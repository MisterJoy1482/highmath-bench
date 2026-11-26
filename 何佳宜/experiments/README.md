# 各人实验目录

一人一个文件夹，命名用**姓名拼音**（如 `hejiayi/`），里面放你自己的东西：脚本、结果表、截图、笔记。

```
experiments/
├── hejiayi/            # 何佳宜
│   ├── README.md       # 必填：测了什么模型、什么参数、结果如何
│   ├── run.py
│   └── results.csv
├── luowang/            # 罗旺
├── yanhaorui/          # 严浩瑞
├── jihaotian/          # 吉豪天
├── lufengsong/         # 卢风松
├── longzhidong/        # 龙治东
└── sujianping/         # 苏健平
```

## 每人 README.md 写四行

```markdown
- 模型：DeepSeek-V4.1-Flash（API，非量化）
- 参数：temperature=1.0，18 题一包，answer-only prompt
- 结果：core 3618 题，准确率 93.2%
- 备注：错题 CSV 在 results/errors_xxx.csv
```

## 不要放

- API key（放环境变量）
- 几百 MB 的 `pred_*.jsonl` 原始预测（大，且能重跑；要留就压成 csv 并截前 50 行样例）
- `.venv/`、`node_modules/`
