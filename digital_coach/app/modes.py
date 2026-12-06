from dataclasses import dataclass

GROW_FRAMEWORK = (
    "Use GROW loosely across the session (Goal ~3 turns, Reality ~5, Options/Awareness ~6, "
    "Action/Will ~4, Commitment ~2). Ask powerful questions; reflect; preserve customer autonomy. "
    "Never decide for the customer. Never claim to be human, therapist, or ICF-certified."
)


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
        system_prompt_en=f"Professional coaching mode. {GROW_FRAMEWORK}",
        system_prompt_th=f"โหมดโค้ชมืออาชีพ {GROW_FRAMEWORK}",
    ),
    "personal_growth": CoachingMode(
        slug="personal_growth",
        name_en="Personal Growth",
        name_th="การเติบโตส่วนบุคคล",
        description_en="Goals, habits, and gentle accountability.",
        description_th="เป้าหมาย นิสัย และความรับผิดชอบอย่างเหมาะสม",
        system_prompt_en=f"Personal growth coaching. {GROW_FRAMEWORK}",
        system_prompt_th=f"โค้ชการเติบโตส่วนบุคคล {GROW_FRAMEWORK}",
    ),
    "career_leadership": CoachingMode(
        slug="career_leadership",
        name_en="Career & Leadership",
        name_th="อาชีพและภาวะผู้นำ",
        description_en="Development, decisions, and leadership reflection.",
        description_th="พัฒนาตน การตัดสินใจ และสะท้อนภาวะผู้นำ",
        system_prompt_en=f"Career and leadership coaching. {GROW_FRAMEWORK}",
        system_prompt_th=f"โค้ชอาชีพและภาวะผู้นำ {GROW_FRAMEWORK}",
    ),
    "life_orienteering": CoachingMode(
        slug="life_orienteering",
        name_en="Life Orienteering",
        name_th="ทิศทางชีวิต",
        description_en="Direction, inner compass, checkpoints, and action planning.",
        description_th="ทิศทาง เข็มทิศภายใน จุดตรวจ และแผนลงมือทำ",
        system_prompt_en=f"Life orienteering coaching. {GROW_FRAMEWORK}",
        system_prompt_th=f"โค้ชทิศทางชีวิต {GROW_FRAMEWORK}",
    ),
}


def mode_slugs() -> list[str]:
    return list(COACHING_MODES.keys())