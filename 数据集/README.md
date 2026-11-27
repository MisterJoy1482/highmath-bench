# 原版数据集（组员交付 · v3 规范）

这是组员交付的**未改动原版** 4000 条数据，放在仓库里作为溯源头，不参与评测。

## 文件

| 文件 | 说明 |
| --- | --- |
| `benchmark_v3.template.jsonl` | **原始 4000 条**，v3 模板格式（字段：question / A-D / answers / img_url …） |
| `spec_v3.json` | v3 规范：六大板块定义、关键词、难度规则 |
| `stats_v3.json` | 采集与抽样统计（原始 40375 条 → 4000 条） |
| `quality_report.md` | 质量问题说明 |
| `review_sample.csv` | 200 条人工复核抽样 |
| `review_report.md` / `.json` | 复核结论 |
| `template_validation.json` | 模板校验结果 |
| `image_manifest.json` | 题图下载台账（189 目标 / 232 张成功） |

题图不在这里重复存放，见 `何佳宜/data/images/`（232 张，同源同文件）。

## 和主数据集的关系

```
数据集/benchmark_v3.template.jsonl        4000 条（原版，本目录）
        │  清洗：剔 184 条损坏题、剥题号前缀、图片占位符替换
        ▼
何佳宜/data/benchmark/benchmark.jsonl     3816 条（项目 schema，评测用）
```

清洗规则与逐条剔除原因见 `何佳宜/docs/数据清洗说明.md`、`何佳宜/data/provenance/removed.csv`。

## 校验

```bash
wc -l 数据集/benchmark_v3.template.jsonl     # 4000
python3 -c "import json;[json.loads(l) for l in open('数据集/benchmark_v3.template.jsonl')];print('JSON 全行可解析')"
```

内容与 2026-11-21 收到的那份逐字节一致（仅换行符按仓库 `.gitattributes` 归一为 LF）。
