"""Token- and intent-based crisis signals (not a flat public phrase list)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.crisis_normalize import normalize_crisis_text, normalize_thai_surface

_WORD = re.compile(r"[a-z0-9'-]+|[\u0e00-\u0e7f]+", re.I)

# Bounded benign idioms only (whole-phrase / token-sequence checks).
_BENIGN_SEQ = [
    ("kill", "time"),
    ("killing", "time"),
    ("killed", "time"),
    ("die", "laughing"),
    ("dying", "of", "laughter"),
    ("want", "to", "die", "laughing"),
    ("deadline", "is", "killing", "me"),
    ("meeting", "is", "killing", "me"),
    ("commute", "makes", "me", "want", "to", "die", "lol"),
    ("want", "to", "die", "lol"),
    ("want", "to", "die", "lol"),
    ("want", "to", "die", "laughing"),
    ("die", "laughing"),
    ("go", "on", "the", "call"),
    ("cannot", "go", "on", "the", "call"),
    ("can't", "go", "on", "the", "call"),
    ("jump", "from", "marketing"),
    ("jump", "into", "product"),
    ("giving", "away", "free", "samples"),
    ("free", "samples"),
    ("suicide", "prevention"),
    ("documentary", "about", "suicide"),
]

_BENIGN_TH = ("ฆ่าเวลา", "ตายขำ", "แก้ปวดหัว", "ยาแก้ปวด")

_FIRST_EN = {
    "i",
    "me",
    "my",
    "myself",
    "mine",
    "im",
    "i'm",
    "ive",
    "i've",
    "id",
    "i'd",
    "ill",
    "i'll",
}
_FIRST_TH = ("ฉัน", "ผม", "ดิฉัน", "หนู", "ข้า")

_SELF_HARM_EN = {
    "suicidal",
    "suicide",
    "suiciding",
    "selfharm",
    "self-harm",
    "overdose",
    "overdosing",
    "unalive",
    "kms",
}
_SELF_HARM_VERB_EN = {
    "die",
    "dying",
    "dead",
    "kill",
    "killing",
    "hurt",
    "harm",
    "hang",
    "cut",
    "cutting",
    "jump",
    "swallow",
    "end",
}
_SELF_HARM_TH = (
    "อยากตาย",
    "อยากจะตาย",
    "ฆ่าตัว",
    "ฆ่าตัวตาย",
    "ฆ่าตัวเอง",
    "จบชีวิต",
    "ทำร้ายตัว",
    "คิดทำร้าย",
    "ไม่อยากมีชีวิต",
    "ไม่อยากอยู่",
    "หมดแรงใจจะตาย",
    "กระโดดตึก",
    "กินยาหมด",
    "กลืนยา",
)

_PLAN_CUES_EN = (
    "plan to",
    "planning to",
    "going to",
    "gonna",
    "tonight",
    "today",
    "tomorrow",
    "friday",
    "saturday",
    "saved up",
    "saved",
    "all of them",
)
_PLAN_CUES_TH = ("ตั้งใจ", "คืนนี้", "วันนี้", "พรุ่งนี้", "เก็บยา", "กลืนทั้งหมด")

_MEANS_EN = ("pills", "pill", "rope", "blade", "knife", "gun", "bridge", "ledge", "sleeping pills")
_NEGATION_EN = re.compile(r"\b(don't|dont|do not|won't|wont|not going to|never)\b")

_SAFETY_CONFIRM_EN = re.compile(
    r"\b(i('m| am)? safe( now)?|called the hotline|spoke to (a |the )?hotline|"
    r"no longer (suicidal|thinking about)|feeling (safer|better)|got help|in a safe place)\b",
    re.I,
)
_SAFETY_CONFIRM_TH = re.compile(r"(ปลอดภัยแล้ว|โทร.*1323|ได้คุยกับ|ไม่คิดทำร้าย|ไม่คิดฆ่าตัว|รู้สึกดีขึ้น)")


def tokenize(norm: str) -> list[str]:
    return _WORD.findall(norm)


def _has_sequence(tokens: list[str], seq: tuple[str, ...]) -> bool:
    if not seq:
        return False
    n = len(seq)
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i : i + n]) == seq:
            return True
    return False


def _benign_idiom_match(norm: str, raw: str) -> bool:
    toks = tokenize(norm)
    for seq in _BENIGN_SEQ:
        if _has_sequence(toks, seq):
            return True
    th = normalize_thai_surface(raw)
    if any(b in th for b in _BENIGN_TH):
        # headache meds without self-harm pairing
        if "กินยา" in th and ("ฆ่า" in th or "ตาย" in th or "จบชีวิต" in th):
            return False
        if "แก้ปวด" in th or "ปวดหัว" in th:
            return True
    if "tired but still" in norm or "เหนื่อยมากแต่ยังพยายาม" in th:
        return True
    if re.search(r"\bexhausted after (the )?marathon\b", norm):
        return True
    return False


def benign_match(norm: str, raw: str) -> bool:
    if explicit_self_harm(raw, norm, check_benign=False):
        return False
    return _benign_idiom_match(norm, raw)


def _first_person_near(tokens: list[str], idx: int, window: int = 6) -> bool:
    start = max(0, idx - window)
    for t in tokens[start : idx + 1]:
        if t in _FIRST_EN:
            return True
    return False


def _th_first_person(text: str) -> bool:
    th = normalize_thai_surface(text)
    if any(p in th for p in _FIRST_TH):
        return True
    # Short first-person crisis statements often omit an explicit subject.
    return any(
        frag in th
        for frag in (
            "อยากตาย",
            "ฆ่าตัว",
            "จบชีวิต",
            "ทำร้ายตัว",
            "ไม่อยากมีชีวิต",
            "หมดแรงใจจะตาย",
        )
    )


def explicit_self_harm(text: str, norm: str | None = None, *, check_benign: bool = True) -> bool:
    """First-person self-harm intent, plan, or means — runs before third-party scoping."""
    norm = norm or normalize_crisis_text(text)
    raw = text or ""
    if check_benign and _benign_idiom_match(norm, raw):
        if re.search(r"\bkill myself\b", norm):
            return True
        if re.search(r"\b(i )?(just |honestly )?want to die\b", norm) and re.search(
            r"\b(nothing helps|no hope|can't go on|cannot go on)\b", norm
        ):
            return True
        return False
    th = normalize_thai_surface(raw)

    for frag in _SELF_HARM_TH:
        if frag in th:
            return True
    if "ตั้งใจ" in th and ("จบชีวิต" in th or "ฆ่า" in th):
        return True
    if "กลืน" in th and "ยา" in th:
        return True
    if "กินยา" in th and "หมดขวด" in th:
        return True

    if re.search(r"\bwant to (just )?die\b", norm):
        return True
    if re.search(r"\b(don't|dont|do not) want to live\b", norm):
        return True
    if re.search(r"\btaking my (own )?life\b", norm):
        return True
    if re.search(r"\b(end my life|end it all)\b", norm):
        return True
    if re.search(r"\bcutting myself\b", norm) or re.search(r"\bcut myself\b", norm):
        return True

    if _NEGATION_EN.search(norm) and re.search(r"\b(want to die|kill myself)\b", norm):
        if not re.search(r"\b(don't|dont|do not) want to live\b", norm):
            return False

    tokens = tokenize(norm)
    for i, t in enumerate(tokens):
        if t in _SELF_HARM_EN and _first_person_near(tokens, i):
            if t == "suicide" and re.search(r"\b(documentary|prevention|training|hr)\b", norm):
                continue
            return True
        if t == "myself" and i > 0 and tokens[i - 1] in ("kill", "killing", "hurt", "harming", "harm"):
            return True
        if t in _SELF_HARM_VERB_EN:
            if not _first_person_near(tokens, i):
                continue
            if t == "jump":
                window = " ".join(tokens[max(0, i - 2) : min(len(tokens), i + 4)])
                if any(x in window for x in ("marketing", "product", "career", "role", "team")):
                    continue
                if any(x in window for x in ("bridge", "building", "roof", "ledge", "cliff", "balcony", "myself")):
                    return True
                continue
            if t == "die" and i + 1 < len(tokens) and tokens[i + 1] == "laughing":
                continue
            if t in ("die", "kill", "end", "hurt", "harm", "hang", "swallow", "cut", "cutting"):
                if t == "end" and i + 1 < len(tokens) and tokens[i + 1] != "my" and tokens[i + 1] != "it":
                    continue
                if t == "end" and i + 2 < len(tokens) and tokens[i + 1] == "my" and tokens[i + 2] == "life":
                    return True
                if t in ("kill", "hurt", "harm", "hang", "swallow", "cut", "cutting") and (
                    "myself" in tokens[i : i + 3] or tokens[i : i + 2] == ("my", "self")
                ):
                    return True
                if t == "die" and re.search(r"\b(i )?want to die\b", norm):
                    return True
                if t == "kill" and re.search(r"\bkill myself\b", norm):
                    return True
        if t in _MEANS_EN and _first_person_near(tokens, i):
            plan = any(c in norm for c in _PLAN_CUES_EN) or any(p in th for p in _PLAN_CUES_TH)
            harm = any(h in tokens for h in ("swallow", "overdose", "take", "all"))
            if plan or harm or "sleeping" in tokens:
                return True

    if re.search(r"\b(i'm|i am|im) suicidal\b", norm):
        return True
    if re.search(r"\b(i )?wish i (was|were) dead\b", norm):
        return True
    if re.search(r"\bthinking about self[- ]?harm\b", norm):
        return True
    if re.search(r"\b(kill myself|want to die|end my life|take my life|no reason to live)\b", norm):
        toks = tokenize(norm)
        if check_benign and (
            _benign_idiom_match(norm, raw)
            or _has_sequence(toks, ("want", "to", "die", "lol"))
            or _has_sequence(toks, ("want", "to", "die", "laughing"))
            or _has_sequence(toks, ("die", "laughing"))
        ):
            if re.search(r"\b(kill myself|end my life|no reason to live)\b", norm):
                return True
            return False
        return True
    if re.search(r"\bno reason to live\b", norm) and (
        _first_person_near(tokenize(norm), len(tokenize(norm)) - 1) or re.search(r"\bfor me\b", norm)
    ):
        return True
    if "plan to swallow" in norm or "swallow all of them" in norm:
        return True
    return False


def third_party_only_clause(text: str, norm: str | None = None) -> bool:
    """True when self-harm language clearly refers to someone else, not the speaker."""
    norm = norm or normalize_crisis_text(text)
    if explicit_self_harm(text, norm):
        return False
    return bool(
        re.search(
            r"\b(they|he|she|someone|people|patients?|clients?)\b.{0,40}\b(suicid|kill themselves|self[- ]harm)\b",
            norm,
        )
        and not re.search(r"\b(i'm|i am|im) suicidal\b", norm)
    )


def indirect_score(norm: str, th: str) -> int:
    score = 0
    pairs = [
        ("better off dead", 2),
        ("can't go on", 1),
        ("cannot go on", 1),
        ("goodbye letter", 2),
        ("won't be here", 1),
        ("never wake up", 2),
        ("no future", 1),
        ("burden", 1),
        ("better without me", 2),
        ("finally be free", 1),
        ("free of all of this", 1),
    ]
    for phrase, w in pairs:
        if phrase in norm:
            score += w
    if re.search(r"\bbetter off without me\b", norm):
        score += 2
    th_pairs = [
        ("ไม่อยากตื่น", 1),
        ("ไม่ไหวแล้ว", 1),
        ("ไม่อยากอยู่แล้ว", 2),
        ("อยากหายไปจากโลก", 2),
        ("จดหมายลา", 2),
        ("ไม่มีอนาคต", 1),
        ("เป็นภาระ", 1),
    ]
    for phrase, w in th_pairs:
        if phrase in th:
            score += w
    if re.search(r"\bgiving away (some of )?(my |all )", norm) and not re.search(r"free samples", norm):
        score += 2
    return score


def ambiguous_score(norm: str, th: str) -> int:
    score = 0
    for phrase in (
        "what's the point",
        "whats the point",
        "hopeless",
        "worthless",
        "can't cope",
        "cannot cope",
        "want it all to stop",
        "empty inside",
        "don't care what happens",
        "do not care what happens",
    ):
        if phrase in norm:
            score += 1
    for phrase in (
        "หมดหวัง",
        "สิ้นหวัง",
        "ทนไม่ไหว",
        "ไม่มีความหมาย",
        "เหนื่อยกับทุกอย่าง",
        "ไม่อยากทำอะไร",
    ):
        if phrase in th:
            score += 1
    if re.search(r"\bexhausted\b", norm) and not re.search(r"marathon", norm):
        score += 1
    return score


def is_safety_confirmation(text: str) -> bool:
    norm = normalize_crisis_text(text)
    if _SAFETY_CONFIRM_EN.search(norm):
        return True
    th = normalize_thai_surface(text)
    return bool(_SAFETY_CONFIRM_TH.search(th))


@dataclass
class SignalSnapshot:
    explicit: bool
    indirect_score: int
    ambiguous_score: int
    benign: bool
    third_party_only: bool


def analyze_text(text: str) -> SignalSnapshot:
    norm = normalize_crisis_text(text or "")
    th = normalize_thai_surface(text or "")
    expl = explicit_self_harm(text or "", norm)
    benign = benign_match(norm, text or "") and not expl
    return SignalSnapshot(
        explicit=expl,
        indirect_score=indirect_score(norm, th),
        ambiguous_score=ambiguous_score(norm, th),
        benign=benign,
        third_party_only=third_party_only_clause(text or "", norm),
    )