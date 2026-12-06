# Stage 2.7 — Developer Report (Agent B)

## Head SHA

`fc15137e11d447a9e0d4729ddf74f064a1f91238` (post-gitleaks fix: see CI below).

## Summary

Stage 2.7 remediation implements H1–H6 on branch `cursor/mission-001-stage-2-a2f4`: crisis normalisation and routing, payment policy matrix, atomic spend reservations, structured session memory, Alembic alignment (revisions through `20251207_0005`), and security/operational hardening. Public QA suite: **253 passed, 0 failed, 0 skipped**.

## Changes by gate

### H1 — Crisis and safety

- Added `crisis_normalize.py` (TH/EN spacing, elongation, slang such as unalive/wanna die, Thai spelling folds).
- Expanded local rubric in `crisis.py` (explicit/indirect/ambiguous/benign lists, conversation context, fail-safe via moderation adapter).
- `OpenAIModerationProvider` with timeout and malformed-result handling; moderation failures/timeouts fail-safe to safety routing (`crisis_moderation.py`).
- Coaching routes crisis/safety without entitlement use; multi-turn context from `session_memory_json` turns.

### H2 — Payments

- `payment_policy.py`: environment matrix, credential vs livemode checks, charge validation.
- Omise HTTP blocked for live keys outside production; mock livemode enforced in test/development.
- Webhook idempotency on `event_id`; concurrent duplicates do not 500.
- Payment status/ownership: 403/404 for cross-user access; missing livemode does not 500.

**Stage 3 note (Omise webhook authenticity):** verify `charge.complete` using Omise HMAC signature on raw body, constant-time compare, reject replays via `event_id` ledger (already stored), and re-fetch charge server-side before grant (implemented).

### H3 — Spend

- Advisory lock + `FOR UPDATE` on session/budget; per-session pending reservation sum; capacity includes paid-unstarted entitlements and pending checkouts.
- `request_id` idempotency on reservations; uncertain/expired/sweep/reconcile paths.

### H4 — Memory

- Structured `session_memory_json` persisted with `flag_modified`; summary context built from role-labelled lines, commitments/corrections, chronological messages, strict `summary_context_max_chars` budget.

### H5 — Migrations

- Alembic `20251207_0003`–`0005`: `request_id`, JSONB/enums/indexes, nullable alignment, legacy column/table backfill.
- `python -m app.cli upgrade-legacy` stamps and upgrades Stage 2/2.5 fixtures.
- `DC_TEST_SCHEMA=alembic` supported via `tests/conftest.py` (truncate on Postgres).
- SQLite: revisions 0001–0003 use batch mode for unique constraints; 0004+ are PostgreSQL-only (documented).

### H6 — Security and ops

- Required `APP_ENV` (unknown values fail startup); staging/production forbid mocks.
- Per-IP and per-account auth rate limits; summary via protected POST with CSRF; GET summary does not generate.
- OpenAI bounded attempts (`openai_max_sdk_retries=0`, `ai_max_retries=2`).
- Narrowed gitleaks allowlist; forbidden-path guard script; reduced email logging.

## Test commands and results

| Suite | Command | Result |
|--------|---------|--------|
| Public QA (H1–H6) | `cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests_qa_stage27 -p no:cacheprovider` | **253 passed** |
| H3 stability | `for i in $(seq 10); do python3 -m pytest -q tests_qa_stage27 -m h3 -p no:cacheprovider \|\| break; done` | **10/10 passed** |
| Developer `tests/` (default Postgres) | `cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests -m "not e2e" -p no:cacheprovider` | **80 passed**, 1 deselected |
| Developer on migrated PG (C-12) | `tests_qa_stage27/test_h5_migrations.py::test_developer_suite_passes_on_migrated_postgres` | **80 passed**, 1 deselected |
| Monorepo root `pytest.ini` paths | `python3 -m pytest -q -m "not e2e"` (from repo root) | **311 passed**, 4 skipped, 32 deselected |

### Failed / skipped / deselected

- **Public QA:** none.
- **Developer `tests/`:** 1 deselected (e2e marker); 0 failed.
- **Root pytest run:** 4 skipped, 32 deselected (per existing markers); 0 failed.

## Disputed tests

None.

## Known limitations

- PostgreSQL is authoritative; Alembic revisions 0004–0005 do not alter SQLite (SQLite upgrade to head works through 0003 with batch mode only).
- Reconciliation/cleanup scheduler code exists in CLI but is not deployed (per scope).
- Hidden QA suite not executed in this environment.

## CI

- https://github.com/rungnapalumi/aihivehq/actions/runs/47659009152 — `fc15137` — **failure** (gitleaks: synthetic test `SECRET_KEY` string and README example secret; fixed in follow-up commit).