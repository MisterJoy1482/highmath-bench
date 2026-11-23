"""打分与统计：总体 / 板块 / 难度 / 板块×难度。

口径说明（汇报时必须讲清楚）：
  · accuracy：无效输出（抽不出字母、拒答、调用失败）一律记为错，符合「模型没答对」
  · valid_rate：能抽出有效选项的比例，用来区分「能力问题」和「输出格式问题」
  · 95% CI：Wilson 区间，1400 题时半宽约 ±2%，换小样本时别把 1% 的差距当真
"""

from __future__ import annotations

import json
import math
import os
import unicodedata
from typing import Any, Dict, Iterable, List, Optional

BOARDS = ["函数", "导数及其应用", "数列", "立体几何", "解析几何", "概率与统计"]
DIFFS = ["基础", "中档", "压轴"]


# ---------------------------------------------------------------- 基础统计
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def _bucket(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    correct = sum(1 for r in rows if r.get("correct"))
    valid = sum(1 for r in rows if r.get("pred"))
    lo, hi = wilson(correct, n)
    return {
        "n": n,
        "correct": correct,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "valid": valid,
        "valid_rate": round(valid / n, 4) if n else 0.0,
        "accuracy_valid_only": round(correct / valid, 4) if valid else 0.0,
        "ci95": [round(lo, 4), round(hi, 4)],
    }


def score(pred_rows: Iterable[Dict[str, Any]], records: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    # 调用失败（余额/网络/超时）不算测评：整行剔除，不进分母，也不算错
    rows = [r for r in pred_rows
            if str(r.get("id")) in records and r.get("method") != "error"]
    by_board: Dict[str, List[Dict[str, Any]]] = {}
    by_diff: Dict[str, List[Dict[str, Any]]] = {}
    by_bd: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        rec = records[str(r["id"])]
        b, d = rec.get("board", "未知"), rec.get("difficulty", "未知")
        by_board.setdefault(b, []).append(r)
        by_diff.setdefault(d, []).append(r)
        by_bd.setdefault(f"{b}/{d}", []).append(r)

    model = rows[0].get("model") if rows else None
    return {
        "model": model,
        "overall": _bucket(rows),
        "by_board": {k: _bucket(v) for k, v in sorted(by_board.items(), key=lambda kv: -len(kv[1]))},
        "by_difficulty": {k: _bucket(v) for k, v in sorted(by_diff.items(), key=lambda kv: DIFFS.index(kv[0]) if kv[0] in DIFFS else 99)},
        "by_board_difficulty": {k: _bucket(v) for k, v in sorted(by_bd.items())},
        "methods": _method_stats(rows),
    }


def _method_stats(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for r in rows:
        m = r.get("method", "unknown")
        out[m] = out.get(m, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def load_records_by_id(path: str) -> Dict[str, Dict[str, Any]]:
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                r = json.loads(line)
                out[str(r["id"])] = r
    return out


def load_predictions(path: str) -> List[Dict[str, Any]]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    # 同一题重复跑过就取最后一条
    latest: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        latest[str(r["id"])] = r
    return list(latest.values())


# ---------------------------------------------------------------- 表格输出
def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _pad(s: str, w: int, align: str = "left") -> str:
    gap = max(0, w - _width(s))
    if align == "right":
        return " " * gap + s
    if align == "center":
        left = gap // 2
        return " " * left + s + " " * (gap - left)
    return s + " " * gap


def format_table(headers: List[str], rows: List[List[str]], aligns: Optional[List[str]] = None) -> str:
    aligns = aligns or ["left"] * len(headers)
    widths = [max(_width(h), *(_width(str(r[i])) for r in rows)) if rows else _width(h) for i, h in enumerate(headers)]
    line = "  ".join(_pad(h, widths[i]) for i, h in enumerate(headers))
    sep = "  ".join("-" * widths[i] for i in range(len(headers)))
    body = "\n".join("  ".join(_pad(str(c), widths[i], aligns[i]) for i, c in enumerate(r)) for r in rows)
    return "\n".join([line, sep, body])


def pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def summary_table(results: List[Dict[str, Any]]) -> str:
    rows = []
    for r in results:
        o = r["overall"]
        rows.append([
            str(r["model"]), str(o["n"]), pct(o["accuracy"]),
            f"{pct(o['ci95'][0])}~{pct(o['ci95'][1])}",
            pct(o["valid_rate"]),
            pct(o["accuracy_valid_only"]),
        ])
    return format_table(
        ["模型", "题数", "准确率", "95% CI", "有效作答率", "有效作答准确率"],
        rows,
        ["left", "right", "right", "center", "right", "right"],
    )


def board_table(results: List[Dict[str, Any]]) -> str:
    models = [r["model"] for r in results]
    boards = [b for b in BOARDS if any(b in r["by_board"] for r in results)]
    rows = []
    for b in boards:
        cells = [str(next((r["by_board"][b]["n"] for r in results if b in r["by_board"]), 0))]
        for r in results:
            cells.append(pct(r["by_board"][b]["accuracy"]) if b in r["by_board"] else "-")
        rows.append([b] + cells)
    return format_table(["板块", "题数"] + [str(m) for m in models], rows,
                        ["left", "right"] + ["right"] * len(models))


def difficulty_table(results: List[Dict[str, Any]]) -> str:
    models = [r["model"] for r in results]
    rows = []
    for d in DIFFS:
        if not any(d in r["by_difficulty"] for r in results):
            continue
        cells = [str(next((r["by_difficulty"][d]["n"] for r in results if d in r["by_difficulty"]), 0))]
        for r in results:
            cells.append(pct(r["by_difficulty"][d]["accuracy"]) if d in r["by_difficulty"] else "-")
        rows.append([d] + cells)
    return format_table(["难度", "题数"] + [str(m) for m in models], rows,
                        ["left", "right"] + ["right"] * len(models))


def write_tables_csv(results: List[Dict[str, Any]], out_dir: str) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def dump(name: str, rows: List[List[Any]], header: List[str]) -> None:
        import csv

        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        written.append(path)

    models = [r["model"] for r in results]

    def long_rows(key: str) -> List[List[Any]]:
        rows = []
        for r in results:
            for k, v in r[key].items():
                rows.append([r["model"], k, v["n"], v["correct"], v["accuracy"], v["valid_rate"], v["ci95"][0], v["ci95"][1]])
        return rows

    header = ["model", "group", "n", "correct", "accuracy", "valid_rate", "ci95_low", "ci95_high"]
    dump("scores_by_board.csv", long_rows("by_board"), header)
    dump("scores_by_difficulty.csv", long_rows("by_difficulty"), header)
    dump("scores_by_board_difficulty.csv", long_rows("by_board_difficulty"), header)
    dump("scores_overall.csv",
         [[r["model"], r["overall"]["n"], r["overall"]["correct"], r["overall"]["accuracy"],
           r["overall"]["valid_rate"], r["overall"]["ci95"][0], r["overall"]["ci95"][1]] for r in results],
         ["model", "n", "correct", "accuracy", "valid_rate", "ci95_low", "ci95_high"])
    return written


def print_score(result: Dict[str, Any]) -> None:
    o = result["overall"]
    print(f"\n模型：{result['model']}    题数：{o['n']}    准确率：{pct(o['accuracy'])} "
          f"(95% CI {pct(o['ci95'][0])}~{pct(o['ci95'][1])})    有效作答率：{pct(o['valid_rate'])}")
    print("\n按板块：")
    print(format_table(["板块", "题数", "准确率", "有效作答率"],
                       [[k, str(v["n"]), pct(v["accuracy"]), pct(v["valid_rate"])] for k, v in result["by_board"].items()],
                       ["left", "right", "right", "right"]))
    print("\n按难度：")
    print(format_table(["难度", "题数", "准确率", "有效作答率"],
                       [[k, str(v["n"]), pct(v["accuracy"]), pct(v["valid_rate"])] for k, v in result["by_difficulty"].items()],
                       ["left", "right", "right", "right"]))
    print("\n答案抽取方式分布：")
    print(format_table(["方式", "题数"], [[k, str(v)] for k, v in result["methods"].items()],
                       ["left", "right"]))
