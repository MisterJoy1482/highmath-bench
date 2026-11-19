"""错题归档与粗分类。

自动分类只做「能靠规则可靠判断」的部分（拒答、抽不出答案、题干缺图、
调用失败），剩下的「答错」一律标成待人工细分——乱猜错误原因比不猜更糟。

导出两份东西：
  · errors_<model>.csv：全量错题，manual_type / manual_note 两列留空给人工填
  · error_summary.json：错题按板块/难度/考点的分布，汇报时直接用
"""

from __future__ import annotations

import csv
import json
import os
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .prompts import has_image_placeholder

MANUAL_TYPES = [
    "概念混淆",
    "计算错误",
    "审题遗漏条件",
    "图形/空间想象错误",
    "分类讨论不全",
    "多步推理中断",
    "公式记忆错误",
    "猜答案",
    "题干或答案本身有误",
    "输出格式问题",
    "其他",
]

REFUSAL = re.compile(r"无法(?:确定|判断|解答|作答|得出)|不能确定|题目(?:有误|信息不足|缺少条件)|缺少(?:必要)?条件|信息不足|无解")


def load_keywords(spec_path: str) -> List[tuple[str, List[str]]]:
    """板块关键词表，用来给错题打考点标签（粗粒度，只为聚合用）。"""
    if not os.path.exists(spec_path):
        return []
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    return [(b["name"], b.get("keywords", [])) for b in spec.get("boards", [])]


def tag_points(rec: Mapping, keywords: Sequence[tuple[str, List[str]]]) -> str:
    text = str(rec.get("stem", ""))
    hits: List[str] = []
    for _, kws in keywords:
        for kw in kws:
            if kw and kw in text:
                hits.append(kw)
    # 去重、保序
    seen, uniq = set(), []
    for h in hits:
        if h not in seen:
            seen.add(h)
            uniq.append(h)
    return "、".join(uniq[:4])


def classify(row: Mapping, rec: Mapping) -> str:
    raw = str(row.get("raw", ""))
    if row.get("method") == "error":
        return "调用失败"
    if row.get("pred") is None:
        if REFUSAL.search(raw):
            return "拒答/无法确定"
        return "未输出有效答案"
    if has_image_placeholder(str(rec.get("stem", ""))):
        return "题干含图（信息缺失）"
    return "答错（待人工细分）"


def build_errors(
    pred_path: str,
    records: Mapping[str, Mapping],
    out_dir: str,
    keywords: Sequence[tuple[str, List[str]]] = (),
    model_name: Optional[str] = None,
    max_raw: int = 500,
) -> Dict[str, Any]:
    from .score import load_predictions

    os.makedirs(out_dir, exist_ok=True)
    rows = load_predictions(pred_path)
    model = model_name or (rows[0].get("model") if rows else "model")

    errs: List[Dict[str, Any]] = []
    for r in rows:
        if r.get("correct"):
            continue
        rec = records.get(str(r["id"])) or {}
        errs.append({
            "model": model,
            "id": r["id"],
            "board": rec.get("board", ""),
            "difficulty": rec.get("difficulty", ""),
            "gold": r.get("gold", ""),
            "pred": r.get("pred") or "",
            "method": r.get("method", ""),
            "auto_type": classify(r, rec),
            "考点": tag_points(rec, keywords),
            "stem": str(rec.get("stem", ""))[:200],
            "options": " | ".join(rec.get("options") or []),
            "raw": str(r.get("raw", ""))[:max_raw].replace("\n", " "),
            "gold_analysis": str(rec.get("analysis", ""))[:300].replace("\n", " "),
            "manual_type": "",
            "manual_note": "",
        })

    csv_path = os.path.join(out_dir, f"errors_{model}.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(errs[0].keys()) if errs else
                           ["model", "id", "board", "difficulty", "gold", "pred", "method",
                            "auto_type", "考点", "stem", "options", "raw", "gold_analysis",
                            "manual_type", "manual_note"])
        w.writeheader()
        w.writerows(errs)

    summary = summarize(errs)
    summary["model"] = model
    summary["csv"] = csv_path
    summary["manual_types"] = MANUAL_TYPES
    with open(os.path.join(out_dir, f"error_summary_{model}.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    write_samples(errs, os.path.join(out_dir, f"errors_samples_{model}.md"))
    return summary


def summarize(errs: List[Dict[str, Any]]) -> Dict[str, Any]:
    def count(key: str) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for e in errs:
            out[str(e.get(key, ""))] = out.get(str(e.get(key, "")), 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    points: Dict[str, int] = {}
    for e in errs:
        for p in str(e.get("考点", "")).split("、"):
            if p:
                points[p] = points.get(p, 0) + 1
    return {
        "total_errors": len(errs),
        "by_auto_type": count("auto_type"),
        "by_board": count("board"),
        "by_difficulty": count("difficulty"),
        "by_method": count("method"),
        "top_points": dict(sorted(points.items(), key=lambda kv: -kv[1])[:20]),
    }


def write_samples(errs: List[Dict[str, Any]], path: str, per_board: int = 2) -> None:
    """按板块各抽几道错题写成 md，方便直接贴进汇报。"""
    rng = random.Random(0)
    by_board: Dict[str, List[Dict[str, Any]]] = {}
    for e in errs:
        if e["auto_type"] == "答错（待人工细分）":
            by_board.setdefault(e["board"], []).append(e)
    lines = ["# 错题样例（自动抽取，供人工复核与汇报摘录）", ""]
    for board, items in by_board.items():
        rng.shuffle(items)
        for e in items[:per_board]:
            lines += [
                f"## [{e['board']} · {e['difficulty']}] 题号 {e['id']}",
                "",
                f"- 正确答案：**{e['gold']}**　模型答案：**{e['pred'] or '（无效）'}**",
                f"- 题干：{e['stem']}",
                f"- 选项：{e['options']}",
                f"- 模型输出：`{e['raw'][:200]}`",
                f"- 官方解析：{e['gold_analysis'][:200] or '（无）'}",
                "",
            ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
