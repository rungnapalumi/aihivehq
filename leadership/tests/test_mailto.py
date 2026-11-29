"""Tests for the email-based (mailto) corporate inquiry form helpers in site/leadership/assets/inquiry.js."""
import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

HERE = Path(__file__).resolve().parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required")


def node(cmd):
    out = subprocess.run([NODE, str(HERE / "mailto_harness.js"), json.dumps(cmd)], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def sample(**over):
    d = {"full_name": "Somchai Test", "company": "Example Co & Partners", "email": "somchai@example.com", "phone": "+66 81 234 5678",
         "participants": "11–25", "duration": "Full day", "objectives": "Build strategic thinking in new managers.",
         "preferred_date": "2027-01-15", "additional": "Bangkok area, Thai/English", "website": "", "consent": True}
    d.update(over)
    return d


def parse(url):
    parts = urlsplit(url)
    return parts.scheme, parts.path, parse_qs(parts.query)


def test_recipient_subject_and_all_fields():
    url = node({"op": "mailto", "data": sample()})["url"]
    scheme, to, q = parse(url)
    assert scheme == "mailto" and to == "rungnapa@aihivehq.com"
    assert q["subject"] == ["AIHive Leadership inquiry – Example Co & Partners"]
    body = q["body"][0]
    for expected in ["Full name: Somchai Test", "Company or organization: Example Co & Partners", "Work email: somchai@example.com",
                     "Phone: +66 81 234 5678", "Estimated number of participants: 11–25", "Preferred program duration: Full day",
                     "Preferred date: 2027-01-15", "Build strategic thinking in new managers.", "Bangkok area, Thai/English"]:
        assert expected in body


def test_special_characters_are_url_encoded():
    url = node({"op": "mailto", "data": sample(company="A&B ?=#", objectives="Line one\nLine two with ไทย")})["url"]
    query = url.split("?", 1)[1]
    assert query.count("&") == 1  # only the subject/body separator; '&' in values is encoded
    assert "#" not in url and " " not in url
    _, _, q = parse(url)
    assert q["subject"] == ["AIHive Leadership inquiry – A&B ?=#"]
    assert "Line two with ไทย" in q["body"][0]


def test_optional_phone_shows_dash():
    _, _, q = parse(node({"op": "mailto", "data": sample(phone="")})["url"])
    assert "Phone: -" in q["body"][0]


def test_validation_rules_and_consent():
    assert node({"op": "validate", "data": sample(), "today": "2026-11-29"})["errors"] == {}
    errs = node({"op": "validate", "data": sample(email="bad", consent=False, preferred_date="2020-01-01", objectives="short"), "today": "2026-11-29"})["errors"]
    assert set(errs) == {"email", "consent", "preferred_date", "objectives"}
