"""
Root pytest configuration.

Marks Playwright/Streamlit browser tests with the ``e2e`` marker based on
filename so individual test files do not need to be edited.
"""
import os
from pathlib import Path

import pytest

_PROVIDER_KEYS = ("OPENAI_API_KEY", "OMISE_SECRET_KEY", "OMISE_PUBLIC_KEY")


def pytest_configure(config):
    for key in _PROVIDER_KEYS:
        if os.environ.get(key, "").strip():
            raise pytest.UsageError(
                f"{key} must be unset for CI/local unit tests. "
                f"Use demo/mock providers: env -u {key} python -m pytest ..."
            )
        os.environ[key] = ""


def pytest_collection_modifyitems(config, items):
    """Auto-mark E2E tests by filename (test_e2e*.py)."""
    e2e_marker = pytest.mark.e2e
    for item in items:
        path = Path(str(item.fspath)).name
        if path.startswith("test_e2e"):
            item.add_marker(e2e_marker)