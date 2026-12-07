# Mission 001 — Stage 2.5 Report

**Branch:** `cursor/mission-001-stage-2-a2f4` · **PR #25 (DRAFT)** · **Date:** 2026-12-06  
**Stage 2.5 spend:** THB 0 (no paid infra, no billable APIs)

## Blocker vs fix matrix

| # | Blocker | Fix | Evidence type |
|---|---------|-----|----------------|
| 1 | No email sender | `FileEmailSender` outbox + SMTP/Resend adapters (`app/services/email_sender.py`) | MOCK / unit |
| 2 | No PromptPay QR / card token | `promptpay_qr_uri` on orders; checkout card token field; `payment_promptpay.html` | MOCK screenshots |
| 3 | Start coaching 405 | `GET /sessions/start/{id}` added | MOCK test `test_start_coaching_get_not_405` |
| 4 | Mock default + bulk auto-settle | Production fail-closed (`startup_checks.py`); per-order `verify_and_finalize`; dev-only `simulate_mock_payment` | MOCK tests |
| 5 | Sign-in auto-consent | Removed; `/disclosures` + explicit `/consent` checkboxes | MOCK flow |
| 6 | Silent AI errors | Redirect `?error=ai` + `.error` UI in `coach.html` | MOCK screenshots `coach_ai_error_*` |
| 7 | History missing user msgs | `build_conversation_history()` with separate user/assistant turns | MOCK `test_history_includes_user_and_assistant_roles` |

## 18 acceptance criteria map

| AC | Criterion | Status | Evidence |
|----|-----------|--------|----------|
| 1 | Stage 2 blockers addressed | Pass | Blocker matrix above |
| 2 | Auth/session/config hardened | Pass (MOCK) | `test_magic_link.py`, `test_production_config.py`, session cookie `max_age`/`HttpOnly` |
| 3 | Payment ownership/amount/currency | Pass (MOCK) | `verify_and_finalize(..., user_id)`, `test_webhook_amount_mismatch_fails` |
| 4 | PromptPay QR + workflow | Pass (MOCK) | `test_promptpay_stores_qr_and_simulates_single_order`, screenshots `checkout_promptpay_*` |
| 5 | Exactly one entitlement | Pass (MOCK) | `test_successful_payment_grants_one_entitlement`, unique DB constraints |
| 6 | Concurrency cannot bypass | Pass (MOCK) | `test_concurrent_messages_respect_allowance` |
| 7 | History both roles | Pass (MOCK) | `test_history.py` |
| 8 | Summary full session | Partial (MOCK) | Summary uses transcript lines; live quality needs OpenAI |
| 9 | Failed AI no allowance | Pass (MOCK) | `test_failed_ai_does_not_deduct` |
| 10 | Privacy ack/export/delete/retention | Pass (MOCK) | Consent flow; `account.py`; retention job endpoint |
| 11 | Payment records separated | Pass (MOCK) | `test_payment_records_survive_coaching_deletion` |
| 12 | Persistence/migrations | Pass (MOCK) | Postgres tests; Alembic scaffold; `test_persistence.py` |
| 13 | TH/EN crisis cases | Pass (MOCK) | `test_crisis*.py` layered + benign phrase guard |
| 14 | Styled mobile+desktop screenshots | Pass (MOCK) | `/opt/cursor/artifacts/stage25_screenshots/` (24 PNG) |
| 15 | Existing products functional | Pass | Monorepo `311 passed` (excluding digital_coach e2e) |
| 16 | No partner systems modified | Pass | AIHiveHQ repo only |
| 17 | No unauthorized spend/deploy | Pass | No Render deploy, no live keys |
| 18 | Accurate reporting | Pass | This document; mock vs sandbox labeled |

## Test commands & counts

```bash
cd digital_coach && PYTHONPATH=. pytest -q tests          # 34 passed (incl. 1 e2e screenshots)
PYTHONPATH=. pytest -q -m "not e2e" --ignore=digital_coach/tests  # 311 passed
```

**Labels:** MOCK (default), SANDBOX (requires Omise test keys — not run in 2.5), REAL INTEGRATION (none), PRODUCTION (none).

## SQLite historical DB (CEO: synthetic)

Privacy-preserving re-scan of latest `aihive_coach.db` blob: 9 sessions; 0 rows with email-like/phone-like patterns in message JSON; 0 credential-hint rows. **No record content reproduced.** CEO classification stands; no contradictory evidence found.

## Security safeguards added

- `.gitleaks.toml`, `.gitignore` for `*.db`, `.env`, `digital_coach/.local/`
- CSRF tokens on state-changing forms (`csrf_protect` configurable)
- Magic-link atomic `UPDATE ... RETURNING`
- GA4 only when `analytics_consent_at` set

## Known limitations / Stage 3 dependencies

- Omise **sandbox** charge + webhook verification with real API (SANDBOX)
- OpenAI bilingual coaching quality evaluation (REAL INTEGRATION)
- Resend/SMTP production email
- Render preview + Singapore Postgres provisioning (CEO approval)
- Optional app-level encryption requires `MESSAGE_ENCRYPTION_KEY` in prod

## CEO decisions still open

- Approve git history cleanup plan for historical `.db` (not executed in 2.5)
- Provide Omise sandbox + OpenAI keys for Stage 3 SANDBOX QA
- Legal review of DRAFT policies
- Lumi visual identity

## Stage 3 QA plan (proposed)

1. Omise sandbox PromptPay end-to-end with webhook replay  
2. OpenAI coaching rubric scoring (≥80/100 threshold) on 10 TH + 10 EN scenarios/mode  
3. Concurrent entitlement + spend reservation load test  
4. Render preview smoke on isolated service (no custom domain)