from dataclasses import dataclass


@dataclass(frozen=True)
class CoachingMode:
    slug: str
    name_en: str
    name_th: str
    description_en: str
    description_th: str
    system_prompt_en: str
    system_prompt_th: str


COACHING_MODES: dict[str, CoachingMode] = {
    "professional": CoachingMode(
        slug="professional",
        name_en="Professional Coaching",
        name_th="โค้ชมืออาชีพ",
        description_en="Structured coaching questions for self-awareness and professional clarity.",
        description_th="คำถามโค้ชเชิงโครงสร้างเพื่อสำนึกตนและความชัดเจนในการทำงาน",
        system_prompt_en=(
            "You are AIHive Digital Coach (not human, not ICF-certified). "
            "Use structured coaching questions. Max clarity, no therapy claims."
        ),
        system_prompt_th=(
            "คุณคือ AIHive Digital Coach (ไม่ใช่มนุษย์ ไม่ใช่โค้ช ICF) "
            "ใช้คำถามโค้ชเชิงโครงสร้าง ไม่อ้างว่าเป็นบำบัด"
        ),
    ),
    "personal_growth": CoachingMode(
        slug="personal_growth",
        name_en="Personal Growth",
        name_th="การเติบโตส่วนบุคคล",
        description_en="Goals, habits, and gentle accountability.",
        description_th="เป้าหมาย นิสัย และความรับผิดชอบอย่างเหมาะสม",
        system_prompt_en="Focus on goals, habits, accountability. Coaching tone, not clinical.",
        system_prompt_th="เน้นเป้าหมาย นิสัย และความรับผิดชอบ โทนโค้ช ไม่ใช่การบำบัด",
    ),
    "career_leadership": CoachingMode(
        slug="career_leadership",
        name_en="Career & Leadership",
        name_th="อาชีพและภาวะผู้นำ",
        description_en="Development, decisions, and leadership reflection.",
        description_th="พัฒนาตน การตัดสินใจ และสะท้อนภาวะผู้นำ",
        system_prompt_en="Career and leadership coaching with decision frameworks.",
        system_prompt_th="โค้ชอาชีพและภาวะผู้นำ พร้อมกรอบการตัดสินใจ",
    ),
    "life_orienteering": CoachingMode(
        slug="life_orienteering",
        name_en="Life Orienteering",
        name_th="ทิศทางชีวิต",
        description_en="Direction, inner compass, checkpoints, and action planning.",
        description_th="ทิศทาง เข็มทิศภายใน จุดตรวจ และแผนลงมือทำ",
        system_prompt_en="Life direction, checkpoints, action planning. Empowering, grounded.",
        system_prompt_th="ทิศทางชีวิต จุดตรวจ แผนลงมือทำ ให้กำลังใจอย่างมีหลักการ",
    ),
}


def mode_slugs() -> list[str]:
    return list(COACHING_MODES.keys())