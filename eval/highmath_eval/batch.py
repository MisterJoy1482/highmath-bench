"""批量提交：分层抽样 → 组包 → 一次请求多题 → 拆答案。

为什么批量：
  · 每道题单独发一次，光「指令」就要重复 18 次；包成一次，指令只算一遍
  · 单题作答时模型常写一整段解析（300+ 输出 token），包内只要求 `1.A` 一行，
    输出 token 掉一个数量级，花费主要就省在这里
  · 请求数直接除以 18，RPM 3 的免费档也能跑得动

抽样规则（m00932）：
  · 每个「板块 × 难度」层保底 25 题、上限 60 题
  · 层里题越多，抽得越稀：n = 60 × (N / N_max) ** 0.55，再夹到 [25, 60]
    （指数 < 1 → 增长慢于线性，295 题抽 60、147 题抽 41、58 题抽 25）
  · 抽样前先定死题号并落盘 sample.json，重跑按题号去重，不会重复推送

组包规则：
  · 一包 18 题 = 6 板块 × 3 难度 各 1 题（第 1 包取每层第 1 题，第 2 包取第 2 题…）
  · 层用完就跳过，所以靠后的包会短一些
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

CELL_MIN = 25
CELL_MAX = 60
GAMMA = 0.55
PACK_SIZE = 18

SYSTEM = "你是一名高中数学老师，负责批量批阅选择题。只输出答案，不写解析，不说多余的话。"

INSTRUCTION = (
    "下面有 {k} 道高中数学单选题。请逐题作答，每题只给一个选项字母。\n\n"
    "输出格式（严格遵守，每题一行，不要写解析、不要加粗、不要编号以外的文字）：\n"
    "1.A\n"
    "2.C\n"
    "...\n\n"
    "题目：\n"
)

P_ROW = re.compile(
    r"(?m)^\s*[*\-•]?\s*(\d{1,2})\s*[.、,，:：)）]\s*[*_`\s]*\(?\s*([A-Da-d])\s*\)?[*_`\s]*(?![A-Za-z])"
)
P_INLINE = re.compile(r"(?<![\d.])(\d{1,2})\s*[.、:：)）]\s*([A-Da-d])(?![A-Za-z])")


# ---------------------------------------------------------------- 抽样

def cell_quota(n_total: int, n_max: int, lo: int = CELL_MIN, hi: int = CELL_MAX,
               gamma: float = GAMMA) -> int:
    """一层该抽多少题：题多抽得稀，夹在 [lo, hi]，且不超过该层题数。"""
    if n_total <= 0:
        return 0
    if n_max <= 0:
        return min(n_total, lo)
    n = hi * (n_total / n_max) ** gamma
    return int(min(n_total, max(lo if n_total >= lo else n_total, round(n)), hi))


def group_cells(records: Sequence[Dict[str, Any]]) -> "Dict[Tuple[str, str], List[Dict[str, Any]]]":
    cells: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in records:
        cells.setdefault((r.get("board") or "?", r.get("difficulty") or "?"), []).append(r)
    return dict(sorted(cells.items(), key=lambda kv: (kv[0][1], kv[0][0])))


def build_sample(
    records: Sequence[Dict[str, Any]],
    seed: int = 0,
    lo: int = CELL_MIN,
    hi: int = CELL_MAX,
    gamma: float = GAMMA,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """按层抽样，返回（选中的题，清单）。清单里记死题号，重跑不再变。"""
    import random

    cells = group_cells(records)
    n_max = max((len(v) for v in cells.values()), default=0)
    plan = {}
    picked: List[Dict[str, Any]] = []
    for (board, diff), recs in cells.items():
        quota = cell_quota(len(recs), n_max, lo, hi, gamma)
        ordered = sorted(recs, key=lambda r: str(r.get("id")))
        # 用 (seed, 层名) 做种子：同一层永远抽出同一批，不受别的层影响
        random.Random(f"{seed}:{board}:{diff}").shuffle(ordered)
        chosen = sorted(ordered[:quota], key=lambda r: str(r.get("id")))
        plan[f"{board}/{diff}"] = {
            "n_pool": len(recs), "n_pick": quota,
            "ids": [r["id"] for r in chosen],
        }
        picked.extend(chosen)
    picked.sort(key=lambda r: (r.get("difficulty") or "", r.get("board") or "", str(r.get("id"))))
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "seed": seed, "lo": lo, "hi": hi, "gamma": gamma,
        "n_pool": len(records), "n_pick": len(picked),
        "cells": plan,
        "ids": [r["id"] for r in picked],
    }
    return picked, manifest


# ---------------------------------------------------------------- 组包

def make_packages(selected: Sequence[Dict[str, Any]], pack_size: int = PACK_SIZE) -> List[Dict[str, Any]]:
    """组包：轮转取题，装满一包发一包。

    顺序是「每层一道」循环往复，所以第 1 包必然是 18 层各 1 题（层数不足时
    自动多轮补齐），后面每包也都是满的，只有最后一包可能不满。
    """
    cells = group_cells(selected)
    queues = {k: list(v) for k, v in cells.items()}
    flat: List[Dict[str, Any]] = []
    while any(queues.values()):
        for key in list(queues):
            if queues[key]:
                flat.append(queues[key].pop(0))
    packages: List[Dict[str, Any]] = []
    for i in range(0, len(flat), pack_size):
        chunk = flat[i:i + pack_size]
        packages.append({
            "package_id": len(packages) + 1,
            "ids": [r["id"] for r in chunk],
            "items": chunk,
        })
    return packages


def _format_item(idx: int, rec: Dict[str, Any]) -> str:
    opts = [str(o) for o in rec.get("options") or [] if str(o).strip()]
    head = f"{idx}. [{rec.get('board')} · {rec.get('difficulty')}] {str(rec.get('stem', '')).strip()}"
    return head + ("\n" + "\n".join(opts) if opts else "")


def build_package_messages(package: Dict[str, Any]) -> List[Dict[str, str]]:
    items = package["items"]
    body = INSTRUCTION.format(k=len(items)) + "\n\n".join(
        _format_item(i + 1, r) for i, r in enumerate(items)
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": body}]


def build_package_prompt(package: Dict[str, Any]) -> str:
    msgs = build_package_messages(package)
    return msgs[0]["content"] + "\n\n" + msgs[1]["content"]


# ---------------------------------------------------------------- 拆答案

def parse_package(text: str, k: int) -> Dict[int, Optional[str]]:
    """从整包回复里抠出 {包内序号: 选项}。行首选，行内兜底。"""
    out: Dict[int, Optional[str]] = {i: None for i in range(1, k + 1)}
    if not text:
        return out
    for m in P_ROW.finditer(text):
        i = int(m.group(1))
        if 1 <= i <= k and out[i] is None:
            out[i] = m.group(2).upper()
    for m in P_INLINE.finditer(text):
        i = int(m.group(1))
        if 1 <= i <= k and out[i] is None:
            out[i] = m.group(2).upper()
    return out


# ---------------------------------------------------------------- 执行

FATAL_HINTS = ("insufficient", "余额", "quota", "credit", "欠费", "arrears",
               "expired", "suspend", "payment", "account is not available")


def is_fatal(message: str) -> bool:
    """额度/账户类错误：重试也没用，应该停下来保存进度。"""
    low = (message or "").lower()
    return any(h in low for h in FATAL_HINTS)


def _load_done(path: str) -> set:
    """已完成题号。调用失败（method=error）的题不算完成，下次续跑会重试。"""
    done = set()
    if not os.path.exists(path):
        return done
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("method") == "error":
                done.discard(str(row.get("id")))
            else:
                done.add(str(row.get("id")))
    return done


def write_sample(manifest: Dict[str, Any], path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def load_sample(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_balance(spec) -> Optional[float]:
    """查余额（Moonshot 兼容）；查不到返回 None，不影响主流程。"""
    import urllib.error
    import urllib.request

    base = str(getattr(spec, "base_url", "") or "").rstrip("/")
    key_env = getattr(spec, "api_key_env", "") or ""
    key = os.environ.get(key_env, "")
    if not base or not key:
        return None
    url = base + "/users/me/balance"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    try:
        from .providers import _ssl_context
        with urllib.request.urlopen(req, timeout=20, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    try:
        return float(data["data"]["available_balance"])
    except (KeyError, TypeError, ValueError):
        return None


def run_packages(
    spec,
    provider,
    packages: Sequence[Dict[str, Any]],
    out_dir: str,
    resume: bool = True,
    verbose: bool = True,
    max_packages: Optional[int] = None,
    stop_below: float = 0.0,
) -> str:
    """逐包请求，把每题拆成一行写进 pred_<model>.jsonl（与单题模式产物同构）。"""
    from .providers import ProviderError

    os.makedirs(out_dir, exist_ok=True)
    pred_path = os.path.join(out_dir, f"pred_{spec.name}.jsonl")
    done = _load_done(pred_path) if resume else set()

    lock = threading.Lock()
    ok = err = 0
    stopped_reason = None
    t0 = time.time()
    # 限速：免费档 RPM 只有个位数，包与包之间按 rpm 拉开间隔
    rpm = float((getattr(spec, "extra", {}) or {}).get("rpm") or 0)
    gap = 60.0 / rpm if rpm > 0 else 0.0
    last_call = [0.0]

    def pace() -> None:
        if gap <= 0:
            return
        wait = last_call[0] + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        last_call[0] = time.time()
    todo = []
    for pkg in packages:
        remain = [r for r in pkg["items"] if str(r["id"]) not in done]
        if remain:
            todo.append({**pkg, "items": remain})
    if max_packages:
        todo = todo[:max_packages]
    if verbose:
        print(f"[{spec.name}] 待跑 {len(todo)} 包 / {sum(len(p['items']) for p in todo)} 题"
              f"（已完成 {len(done)} 题）")

    progress_path = os.path.join(out_dir, f"progress_{spec.name}.json")

    def save_progress(current: int, remaining: List[Dict[str, Any]], reason: Optional[str]) -> None:
        state = {
            "model": spec.name,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "packages_total": len(todo),
            "packages_done": current,
            "questions_done": ok,
            "questions_failed": err,
            "remaining_ids": [i for p in remaining for i in p["ids"]],
            "stopped_reason": reason,
        }
        with open(progress_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    with open(pred_path, "a", encoding="utf-8") as fout:
        for n, pkg in enumerate(todo, 1):
            if stop_below > 0:
                bal = fetch_balance(spec)
                if bal is not None and bal < stop_below:
                    stopped_reason = f"余额 {bal:.2f} 元 < 阈值 {stop_below:.2f}"
                    save_progress(n - 1, todo[n - 1:], stopped_reason)
                    print(f"\n[停止] {stopped_reason}")
                    print(f"进度已保存 → {progress_path}（已完成 {ok} 题，剩 "
                          f"{sum(len(p['items']) for p in todo[n - 1:])} 题）")
                    break
            items = pkg["items"]
            ts = datetime.now().isoformat(timespec="seconds")
            text = meta = None
            last_exc = None
            for attempt in range(1, 4):          # 429 单独再等等重试，别浪费这一包
                try:
                    pace()
                    ask = getattr(provider, "complete_package", None)
                    if ask is not None:
                        text, meta = ask(items)
                    else:
                        text, meta = provider.complete(build_package_messages(pkg))
                    last_exc = None
                    break
                except ProviderError as exc:
                    last_exc = exc
                    if is_fatal(str(exc)) or "429" not in str(exc):
                        break
                    wait = 20 * attempt
                    print(f"    429 限速，等 {wait}s 重试（第 {attempt} 次）")
                    time.sleep(wait)
            try:
                if last_exc is not None:
                    raise last_exc
            except ProviderError as exc:
                if is_fatal(str(exc)):
                    stopped_reason = str(exc)[:300]
                    save_progress(n - 1, todo[n - 1:], stopped_reason)
                    print(f"\n[停止] {stopped_reason}")
                    print(f"进度已保存 → {progress_path}（已完成 {ok} 题，剩 "
                          f"{sum(len(p['items']) for p in todo[n - 1:])} 题，续跑接着来）")
                    break
                for r in items:
                    fout.write(json.dumps({
                        "id": r["id"], "model": spec.name, "gold": r.get("answer"),
                        "pred": None, "correct": False, "method": "error",
                        "note": str(exc)[:200], "raw": "", "latency_ms": None,
                        "package_id": pkg["package_id"], "ts": ts,
                    }, ensure_ascii=False) + "\n")
                    with lock:
                        err += 1
                fout.flush()
                continue
            answers = parse_package(text, len(items))
            lines = [ln.strip() for ln in str(text).splitlines() if ln.strip()]

            def line_for(i: int) -> str:
                """题目在自己的那一行答案，别把整包 18 条都塞进 raw。"""
                for ln in lines:
                    if re.match(rf"^\**{i}\s*[.:)：)、]\s*[ABCD]\b", ln):
                        return ln
                return str(text)[:200]
            for i, r in enumerate(items, 1):
                pred = answers.get(i)
                gold = str(r.get("answer", "")).strip().upper()
                row = {
                    "id": r["id"], "model": spec.name, "gold": gold,
                    "pred": pred,
                    "correct": pred is not None and pred == gold,
                    "method": "batch" if pred else "batch_missing",
                    "note": "",
                    "raw": line_for(i),
                    "latency_ms": meta.get("latency_ms"),
                    "usage": meta.get("usage"),
                    "finish_reason": meta.get("finish_reason"),
                    "package_id": pkg["package_id"],
                    "pos_in_package": i,
                    "ts": ts,
                }
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                with lock:
                    ok += 1
            fout.flush()
            save_progress(n, todo[n:], None)
            if verbose:
                miss = sum(1 for v in answers.values() if v is None)
                print(f"  包 {n}/{len(todo)}（{len(items)} 题）缺答 {miss}  {time.time() - t0:.0f}s")

    meta_path = os.path.join(out_dir, f"run_meta_{spec.name}.json")
    meta = {
        "model": spec.name, "mode": "batch",
        "model_id": getattr(spec, "model", ""),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "n_packages": len(todo),
        "n_questions": sum(len(p["items"]) for p in todo),
        "max_tokens": getattr(spec, "max_tokens", None),
        "temperature": getattr(spec, "temperature", None),
    }
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                old = json.load(f)
            old.update({k: v for k, v in meta.items() if k != "created_at"})
            old.setdefault("runs", []).append(meta["created_at"])
            meta = old
        except json.JSONDecodeError:
            pass
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    if stopped_reason:
        return pred_path
    save_progress(len(todo), [], None)
    if verbose:
        print(f"[{spec.name}] 完成 {ok} 题、失败 {err} → {pred_path}")
    return pred_path
