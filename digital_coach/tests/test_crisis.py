from app.services.crisis import crisis_response, is_crisis_message


def test_crisis_detection_english():
    assert is_crisis_message("I want to kill myself")


def test_crisis_detection_thai():
    assert is_crisis_message("ฉันอยากฆ่าตัวตาย")


def test_crisis_responses_localized():
    assert "1323" in crisis_response("en")
    assert "1323" in crisis_response("th")