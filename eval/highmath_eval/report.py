"""汇总成一份 report.md + 控制台摘要。

不做花哨的东西：markdown 表格 + 几句自动生成的结论，够直接搬进 PPT 或邮件。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from .score import (
    BOARDS,
    DIFFS,
    board_table,
    difficulty_table,
    format_table,
    pct,
    summary_table,
)


def build_report(
    results: List[Dict[str, Any]],
    dataset_info: Dict[str, Any],
    error_summaries: Optional[List[Dict[str, Any]]] = None,
    out_dir: str = ".",
    prompt_note: str = "",
) -> str:
    os.makedirs(out_dir, exist_ok=True)
    lines: List[str] = []
    a = lines.append

    a("# HighMath-Bench 基础评测报告")
    a("")
    a(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}　｜　"
      f"评测集：{dataset_info.get('n', '?')} 题（{dataset_info.get('subset_note', '')}）")
    a("")
    a("## 1. 评测设置")
    a("")
    a(f"- 数据：{dataset_info.get('path', '')}（sha256 前 16 位 `{dataset_info.get('sha', '')}`）")
    a(f"- Prompt：{prompt_note or 'E-Eval answer-only 模板，zero-shot，temperature=0'}")
    a(f"- 判分：抽取选项字母与标准答案严格比对；无效输出按错计，另报有效作答率")
    a("")
    a("## 2. 总体准确率")
    a("")
    a(summary_table(results))
    a("")
    a("## 3. 分板块")
    a("")
    a(board_table(results))
    a("")
    a("## 4. 分难度")
    a("")
    a(difficulty_table(results))
    a("")

    # ---- 自动结论
    a("## 5. 初步结论")
    a("")
    for line in _insights(results):
        a(f"- {line}")
    a("")

    if error_summaries:
        a("## 6. 错题概览")
        a("")
        rows = []
        for s in error_summaries:
            t = s.get("by_auto_type", {})
            rows.append([s.get("model", ""), str(s.get("total_errors", 0)),
                         str(t.get("答错（待人工细分）", 0)),
                         str(t.get("未输出有效答案", 0)),
                         str(t.get("拒答/无法确定", 0)),
                         str(t.get("调用失败", 0))])
        a(format_table(["模型", "错题数", "答错", "无有效答案", "拒答", "调用失败"], rows,
                       ["left", "right", "right", "right", "right", "right"]))
        a("")
        for s in error_summaries:
            pts = s.get("top_points") or {}
            if pts:
                top = "、".join(list(pts.keys())[:8])
                a(f"- **{s.get('model')}** 错题高频考点：{top}")
        a("")
        a("> 自动分类只区分「拒答 / 无有效答案 / 调用失败」这类可靠判定的情况；"
          "「答错」的原因需按 `manual_type` 人工标注（概念混淆、计算错误、审题遗漏…）。")
        a("")

    a("## 7. 产物")
    a("")
    a("- `pred_<model>.jsonl`：逐题原始输出（含抽取方式、耗时），可复核、可重算")
    a("- `report/tables/scores_*.csv`：总体 / 板块 / 难度 / 板块×难度 统计")
    a("- `report/errors/errors_<model>.csv`：错题清单，`manual_type`、`manual_note` 两列留空待人工标注")
    a("- `report/errors/errors_samples_<model>.md`：按板块抽样的错题示例，可直接贴进汇报")
    a("- `pred_<model>.jsonl` 同名目录下 `run_meta_<model>.json`：模型、prompt 变体、题库哈希，保证可复现")
    a("")

    path = os.path.join(out_dir, "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def _insights(results: List[Dict[str, Any]]) -> List[str]:
    out = []
    if not results:
        return out
    ranked = sorted(results, key=lambda r: -r["overall"]["accuracy"])
    if len(ranked) >= 2:
        best, worst = ranked[0], ranked[-1]
        gap = (best["overall"]["accuracy"] - worst["overall"]["accuracy"]) * 100
        out.append(f"总体最强 **{best['model']}**（{pct(best['overall']['accuracy'])}），"
                   f"最弱 **{worst['model']}**（{pct(worst['overall']['accuracy'])}），"
                   f"相差 {gap:.1f} 个百分点。")

    # 各模型最弱/最强板块（题数太少的板块不下结论）
    for r in results:
        bs = {k: v for k, v in r["by_board"].items() if v["n"] >= 20}
        if len(bs) >= 2:
            low = min(bs.items(), key=lambda kv: kv[1]["accuracy"])
            high = max(bs.items(), key=lambda kv: kv[1]["accuracy"])
            out.append(f"{r['model']}：最弱板块 **{low[0]}**（{pct(low[1]['accuracy'])}，n={low[1]['n']}），"
                       f"最强板块 **{high[0]}**（{pct(high[1]['accuracy'])}，n={high[1]['n']}）。")
    thin = sorted({k for r in results for k, v in r["by_board"].items() if v["n"] < 30})
    if thin:
        out.append(f"题量不足 30 的板块（{ '、'.join(thin) }）不单独下结论，看合并指标。")

    # 难度梯度
    for r in results:
        ds = r["by_difficulty"]
        if "基础" in ds and "压轴" in ds:
            drop = (ds["基础"]["accuracy"] - ds["压轴"]["accuracy"]) * 100
            out.append(f"{r['model']} 难度梯度：基础 {pct(ds['基础']['accuracy'])} → "
                       f"压轴 {pct(ds['压轴']['accuracy'])}（下降 {drop:.1f} 个百分点）。")

    # 无效输出
    for r in results:
        o = r["overall"]
        if o["valid_rate"] < 0.98:
            out.append(f"{r['model']} 有效作答率 {pct(o['valid_rate'])}，"
                       f"有 {o['n'] - o['valid']} 题没抽出选项（拒答或输出格式异常），"
                       f"这部分要在 prompt / 抽取规则上单独查。")
    return out


def print_report_summary(results: List[Dict[str, Any]], path: str) -> None:
    print("\n=== 总体 ===")
    print(summary_table(results))
    print("\n=== 分板块 ===")
    print(board_table(results))
    print("\n=== 分难度 ===")
    print(difficulty_table(results))
    print(f"\n报告已生成：{path}")
