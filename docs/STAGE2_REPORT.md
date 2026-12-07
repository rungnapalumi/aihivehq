# Mission 001 — Stage 2 Report (DRAFT)

## Completed work

- **Stage 2.0:** Privacy-preserving investigation of committed `aihive_coach/aihive_coach.db` blobs in git history; secret pattern scan of current tree and history paths.
- **Stage 2.1:** New `digital_coach/` FastAPI app with PostgreSQL (SQLAlchemy), four coaching modes as configuration, magic-link auth (console email sender), entitlements, server-side message counting with idempotency + row locking, crisis routing (TH/EN), summary without message deduction, spend caps, account export/delete, retention job stub.
- **Stage 2.2:** Omise sandbox architecture (`omise_mock` default), PromptPay/card charge flow, server-side charge verification, webhook deduplication, reconciliation endpoint, refund-ready payment status enum, Stripe PromptPay stub, test vs live transaction flag.
- **Analytics:** Consent-gated GA4 hook (disabled), private analytics events table, CEO admin dashboard at `/admin/ceo`.
- **Legal drafts:** Thai + English DRAFT privacy, terms, refund under `docs/legal/`.
- **Tests:** 19 pytest cases in `digital_coach/tests/` (18 unit/integration + 1 Playwright screenshot harness).

## SQLite history investigation (no record content reproduced)

| Finding | Detail |
|--------|--------|
| Committed path | `aihive_coach/aihive_coach.db` (multiple blobs, ~36–45 KB) |
| Removal | Untracked in PR merges Nov 2025; remains in public git history |
| Schema | `sessions`, `action_plans`, `api_usage_logs` |
| Row counts (latest blob) | 9–13 `sessions`; 0 `action_plans`; 0 `api_usage_logs` |
| PII heuristics | No email-like fields in sampled columns; `user_id` length 16 (opaque ids, not UUID format) |
| Categories | All sampled rows: `Personal Growth` |
| Message JSON | Present in `sessions.messages_json`; short sessions (avg ~2 messages) consistent with dev/demo use — **treat as potentially sensitive coaching content until CEO confirms** |

### Recommended containment (not executed in Stage 2)

1. **Assume breach discipline:** Rotate any credentials ever used on dev machines that produced the DB; confirm no production secrets were embedded in message JSON.
2. **Stop recurrence:** `*.db` already in `.gitignore`; add CI check (`git grep` / `gitleaks`) for `.db` and secret patterns on PRs.
3. **History cleanup plan (CEO + legal approval):** `git filter-repo --path aihive_coach/aihive_coach.db --invert-paths` on a mirror, force-push to new history, invalidate forks, GitHub support cache purge request.
4. **Public disclosure:** If CEO determines real user content existed, consider user notification per PDPA/GDPR counsel.

### Secrets scan

- No high-confidence API key patterns in the current tree.
- No `secrets.toml` paths in history listing.
- Omise/OpenAI placeholders only via `.env.example`.

## Security & privacy assessment

| Area | Status |
|------|--------|
| Auth | Signed session cookie after hashed magic-link token |
| Authorization | Coaching sessions scoped by `user_id` (tested) |
| Payments | Charge status verified via provider retrieve API (mock/live) |
| AI failures | No credit deduction; no fake scripted coach fallback on errors |
| Logging | No conversation content in analytics properties filter |
| Remaining risks | Draft legal docs; magic links logged to console in dev; cumulative spend cap needs live monitoring; Omise live keys not configured in Stage 2 |

## Tests (evidence)

```text
digital_coach: 19 passed (includes Playwright 16 screenshots)
Monorepo unit job: excludes digital_coach (separate Postgres job in CI)
```

Screenshot artifacts (mobile + desktop × 8 screens):

- `/opt/cursor/artifacts/digital_coach_screenshots/` — `landing`, `modes`, `sign_in`, `checkout`, `payment_confirmation`, `coach`, `summary`, `account` × `{mobile,desktop}.png`

## AI quality notes

All automated tests use **MockAIProvider**. Real Thai/English coaching quality, crisis nuance, and summary usefulness require CEO-provided **OpenAI API key** and staged human QA — not evaluated in Stage 2.

Estimated mock cost per full session: ~USD 0.02–0.08 depending on message count (well under configured caps). Cumulative experiment cap default USD 10.00 with purchase gating when insufficient headroom.

## Outstanding / blockers

- Omise **sandbox public/secret keys** from CEO for live API integration testing.
- **OpenAI key** for bilingual quality validation.
- Professional **legal review** of draft policies before consent in production.
- **Lumi visual design** replacement for wireframe CSS variables theme.
- Render Postgres (Singapore) provisioning deferred per mission constraints.

## Recommended Stage 3 QA plan

1. Configure Omise sandbox + OpenAI keys in private env (not committed).
2. End-to-end PromptPay manual test + webhook replay from Omise dashboard.
3. Bilingual coaching quality rubric (10 scenarios per mode).
4. Load test concurrent message posts (20+ parallel) on staging Postgres.
5. PDPA/legal sign-off and history rewrite decision for SQLite blob.
6. CEO acceptance of design system integration and pricing copy.

## CEO decisions required

- Approve git history rewrite for `aihive_coach.db` or accept residual risk.
- Provide Omise sandbox + OpenAI credentials for Stage 3.
- Approve DRAFT legal documents and refund rules.
- Confirm whether historical DB content was synthetic demo-only.
- Approve Render Postgres region/plan when moving beyond isolated branch.