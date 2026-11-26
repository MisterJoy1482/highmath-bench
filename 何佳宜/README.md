# HighMath-Bench

面向高中数学解题能力的大模型评测基准（Educational LLM Benchmark 课程项目）。

- 课程：《专业实训-中级》2026 秋季，云南大学
- 成员：何佳宜、罗旺、严浩瑞、吉豪天、卢风松、龙治东、苏健平
- 参考：CMMLU / C-Eval / E-Eval 的数据形式，MATH、GSM8K 的难度设计
- 状态：数据集完成（3816 题），Kimi K3.1 Pro 已跑完全量 3618 题，总体 **95.1%**

## 我们在做什么

构建一个只考高中数学的中文 benchmark，用同一套题对比多个大模型的解题能力，回答"模型在哪类题上强、哪类题上弱、为什么"。

- **评测对象**：常见开源权重模型（DeepSeek、Qwen、GLM、Kimi 等），走 API 调用，保证模型版本与精度可复现
- **评测形式**：单选题，E-Eval 的 answer-only prompt，只比较选项字母
- **指标**：总体准确率、分板块/分难度准确率、有效作答率，带 95% 置信区间
- **错题分析**：错题按板块与考点落盘，人工标注错因（概念混淆 / 计算错误 / 审题遗漏 / 图形想象 / 分类讨论不全 …）

## 已有结果

Kimi K3.1 Pro（`kimi-k3.1-pro`，temperature 1.0，`reasoning_effort=low`，18 题一包批量提交）跑完 core 全量：

| 维度 | 结果 |
| --- | --- |
| 总体 | **95.1%**（3618 题，CI 94.3%~95.7%） |
| 板块最强 | 概率与统计 96.6%、导数 96.6%、数列 96.2% |
| 板块最弱 | 立体几何 92.6%、函数 93.4% |
| 难度 | 基础 95.5%、中档 96.0%、压轴 91.8% |
| 成本 | 全量约 ¥23（单题 ¥0.0064） |

高思考档消融（`reasoning_effort=max`）：178 道错题纠正 89 道（50%），但 479 题抽检显示原本答对的题有 1.04% 会被想坏，且集中在计数原理（1.94%）；全库预计 95.1% → **96.5%**，增益主要来自压轴（91.8% → 94.9%）。

完整表格见 [`docs/评测结果.md`](docs/评测结果.md)。

## 数据

`data/benchmark/benchmark.jsonl`，共 3816 道单选题。原始采集 40375 条（1010jiajiao、jyeoo 两个来源），按板块证据、选项质量、图片占比等六道闸筛到 4000 条，再剔除 184 条损坏题，得到 3816 条。

| 维度 | 分布 |
| --- | --- |
| 板块 | 函数 728、解析几何 727、概率与统计 713、数列 686、立体几何 666、导数及其应用 296 |
| 难度 | 基础 1567、中档 1509、压轴 740 |
| 答案 | A 785、B 1004、C 1132、D 895 |
| 纯文本可答 | 3618 题（core）；198 题为含图题（extended），纯文本模型不可答，评测默认剔除 |

配套文件：

| 文件 | 说明 |
| --- | --- |
| `data/benchmark/stats.json` | 本版分布统计与逐条剔除原因 |
| `data/benchmark/spec.json` | 六大板块定义、关键词、难度划分标准 |
| `data/benchmark/prompts.jsonl` | 3618 条评测 prompt，可直接喂给任何模型 |
| `交付_数据集与评测脚本/dataset/benchmark_v3.template.jsonl` | 同学交付的原始 4000 条（v3 规范） |
| `交付_数据集与评测脚本/dataset/benchmark_v3.clean.jsonl` | 清洗后的 3816 条（v3 规范） |
| `交付_数据集与评测脚本/dataset/removed.csv` | 被剔除的 184 条及原因 |
| `data/benchmark/archive/benchmark_v1_1400.jsonl` | 旧版 1400 条，留档 |
| `data/questions.jsonl` | 爬取的原始题库（2155 条，旧版口径） |

## 代码结构

```
crawler/     教辅站点爬虫（k12crawler 包：pipeline / storage / 测试）
交付_数据集与评测脚本/  同学交付的独立可跑版本：4000 条数据集 + 另一套评测脚本
data/        题库与数据集
docs/        进度、清洗说明、评测结果、实验记录
eval/        评测工具：生成 prompt、调 API（含批量）、抽答案、打分、错题归档、出报告
results/     数据质量检查与评测产物（运行产物不入库，报告入 docs/）
scripts/     一次性脚本（数据集导入与清洗）
```

## 复现

```bash
# 1. 离线演练（不花钱，验证流程）
python3 eval/run_eval.py demo --limit 300

# 2. 生成 prompt
python3 eval/run_eval.py prompts --subset core

# 3. 真跑（单题模式）
export DEEPSEEK_API_KEY=sk-xxx
python3 eval/run_eval.py run -m deepseek

# 4. 真跑（批量模式：18 题一包，省 token、抗限速）
export MOONSHOT_API_KEY=sk-xxx
python3 eval/run_eval.py batch -m kimi-k3.1-pro --dry-run   # 先看抽样与花费
python3 eval/run_eval.py batch -m kimi-k3.1-pro --stop-below 0.5

# 5. 出报告
python3 eval/run_eval.py report -p results/eval/batch
```

评测工具细节见 [`eval/README.md`](eval/README.md)。

## 进度

详细记录见 [`docs/progress.md`](docs/progress.md)，每次真跑的台账见 [`docs/实验记录.md`](docs/实验记录.md)。

| 阶段 | 课程要求 | 状态 |
| --- | --- | --- |
| 选题（W2-4） | 确定选题与方向 | ✅ 已完成（HighMath-Bench） |
| 数据集（W7-9） | 构建基准数据集 | ✅ 已完成（4000 抽样→3816 清洗） |
| 期中（W11-13） | 数据集构建 + 基础评测情况 | ✅ 数据集 + 评测工具 + Kimi 全量 3618 题（95.1%） |
| 期末（W16-18） | 完成所有基础要求 | 🚧 多模型对照、错题人工归类、含图子集 |

## 还没做的

- 多模型对照（目前只有 Kimi 全量；DeepSeek / Qwen / GLM 待接）
- 178 条错题的人工错因标注（CSV 已留 `manual_type` / `manual_note` 空列）
- 含图子集（extended 198 题）的图像能力评测
- 多次采样稳定性检验（temperature>0 的方差）
- 非开源模型对照（课程附加项，暂不做）

## 协作

- 分支与提交规范见根目录 [`CONTRIBUTING.md`](../CONTRIBUTING.md)
- 数据、代码、文档分工，避免多人同时改同一文件
- 密钥只走环境变量，`eval/config/models.json` 已在 `.gitignore` 中
