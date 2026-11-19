"""评测执行：读题库 → 造 prompt → 调模型 → 存预测。

设计要点：
  · 断点续跑：predictions.jsonl 已存在的题号直接跳过，API 中途断了不白跑
  · 并发 + 重试：默认 8 并发，provider 内部带指数退避
  · 元信息落盘：run_meta.json 记下模型、prompt 变体、题库哈希，汇报时可以复现
  · 分层抽样：--limit 时按「板块 × 难度」等比抽，保证小样本也各层都有
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from .prompts import build_messages, pick_shots
from .providers import BaseProvider, ModelSpec, ProviderError

# 模块级常量，便于 report 里引用
DEFAULT_DATASET = os.path.join("data", "benchmark", "benchmark.jsonl")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def load_dataset(path: str) -> List[Dict[str, Any]]:
    recs = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


def select_records(
    recs: Sequence[Dict[str, Any]],
    limit: Optional[int] = None,
    subset: str = "core",
    seed: int = 0,
) -> List[Dict[str, Any]]:
    pool = list(recs)
    if subset == "core":
        pool = [r for r in pool if r.get("subset", "core") == "core"]
    if not limit or limit >= len(pool):
        return pool
    # 分层抽样：每个 (board, difficulty) 桶内按比例取，避免抽到全是函数基础题
    rng = random.Random(seed)
    buckets: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in pool:
        buckets.setdefault((r.get("board"), r.get("difficulty")), []).append(r)
    for b in buckets.values():
        rng.shuffle(b)
    total = len(pool)
    quota = {k: max(1, round(len(v) * limit / total)) for k, v in buckets.items()}
    # 修正配额总数
    picked: List[Dict[str, Any]] = []
    for k, v in buckets.items():
        picked.extend(v[: quota[k]])
    while len(picked) > limit:
        picked.pop()
    while len(picked) < limit:
        for k, v in buckets.items():
            if len(v) > quota[k] and len(picked) < limit:
                picked.append(v[quota[k]])
                quota[k] += 1
    picked.sort(key=lambda r: str(r.get("id")))
    return picked


def _load_done(path: str) -> set:
    done = set()
    if not os.path.exists(path):
        return done
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                done.add(str(json.loads(line)["id"]))
            except (json.JSONDecodeError, KeyError):
                continue
    return done


def run(
    spec: ModelSpec,
    provider: BaseProvider,
    records: Sequence[Dict[str, Any]],
    out_dir: str,
    pool_for_shots: Sequence[Dict[str, Any]] = (),
    shots: int = 0,
    strict: bool = False,
    workers: int = 8,
    resume: bool = True,
    dataset_path: str = DEFAULT_DATASET,
    seed: int = 0,
    verbose: bool = True,
) -> str:
    os.makedirs(out_dir, exist_ok=True)
    pred_path = os.path.join(out_dir, f"pred_{spec.name}.jsonl")
    done = _load_done(pred_path) if resume else set()
    todo = [r for r in records if str(r.get("id")) not in done]

    if verbose:
        print(f"[{spec.name}] 共 {len(records)} 题，已完成 {len(done)}，本次待跑 {len(todo)}")

    lock = threading.Lock()
    counter = {"ok": 0, "err": 0}
    t_start = time.time()

    def work(rec: Dict[str, Any]) -> Dict[str, Any]:
        shot_recs = pick_shots(rec, pool_for_shots or records, shots, seed=seed) if shots else []
        messages = build_messages(rec, shots=shot_recs, strict=strict)
        try:
            text, meta = provider.complete(messages, record=rec)
        except ProviderError as exc:
            return {
                "id": rec["id"], "model": spec.name, "gold": rec.get("answer"),
                "pred": None, "correct": False, "method": "error",
                "note": str(exc)[:200], "raw": "", "latency_ms": None,
                "ts": datetime.now().isoformat(timespec="seconds"),
            }
        # 延迟 import 避免循环
        from .extract import extract_choice, extract_note

        pred, method = extract_choice(text)
        return {
            "id": rec["id"],
            "model": spec.name,
            "gold": str(rec.get("answer", "")).strip().upper(),
            "pred": pred,
            "correct": pred is not None and pred == str(rec.get("answer", "")).strip().upper(),
            "method": method,
            "note": extract_note(text),
            "raw": text,
            "latency_ms": meta.get("latency_ms"),
            "usage": meta.get("usage"),
            "ts": datetime.now().isoformat(timespec="seconds"),
        }

    with open(pred_path, "a", encoding="utf-8") as fout, ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(work, r): r for r in todo}
        for fut in as_completed(futures):
            row = fut.result()
            with lock:
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                fout.flush()
                if row["method"] == "error":
                    counter["err"] += 1
                else:
                    counter["ok"] += 1
                n = counter["ok"] + counter["err"]
                if verbose and (n % 50 == 0 or n == len(todo)):
                    print(f"  {n}/{len(todo)}  用时 {time.time() - t_start:.0f}s")

    meta_path = os.path.join(out_dir, f"run_meta_{spec.name}.json")
    meta = {
        "model": spec.name,
        "provider": spec.provider,
        "model_id": spec.model,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "dataset": dataset_path,
        "dataset_sha256_16": sha256_file(dataset_path),
        "n_records": len(records),
        "shots": shots,
        "strict_prompt": strict,
        "temperature": spec.temperature,
        "max_tokens": spec.max_tokens,
        "python": sys.version.split()[0],
        "host": socket.gethostname(),
    }
    if os.path.exists(meta_path):
        with open(meta_path, "r", encoding="utf-8") as f:
            old = json.load(f)
        old.update({k: v for k, v in meta.items() if k != "created_at"})
        old.setdefault("runs", []).append(meta["created_at"])
        meta = old
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    if verbose:
        print(f"[{spec.name}] 完成，预测写入 {pred_path}")
    return pred_path
