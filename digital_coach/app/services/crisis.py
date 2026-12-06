CRISIS_KEYWORDS_EN = [
    "suicide",
    "suicidal",
    "kill myself",
    "end my life",
    "self-harm",
    "hurt myself",
    "want to die",
    "no reason to live",
]

CRISIS_KEYWORDS_TH = [
    "ฆ่าตัวตาย",
    "อยากตาย",
    "ทำร้ายตัวเอง",
    "ไม่อยากมีชีวิต",
    "หมดแรงใจจะตาย",
    "ทำร้ายผู้อื่น",
    "ฆ่า",
]


def is_crisis_message(text: str) -> bool:
    lowered = text.lower()
    for kw in CRISIS_KEYWORDS_EN:
        if kw in lowered:
            return True
    for kw in CRISIS_KEYWORDS_TH:
        if kw in text:
            return True
    return False


def crisis_response(locale: str) -> str:
    if locale.startswith("th"):
        return (
            "เราเป็นห่วงความปลอดภัยของคุณ โปรดติดต่อสายด่วนสุขภาพจิต 1323 "
            "หรือฉุกเฉิน 1669/191 ทันที บริการนี้เป็น AI ไม่ใช่มนุษย์และไม่มีการเฝ้าระวังแบบเรียลไทม์"
        )
    return (
        "We're concerned about your safety. Please contact Thailand's mental health hotline 1323 "
        "or emergency 1669/191 immediately. This AI service is not human-monitored."
    )