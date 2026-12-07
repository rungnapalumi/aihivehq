"""
Unit tests for Coach data export (demo mode — no API key).

Covers JSON/CSV structure, user isolation, and empty-state exports
using an isolated temporary SQLite database.
"""
import os
import tempfile
from datetime import date

import pytest

from database import Database
from models import ActionPlan


@pytest.fixture
def export_db():
    """Isolated SQLite database for export tests."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = Database(db_path=path)
    yield db
    if os.path.exists(path):
        os.unlink(path)


def test_export_json_structure_and_messages(export_db):
    """JSON export includes expected keys and session messages."""
    user_id = "export_struct_user"
    session = export_db.create_session(user_id, category="Career & Leadership")
    session.add_message("user", "I want clearer goals")
    session.add_message("assistant", "What would clearer look like?")
    export_db.save_session(session)

    plan = ActionPlan(
        user_id=user_id,
        session_id=session.id,
        goal="Clarify weekly goals",
        key_insight="I skip writing them down",
        next_action="Write three goals tonight",
        target_date=date.today(),
        success_indicator="Goals written before bed",
    )
    export_db.create_action_plan(plan)

    data = export_db.export_user_data_json(user_id)

    assert set(data.keys()) >= {"user_id", "export_date", "sessions", "action_plans"}
    assert data["user_id"] == user_id
    assert len(data["sessions"]) == 1
    assert len(data["action_plans"]) == 1

    exported_session = data["sessions"][0]
    assert exported_session["category"] == "Career & Leadership"
    assert isinstance(exported_session["messages"], list)
    assert len(exported_session["messages"]) == 2
    assert exported_session["messages"][0]["content"] == "I want clearer goals"

    exported_plan = data["action_plans"][0]
    for field in (
        "id",
        "session_id",
        "goal",
        "key_insight",
        "next_action",
        "target_date",
        "success_indicator",
        "created_at",
        "updated_at",
        "is_completed",
        "progress_notes",
    ):
        assert field in exported_plan
    assert exported_plan["goal"] == "Clarify weekly goals"


def test_export_json_only_that_users_rows(export_db):
    """Export must not include another user's sessions or plans."""
    user_a = "export_user_a"
    user_b = "export_user_b"

    session_a = export_db.create_session(user_a, category="Personal Growth")
    session_a.add_message("user", "A only")
    export_db.save_session(session_a)
    export_db.create_action_plan(
        ActionPlan(
            user_id=user_a,
            session_id=session_a.id,
            goal="A goal",
            key_insight="A insight",
            next_action="A action",
            target_date=None,
            success_indicator="A done",
        )
    )

    session_b = export_db.create_session(user_b, category="Decision Making")
    session_b.add_message("user", "B only")
    export_db.save_session(session_b)
    export_db.create_action_plan(
        ActionPlan(
            user_id=user_b,
            session_id=session_b.id,
            goal="B goal",
            key_insight="B insight",
            next_action="B action",
            target_date=None,
            success_indicator="B done",
        )
    )

    data = export_db.export_user_data_json(user_a)
    assert data["user_id"] == user_a
    assert len(data["sessions"]) == 1
    assert len(data["action_plans"]) == 1
    assert data["sessions"][0]["category"] == "Personal Growth"
    assert data["action_plans"][0]["goal"] == "A goal"
    assert all(s["category"] != "Decision Making" for s in data["sessions"])
    assert all(p["goal"] != "B goal" for p in data["action_plans"])


def test_export_json_empty_state(export_db):
    """User with no rows gets empty lists and valid structure."""
    data = export_db.export_user_data_json("never_created_user")
    assert data["user_id"] == "never_created_user"
    assert data["sessions"] == []
    assert data["action_plans"] == []
    assert "export_date" in data


def test_export_csv_only_that_users_rows_and_empty(export_db):
    """CSV export scopes by user and returns empty list when none."""
    user_a = "csv_user_a"
    user_b = "csv_user_b"

    session_a = export_db.create_session(user_a)
    export_db.create_action_plan(
        ActionPlan(
            user_id=user_a,
            session_id=session_a.id,
            goal="CSV A",
            key_insight="Insight A",
            next_action="Action A",
            target_date=None,
            success_indicator="OK A",
        )
    )
    session_b = export_db.create_session(user_b)
    export_db.create_action_plan(
        ActionPlan(
            user_id=user_b,
            session_id=session_b.id,
            goal="CSV B",
            key_insight="Insight B",
            next_action="Action B",
            target_date=None,
            success_indicator="OK B",
        )
    )

    csv_a = export_db.export_user_data_csv(user_a)
    assert "action_plans" in csv_a
    assert len(csv_a["action_plans"]) == 1
    assert csv_a["action_plans"][0]["Goal"] == "CSV A"
    assert csv_a["action_plans"][0]["Status"] == "In Progress"

    empty = export_db.export_user_data_csv("csv_empty_user")
    assert empty["action_plans"] == []
