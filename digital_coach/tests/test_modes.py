from app.modes import COACHING_MODES, mode_slugs


def test_four_modes_configured():
    assert len(mode_slugs()) == 4
    for slug in ("professional", "personal_growth", "career_leadership", "life_orienteering"):
        assert slug in COACHING_MODES