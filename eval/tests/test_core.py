"""核心逻辑单测：答案抽取、分层抽样、打分口径。

    python -m unittest discover -s eval/tests -t eval
不需要装任何第三方依赖。
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from highmath_eval import prompts as P
from highmath_eval.errors import classify
from highmath_eval.extract import extract_choice
from highmath_eval.runner import select_records
from highmath_eval.score import score

REC = {
    "id": 7,
    "board": "函数",
    "difficulty": "基础",
    "stem": "函数f(x)=x^2的零点个数是",
    "options": ["A. 0", "B. 1", "C. 2", "D. 3"],
    "answer": "B",
    "subset": "core",
}


class TestExtract(unittest.TestCase):
    def test_common_styles(self):
        cases = {
            "答案：B": "B",
            "答案是 B。": "B",
            "故选C。": "C",
            "正确选项为 D。": "D",
            "（A）": "A",
            "B": "B",
            "选B": "B",
        }
        for text, want in cases.items():
            got, _ = extract_choice(text)
            self.assertEqual(got, want, text)

    def test_fullwidth(self):
        self.assertEqual(extract_choice("答案：Ｃ")[0], "C")

    def test_last_marker_wins(self):
        text = "先猜 A 不对。\n最终答案：D"
        self.assertEqual(extract_choice(text)[0], "D")

    def test_explanation_only_is_none(self):
        self.assertEqual(extract_choice("这个函数在区间上单调递增。")[0], None)

    def test_refusal(self):
        letter, method = extract_choice("题目信息不足，无法确定答案。")
        self.assertIsNone(letter)
        self.assertEqual(method, "refusal")

    def test_restating_options_not_misread(self):
        """模型把四个选项抄一遍时，不能把首行的 A 当成答案。"""
        text = "A. 0\nB. 1\nC. 2\nD. 3\n以上选项都不对，这题有问题。"
        self.assertIsNone(extract_choice(text)[0])


class TestPrompts(unittest.TestCase):
    def test_zero_shot_shape(self):
        text = P.build_prompt(REC)
        self.assertTrue(text.startswith("以下是中国关于函数的单项选择题"))
        self.assertTrue(text.rstrip().endswith("答案："))
        self.assertIn("A. 0", text)
        self.assertNotIn("答案：B", text)

    def test_fewshot_contains_answer(self):
        shot = dict(REC, id=99, answer="C")
        text = P.build_prompt(REC, shots=[shot])
        self.assertIn("答案：C", text)
        self.assertEqual(text.count("单项选择题"), 2)

    def test_strict_prefix(self):
        self.assertTrue(P.build_prompt(REC, strict=True).startswith("请只回答选项字母"))

    def test_image_placeholder_marked(self):
        rec = dict(REC, stem="函数{{img:1}}的零点个数是")
        self.assertIn("（图）", P.build_prompt(rec))
        self.assertNotIn("{{img:", P.build_prompt(rec))


class TestSelection(unittest.TestCase):
    def test_core_subset_excludes_image_items(self):
        recs = [REC, dict(REC, id=8, subset="extended")]
        picked = select_records(recs, None, "core")
        self.assertEqual([r["id"] for r in picked], [7])

    def test_limit_is_stratified_and_unique(self):
        recs = []
        boards = ["函数", "数列", "立体几何"]
        diffs = ["基础", "中档", "压轴"]
        i = 0
        for b in boards:
            for d in diffs:
                for _ in range(10):
                    i += 1
                    recs.append({"id": i, "board": b, "difficulty": d, "subset": "core"})
        picked = select_records(recs, 30, "core", seed=1)
        self.assertEqual(len(picked), 30)
        self.assertEqual(len({r["id"] for r in picked}), 30)
        # 每个板块都应该被抽到
        self.assertEqual({r["board"] for r in picked}, set(boards))


class TestScore(unittest.TestCase):
    def test_invalid_counts_as_wrong(self):
        records = {str(i): dict(REC, id=i) for i in range(1, 5)}
        rows = [
            {"id": 1, "gold": "B", "pred": "B", "correct": True, "method": "answer_marker"},
            {"id": 2, "gold": "B", "pred": "A", "correct": False, "method": "answer_marker"},
            {"id": 3, "gold": "B", "pred": None, "correct": False, "method": "refusal"},
            {"id": 4, "gold": "B", "pred": "B", "correct": True, "method": "bare_line"},
        ]
        r = score(rows, records)["overall"]
        self.assertEqual(r["n"], 4)
        self.assertEqual(r["accuracy"], 0.5)
        self.assertEqual(r["valid_rate"], 0.75)
        self.assertEqual(r["accuracy_valid_only"], round(2 / 3, 4))
        self.assertLess(r["ci95"][0], 0.5)
        self.assertGreater(r["ci95"][1], 0.5)


class TestClassify(unittest.TestCase):
    def test_types(self):
        self.assertEqual(classify({"pred": None, "method": "refusal", "raw": "无法确定"}, REC), "拒答/无法确定")
        self.assertEqual(classify({"pred": None, "method": "none", "raw": "嗯"}, REC), "未输出有效答案")
        self.assertEqual(classify({"pred": "A", "method": "answer_marker", "raw": ""}, REC), "答错（待人工细分）")
        img_rec = dict(REC, stem="函数{{img:1}}的零点")
        self.assertEqual(classify({"pred": "A", "method": "answer_marker", "raw": ""}, img_rec), "题干含图（信息缺失）")


if __name__ == "__main__":
    unittest.main()
