# HighMath-Bench 评测工具

面向高中数学解题能力的大模型评测，对应课程「Educational LLM Benchmark」的**基础评测**环节。
纯标准库实现，不装依赖也能跑；模型接口走 OpenAI 兼容协议，换模型只改配置。

## 现在能做什么

| 能力 | 状态 |
| --- | --- |
| 生成 E-Eval 风格 prompt（zero-shot / few-shot / strict） | ✅ |
| 调 OpenAI 兼容 API（DeepSeek / Qwen / GLM / Kimi / 豆包 / 本地 vLLM、Ollama） | ✅ 代码就绪，密钥一填就能跑 |
| 从模型输出抽选项字母、兼容各种作答格式 | ✅ |
| 分板块 / 难度 / 板块×难度 准确率 + 95% 置信区间 | ✅ |
| 错题归档（CSV + 按板块抽样 md + 自动粗分类） | ✅ |
| 多模型汇总成 report.md | ✅ |
| 离线全流程演练（不花钱） | ✅ `demo` 命令 |
| 批量提交（一包 18 题，省 token 省请求） | ✅ `batch` 命令 |

**还没做**：接真 API 跑数据（工具已就绪）、错题原因的人工细分、汇报 PPT。

## 快速开始

```bash
cd /Users/hejiayi/Desktop/resource/python/a

# 1) 看 prompt 长什么样（不调模型）
python3 eval/run_eval.py prompts --limit 3

# 2) 离线演练：3 个假模型跑 300 题，走完打分→错题→报告
python3 eval/run_eval.py demo --limit 300

# 3) 单元测试
python3 -m unittest discover -s eval/tests -t eval
```

演练产物在 `results/eval/demo/`，报告是 `results/eval/demo/report/report.md`。
里面的数字是**假模型**造出来的，只用来看流程和表长什么样，别当结论。

## 真跑模型

```bash
cp eval/config/models.example.json eval/config/models.json
# 编辑 models.json：删掉不用的模型；密钥用环境变量传

export DEEPSEEK_API_KEY=sk-xxx
export DASHSCOPE_API_KEY=sk-xxx

python3 eval/run_eval.py models                      # 确认配置读到了
python3 eval/run_eval.py run -m deepseek,qwen --limit 100   # 先小样本试跑
python3 eval/run_eval.py run -m deepseek,qwen                # 全量 1376 题
python3 eval/run_eval.py report -p results/eval/run1         # 出报告
```

配置项（`eval/config/models.json` 每个模型一段）：

| 字段 | 说明 |
| --- | --- |
| `provider` | 固定 `openai_compatible` |
| `model` | 厂商的模型名，如 `deepseek-chat`、`qwen2.5-72b-instruct` |
| `base_url` | 兼容接口地址，不带 `/chat/completions` |
| `api_key_env` | 存密钥的环境变量名；本地模型留空 |
| `temperature` / `max_tokens` | 默认 0 / 512，评测要固定住 |
| `timeout` / `retries` | 默认 60s / 3 次，带指数退避 |

常用 `base_url`：

- DeepSeek `https://api.deepseek.com/v1`
- 通义千问（DashScope 兼容模式）`https://dashscope.aliyuncs.com/compatible-mode/v1`
- 智谱 GLM `https://open.bigmodel.cn/api/paas/v4`
- Kimi `https://api.moonshot.cn/v1`
- 豆包（火山方舟）`https://ark.cn-beijing.volces.com/api/v3`
- 本地 vLLM `http://127.0.0.1:8000/v1`，Ollama `http://127.0.0.1:11434/v1`

注意：
- `deepseek-reasoner` 这类推理模型单题输出会很长，`max_tokens` 要抬到 2048+，否则答案容易被截断。
- 默认 8 并发。免费额度的接口容易被限流，先 `--limit 50 --workers 4` 摸一下。
- 中途断了直接重跑同一条命令，已完成的题会跳过（断点续跑）。

## 批量提交（跑全量用这个）

单题单请求在免费档跑不动（RPM 3 意味着 853 题要 5 小时），而且模型每道都写解析、
输出 token 是输入的两三倍。`batch` 子命令把 18 道题拼成一个请求，只要求回复
`1.A` 这样的行，输出 token 掉一个数量级。

```bash
# 只看抽样/组包计划和预估花费，不调模型
python3 eval/run_eval.py batch --dry-run

# 真跑（密钥走环境变量）
export MOONSHOT_API_KEY=...
python3 eval/run_eval.py batch -m kimi-k3.1-pro

# 出报告（产物与单题模式完全兼容）
python3 eval/run_eval.py report -p results/eval/batch
```

**抽样规则**：每个「板块 × 难度」层保底 25 题、上限 60 题；层里题越多抽得越稀，
`n = 60 × (N/N_max)^0.55` 夹到 `[25, 60]`。当前 18 层共抽 **853 题**，覆盖面从
56 题（导数·压轴）的 45% 到 294 题的 20%。

**题号先定死**：抽样结果写进 `results/eval/batch/sample.json`，后面无论重跑几次、
换几个模型，都按这份题号清单来，不会重复推送也不会漏。要重抽加 `--resample`。

**组包**：轮转取题（每层一道循环），所以一包 18 题必然是 18 层各 1 题，
853 题正好 48 包（47 包满员）。包内顺序固定，解析按序号回填，包与包之间互不影响。

**成本**：按 kimi-k3.1-pro 的 ¥13/¥68 每 MTok、实测 219 入/326 出折算，
单题约 ¥0.025；批量后输出只剩几个 token，全量 853 题约 **¥1~2**、48 次请求、
RPM 3 的情况下 20 分钟跑完。

## 数据口径

- 题库：`data/benchmark/benchmark.jsonl`，1400 题，全部单选，只覆盖高中数学。
- 默认评测集：`subset=core` 的 **1376 题**。剔除的 24 题题干里有 `{{img:N}}` 公式图，纯文本模型看不到图，判它错没意义。
- 板块：函数 639、概率与统计 201、数列 196、立体几何 185、解析几何 149、导数及其应用 30。
- 难度：基础 555 / 中档 550 / 压轴 295。
- 题量分布不均是事实，**分板块结论要带题数看**：导数只有 30 题，一个板块差 2% 就是 0–1 道题的差别。

## Prompt

对齐课程 PPT 里 E-Eval 的 answer-only 模板：

```
以下是中国关于{板块}的单项选择题，请选出其中的正确答案。

{题干}
A. ...
B. ...
C. ...
D. ...

答案：
```

两个可选变体：

- `--shots 2`：在目标题前插 2 道同板块带答案的示例，测 few-shot 增益。
- `--strict`：在题干前加「只回答选项字母」，用来做 prompt 敏感性对照——很多模型的差距其实来自输出格式而不是解题能力。

## 判分口径

1. 用规则从模型输出抽选项字母（`答案：X` / `故选 X` / `（X）` / 单独一个字母 / `正确选项为 X`，支持全角）。
2. 与标准答案严格比对。
3. **抽不出字母的一律记为错**，同时单独报「有效作答率」，把「不会做」和「不会按格式说」分开。
4. 95% 置信区间用 Wilson 区间，1400 题时半宽约 ±2.3%；比这更小的模型差距不要下结论。

## 输出结构

```
results/eval/<run>/
├── pred_<model>.jsonl          逐题结果：gold / pred / method / raw / 耗时
├── run_meta_<model>.json       模型、prompt 变体、题库 sha256、时间，用于复现
└── report/
    ├── report.md               汇总报告（文字表格 + 自动结论）
    ├── tables/scores_*.csv     总体 / 板块 / 难度 / 板块×难度
    └── errors/
        ├── errors_<model>.csv      错题清单，含空白 manual_type / manual_note 列
        ├── errors_samples_<model>.md  按板块抽的错题样例
        └── error_summary_<model>.json 错题分布
```

## 错题怎么分类

自动只做四类能靠规则判定的事：

| auto_type | 含义 |
| --- | --- |
| `答错（待人工细分）` | 模型给了合法选项但选错，能力问题 |
| `拒答/无法确定` | 输出「信息不足」「题目有误」 |
| `未输出有效答案` | 抽不出字母，输出格式问题 |
| `题干含图（信息缺失）` | 题面依赖图片（默认集已排除） |
| `调用失败` | API 报错、超时 |

「答错」的原因需要人工填 `manual_type`，枚举在 `errors.py` 的 `MANUAL_TYPES`：
概念混淆 / 计算错误 / 审题遗漏条件 / 图形与空间想象错误 / 分类讨论不全 / 多步推理中断 / 公式记忆错误 / 猜答案 / 题干或答案本身有误 / 输出格式问题 / 其他。

建议抽样标注，不要全标：每个模型每个板块抽 10–15 道，够支撑「错在哪」的结论就行。

## 已知局限

- 只测选择题正确率，没有过程分——和选题汇报里说的「过程得分」还有差距，属于下一步。
- 数据来源是教辅网站，存在训练集污染可能；原创改编题目前没做。
- 单一 prompt、单次采样（temperature=0），没有做多次采样稳定性。

## 已生成的 prompt

`data/benchmark/prompts.jsonl`：1376 条 zero-shot prompt，一行一条，字段 `id/board/difficulty/gold/prompt`。
要换成 few-shot 或 strict 版本，重跑 `run_eval.py prompts --shots 2 --out ...` 即可。
