# HighMath-Bench

面向高中数学解题能力的大模型评测基准（Educational LLM Benchmark 课程项目）。

- 课程：《专业实训-中级》2026 秋季
- 成员：何佳宜、罗旺、严浩瑞、吉豪天、卢风松、龙治东、苏健平
- 参考：CMMLU / C-Eval / E-Eval 的数据形式，MATH、GSM8K 的难度设计

## 我们在做什么

构建一个只考高中数学的中文 benchmark，用同一套题对比多个大模型的解题能力，回答"模型在哪类题上强、哪类题上弱、为什么"。

- **评测对象**：常见开源大模型（DeepSeek、Qwen、GLM、Kimi 等），主打 API 调用，保证模型版本和精度可复现
- **评测形式**：单选题，用 E-Eval 的 answer-only prompt，只比较选项字母
- **指标**：总体准确率、分板块/分难度的准确率、有效作答率、带 95% 置信区间
- **错题分析**：错题按板块落盘，人工标注错因（概念混淆 / 计算错误 / 审题遗漏 / 图形想象 / 分类讨论不全 …）

## 数据

`data/benchmark/benchmark.jsonl`，共 1400 道单选题，全部来自高考真题与名校模拟题的公开题目。

| 维度 | 分布 |
| --- | --- |
| 板块 | 函数 639、概率与统计 201、数列 196、立体几何 185、解析几何 149、导数及其应用 30 |
| 难度 | 基础 555、中档 550、压轴 295 |
| 答案 | A 294、B 402、C 384、D 320 |
| 需图片的题 | 24 题（题干含公式图，纯文本模型不可答，评测时默认剔除） |

配套文件：

- `data/benchmark/stats.json`：从 2155 道原始题目筛到 1400 道的完整统计与剔除原因
- `data/benchmark/spec.json`：六大板块的定义、关键词与难度划分标准
- `data/benchmark/prompts.jsonl`：1376 条评测 prompt（已剔除需图片的题），可直接喂给任何模型
- `data/questions.jsonl`：爬取的原始题库（2155 条）
- `data/k12.sqlite3`：爬虫落库的数据库（体积大，未入库，可用 `crawler/` 重建）

## 代码结构

```
crawler/     教辅站点的题目爬虫（k12crawler 包，含 pipeline / storage / 测试）
data/        题库与数据集说明
eval/        评测工具：生成 prompt、调 API、抽答案、打分、错题归档、出报告
results/     数据质量检查与评测评测产物
```

评测工具的用法见 [`eval/README.md`](eval/README.md)，一条命令跑通全流程：

```bash
python3 eval/run_eval.py demo --limit 300     # 离线演练，不花钱
python3 eval/run_eval.py run -m deepseek,qwen # 真跑（需要 API 密钥）
python3 eval/run_eval.py report -p results/eval/run1
```

## 进度

详细记录见 [`docs/progress.md`](docs/progress.md)。

| 阶段 | 课程要求 | 状态 |
| --- | --- | --- |
| 选题（W2-4） | 确定选题与方向 | 已完成 |
| 数据集（W7-9） | 构建基准数据集 | 已完成（1400 题） |
| 期中（W11-13） | 数据集构建 + 基础评测情况 | 数据集完成，评测工具就绪，待接入模型跑真实数据 |
| 期末（W16-18） | 完成所有基础要求 | 待开始 |

## 还没做的

- 真实模型评测数据（工具已就绪，等 API 密钥）
- 错题原因的成批人工标注
- 非开源模型对照（课程附加项，暂不做）
- 多次采样的稳定性检验
