"""Prompt 构造。

模板对齐 E-Eval 的 answer-only prompt（课程 PPT 第 22 页）：
    以下是中国关于{科目}考试的单项选择题，请选出其中的正确答案。
    {题目}
    A. ...
    B. ...
    C. ...
    D. ...
    答案：

另外提供两档变体：
    · few-shot：在目标题前插入同板块的 k 道带答案示例（k=0 即 zero-shot）
    · strict：在题干前加一句「只输出字母」，用来做 prompt 敏感性对照

注意：题库里 24 道题的题干含公式图片（{{img:N}} 占位符），纯文本模型看不到图，
默认把它们排除在评测集外（见 subset=core）。
"""

from __future__ import annotations

import re
from typing import Iterable, Mapping, Sequence

SYSTEM_PROMPT = "你是一个参加中国高中数学考试的答题助手。"

ANSWER_ONLY = (
    "以下是中国关于{board}的单项选择题，请选出其中的正确答案。\n\n"
    "{body}\n\n答案："
)

STRICT_PREFIX = "请只回答选项字母（A、B、C、D 中的一个），不要输出解析过程。"

# "{{img:1}}" / "{{img:1,2}}" 之类
IMG_RE = re.compile(r"\{\{img:[^}]*\}\}")
OPT_RE = re.compile(r"^\s*([A-D])[\.、．:：]\s*(.*)$", re.S)


def has_image_placeholder(text: str) -> bool:
    return bool(IMG_RE.search(text or ""))


def strip_images(text: str) -> str:
    """把图片占位符换成可读标记，便于模型知道这里缺了一块。"""
    return IMG_RE.sub("（图）", text or "")


def _options_block(options: Sequence[str]) -> str:
    """统一成 'A. xxx' 四行。options 里可能已经带字母前缀。"""
    lines = []
    for i, raw in enumerate(options):
        letter = "ABCD"[i]
        m = OPT_RE.match(str(raw).strip())
        text = m.group(2).strip() if m else str(raw).strip()
        lines.append(f"{letter}. {text}")
    return "\n".join(lines)


def question_body(rec: Mapping) -> str:
    stem = strip_images(str(rec.get("stem", "")).strip())
    # 题干末尾常见「（ ）」空括号，保留原样即可，不影响模型理解
    return f"{stem}\n{_options_block(rec.get('options') or [])}"


def build_prompt(
    rec: Mapping,
    shots: Iterable[Mapping] = (),
    strict: bool = False,
    with_answer: bool = False,
) -> str:
    """构造单题 prompt；with_answer=True 用于 few-shot 示例。"""
    parts = []
    for s in shots:
        parts.append(ANSWER_ONLY.format(board=s.get("board", "数学"), body=question_body(s)) + str(s.get("answer", "")).strip())
    tmpl = ANSWER_ONLY.format(board=rec.get("board", "数学"), body=question_body(rec))
    if strict:
        tmpl = STRICT_PREFIX + "\n\n" + tmpl
    parts.append(tmpl)
    prompt = "\n\n".join(parts)
    if with_answer:
        prompt += str(rec.get("answer", "")).strip()
    return prompt


def build_messages(
    rec: Mapping,
    shots: Iterable[Mapping] = (),
    strict: bool = False,
) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_prompt(rec, shots=shots, strict=strict)},
    ]


def pick_shots(
    rec: Mapping,
    pool: Sequence[Mapping],
    k: int,
    seed: int = 0,
) -> list[Mapping]:
    """从同板块里挑 k 道其它题做示例，固定 seed 保证可复现。"""
    if k <= 0:
        return []
    import random

    cand = [r for r in pool if r.get("board") == rec.get("board") and str(r.get("id")) != str(rec.get("id"))]
    if len(cand) < k:
        cand = [r for r in pool if str(r.get("id")) != str(rec.get("id"))]
    rng = random.Random(f"{seed}:{rec.get('id')}")
    rng.shuffle(cand)
    return cand[:k]
