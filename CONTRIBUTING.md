# 协作规范

仓库：`git@github.com:MisterJoy1482/highmath-bench.git`（private）

## 谁能改

- 7 名组员都加为 **Collaborator（Write 权限）**：Settings → Collaborators → Add people
- `main` 分支建议开 **branch protection**：Require a pull request before merging（至少 1 人 review）

## 分支怎么开

| 前缀 | 用途 | 例子 |
| --- | --- | --- |
| `data/` | 数据集增删改 | `data/fix-option-format` |
| `eval/` | 评测代码 | `eval/batch-mode` |
| `docs/` | 文档与汇报材料 | `docs/midterm-slides` |
| `fix/` | 修 bug | `fix/img-path-backslash` |

一个人一个分支，做完提 PR 合 `main`。**不要直接往 `main` push**（除了初始化阶段）。

## 提交信息

`<范围>: <做了什么>`，一句话说清，别写"更新""修改"。

```
data: 剔除选项含图占位符的 82 条
eval: 批量模式支持 18 题一包
docs: 补 479 题单调性抽检结果
```

## 拉取与推送

```bash
git pull --rebase origin main   # 推之前先拉
git push origin <你的分支>
```

遇到冲突优先保住别人的数据改动，别 `push -f`。

## 什么不能进库

| 类型 | 原因 | 处理 |
| --- | --- | --- |
| API 密钥 | 泄露即被盗刷 | 只走环境变量；`eval/config/models.json` 已在 `.gitignore` |
| `results/eval/**` 运行产物 | 几十 MB 且可再生 | 本地保留，只把 `docs/评测结果.md` 这种汇总提交 |
| `data/k12.sqlite3` | 4.5 MB 二进制 | 用脚本重建 |
| `.venv/`、`__pycache__/`、`.DS_Store` | 环境垃圾 | 已 ignore |

提交前自查：

```bash
git status                       # 有没有意外的大文件
git diff --cached | grep -i api_key   # 有没有密钥
```

## 数据改动要写清楚

动 `data/benchmark/*` 的 PR 必须说明：改了多少条、为什么改、`stats.json` 是否同步更新。
清洗逻辑统一放 `scripts/`，不要手工改 jsonl。

## 进度怎么记

- 每次真跑（烧钱的那种）在 `docs/实验记录.md` 加一行：日期、模型、档位、样本、耗时、花费、结果
- 阶段性节点在 `docs/progress.md` 追加一节
- 任务分工用 GitHub Issues 或 Projects 看板（一条 issue 一件事，指派到人）
