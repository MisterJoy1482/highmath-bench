"""批量提交相关单测：抽样配额、抽样稳定性、组包完整性、答案解析。"""

from __future__ import annotations

import unittest

from highmath_eval.batch import (
    _load_done,
    build_package_messages,
    build_sample,
    cell_quota,
    group_cells,
    make_packages,
    is_fatal,
    parse_package,
)


def fake_records(n_per_cell=(300, 300, 150, 60), cells=(("函数", "基础"), ("函数", "中档"),
                                                         ("数列", "基础"), ("导数及其应用", "压轴"))):
    recs = []
    i = 0
    for key, n in zip(cells, n_per_cell):
        for _ in range(n):
            i += 1
            recs.append({"id": i, "board": key[0], "difficulty": key[1],
                         "stem": f"题干 {i}", "options": ["A. 1", "B. 2", "C. 3", "D. 4"],
                         "answer": "A", "subset": "core"})
    return recs


class TestQuota(unittest.TestCase):
    def test_clamped(self):
        self.assertEqual(cell_quota(10, 300), 10)      # 层里只有 10 题，全取
        self.assertEqual(cell_quota(300, 300), 60)     # 最大层取上限
        self.assertEqual(cell_quota(50, 300), 25)      # 小于下限时保底，但不超过题数

    def test_grows_slower_than_linear(self):
        # 题量翻倍，抽取量不该翻倍（增长越慢越好）
        small, big = cell_quota(100, 300), cell_quota(200, 300)
        self.assertLess(big, small * 2)
        self.assertLessEqual(big, 60)

    def test_monotone(self):
        quotas = [cell_quota(n, 300) for n in (25, 50, 100, 200, 300)]
        self.assertEqual(quotas, sorted(quotas))


class TestSample(unittest.TestCase):
    def test_deterministic_and_unique(self):
        recs = fake_records()
        a, man_a = build_sample(recs, seed=7, lo=20, hi=40)
        b, _ = build_sample(recs, seed=7, lo=20, hi=40)
        self.assertEqual([r["id"] for r in a], [r["id"] for r in b])
        ids = [r["id"] for r in a]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), man_a["n_pick"])

    def test_respects_bounds(self):
        recs = fake_records()
        sel, man = build_sample(recs, seed=0, lo=25, hi=60)
        for cell, info in man["cells"].items():
            self.assertLessEqual(info["n_pick"], min(60, info["n_pool"]), cell)
            if info["n_pool"] >= 25:
                self.assertGreaterEqual(info["n_pick"], 25, cell)

    def test_manifest_ids_match_selection(self):
        recs = fake_records()
        sel, man = build_sample(recs, seed=3)
        self.assertEqual(sorted(str(r["id"]) for r in sel), sorted(str(i) for i in man["ids"]))


class TestPackages(unittest.TestCase):
    def test_covers_every_item_once(self):
        recs = fake_records((60, 60, 40, 26))
        sel, _ = build_sample(recs, seed=0, lo=25, hi=60)
        pkgs = make_packages(sel, pack_size=18)
        ids = [i for p in pkgs for i in p["ids"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), {r["id"] for r in sel})

    def test_packs_are_full_until_tail(self):
        recs = fake_records((60, 60, 40, 30))
        sel, _ = build_sample(recs, seed=0, lo=25, hi=60)
        pkgs = make_packages(sel, pack_size=18)
        sizes = [len(p["items"]) for p in pkgs]
        self.assertEqual(sizes[0], 18)
        self.assertTrue(all(s == 18 for s in sizes[:-1]), sizes)
        self.assertLessEqual(sizes[-1], 18)

    def test_broad_coverage_first_pack(self):
        recs = fake_records()
        sel, _ = build_sample(recs, seed=0, lo=25, hi=60)
        pkgs = make_packages(sel, pack_size=18)
        cells = {(r["board"], r["difficulty"]) for r in pkgs[0]["items"]}
        self.assertEqual(cells, set(group_cells(sel)))


class TestParse(unittest.TestCase):
    def test_plain_lines(self):
        got = parse_package("1.A\n2.B\n3.C", 3)
        self.assertEqual(got, {1: "A", 2: "B", 3: "C"})

    def test_messy_formats(self):
        text = "答案如下：\n1) c\n2、D\n3：a\n4.  **B**\n5 . A"
        self.assertEqual(parse_package(text, 5), {1: "C", 2: "D", 3: "A", 4: "B", 5: "A"})

    def test_ignore_out_of_range(self):
        got = parse_package("1.A\n9.B\n2.C", 2)
        self.assertEqual(got, {1: "A", 2: "C"})

    def test_missing_lines_stay_none(self):
        got = parse_package("1.A\n3.C", 3)
        self.assertIsNone(got[2])

    def test_does_not_read_question_number_as_answer(self):
        got = parse_package("1.A\n2.B", 2)
        self.assertEqual(got[2], "B")   # 不会把行首 2 误当选项


class TestPrompt(unittest.TestCase):
    def test_all_items_numbered(self):
        recs = fake_records((10, 10, 10, 10))
        sel, _ = build_sample(recs, seed=0, lo=25, hi=60)
        pkgs = make_packages(sel, pack_size=18)
        msgs = build_package_messages(pkgs[0])
        body = msgs[-1]["content"]
        n = len(pkgs[0]["items"])
        for i in range(1, n + 1):
            self.assertIn(f"\n{i}. ", body)
        self.assertIn("1.A", body)          # 格式示例
        self.assertIn("system", msgs[0]["role"])


if __name__ == "__main__":
    unittest.main()


class TestQuotaStop(unittest.TestCase):
    def test_fatal_messages(self):
        self.assertTrue(is_fatal("Error 403: insufficient balance"))
        self.assertTrue(is_fatal("账户余额不足，请充值"))
        self.assertTrue(is_fatal("quota exceeded"))
        self.assertFalse(is_fatal("timeout after 60s"))
        self.assertFalse(is_fatal("429 Organization Rate limit exceeded"))

    def test_error_rows_not_counted_as_done(self):
        import json
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write(json.dumps({"id": 1, "method": "batch"}) + "\n")
            f.write(json.dumps({"id": 2, "method": "error"}) + "\n")
            f.write(json.dumps({"id": 3, "method": "batch_missing"}) + "\n")
            path = f.name
        done = _load_done(path)
        self.assertEqual(done, {"1", "3"})   # 2 号失败过，续跑要重试
