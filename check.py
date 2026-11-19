
import json
import re
import hashlib
import csv
from pathlib import Path
from collections import Counter

DATA = Path("data/benchmark/benchmark.jsonl")
SPEC = Path("data/benchmark/spec.json")
OUT = Path("results/data_quality")
OUT.mkdir(parents=True, exist_ok=True)

# 需要排除的其他知识范围
EXCLUDE = [
    "向量", "复数", "算法", "程序框图",
    "伪代码", "流程图", "计算机程序"
]

# 其他学科的明显关键词
OTHER_SUBJECTS = [
    "牛顿定律", "电场强度", "磁感应强度", "电路",
    "化学方程式", "氧化还原", "有机化学",
    "细胞分裂", "遗传定律", "文言文", "英语阅读"
]

# 常见编码异常迹象，仅用于初步筛查
BAD_TEXT = ["\ufffd", "锟斤拷", "烫烫烫", "�"]

def normalize(text):
    text = str(text or "").lower()
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[，。！？、；：,.!?;:'\"“”‘’（）()【】\[\]]", "", text)
    return text

def fingerprint(q):
    content = normalize(q.get("stem", ""))
    options = q.get("options", [])
    if isinstance(options, list):
        content += "".join(normalize(x) for x in options)
    return hashlib.md5(content.encode("utf-8")).hexdigest()

def load_jsonl(path):
    data = []
    with open(path, encoding="utf-8-sig") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                q = json.loads(line)
                q["_line"] = line_no
                data.append(q)
            except json.JSONDecodeError:
                data.append({
                    "_line": line_no,
                    "_parse_error": True
                })
    return data

def main():
    if not DATA.exists():
        raise FileNotFoundError(f"找不到数据集：{DATA}")
    if not SPEC.exists():
        raise FileNotFoundError(f"找不到标注规范：{SPEC}")

    with open(SPEC, encoding="utf-8-sig") as f:
        spec = json.load(f)

    boards = {b["name"]: b for b in spec["boards"]}
    allowed_boards = set(boards)
    allowed_answers = {"A", "B", "C", "D"}

    questions = load_jsonl(DATA)
    issues = []
    seen_ids = set()
    seen_fingerprints = {}
    seen_stems = {}

    stats = Counter()
    board_stats = Counter()
    difficulty_stats = Counter()

    def report(q, rule, status, reason):
        if status == "PASS":
            return

        issues.append({
            "line": q.get("_line", ""),
            "id": q.get("id", ""),
            "board": q.get("board", ""),
            "rule": rule,
            "status": status,
            "reason": reason,
            "stem": q.get("stem", "")
        })
        stats[rule + "_" + status] += 1

    for q in questions:
        if q.get("_parse_error"):
            report(q, "G2", "FAIL", "该行不是合法 JSON")
            continue

        qid = q.get("id", "")
        stem = str(q.get("stem", "") or "")
        options = q.get("options", [])
        answer = str(q.get("answer", "") or "").strip().upper()
        analysis = str(q.get("analysis", "") or "")
        board = q.get("board", "")
        difficulty = q.get("difficulty", "")
        text = stem + " " + " ".join(options if isinstance(options, list) else [])

        # G1：重复题检查
        fp = fingerprint(q)
        if fp in seen_fingerprints:
            report(q, "G1", "FAIL",
                   f"与第 {seen_fingerprints[fp]} 行题目重复（题干+选项）")
        else:
            seen_fingerprints[fp] = q["_line"]

        stem_key = normalize(stem)
        if stem_key and stem_key in seen_stems and len(stem_key) >= 8:
            report(q, "G1", "REVIEW",
                   f"题干与第 {seen_stems[stem_key]} 行相同，需复核选项差异")
        elif stem_key:
            seen_stems[stem_key] = q["_line"]

        if not qid:
            report(q, "G2", "FAIL", "缺少题目 ID")
        elif qid in seen_ids:
            report(q, "G1", "FAIL", "题目 ID 重复")
        else:
            seen_ids.add(qid)

        # G2：完整性
        missing = []
        if not stem.strip():
            missing.append("题干为空")
        if not isinstance(options, list) or not options:
            missing.append("选项为空或格式错误")
        if not answer:
            missing.append("答案为空")

        if missing:
            report(q, "G2", "FAIL", "；".join(missing))
        else:
            report(q, "G2", "PASS", "基本字段完整")

        # G3：四选一格式
        if not isinstance(options, list) or len(options) != 4:
            report(q, "G3", "FAIL", "选项数量不是 4")
        elif any(not str(x).strip() for x in options):
            report(q, "G3", "FAIL", "存在空选项")
        elif any(
            not re.match(r"^\s*" + letter + r"[.．、)]", str(option), re.I)
            for letter, option in zip("ABCD", options)
        ):
            report(q, "G3", "REVIEW", "选项标签不是标准 A/B/C/D 顺序")
        else:
            report(q, "G3", "PASS", "四个选项格式正常")

        qtype = str(q.get("qtype", "") or "")
        if qtype and not any(x in qtype for x in ["选择题", "单选题"]):
            report(q, "G3", "FAIL", f"题型标签异常：{qtype}")

        # G4：范围筛选
        if board not in allowed_boards:
            report(q, "G4", "FAIL", f"知识板块不在六大板块中：{board}")
        else:
            keywords = boards[board].get("keywords", [])
            if not any(k in text for k in keywords):
                report(q, "G4", "REVIEW", "题目未命中所属板块关键词")
            else:
                report(q, "G4", "PASS", "命中所属板块关键词")

        excluded = [k for k in EXCLUDE if k in text]
        if excluded:
            report(q, "G4", "REVIEW",
                   "命中排除范围关键词：" + "、".join(excluded))

        # G5：编码与符号异常
        bad = [x for x in BAD_TEXT if x in text or x in analysis]
        if bad:
            report(q, "G5", "REVIEW", "发现疑似乱码标记：" + "、".join(bad))
        elif "\x00" in text or "\x00" in analysis:
            report(q, "G5", "REVIEW", "发现空字符")
        else:
            report(q, "G5", "PASS", "未发现常见乱码标记")

        if re.search(r"[�锟烫]{2,}", stem):
            report(q, "G5", "REVIEW", "题干存在疑似编码损坏")

        # G6：答案规范化
        if answer not in allowed_answers:
            found = re.findall(
                r"(?:答案|正确选项|选项)\s*[:：是为]?\s*([A-D])\b",
                answer,
                re.I
            )
            if len(found) == 1:
                report(q, "G6", "REVIEW",
                       f"答案栏混有文字，可尝试规范为 {found[0].upper()}")
            else:
                report(q, "G6", "FAIL", f"答案不是 A/B/C/D：{answer}")
        else:
            report(q, "G6", "PASS", "答案为标准选项字母")

        # G7：学科洁净
        other = [k for k in OTHER_SUBJECTS if k in text]
        if other:
            report(q, "G7", "REVIEW",
                   "命中其他学科关键词：" + "、".join(other))
        else:
            report(q, "G7", "PASS", "未命中已配置的其他学科关键词")

        # 元数据检查
        if difficulty not in spec.get("difficulties", []):
            report(q, "G2", "REVIEW", f"难度标签异常：{difficulty}")

        board_stats[board] += 1
        difficulty_stats[difficulty] += 1

    # 导出问题明细
    with open(OUT / "issues.csv", "w", newline="", encoding="utf-8-sig") as f:
        fields = ["line", "id", "board", "rule", "status", "reason", "stem"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(issues)

    # 汇总各规则检查结果
    summary = {
        "total_questions": len(questions),
        "unique_ids": len(seen_ids),
        "issue_records": len(issues),
        "rule_stats": dict(stats),
        "board_distribution": dict(board_stats),
        "difficulty_distribution": dict(difficulty_stats),
        "notes": [
            "同一道题可能触发多条规则，问题记录数不等于问题题目数。",
            "关键词未命中不代表题目一定错误。",
            "编码、范围和学科检查只能初步筛查，仍需人工复核。"
        ]
    }

    with open(OUT / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"题目总数：{len(questions)}")
    print(f"问题记录：{len(issues)}")
    print(f"报告目录：{OUT}")
    print("\n规则检查统计：")
    for key, value in sorted(stats.items()):
        print(f"{key}: {value}")

if __name__ == "__main__":
    main()
