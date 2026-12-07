STRINGS = {
    "en": {
        "landing_title": "AIHive Digital Coach",
        "landing_subtitle": "One-time THB 29 · 20 coaching messages + personalized summary",
        "ai_disclosure": "AI-powered digital coach — not a human, ICF-certified coach, or licensed therapist.",
        "select_mode": "Choose your coaching mode",
        "sign_in": "Sign in with email",
        "checkout": "Checkout",
        "price_label": "THB 29 one-time",
        "messages_remaining": "Messages remaining",
        "low_balance_notice": "You have 5 messages remaining.",
        "finish_early": "Finish early",
        "generate_summary": "Coaching summary",
        "crisis_resources": (
            "If you are in crisis, please reach Thailand Department of Mental Health hotline 1323, "
            "emergency 1669/191, or local emergency services. This service does not provide human monitoring."
        ),
        "privacy_consent": "I have read and agree to the privacy notice (draft).",
        "export_data": "Export my data",
        "delete_data": "Delete my account and data",
        "error_ai": "We could not complete your coaching response. No message was deducted. Please retry.",
    },
    "th": {
        "landing_title": "AIHive Digital Coach",
        "landing_subtitle": "ครั้งเดียว 29 บาท · 20 ข้อความโค้ช + สรุปเฉพาะบุคคล",
        "ai_disclosure": "โค้ชดิจิทัลขับเคลื่อนด้วย AI — ไม่ใช่มนุษย์ โค้ช ICF หรือนักบำบัดที่มีใบอนุญาต",
        "select_mode": "เลือกโหมดโค้ช",
        "sign_in": "เข้าสู่ระบบด้วยอีเมล",
        "checkout": "ชำระเงิน",
        "price_label": "29 บาท ครั้งเดียว",
        "messages_remaining": "ข้อความคงเหลือ",
        "low_balance_notice": "คุณเหลือข้อความ 5 ข้อความ",
        "finish_early": "จบก่อนกำหนด",
        "generate_summary": "สรุปการโค้ช",
        "crisis_resources": (
            "หากคุณอยู่ในภาวะวิกฤต โปรดติดต่อสายด่วนสุขภาพจิต 1323 ฉุกเฉิน 1669/191 "
            "หรือบริการฉุกเฉินในพื้นที่ บริการนี้ไม่มีผู้เฝ้าระวังแบบมนุษย์"
        ),
        "privacy_consent": "ฉันได้อ่านและยอมรับประกาศความเป็นส่วนตัว (ฉบับร่าง)",
        "export_data": "ส่งออกข้อมูลของฉัน",
        "delete_data": "ลบบัญชีและข้อมูลของฉัน",
        "error_ai": "ไม่สามารถตอบได้ในขณะนี้ ไม่มีการหักข้อความ โปรดลองอีกครั้ง",
    },
}


def t(locale: str, key: str) -> str:
    lang = "th" if locale.startswith("th") else "en"
    return STRINGS[lang].get(key, STRINGS["en"].get(key, key))