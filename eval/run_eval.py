#!/usr/bin/env python3
"""HighMath-Bench 评测入口。

    python eval/run_eval.py prompts     # 看 prompt 长什么样
    python eval/run_eval.py demo        # 不花钱的离线全流程演练
    python eval/run_eval.py run -m qwen # 真跑 API（先填 eval/config/models.json）
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from highmath_eval.cli import main  # noqa: E402

if __name__ == "__main__":
    main(sys.argv[1:])
