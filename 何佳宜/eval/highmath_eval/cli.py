"""命令行入口。

常用：
    python eval/run_eval.py prompts            # 只生成 prompt，看格式
    python eval/run_eval.py demo               # 全流程离线演练（Mock 模型）
    python eval/run_eval.py run -m qwen,deepseek --limit 100
    python eval/run_eval.py score -p results/eval/<run>/predictions.jsonl
    python eval/run_eval.py report -p results/eval/<run>/predictions.jsonl
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List

from . import errors as err_mod
from . import prompts as p_mod
from .providers import build_provider, load_specs
from .report import build_report, print_report_summary
from .batch import (
    build_sample,
    build_package_prompt,
    load_sample,
    make_packages,
    run_packages,
    write_sample,
)
from .runner import load_dataset, run, select_records, sha256_file
from .score import (
    format_table,
    load_predictions,
    load_records_by_id,
    pct,
    print_score,
    score,
    summary_table,
    write_tables_csv,
)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # eval/
ROOT = os.path.dirname(HERE)                                        # 项目根
DEFAULT_DATASET = os.path.join(ROOT, "data", "benchmark", "benchmark.jsonl")
DEFAULT_CONFIG = os.path.join(HERE, "config", "models.json")
EXAMPLE_CONFIG = os.path.join(HERE, "config", "models.example.json")
SPEC_PATH = os.path.join(ROOT, "data", "benchmark", "spec.json")
RESULTS = os.path.join(ROOT, "results", "eval")


def _dataset(path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def _load_specs_or_fail(path: str):
    if not os.path.exists(path):
        sys.exit(f"找不到模型配置：{path}\n先复制模板：cp {EXAMPLE_CONFIG} {path}")
    return load_specs(path)


def cmd_prompts(args: argparse.Namespace) -> None:
    recs = load_dataset(_dataset(args.dataset))
    selected = select_records(recs, args.limit, args.subset, seed=args.seed)
    out = _dataset(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for r in selected:
            shots = p_mod.pick_shots(r, recs, args.shots, seed=args.seed) if args.shots else []
            f.write(json.dumps({
                "id": r["id"],
                "board": r.get("board"),
                "difficulty": r.get("difficulty"),
                "gold": r.get("answer"),
                "prompt": p_mod.build_prompt(r, shots=shots, strict=args.strict),
            }, ensure_ascii=False) + "\n")
    print(f"已生成 {len(selected)} 条 prompt → {out}\n")
    print("=" * 70)
    for r in selected[:2]:
        print(p_mod.build_prompt(r, strict=args.strict))
        print("-" * 70)


def cmd_run(args: argparse.Namespace) -> None:
    specs = _load_specs_or_fail(args.config)
    names = [n.strip() for n in args.models.split(",") if n.strip()] if args.models else list(specs)
    unknown = [n for n in names if n not in specs]
    if unknown:
        sys.exit(f"配置里没有这些模型：{unknown}\n可用：{list(specs)}")

    ds = _dataset(args.dataset)
    recs = load_dataset(ds)
    selected = select_records(recs, args.limit, args.subset, seed=args.seed)
    out_dir = args.out or os.path.join(RESULTS, args.run_name)
    print(f"数据集 {len(recs)} 题 → 本次评测 {len(selected)} 题；输出目录 {out_dir}")

    for name in names:
        spec = specs[name]
        try:
            provider = build_provider(spec)
        except Exception as exc:  # 配置/密钥问题，给一行人话，别甩 traceback
            sys.exit(f"[{name}] {exc}")
        run(spec, provider, selected, out_dir, pool_for_shots=recs,
            shots=args.shots, strict=args.strict, workers=args.workers,
            resume=not args.no_resume, dataset_path=ds, seed=args.seed)
    print("\n跑完。下一步：")
    for name in names:
        print(f"  python eval/run_eval.py score  -p {out_dir}/pred_{name}.jsonl")
    print(f"  python eval/run_eval.py report -p {out_dir}")


def _score_one(pred_path: str, dataset: str) -> Dict[str, Any]:
    recs = load_records_by_id(dataset)
    rows = load_predictions(pred_path)
    return score(rows, recs)


def cmd_score(args: argparse.Namespace) -> None:
    ds = _dataset(args.dataset)
    result = _score_one(args.pred, ds)
    print_score(result)
    out_dir = args.out or os.path.dirname(os.path.abspath(args.pred))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, f"score_{result['model']}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    write_tables_csv([result], os.path.join(out_dir, "tables"))
    print(f"\n已写出 score_{result['model']}.json 与 tables/*.csv → {out_dir}")


def cmd_errors(args: argparse.Namespace) -> None:
    ds = _dataset(args.dataset)
    recs = load_records_by_id(ds)
    kws = err_mod.load_keywords(SPEC_PATH)
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.pred)), "errors")
    summary = err_mod.build_errors(args.pred, recs, out_dir, kws)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n错题清单 → {summary['csv']}")


def cmd_report(args: argparse.Namespace) -> None:
    ds = _dataset(args.dataset)
    recs = load_records_by_id(ds)
    kws = err_mod.load_keywords(SPEC_PATH)
    pred_files = _expand(args.pred)
    results: List[Dict[str, Any]] = []
    err_summaries: List[Dict[str, Any]] = []
    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(pred_files[0])), "report")
    os.makedirs(out_dir, exist_ok=True)

    for p in pred_files:
        r = _score_one(p, ds)
        results.append(r)
        err_dir = os.path.join(out_dir, "errors")
        err_summaries.append(err_mod.build_errors(p, recs, err_dir, kws))

    results.sort(key=lambda r: -r["overall"]["accuracy"])
    write_tables_csv(results, os.path.join(out_dir, "tables"))
    dataset = load_dataset(ds)
    n_core = sum(1 for r in dataset if r.get("subset", "core") == "core")
    info = {
        "path": os.path.relpath(ds, ROOT),
        "sha": sha256_file(ds),
        "n": len(load_predictions(pred_files[0])),
        "subset_note": f"全库 {len(dataset)} 题，纯文本核心集 {n_core} 题，含公式图 {len(dataset) - n_core} 题默认剔除",
    }
    note = args.prompt_note or "E-Eval answer-only 模板；zero-shot；temperature=0；只比较选项字母"
    path = build_report(results, info, err_summaries, out_dir, prompt_note=note)
    print_report_summary(results, path)
    print(f"错题：{os.path.join(out_dir, 'errors')}")


def cmd_demo(args: argparse.Namespace) -> None:
    """不用 API，直接把整条链路跑通：prompt → 假模型回答 → 抽答案 → 打分 → 错题 → 报告。"""
    ds = _dataset(args.dataset)
    recs = load_dataset(ds)
    selected = select_records(recs, args.limit, "core", seed=0)
    out_dir = args.out or os.path.join(RESULTS, "demo")
    os.makedirs(out_dir, exist_ok=True)
    print(f"离线演练：{len(selected)} 题，3 个 Mock 模型 → {out_dir}")

    from .providers import ModelSpec

    specs = [
        ModelSpec(name="mock-deepseek", provider="mock", skill=0.84),
        ModelSpec(name="mock-qwen", provider="mock", skill=0.79),
        ModelSpec(name="mock-glm", provider="mock", skill=0.68),
    ]
    for spec in specs:
        run(spec, build_provider(spec), selected, out_dir, shots=0, strict=False,
            workers=16, resume=not args.no_resume, dataset_path=ds)

    ns = argparse.Namespace(pred=[out_dir], dataset=args.dataset, out=None, prompt_note=None)
    cmd_report(ns)


def cmd_batch(args: argparse.Namespace) -> None:
    """分层抽样 + 组包 + 批量提交（一个请求 18 题，回复按 `1.A` 拆回来）。"""
    ds = _dataset(args.dataset)
    recs = load_dataset(ds)
    pool = [r for r in recs if args.subset == "all" or r.get("subset", "core") == "core"]
    out_dir = args.out or os.path.join(RESULTS, "batch")
    sample_path = _dataset(args.sample_out) if args.sample_out else os.path.join(out_dir, "sample.json")

    old_ids = set()
    if os.path.exists(sample_path):
        old_ids = {str(i) for i in load_sample(sample_path)["ids"]}

    if os.path.exists(sample_path) and not args.resample:
        man = load_sample(sample_path)
        ids = {str(i) for i in man["ids"]}
        selected = [r for r in pool if str(r["id"]) in ids]
        print(f"复用已有抽样 {sample_path}：{len(selected)} 题（题号已定死，不会重复推送）")
    else:
        selected, man = build_sample(pool, seed=args.seed, lo=args.min, hi=args.max)
        new_ids = {str(r["id"]) for r in selected}
        lost = old_ids - new_ids
        if lost:                       # 老清单里的题号必须还在，否则已跑的结果就白费了
            raise SystemExit(f"[中止] 新抽样丢了 {len(lost)} 个已跑题号（先别 --resample，换回原参数）")
        write_sample(man, sample_path)
        print(f"抽样完成：{len(pool)} → {len(selected)} 题（含已跑 {len(old_ids & new_ids)} 题），"
              f"清单写入 {sample_path}")

    packages = make_packages(selected, args.pack_size)
    full = sum(1 for p in packages if len(p["items"]) == args.pack_size)
    est_chars = sum(len(build_package_prompt(p)) for p in packages)
    est_in = int(est_chars / 1.6)
    est_out = len(selected) * 4
    est_cost = est_in / 1e6 * args.price_in + est_out / 1e6 * args.price_out
    est_min = len(packages) * args.sec_per_pack / 60

    rows = [[k, v["n_pool"], v["n_pick"], f"{v['n_pick'] / v['n_pool']:.0%}"]
            for k, v in sorted(man["cells"].items(), key=lambda kv: -kv[1]["n_pool"])]
    print()
    print(format_table(["层（板块/难度）", "池中题数", "抽取", "比例"], rows))
    print()
    print(f"共 {len(selected)} 题，组 {len(packages)} 包（满 {args.pack_size} 题的 {full} 包）")
    print(f"预估输入 {est_in / 1000:.1f}K token、输出 {est_out / 1000:.1f}K token"
          f" ≈ ¥{est_cost:.2f}（按 ¥{args.price_in}/¥{args.price_out} 每 MTok）")
    print(f"按每包 {args.sec_per_pack:.0f} 秒估算 ≈ {est_min:.0f} 分钟")
    print()

    if args.dry_run:
        pkg = packages[0]
        print("=" * 70)
        print(build_package_prompt(pkg)[:1200])
        print("=" * 70)
        print(f"[dry-run] 第一包题号：{pkg['ids']}")
        return

    specs = _load_specs_or_fail(args.config)
    names = [n.strip() for n in args.models.split(",") if n.strip()] if args.models else list(specs)
    unknown = [n for n in names if n not in specs]
    if unknown:
        sys.exit(f"配置里没有这些模型：{', '.join(unknown)}")
    for name in names:
        spec = specs[name]
        provider = build_provider(spec)
        run_packages(spec, provider, packages, out_dir,
                     resume=not args.no_resume, max_packages=args.max_packages,
                     stop_below=args.stop_below)
    print(f"\n预测文件在 {out_dir}，下一步：python3 eval/run_eval.py report -p {out_dir}")


def cmd_models(args: argparse.Namespace) -> None:
    if not os.path.exists(args.config):
        print(f"还没有 {args.config}，模板在 {EXAMPLE_CONFIG}")
        return
    specs = load_specs(args.config)
    rows = [[s.name, s.provider, s.model or "-", s.base_url or "-", s.api_key_env or "-"] for s in specs.values()]
    print(format_table(["名称", "provider", "model", "base_url", "密钥环境变量"], rows))


def _expand(patterns) -> List[str]:
    """支持：目录（取其中 pred_*.jsonl）、通配符、具体文件。"""
    if isinstance(patterns, str):
        patterns = [patterns]
    out: List[str] = []
    for p in patterns:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "pred_*.jsonl"))))
        elif any(ch in p for ch in "*?["):
            out.extend(sorted(glob.glob(p)))
        else:
            out.append(p)
    if not out:
        sys.exit("没有匹配到预测文件")
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="highmath-eval", description="HighMath-Bench 评测工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser, with_dataset: bool = True) -> None:
        if with_dataset:
            sp.add_argument("--dataset", default=DEFAULT_DATASET, help="题库 jsonl")
        sp.add_argument("--limit", type=int, default=None, help="只跑前 N 题（分层抽样）")
        sp.add_argument("--seed", type=int, default=0)

    p = sub.add_parser("prompts", help="生成 prompt 文件并预览")
    common(p)
    p.add_argument("--out", default=os.path.join(ROOT, "data", "benchmark", "prompts.jsonl"))
    p.add_argument("--shots", type=int, default=0)
    p.add_argument("--strict", action="store_true", help="加「只输出字母」指令")
    p.add_argument("--subset", default="core", choices=["core", "all"])
    p.set_defaults(func=cmd_prompts)

    r = sub.add_parser("run", help="调用模型跑评测")
    common(r)
    r.add_argument("-m", "--models", default="", help="逗号分隔，默认全部")
    r.add_argument("--config", default=DEFAULT_CONFIG)
    r.add_argument("--out", default=None)
    r.add_argument("--run-name", default="run1")
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--shots", type=int, default=0)
    r.add_argument("--strict", action="store_true")
    r.add_argument("--subset", default="core", choices=["core", "all"])
    r.add_argument("--no-resume", action="store_true")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("score", help="对预测结果打分")
    common(s)
    s.add_argument("-p", "--pred", required=True)
    s.add_argument("--out", default=None)
    s.set_defaults(func=cmd_score)

    e = sub.add_parser("errors", help="导出错题清单")
    common(e)
    e.add_argument("-p", "--pred", required=True)
    e.add_argument("--out", default=None)
    e.set_defaults(func=cmd_errors)

    rep = sub.add_parser("report", help="多模型汇总报告")
    common(rep)
    rep.add_argument("-p", "--pred", nargs="+", required=True, help="可传多个预测文件或通配符")
    rep.add_argument("--out", default=None)
    rep.add_argument("--prompt-note", default=None)
    rep.set_defaults(func=cmd_report)

    d = sub.add_parser("demo", help="离线全流程演练（Mock）")
    common(d)
    d.add_argument("--out", default=None)
    d.add_argument("--no-resume", action="store_true")
    d.set_defaults(func=cmd_demo)

    b = sub.add_parser("batch", help="分层抽样 + 组包批量提交")
    common(b)
    b.add_argument("-m", "--models", default="", help="逗号分隔，默认全部")
    b.add_argument("--config", default=DEFAULT_CONFIG)
    b.add_argument("--out", default=None)
    b.add_argument("--sample-out", default=None, help="抽样清单路径（默认 <out>/sample.json）")
    b.add_argument("--subset", default="core", choices=["core", "all"])
    b.add_argument("--min", type=int, default=25, help="每层保底题数")
    b.add_argument("--max", type=int, default=60, help="每层上限题数")
    b.add_argument("--pack-size", type=int, default=18, help="每包题数")
    b.add_argument("--stop-below", type=float, default=0.0,
                   help="每包开始前查余额，低于该值（元）就停下（0=不查）")
    b.add_argument("--max-packages", type=int, default=None)
    b.add_argument("--dry-run", action="store_true", help="只出抽样/组包计划，不调 API")
    b.add_argument("--resample", action="store_true", help="忽略已有 sample.json 重新抽")
    b.add_argument("--no-resume", action="store_true")
    b.add_argument("--price-in", type=float, default=13.0, help="输入价格 元/MTok")
    b.add_argument("--price-out", type=float, default=68.0, help="输出价格 元/MTok")
    b.add_argument("--sec-per-pack", type=float, default=25.0, help="每包预估秒数")
    b.set_defaults(func=cmd_batch)

    m = sub.add_parser("models", help="查看模型配置")
    m.add_argument("--config", default=DEFAULT_CONFIG)
    m.set_defaults(func=cmd_models)
    return ap


def main(argv: List[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)
