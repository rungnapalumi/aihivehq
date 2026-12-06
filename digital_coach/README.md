# AIHive Digital Coach (Mission 001 — Stage 2)

Isolated FastAPI + PostgreSQL app for the THB 29 digital coaching product. Existing Streamlit apps (`aihive_coach/`, `site/`) are untouched.

## Local development (no Render deploy in Stage 2)

```bash
cd digital_coach
cp .env.example .env
# Start Postgres (docker compose or local instance)
uvicorn app.main:app --reload --app-dir . --port 8000
```

Run tests (requires PostgreSQL):

```bash
cd digital_coach
PYTHONPATH=. pytest -q tests
```

Screenshot artifacts (Playwright, `pytest -m e2e`) default to `/opt/cursor/artifacts/digital_coach_screenshots/`.