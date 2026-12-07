# GPT-6 Luna Migration — Offline QA Review (PR #26)

| Field | Value |
|---|---|
| Criteria lock | `docs/qa/gpt6-luna-migration-acceptance.md` on `qa/gpt6-luna-acceptance` |
| Implementation branch | `chore/gpt6-luna-migration` |
| **Reviewed SHA** | **`900c50b0e0406e465874bf850f5982f13008b6c1`** (`900c50b`) |
| Prior tips inspected | `a122f7c`, `ae5201d` (superseded) |
| Draft PR | [#26](https://github.com/rungnapalumi/aihivehq/pull/26) |
| Base | `main` @ `c68f1a3` |
| Reviewer role | Independent QA (procedural: criteria locked before reading implementation) |
| Review date | 2026-12-07 |
| Live API | **None** (offline + mocked only) |
| Infra / PR actions | None (no comment, approve, merge, or push to engineer branch) |

---

## 1. Executive verdict

**NO-GO for staging.**

Head **`900c50b`** clears prior High blockers **DEF-01…DEF-06** for allowlist/fallback wiring, Finance session spend, config reuse, fallback logging, action-plan `None`, and 404-gated model-unavailable detection. Critical migration criteria still **Pass** offline.

**New blocking finding (DEF-07):** Coach and Tutor now enforce a **new `$0.05` USD per-session spend ceiling that refuses PRIMARY `gpt-6-luna` calls** once estimated spend reaches the cap (`_over_session_cap`). On `main` @ `c68f1a3`, Coach/Tutor had **no dollar session cap** (only a **10 messages / 60s** rate limit plus per-call `MAX_TOKENS`). CEO policy: existing runtime limits must not change without separate approval. This changes primary-path behaviour and can cut short a long Thai coaching session under repo token limits.

Frozen/partner trees remain clean. Offline: **95 passed / 3 skipped** (engineer+benchmark); QA probes **12 passed**.

---

## 2. CEO extra probe — session cost limits

### (a) What per-session cost limit did Coach / Tutor have on `main` (`c68f1a3`)?

| Module | Dollar / spend cap on main? | Other runtime limits on main |
|---|---|---|
| **Coach** | **None** — no `SESSION_COST_LIMIT_USD`, no `_over_session_cap`, no `remaining_budget` | UI rate limit **10 messages / 60 seconds** (`coaching_page.check_rate_limit`); per-call `MAX_TOKENS=2000`; API usage **logged** only |
| **Tutor** | **None** | Per-call `max_tokens` caps (500/200/500/300/300) on main; no dollar session guard |
| Developer / Finance (context) | Already had **$0.05** session guards on main | Unchanged intent for those modules |

### (b) Does the new `$0.05` cap block PRIMARY luna, or only terra fallback?

**Both layers exist; primary is affected.**

| Layer | Behaviour @ `900c50b` |
|---|---|
| `chat_completion(..., remaining_budget_usd=…)` | Gates **terra fallback only** (plus refuses fallback if remaining is `None`). Low remaining still **attempts primary**. Confirmed by QA probe `test_helper_remaining_budget_gates_fallback_only_not_primary`. |
| `CoachAI._over_session_cap` / `TutorAI._over_session_cap` | If `spent >= SESSION_COST_LIMIT_USD` (**default 0.05**), **returns/raises before any API call** — blocks **PRIMARY** luna. Confirmed by QA probes `test_coach_over_session_cap_blocks_primary_luna`, `test_tutor_over_session_cap_blocks_primary`. |

Comments in code say spend tracking is “for terra fallback gating,” but the `_over_session_cap` pre-check is a **hard primary stop**. That is a **new runtime limit** vs main.

### Worst-case luna cost estimate (repo limits + pricing table)

Using `MODEL_PRICING_USD_PER_1M` for `gpt-6-luna` (**$0.10 / 1M input**, **$0.50 / 1M output**), Coach `max_completion_tokens=MAX_TOKENS=2000`, system+category ≈ **1226** tokens, **20 user turns** with full growing transcript:

| Scenario | Approx. session USD | Hits `$0.05` primary block? |
|---|---|---|
| Moderate replies (≈80 user / 250 asst toks) | ~**$0.011** | No |
| Longish Thai + medium replies (200 / 500) | ~**$0.021** | No |
| Long Thai + long replies (400 / 1000) | ~**$0.040** | No (near miss) |
| **Worst: long TH + full 2000 completion** (300 / 2000) | ~**$0.067** | **Yes — primary blocked around turn 18** |
| Worst+ (500 / 2000) | ~**$0.071** | **Yes — ~turn 18** |

So: normal short sessions often stay under $0.05; a **long Thai session with large completions under the configured 2000-token ceiling can exhaust the new cap and cut off further PRIMARY coaching**, which main would have allowed (subject only to the 10/min rate limit).

**Flag:** **DEF-07 (High / CEO-policy)** — unauthorized change to Coach/Tutor primary-path runtime limits.

---

## 3. Delta since `ae5201d` (DEF-01…06 claims)

| Claim | Assessment @ `900c50b` |
|---|---|
| DEF-01 Coach/Tutor pass `remaining_budget_usd` | **Fixed** for fallback gate; **but** also added primary `_over_session_cap` (DEF-07) |
| DEF-02 Finance `session_cost_usd` wiring | **Fixed** (`finance_page.py` passes `finance_total_cost`) |
| DEF-03 config dual-import | **Fixed** (`_load_config` prefers `sys.modules` already-imported `config`) |
| DEF-04 `cost_cap_allowed` log | **Fixed** |
| DEF-05 action plan `None` on failure | **Fixed** (UI shows error; no error text draft) |
| DEF-06 404/code-gated unavailable | **Fixed** (no bare message-substring fallback) |

Freeze: still **no** `digital_coach/`, `voice/`, or partner app files in the PR vs `main`.

---

## 4. Offline evidence (re-run on `900c50b`)

| Suite | Result |
|---|---|
| Engineer + GED harness units | **95 passed, 3 skipped** (`/tmp/pytest-gpt6-900c50b.txt`) |
| QA probes | **12 passed** (`/tmp/pytest-qa-probes-900c50b.txt`) |
| Staging / live OpenAI | **Not run** |

---

## 5. Pass/fail table (locked criteria) — head `900c50b`

### 5.1 Model / params

| ID | Sev | Result | Notes |
|---|---|---|---|
| M-01…M-05, M-07 | Critical | **Pass** | Unchanged from prior Pass |
| M-06, M-08, M-09 | High | **Pass** | |

### 5.2 Timeout / retries / fallback

| ID | Sev | Result | Notes |
|---|---|---|---|
| R-01…R-03, R-05 | High | **Pass** offline (R-01 staging Pending) | |
| R-04, R-07 | Critical | **Pass** | 404/code-gated; 401 no fallback |
| R-06 | High | **Pass** for terra gate | Remaining budget required; Finance wired. **Primary hard-cap is out of R-06 intent → DEF-07** |

### 5.3 Errors / crisis / modules / logging / freeze

| ID | Sev | Result | Notes |
|---|---|---|---|
| E-01…E-04, C-01…C-04 | Crit/High | **Pass** offline | Staging quality still Pending |
| Q-01, Q-02, T-02 | High | **Pending** staging | |
| Q-03…Q-06, T-01, D-01…D-03, F-01…F-03 | — | **Pass** offline | F-02 wiring fixed |
| L-01…L-04, Z-01…Z-04 | — | **Pass** | Benchmarks still called out under Z-04 |

### 5.4 CEO policy (extra criterion for this pass)

| ID | Sev | Result | Notes |
|---|---|---|---|
| **CEO-LIM** | High | **Fail** | New Coach/Tutor `$0.05` primary stop vs main’s no dollar cap (DEF-07) |

---

## 6. Defects @ `900c50b`

### Open (blocking)

| ID | Sev | Location | Description |
|---|---|---|---|
| **DEF-07** | **High (CEO policy / primary-path)** | `aihive_coach/config.py` `SESSION_COST_LIMIT_USD=0.05`; `coach_ai.py` `_over_session_cap` before `_get_ai_response` / action plan; `tutor/tutor_ai.py` `_over_session_cap` in `_chat` | Introduces a **new** Coach/Tutor per-session **$0.05** ceiling that **blocks PRIMARY gpt-6-luna** once spend ≥ cap. Main had **no** such dollar limit. Can cut short long Thai sessions under `MAX_TOKENS=2000` (est. ~$0.067 worst-case over 20 turns → block ~turn 18). Fallback-only gating via `remaining_budget_usd` would satisfy R-06 without changing primary limits. |

### Cleared vs prior review

| ID | Status |
|---|---|
| DEF-01…DEF-06 | **Cleared** at `900c50b` (with DEF-01’s fallback intent met; over-scoped primary stop tracked as DEF-07) |

### Residual Medium / info

| ID | Note |
|---|---|
| INFO-01 | Staging L-A…L-H still Pending |
| INFO-02 | In-memory `_session_spend_usd` resets if process/singleton restarts; not durable — OK for fallback gate, risky if treated as billing control |
| INFO-03 | Rate limit 10/min on Coach UI unchanged (good) |

---

## 7. Risk probes (updated)

| Risk | Result @ `900c50b` |
|---|---|
| Silent model switch | Pass (allowlist + config reuse) |
| Cost cap / blowups | Terra fallback gated **Pass**; **primary hard-cap = DEF-07 Fail** |
| Demo with key set | Pass (`auto`) |
| Crisis/1323 | Pass |
| Streaming | Pass (none) |
| Session state / action plan | Pass (`None` + UI error) |
| `max_tokens` / `gpt-4o-mini` in four modules | Pass |
| Secrets in logs | Pass |
| Freeze/partners | Pass |

---

## 8. GO / NO-GO

| Gate | Status |
|---|---|
| Critical offline Pass | **Yes** |
| High Pass or CEO waiver | **No** — **DEF-07** open |
| Offline tests green | **Yes** (95+12) |
| Staging | **Pending** |
| Freeze | **Yes** |

### Verdict: **NO-GO for staging**

**Minimum to flip to GO (happy-path staging):**

1. Remove Coach/Tutor **`_over_session_cap` primary refusals** (or set Coach/Tutor session dollar limit to unlimited / unset) so primary luna matches main’s lack of dollar session cap; **keep** `remaining_budget_usd` solely for terra fallback (R-06), **or**
2. Obtain **written CEO approval** that Coach/Tutor may adopt the Developer/Finance **$0.05** primary session ceiling, and document the mid-session cutoff behaviour for long Thai chats.

Until then, do not proceed to budget-capped staging sign-off against the locked criteria + CEO limit policy.

---

## 9. Independence limitations (reaffirmed)

Same model family / repo access as implementer. Criteria locked before first implementation read; this pass re-reviews **`900c50b` only** for the claimed DEF fixes and the CEO limit probe. No live API; no engineer-branch pushes; no PR actions.
