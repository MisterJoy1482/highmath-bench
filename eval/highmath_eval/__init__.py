"""HighMath-Bench 评测工具包。

模块划分：
    prompts    —— E-Eval 风格的 answer-only prompt（支持 few-shot / strict）
    providers  —— OpenAI 兼容客户端 + 离线 Mock
    extract    —— 从模型输出抽选项字母
    runner     —— 并发执行、断点续跑、元信息落盘
    score      —— 准确率统计（总体/板块/难度/交叉 + Wilson 置信区间）
    errors     —— 错题归档与粗分类
    report     —— 汇总成 report.md
"""

__version__ = "0.1.0"
