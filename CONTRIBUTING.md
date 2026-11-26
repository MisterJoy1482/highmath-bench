# 协作与提交流程

一个人一个文件夹，各写各的。你只改自己文件夹里的东西，别人的目录不用管。

> **Windows 用户看这里**：下面的命令在 PowerShell 里直接跑。路径用**双引号**包住（cmd 不认单引号）。第一次 `git` 命令会弹浏览器让你登录 GitHub，点授权就行，不用配 SSH key。

---

## 零、你会用到的两条命令速查

| 我要干什么 | 命令 |
| --- | --- |
| 第一次拉仓库（250 KB） | 见下面【第一次】 |
| 每次开工前同步 | `git pull --rebase origin main` |
| 交作业 | 见下面【每一次】 |

---

## 一、第一次（只做一遍）

```powershell
git clone --filter=blob:none --no-checkout https://github.com/MisterJoy1482/highmath-bench.git
cd highmath-bench
git sparse-checkout init --no-cone
git sparse-checkout set "/README.md" "/CONTRIBUTING.md"
git checkout main
git sparse-checkout add "/罗旺/"
```

最后一行换成你自己的名字（`/严浩瑞/`、`/吉豪天/` …）。这一步不加，后面 `git add` 会报错。

拉完本地只有两个 md 文件，`.git` 约 250 KB。45 MB 的数据集和题图一个字节都没下。

---

## 二、每一次（改完东西要交）

```powershell
cd highmath-bench                       # 进仓库目录
git checkout main
git pull --rebase origin main           # 先同步别人的改动

git checkout -b exp/luowang             # 建自己的分支（名字换拼音）
                                        # 分支已存在就改用：git checkout exp/luowang

# ---- 在这里改文件、跑脚本，结果放进 罗旺/ 里 ----

git status                              # 看看改了啥，别把 .venv、key 加进去
git add 罗旺
git commit -m "exp: 罗旺 DeepSeek 全量 3618 题"
git push origin exp/luowang
```

推完终端会打印一个 `pull/new/exp/luowang` 链接，点开 → `Create pull request`。我合并之后，你下次回到【每一次】开头重新同步即可。

---

## 三、别人合并了东西，你本地没跟上

```powershell
git checkout main
git pull --rebase origin main
git sparse-checkout add "/何佳宜/docs/"     # 需要看结果就按需拉，不用重新 clone
```

## 四、分支已经合过、想重新开一个

```powershell
git checkout main
git pull --rebase origin main
git branch -D exp/luowang
git checkout -b exp/luowang
```

---

## 五、为什么这么拉（可选阅读）

仓库里 45 MB 的数据集、题图、爬虫原始数据你用不上，别全拉。用下面这三行，**只下载约 250 KB**：

```bash
git clone --filter=blob:none --no-checkout https://github.com/MisterJoy1482/highmath-bench.git
cd highmath-bench
git sparse-checkout init --no-cone
git sparse-checkout set '/README.md' '/CONTRIBUTING.md'
git checkout main
```

拉完你本地只有 `README.md` 和 `CONTRIBUTING.md` 两个文件，`.git` 目录 250 KB 左右。代码和数据的实际内容都还在服务器上，用到时再按需拉。

> 上面用的是 HTTPS，Windows 第一次会让你在浏览器里登录 GitHub，点授权即可。已配好 SSH key 的把地址换成 `git@github.com:MisterJoy1482/highmath-bench.git`。

**需要看别人的东西时**，按需加目录，不用重新 clone：

```bash
git sparse-checkout add '/何佳宜/eval/'        # 拉评测脚本
git sparse-checkout add '/何佳宜/docs/'        # 拉报告
git sparse-checkout add '/何佳宜/data/benchmark/'   # 拉数据集（3 MB）
```

---

## 六、手动分步版（命令速查已够就别看）

**第一步：先把自己的文件夹加入稀疏检出**，否则 `git add` 会拒绝（这是最容易踩的坑）：

```bash
git sparse-checkout add '/罗旺/'      # 换成你自己的名字
```

**第二步：开分支、写东西、提交**

```bash
git checkout -b exp/luowang          # 名字换成你自己的拼音
mkdir -p 罗旺
# 把脚本、结果 csv、图表、README.md 放进去
git add 罗旺
git commit -m "exp: 罗旺 DeepSeek 全量 3618 题，95.1%"
git push origin exp/luowang
```

推上去终端会打印一个链接，点开就是建 PR 的页面（`Create pull request`）。

**第三步：合并后同步**

```bash
git checkout main
git pull --rebase origin main
```

---

## 七、不想用命令行的

1. 打开仓库网页，点左上角 `main` 分支下拉 → 输入 `exp/luowang` → **Create branch**
2. 在该分支下点 `Add file` → `Upload files`，把文件夹拖进去（**目录名用你自己的名字**）
3. 底部选 `Create a new branch` → 分支名同样填 `exp/luowang` → `Propose changes`
4. 点 `Create pull request`

网页上传的缺点是每次改都得重传整个文件，只适合放最终结果，不适合反复调脚本。

---

## 八、每个文件夹里放什么

`罗旺/README.md` 四行就够：

```markdown
- 模型：DeepSeek-V4.1-Flash（API，2026-11-26 跑）
- 参数：temperature 0.3，max_tokens 4096，18 题/包
- 结果：3618 题，总体 95.1%，压轴 91.8%
- 备注：错题在 errors.csv，图表在 figures/
```

## 九、不要提交的东西

| 别提交 | 原因 |
| --- | --- |
| API key、`.env` | 进了 git 就等于公开，删了历史里也还在 |
| `.venv/`、`node_modules/` | 别人自己装 |
| `pred_*.jsonl` 原始预测 | 一个模型几十 MB，单独发我 |
| `*.sqlite3` | 数据库文件，用脚本重建 |

`.gitignore` 已经挡了大部分。提交前跑一下 `git status`，看见一堆没见过的文件就先问我。

## 十、常见报错

| 报错 | 原因 | 解决 |
| --- | --- | --- |
| `paths ... exist outside of your sparse-checkout definition` | 没把自己的文件夹加进稀疏检出 | `git sparse-checkout add '/你的名字/'` |
| `! [rejected] main -> main` | main 有分支保护，不能直接推 | 改成推 `exp/xxx` 分支，走 PR |
| `fatal: Authentication failed` | 没配 SSH key | 加公钥到 GitHub，或改用 HTTPS |
| `Updates were rejected` | 别人先推了 | `git pull --rebase origin main` 再推 |
| clone 卡住不动 | 网络问题 | 重试，或改用 HTTPS 地址 |

## 十一、分支与提交信息约定

- 分支：`exp/<拼音>`（个人实验）、`data/<说明>`、`docs/<说明>`、`fix/<说明>`
- 提交：`<范围>: <做了什么>`，比如 `exp: 罗旺 Qwen 全量结果`
- 一次提交只做一件事，别把三个模型的结果塞一个 commit
