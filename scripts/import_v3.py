#!/usr/bin/env python3
"""把同学交付的 benchmark_v3 清洗后导入为项目主数据集。

规则（按优先级）：
  1) 题干提到图但 img_url 为空 -> 不可解，剔除
  2) 选项里含 {{img:N}} 占位符 -> 选项损坏，剔除
  3) 题干开头是截断片段（的/个/种/张/同/条/名/位/次/年/右标点/连词） -> 剔除
  4) 题干有连续标点 -> 剔除
  5) 已知丢数字的题（硬编码 id） -> 剔除
  6) 答案不在选项 / 选项重复 / 题干过短 -> 剔除
  7) 题干含 {{img:N}} 且确有配图 -> 保留但标 extended（纯文本模型答不了）

产物：
  dataset/benchmark_v3.clean.jsonl      清洗后（v3 原始 schema）
  dataset/removed.csv                   剔除清单
  data/benchmark/benchmark.jsonl        本项目 schema（评测脚本直接吃）
  data/benchmark/stats.json             分布统计
旧数据集归档到 data/benchmark/archive/。
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "交付_数据集与评测脚本" / "dataset" / "benchmark_v3.template.jsonl"
OUTDIR = ROOT / "交付_数据集与评测脚本" / "dataset"
BENCH = ROOT / "data" / "benchmark"

FIG_WORDS = re.compile(r"如图|下图|上图|图中|图所示|三视图|图示|见图")
IMG_REF = re.compile(r"\{\{img:(\d+)\}\}")
TRUNC_START = re.compile(r"^(的|个|种|张|同|条|名|位|次|年|月|日|元|米|）|\)|，|。|、|；|：|．|\.)")
BLANK_SUB = re.compile(r"_{3,}")
NUM_PREFIX = re.compile(r"^\s*(?:\d{1,2}\s*[、.．]|[（(]\s*\d{1,2}\s*[）)])\s*")
DUP_PUNCT = re.compile(r"[，。、；]{2,}")
# 明确被清洗掉数字的题（人工核对）
MANUAL_DROP = {
    "1010jiajiao-d6ffdbd39213048351ecd758daaba41b": "题干丢数字：每个顶点染上?种颜色",
    "1010jiajiao-7f4aae6c23f218cb": "题干留空：共有 种不同的支撑身体的方式",
}
DIFF_MAP = {"easy": "基础", "medium": "中档", "hard": "压轴"}


def why_drop(rec: dict) -> str:
    q = rec["question"].strip()
    ch = rec["choices"]
    ans = rec["answers"]
    if rec["id"] in MANUAL_DROP:
        return MANUAL_DROP[rec["id"]]
    if FIG_WORDS.search(q) and not rec.get("img_url"):
        return "题干提图但无图"
    if any("{{img" in v for v in ch.values()):
        return "选项含图占位符"
    if TRUNC_START.match(q):
        return "题干开头截断"
    if BLANK_SUB.search(q):
        return "题干下标被清空"
    if DUP_PUNCT.search(q):
        return "题干连续标点"
    if len(q) < 10:
        return "题干过短"
    if not ans or ans[0] not in ch:
        return "答案不在选项"
    if len(set(ch.values())) < 4:
        return "选项重复"
    return ""


def IMG_PATH(url: str) -> str:
    """回到正斜杠 + 相对项目根的路径，跨平台可用。"""
    return "交付_数据集与评测脚本/dataset/" + url.replace("\\", "/")


def to_project(rec: dict, new_id: int) -> dict:
    ext = rec["metadata"]["extensions"]
    q = IMG_REF.sub("（图）", NUM_PREFIX.sub("", rec["question"].strip()))
    opts = [f"{k}. {IMG_REF.sub('（图）', rec['choices'][k]).strip()}" for k in "ABCD"]
    if "{{img" in rec["question"] or ext.get("subset") == "extended":
        subset = "extended"
    else:
        subset = "core"
    imp = ext.get("has_formula_image") or any("{{img" in v for v in rec["choices"].values())
    n_img = len(IMG_REF.findall(rec["question"]))
    img = IMG_PATH(rec["img_url"]) if rec.get("img_url") else ""
    if img and not (ROOT / img).exists():
        img = ""  # 下载失败/坏文件的死链不要写进数据
    return {
        "id": new_id,
        "source_url": rec["metadata"]["source"].get("url") or "",
        "board": ext.get("board") or (rec["metadata"]["content"].get("knowledge_points") or ["未标注"])[0],
        "sub_board": ext.get("sub_board"),
        "difficulty": DIFF_MAP.get(rec["metadata"]["content"].get("difficulty"), "中档"),
        "difficulty_score": ext.get("difficulty_score"),
        "stem": q,
        "options": opts,
        "answer": rec["answers"][0],
        "analysis": (rec["metadata"].get("answer") or {}).get("explanation") or "",
        "images": [img] if img else [],
        "img_placeholders": n_img,
        "images_incomplete": bool(img and n_img > 1),
        "has_formula_image": bool(imp),
        "subset": subset,
        "stem_len": len(q),
    }


def main() -> None:
    rows = [json.loads(l) for l in SRC.open(encoding="utf-8")]
    kept, dropped = [], []
    for rec in rows:
        reason = why_drop(rec)
        if reason:
            dropped.append({"id": rec["id"], "reason": reason,
                            "question": rec["question"][:80].replace("\n", " ")})
        else:
            kept.append(rec)

    # 题干去重（保留先出现的）
    seen, uniq = set(), []
    for rec in kept:
        key = re.sub(r"\s+", "", rec["question"])
        if key in seen:
            dropped.append({"id": rec["id"], "reason": "题干重复", "question": rec["question"][:80]})
            continue
        seen.add(key)
        uniq.append(rec)

    clean_path = OUTDIR / "benchmark_v3.clean.jsonl"
    with clean_path.open("w", encoding="utf-8") as f:
        for rec in uniq:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    removed_path = OUTDIR / "removed.csv"
    with removed_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "reason", "question"])
        w.writeheader()
        w.writerows(dropped)

    BENCH.mkdir(parents=True, exist_ok=True)
    archive = BENCH / "archive"
    old = BENCH / "benchmark.jsonl"
    if old.exists():
        archive.mkdir(exist_ok=True)
        target = archive / "benchmark_v1_1400.jsonl"
        if not target.exists():          # 只归档一次，重跑不覆盖
            old.replace(target)

    proj = [to_project(rec, i) for i, rec in enumerate(uniq, 1)]
    with old.open("w", encoding="utf-8") as f:
        for rec in proj:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def dist(key):
        return dict(Counter(r[key] for r in proj))

    stats = {
        "raw_total": len(rows),
        "kept": len(proj),
        "dropped": len(dropped),
        "drop_reasons": dict(Counter(d["reason"] for d in dropped)),
        "subset": dist("subset"),
        "board": dist("board"),
        "difficulty": dist("difficulty"),
        "answer_dist": dist("answer"),
        "source": dict(Counter("1010jiajiao" if "1010" in r["source_url"] else "jyeoo" for r in proj)),
        "avg_stem_len": round(sum(r["stem_len"] for r in proj) / max(1, len(proj)), 1),
        "with_analysis": sum(1 for r in proj if r["analysis"]),
        "note": "由交付包 benchmark_v3 清洗导入；见 docs/数据清洗说明.md",
    }
    (BENCH / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"原始 {len(rows)} -> 保留 {len(proj)}，剔除 {len(dropped)}")
    for reason, n in Counter(d["reason"] for d in dropped).most_common():
        print(f"  {reason}: {n}")
    print("板块:", stats["board"])
    print("难度:", stats["difficulty"])
    print("subset:", stats["subset"])
    print("答案:", stats["answer_dist"])


if __name__ == "__main__":
    main()
