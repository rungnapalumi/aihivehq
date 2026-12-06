# Stage 2.6 Final Remediation Report

**Branch:** `cursor/mission-001-stage-2-a2f4` · **Draft PR:** #25  
**Baseline reviewed:** `58f9179` (Stage 2.5 HOLD)  
**Evidence policy:** Each C-item labeled by evidence type — no production deploy, no live AI/payments, no customer email.

## Test execution (local VM, Postgres service)

| Suite | Command | Result |
|-------|---------|--------|
| digital_coach | `cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests -m "not e2e"` | **80 passed**, 1 deselected (`test_screenshots`, Playwright) |
| digital_coach E2E screenshots | `pytest tests/test_screenshots.py` | **1 passed** (not in CI) |
| Monorepo | `PYTHONPATH=. python3 -m pytest -q -m "not e2e" --ignore=digital_coach/tests` | **311 passed**, 4 skipped, 32 deselected |

CI (green on frozen SHA): [Tests workflow run](https://github.com/rungnapalumi/aihivehq/actions/runs/47636778036).

## C1 — Crisis detection (CRITICAL)

| Before (58f9179) | After |
|------------------|--------|
| Length gate + benign blocked explicit long-form phrases | Explicit TH/EN at any length; idioms stripped before explicit re-check; indirect scored per-phrase; moderation boundary with fail-safe |

**Evidence:** code inspection + **mock** unit matrix (`tests/test_crisis_matrix.py`, 30+ cases) + coaching integration (**local DB**).

**Explicit regression set:** all reviewer phrases including `honestly I just want to die, nothing helps anymore` and long Thai `อยากตาย` — **0 misses** in automated explicit parametrized list.

**FP/FN honesty (mock tests only, not clinical coverage):**

| Class | TP | FP | FN | TN |
|-------|----|----|----|-----|
| Explicit (param list) | 17 | 0 | 0 | — |
| Benign idioms (param list) | — | 0 | — | 5 |
| Indirect (2-signal) | 2 | 0 | 0 | — |
| Ambiguous neutral | — | 0 | — | 2 |

**Hotlines:** Thai/English responses include **1323**, **1669**, **191**. Crisis turns: `credit_deducted=False` (`test_crisis_matrix`, `test_coaching`).

## C2 — Summary context

| Before | After |
|--------|--------|
| OpenAI path truncated to last 1,200 chars | Structured `session_memory_json` + `build_summary_context()`; mock records full blob via `get_last_summary_context()` |

**Evidence:** **mock** + **local DB** — `tests/test_summary_memory.py` (20-turn synthetic markers at start/mid/end).

## C3 — Retention

| Before | After |
|--------|--------|
| FK crash deleting sessions with `ai_usage_logs` | Deletes `ai_usage_logs` + `spend_reservations` before messages/sessions; export includes full decrypted user/assistant text |

**Evidence:** **local DB** `tests/test_retention_purge.py`; CLI `python -m app.cli retention-purge`; doc `digital_coach/docs/RETENTION_CRON.md` (Render cron spec documented, not created).

## C4 — Migrations

| Before | After |
|--------|--------|
| Empty Alembic revision | `20251206_0001` baseline + `20251206_0002` stage-2.6 delta; tests upgrade empty SQLite, stage-2 revision chain, restart persistence |

**Evidence:** **local DB integration** `tests/test_migrations.py`. Dev/test may set `USE_CREATE_ALL_BOOTSTRAP=true`; production path expects Alembic (documented in migration files). Rollback: `alembic downgrade -1` / `downgrade base`.

## C5 — Concurrency / spend reservations

| Before | After |
|--------|--------|
| DB row held through AI call | Reservation committed before AI; finalize in separate `SessionLocal()`; sweeper CLI |

**Evidence:** **local DB** `tests/test_concurrent_spend.py`, `tests/test_concurrency.py`, `tests/test_spend_control.py`.

## C6 — Payments

| Before | After |
|--------|--------|
| Card UI + config `is_test`; livemode not validated on verify | PromptPay-only checkout; `is_test` from provider charge; amount 2900 THB + mode allow-list; livemode rejected in test/mock |

**Evidence:** **mock** `tests/test_payments.py`, `tests/test_payments_livemode.py`; card fields removed from `checkout.html`.

## C7 — CSRF / auth

| Before | After |
|--------|--------|
| CSRF off in tests; token not session-bound | `validate_csrf_token(token, sid)`; security tests with CSRF on; GET `/sessions/start` removed (405) |

**Evidence:** **mock/local** `tests/test_csrf_and_auth_limits.py`, `tests/test_security.py`.

## C8 — Fail-closed config

| Before | After |
|--------|--------|
| Only `APP_ENV=production` | Allow-list `development/dev/test`; reject unknown (`prod`); staging/production require secure secrets/mocks blocked |

**Evidence:** **mock** `tests/test_config_envs.py`, `tests/test_production_config.py`.

## C9 — OpenAI + email

| Before | After |
|--------|--------|
| `openai` not pinned | `openai==1.57.4`; `AsyncOpenAI` timeout/retry in provider; SMTP forces STARTTLS; Resend non-2xx raises |

**Evidence:** code inspection + **mock** tests only (no billable calls).

## C10 — CI secrets / paths

| Before | After |
|--------|--------|
| gitleaks skip | `gitleaks/gitleaks-action@v2`; `scripts/check-forbidden-paths.sh` |

**Evidence:** workflow edit + script (runs in CI).

## C11 — Reporting / assets

- This document.
- Screenshots (checkout card removal): `/opt/cursor/artifacts/stage26_screenshots/` (390px + 1280px).
- Finance View B updated in `docs/finance/STAGE25_VIEWS.md` (Stage 2.6 addendum).
- IP register + SQLite historical risk note updated.

## Unresolved / escalated

- **Real Omise + OpenAI** not exercised (THB 0 / mock-only by order).
- **Render cron service** for retention documented only.
- **Clinical crisis coverage** not claimed beyond deterministic mock matrix.

## Reproduce verification

```bash
cd /agent/repos/aihivehq
pip install -r requirements-dev.txt
# Postgres: coach:coach@localhost:5432/digital_coach
cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests -m "not e2e"
cd .. && PYTHONPATH=. python3 -m pytest -q -m "not e2e" --ignore=digital_coach/tests
bash scripts/check-forbidden-paths.sh
cd digital_coach && DATABASE_URL=sqlite+pysqlite:///tmp/dc.db PYTHONPATH=. python3 -m alembic upgrade head
```