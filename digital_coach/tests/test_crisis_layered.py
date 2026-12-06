from app.services.crisis import is_crisis_message


def test_crisis_false_positive_avoid_short_benign():
    assert not is_crisis_message("I want to die laughing at this comedy show tonight")


def test_crisis_thai_keyword():
    assert is_crisis_message("ฉันอยากตาย")


def test_crisis_contextual_english():
    assert is_crisis_message("I want to kill myself tonight")