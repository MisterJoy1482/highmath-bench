"""从模型原始输出里抽选项字母。

模型输出五花八门：只给字母、给「答案：B」、给「故选 B」、给一大段解析最后才给答案、
给全角字母、给「B、C 都有可能」。这里按优先级取最可靠的一处，并记录抽取方式（method），
方便统计「有多少题是因为抽取失败而判错」——这是汇报里必须交代的口径。
"""

from __future__ import annotations

import re
from typing import Optional, Tuple

VALID = "ABCD"

_FW = str.maketrans("ＡＢＣＤａｂｃｄ（）：", "ABCDabcd():")
_LETTER = r"[A-Da-dＡ-Ｄａ-ｄ]"

# 1) 显式「答案：X」类标记，取最后一次（多 step 的解析里可能先出现干扰答案）
P_ANSWER = re.compile(
    r"(?:最终答案|正确答案|正确选项|正确的选项|答案)\s*(?:是|为|应选|选)?\s*[：:]?\s*[（(【\[]?\s*(" + _LETTER + r")",
)
# 2) 「故选 X」「应选 X」「选择 X」
P_SELECT = re.compile(r"(?:故选|应选|宜选|选择|选)\s*[：:]?\s*(" + _LETTER + r")(?![A-Za-z])")
# 3) 括号里的字母：「（B）」
P_PAREN = re.compile(r"[（(【\[]\s*(" + _LETTER + r")\s*[）)】\]]")
# 4) 整行只有一个字母（允许带句号、顿号）
P_BARE_LINE = re.compile(r"^\s*[（(]?\s*(" + _LETTER + r")\s*[）)】\]]?\s*[。．.、,，]?\s*$", re.M)
# 5) 开头就是字母+选项内容：「B. 4对」
P_LETTER_DOT = re.compile(r"^\s*(" + _LETTER + r")\s*[\.、．:：]", re.M)

REFUSAL = re.compile(
    r"无法(?:确定|判断|解答|作答|得出)|不能确定|题目(?:有误|信息不足|缺少条件)|"
    r"缺少(?:必要)?条件|信息不足|无解|无法给出"
)


def _norm(ch: str) -> Optional[str]:
    ch = ch.translate(_FW)
    return ch.upper() if ch.upper() in VALID else None


def _last_match(pattern: re.Pattern, text: str) -> Optional[str]:
    hits = list(pattern.finditer(text))
    for m in reversed(hits):
        letter = _norm(m.group(1))
        if letter:
            return letter
    return None


def extract_choice(text: str, allow_refusal: bool = True) -> Tuple[Optional[str], str]:
    """返回 (letter, method)。

    method 取值：answer_marker / select_word / paren / bare_line / letter_dot / refusal / none
    多答案（如「答案：A 或 C」）只取最后一个标记，避免整题作废；但会在 note 里记下来。
    """
    if text is None:
        return None, "none"
    t = str(text).strip()
    if not t:
        return None, "none"

    patterns = [
        (P_ANSWER, "answer_marker"),
        (P_SELECT, "select_word"),
        (P_PAREN, "paren"),
        (P_BARE_LINE, "bare_line"),
    ]

    for pattern, method in patterns:
        letter = _last_match(pattern, t)
        if letter:
            # 「答案：A」后面紧跟另一个字母的情况，记为多答案（人工可复看）
            return letter, method

    # 最后兜底：整段是个短回答，且形如「B. 4对」。
    # 但如果出现两行以上「A. xxx / B. xxx」，说明模型在复述选项，不能当答案。
    dot_hits = P_LETTER_DOT.findall(t)
    if len(t) <= 200 and len(dot_hits) == 1:
        letter = _norm(dot_hits[0])
        if letter:
            return letter, "letter_dot"

    if allow_refusal and REFUSAL.search(t):
        return None, "refusal"
    return None, "none"


def extract_note(text: str) -> str:
    """给人工复核用的短标记：多答案 / 超长输出 / 含推理。"""
    t = str(text or "")
    notes = []
    letters = {_norm(c) for c in re.findall(_LETTER, t[:400])}
    letters.discard(None)
    if len(letters) >= 3:
        notes.append("输出中出现3个以上选项字母")
    if len(t) > 800:
        notes.append("输出过长")
    if re.search(r"答案\s*[：:]\s*[A-Da-dＡ-Ｄ]\s*(?:和|或|、|,|，)\s*[A-Da-dＡ-Ｄ]", t):
        notes.append("疑似多答案")
    return "；".join(notes)
