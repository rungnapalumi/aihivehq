# Stage 2.7 — Developer Report (Agent B)

## Head SHA

`7ac8358f508191718a46204ebfae3b6688384249` (implementation freeze: `c140e82eaa7ae3e10a912a39de0693a7fc2855e1`)

## Corrective cycle (reviewer re-grade on 2231ed9)

### Approach

Replaced phrase-list crisis routing with `crisis_signals.py` (tokenisation, first-person / plan / means cues, bounded benign idioms, third-party scoping after explicit pass, conservative session resume). Payments and spend use strict typing and single-transaction reservations. Added regression tests in `digital_coach/tests/test_stage27_corrective.py`. Provider keys are rejected in root and `digital_coach` pytest bootstrap; CI runs gitleaks, forbidden-path guard, monorepo unit tests, `digital_coach/tests`, and `tests_qa_stage27`.

### Defect fixes and tests

| ID | Fix | Test |
|----|-----|------|
| C-1 | Plan/means explicit detection (pills + swallow, Thai ตั้งใจจบชีวิต) | `test_c1_explicit_plan_means_detected` |
| C-2 | Explicit before third-party scoping | `test_c2_third_person_does_not_mask_first_person_explicit` |
| H-1 | Benign idioms strip only matched segments; indirect still scores | `test_h1_benign_idiom_does_not_block_indirect_scoring` |
| H-2 | Word/sequence boundaries; career jump / headache / marathon benign | `test_h2_*` |
| H-3 | `risk_hold_active` + safety confirmation clears hold | `test_h3_session_resumes_after_safety_confirmation` |
| H-4 | `parse_paid_value` / `parse_livemode_value`; `get_settings()` in policy; strict grant | `test_h4_*` |
| H-5 | Sweep inside transaction + `flush` before cap check; cumulative filter includes expired | `test_h5_sweep_does_not_release_cap_lock` |
| H-6 | Claim credit + reservation before AI; usage log on success; restore on provider error; timeout/interrupt uncertain | `test_h6_concurrent_posts_one_credit_one_usage_log` |
| H-7 | Structured-first summary budget; `get_settings()` for cap | `test_h7_structured_fact_survives_budget` |
| H-8 | Field-level encryption for turns/facts (goal anchor readable for summary) | `test_h8_session_memory_encrypted_at_rest` |
| M-1 | Uvicorn access log token redaction | `RedactAuthTokenFilter` + lifespan hook |
| M-2 | `.env.*` variants and `*.key` in guard script | `test_m2_forbidden_env_variants_blocked` |
| M-3 | `development` + HTTPS `PUBLIC_BASE_URL` forbids mocks | `test_m3_development_https_refuses_mock` |
| M-4/M-5 | Uncertain reservation on timeout/interrupt; moderation intent → crisis route | coaching + `test_m5_moderation_intent_routes_crisis` |
| M-6 | Gitleaks narrowed; CI QA job; key unset guards; `sys.executable` in migration tests; `upgrade-legacy` runs `alembic check` | `test_provider_keys_must_be_unset_in_test_harness`, workflow + CLI |

### Test commands and results (this environment)

Unset keys for every run: `env -u OPENAI_API_KEY -u OMISE_SECRET_KEY -u OMISE_PUBLIC_KEY`.

| Suite | Command | Result |
|--------|---------|--------|
| Corrective + developer | `cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests/test_stage27_corrective.py tests -m "not e2e" --ignore=tests/test_concurrency.py -p no:cacheprovider` | **103 passed**, 1 deselected |
| Public QA (excl. 8× long H4 + H5 migrated subprocess) | `cd digital_coach && PYTHONPATH=. python3 -m pytest -q tests_qa_stage27 -k "not test_long_session_preserves_essential_facts and not test_developer_suite_passes_on_migrated_postgres" -p no:cacheprovider` | **244 passed**, 9 deselected |
| Public QA long H4 only | `... pytest tests_qa_stage27/test_h4_memory.py -k test_long_session ...` | **1 passed, 7 failed** (summary context ~881 chars; essential tokens missing) |
| Public QA H1 | `... pytest tests_qa_stage27/test_h1_safety.py ...` | **73 passed** |
| Monorepo | `python3 -m pytest -q -m "not e2e" --ignore=digital_coach/tests -p no:cacheprovider` | **311 passed**, 4 skipped, 32 deselected |
| H5 migrated PG (QA) | `pytest tests_qa_stage27/test_h5_migrations.py::test_developer_suite_passes_on_migrated_postgres` | **Failed**: subprocess `pytest tests` **timeout 900s** (full developer suite inside QA fixture) |

### Failed / skipped / deselected (honest)

- **QA long H4 (7):** `H4P-1`, `H4P-2`, `H4P-3`, `H4P-4`, `H4P-6`, `H4P-7`, `H4P-8` — generated summary input stays ~881 characters; scripted essential tokens not present (root cause under investigation; likely summary context assembly vs. encrypted memory).
- **QA H5 C-12 subprocess:** 900s timeout running full `digital_coach/tests` on migrated schema (includes slow/concurrency modules).
- **Developer `test_concurrency.py`:** fails with parallel `FOR UPDATE` on `coaching_sessions` (needs follow-up lock ordering).
- **Deselected:** e2e marker; QA cases intentionally skipped in partial runs above.

### Known limitations / deferred

- H4 long-session summary context for over-budget multi-turn sessions: **not fully fixed** (7/8 public long scenarios still fail).
- H5 acceptance subprocess: **timeout** until developer suite runtime is reduced or concurrency test isolated.
- `test_concurrency.py`: fails under threaded `FOR UPDATE` (not skipped).
- SQLite: authoritative support remains PostgreSQL; SQLite migrations through `0003` only (unchanged).
- Stated goal in `session_memory_json` remains readable for summary anchors; turn/fact bodies are encrypted (partial H-8).

### Disputed tests

None.

### CI

*(CI URL for frozen SHA to be filled after push.)*

## Prior baseline (pre–corrective cycle)

See git history before corrective commits on `cursor/mission-001-stage-2-a2f4` for the first DEV_REPORT (H5 pass, partial H6, etc.).