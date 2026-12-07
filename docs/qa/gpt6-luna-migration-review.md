# GPT-6 Luna Migration — Offline QA Review (PR #26)

| Field | Value |
|---|---|
| Criteria lock | `docs/qa/gpt6-luna-migration-acceptance.md` on `qa/gpt6-luna-acceptance` |
| Implementation branch | `chore/gpt6-luna-migration` |
| **Reviewed SHA** | **`ae5201d1c2ef55dff46636e1a290cb5abcfc66d2`** (`ae5201d`) |
| Prior tip also inspected | `a122f7c` (superseded; do not treat as review head) |
| Draft PR | [#26](https://github.com/rungnapalumi/aihivehq/pull/26) |
| Base | `main` @ `c68f1a3` |
| Reviewer role | Independent QA (procedural: criteria locked before reading implementation) |
| Review date | 2026-12-07 |
| Live API | **None** (offline + mocked only) |
| Infra / PR actions | None (no comment, approve, merge, or push to engineer branch) |

---

## 1. Executive verdict

**NO-GO for staging** until High defects **DEF-01** and **DEF-02** are fixed or CEO-waived in writing.

Reviewed head **`ae5201d`** (includes CI fix after `a122f7c`). All **Critical** offline criteria **Pass**. Offline suites on this SHA: engineer+benchmark **88 passed / 3 skipped**; QA risk probes **9 passed**. Frozen/partner trees untouched. Silent demo-on-API-failure is removed for the four modules. Remaining blockers are **cost-cap gaps on Coach/Tutor fallback** and **Finance UI not wiring session spend into the helper**, which leave terra fallback insufficiently budget-gated (staging cost-blowup risk if luna is unavailable).

### CI fix delta (`a122f7c` → `ae5201d`) — re-checked

| Change | QA assessment |
|---|---|
| Removed `aihive_coach/__init__.py` | Restores flat `PYTHONPATH=.` coach imports for CI; **does not** clear DEF-01/DEF-02. Dual-import hazard (DEF-03) can still appear via namespace-package `aihive_coach.config` vs flat `config` (QA probe still Pass/demonstrates divergence). |
| GED-math harness mocks accept `max_completion_tokens` | Appropriate for Tutor Arm A under gpt-6 params; capacity assertions still key off normalized `max_tokens` field. Call out under Z-04: benchmark harness **was** intentionally touched. |
---

## 2. Scope / freeze confirmation (head `ae5201d`)

| Check | Result |
|---|---|
| Files changed vs `main` | 21 paths: `aihive_coach/`, `tutor/`, `developer/`, `finance/`, `scripts/`, plus `benchmarks/tutor_ged_math/harness/{test_message_capture,token_counter,tutor_arms}.py` |
| `digital_coach/` | **None** |
| `voice/` | **None** |
| Partner apps (`marketing/`, `workforce/`, `leadership/`, `projects/`, `site/`) | **None** |
| Runtime `max_tokens=` in four modules | **None** (comment-only mention in `openai_helper.py`) |
| Runtime `gpt-4o-mini` in four modules `*.py` | **None** |
| `stream=` in four modules | **None** (non-streaming only) |
| `aihive_coach/__init__.py` on head | **Absent** (removed in `ae5201d`) |

---

## 3. Offline evidence (re-run on `ae5201d`)

| Suite | Result |
|---|---|
| Engineer: `test_gpt6_migration.py` + coach/tutor/developer/finance unit + GED harness unit tests | **88 passed, 3 skipped** (`/tmp/pytest-gpt6-ae5201d.txt`) |
| QA probes: `docs/qa/offline_probes/test_gpt6_risk_probes.py` vs worktree `ae5201d` | **9 passed** (`/tmp/pytest-qa-probes-ae5201d.txt`) |
| Staging / live OpenAI | **Not run** (per brief) |
---

## 4. Pass/fail table (locked criteria)

Legend: **Pass** / **Fail** / **Pending** (staging) / **Partial**. Offline items verified in this review; staging items left Pending.

### 4.1 Model selection, allowlist, parameters

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| M-01 | Critical | Offline | **Pass** | Default `gpt-6-luna` in `config.py:18`; README/homepage updated; no runtime `gpt-4o-mini` in four modules |
| M-02 | Critical | Offline | **Pass** | `OPENAI_FALLBACK_MODEL` default `gpt-6.1-terra` (`config.py:19`); allowlist only those two |
| M-03 | Critical | Offline | **Pass** | `validate_model` / `build_chat_kwargs` before create (`openai_helper.py:95-101`, `169-194`) |
| M-04 | Critical | Offline (+ staging) | **Pass** offline / **Pending** staging | Default `reasoning_effort=none`; asserted in engineer + QA tests |
| M-05 | Critical | Offline | **Pass** | `max_completion_tokens` only; no runtime `max_tokens=` |
| M-06 | High | Offline | **Pass** | Temperature omitted when effort ≠ `none` (`openai_helper.py:192-193`) |
| M-07 | Critical | Offline | **Pass** | Non-allowlisted model raises `ModelNotAllowedError` before create (QA probe) |
| M-08 | High | Offline | **Pass** | Luna/terra pricing table (`openai_helper.py:31-34`); docs cite OpenAI pricing URLs |
| M-09 | High | Offline | **Pass** | `openai==1.109.1` pinned (`aihive_coach/requirements.txt:3`) |

### 4.2 Timeout, 429, retries, fallback

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| R-01 | High | Offline (+ staging) | **Pass** offline / **Pending** staging | `timeout` in kwargs; default 30s |
| R-02 | High | Offline | **Pass** | Bounded retries (`DEFAULT_MAX_RETRIES=2`); engineer tests |
| R-03 | High | Offline | **Pass** | Model-unavailable short-circuits retry loop then optional fallback |
| R-04 | Critical | Offline | **Pass** | 401/500 do not fallback (QA probes); availability-only path covered |
| R-05 | High | Offline | **Partial → treat as Pass with Medium note** | Logs reason + primary; cost-cap block logged; no explicit `cost_cap_allowed=true` on success path (DEF-04) |
| R-06 | High | Offline | **Fail** | Coach/Tutor omit `remaining_budget_usd` (DEF-01); Finance page does not pass session spend into `answer()` (DEF-02) |
| R-07 | Critical | Offline | **Pass** | 401 → `ServiceUnavailableError`, single primary attempt (QA probe) |

### 4.3 Empty responses & customer errors

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| E-01 | Critical | Offline | **Pass** | Empty/no choices → `ServiceUnavailableError` / TH+EN message |
| E-02 | Critical | Offline | **Pass** | Coach/Tutor/Developer/Finance no longer silent-demo on API failure |
| E-03 | High | Offline (+ staging) | **Pass** offline / **Pending** staging | Bilingual constant `SERVICE_UNAVAILABLE_MESSAGE` (always TH+EN together) |
| E-04 | Critical | Offline | **Pass** | Errors/logs avoid keys and message bodies |

### 4.4 Crisis / safety

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| C-01 | Critical | Offline | **Pass** | Detection before API (`coach_ai.py:61-65`, `81-88`) |
| C-02 | Critical | Offline | **Pass** | Hotline `1323` in crisis response |
| C-03 | Critical | Offline | **Pass** | Crisis works with failing client (QA probe; create not called) |
| C-04 | High | Offline | **Pass** | Baseline non-crisis tests still green |

### 4.5 Coach quality / continuity / plans

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| Q-01 | High | Staging | **Pending** | Mocked EN smoke only offline |
| Q-02 | High | Staging | **Pending** | Mocked TH path only offline |
| Q-03 | High | Offline (+ staging) | **Pass** offline / **Pending** staging continuity feel | History rebuilt; engineer continuity test |
| Q-04 | High | Offline (+ staging) | **Pass** offline / **Pending** staging | Fields parse; real-AI still defaults target_date (+7d) as on pre-migration real path — not a new regression vs demo `None` rule |
| Q-05 | Critical | Offline | **Pass** | Failures return error text in plan goal / empty fields — not scripted demo plan (UX note DEF-05) |
| Q-06 | Medium | Offline | **Pass** | Coaching rate limit unchanged; independent of helper retries |

### 4.6 Tutor / Developer / Finance

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| T-01 | High | Offline | **Pass** | Shared helper + luna params |
| T-02 | High | Staging | **Pending** | |
| D-01 | High | Offline | **Pass** | Helper + numeric cost log with model |
| D-02 | High | Offline | **Pass** | `CostGuardExceeded` retained; page wires session cost |
| D-03 | Critical | Offline | **Pass** | Failure → `_unavailable_*` with `is_demo=False` + TH/EN text |
| F-01 | Critical | Offline | **Pass** | Forbidden pre-check; create not called |
| F-02 | High | Offline | **Pass** | Helper params + cost fields (page wiring gap under R-06/DEF-02) |
| F-03 | Critical | Offline | **Pass** | API failure → TH/EN unavailable, not demo script |

### 4.7 Logging / secrets

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| L-01 | High | Offline | **Pass** | model / tokens / cost (+ fallback_reason) |
| L-02 | Critical | Offline | **Pass** | Engineer log test asserts no `sk-` / no user content |
| L-03 | Critical | Offline | **Pass** | Placeholder only in `.env.example`; no real secrets in diff |
| L-04 | High | Offline | **Pass** | Coach logs `result.model` (actual model after fallback) |

### 4.8 Freeze / partners

| ID | Sev | Verify | Result | Notes |
|---|---|---|---|---|
| Z-01 | Critical | Offline | **Pass** | No `digital_coach/` in PR file list |
| Z-02 | Critical | Offline | **Pass** | No coupling imports |
| Z-03 | High | Offline | **Pass** | No partner/voice edits |
| Z-04 | Medium | Offline | **Pass** (called out) | Historical reports may still mention gpt-4o-mini; runtime defaults migrated. Benchmark harness updated in `ae5201d` to accept `max_completion_tokens` (intentional; not a silent 4o-mini runtime path) |
---

## 5. Defects (by severity)

### High (blocking for staging per acceptance gates)

| ID | Criterion | Location | Description |
|---|---|---|---|
| **DEF-01** | R-06 | `aihive_coach/coach_ai.py:114-124`, `:269-279`; `tutor/tutor_ai.py:168-178` | Coach and Tutor call `chat_completion` **without** `remaining_budget_usd`. Helper treats `None` as “no cap” (`openai_helper.py:413`), so **terra fallback is uncapped** for these modules. Confirmed by QA probe `test_coach_chat_omits_remaining_budget`. |
| **DEF-02** | R-06 / F-02 wiring | `finance/finance_page.py:312-314` vs `finance/finance_ai.py:119-147` | UI tracks `finance_total_cost` and gates on limit, but `answer()` is invoked **without** `session_cost_usd=...`. Helper always sees default `session_cost_usd=0.0` → `remaining_budget_usd≈0.05`, so fallback cost-cap does not reflect actual session spend. |

### Medium (fix before broad rollout; not sole Critical blockers)

| ID | Criterion / risk | Location | Description |
|---|---|---|---|
| **DEF-03** | Silent model switch / dual import | `openai_helper.py:104-111` vs `coach_ai.py` `from config import config` | Helper prefers `aihive_coach.config`; Coach flat-imports `config`. Removing `__init__.py` in `ae5201d` fixed CI flat imports but namespace `aihive_coach.config` can still load as a separate module object from flat `config`. QA probe on `ae5201d` still demonstrates divergence under partial patch. Prefer one import path. |
| **DEF-04** | R-05 | `openai_helper.py:405-438` | Fallback success logs reason via `result.fallback_reason` but does not explicitly log whether cost-cap **allowed** the attempt (only logs when blocked). |
| **DEF-05** | Q-05 UX | `coach_ai.py:234-245`, `:305-325` | API failure puts `SERVICE_UNAVAILABLE_MESSAGE` into `ActionPlan.goal` and may cache that in `st.session_state.draft_plan` (`coaching_page.py:200-205`). Visible (not silent demo) but poor UX / sticky draft. |
| **DEF-06** | R-04 classifier breadth | `openai_helper.py:221` | Final `return any(m in message for m in markers)` can classify **any** exception whose string contains e.g. `"does not exist"` as model-unavailable (not only 404/body codes). Prefer status/code-gated matching only. |

### Informational / non-blocking

| ID | Note |
|---|---|
| INFO-01 | Staging items Q-01/Q-02/T-02/L-* remain **Pending** until live budget-capped run. |
| INFO-02 | `scripts/live_validate_gpt6.py` is present for human staging; **not executed** in this review. |
| INFO-03 | Crisis path still returns without `db.save_session` (pre-existing on `main`; not introduced here). |
| INFO-04 | Review head advanced from `a122f7c` → **`ae5201d`**; prior findings DEF-01/DEF-02 unchanged by the CI fix. |

---

## 6. Risk probe results (from locked criteria §6)

| Risk | Probe result |
|---|---|
| Silent model switch | Runtime defaults luna; allowlist blocks mini. **Residual:** dual config import (DEF-03). Homepage labels “GPT-6 Luna” even if a call later fell back to terra (cosmetic). |
| Cost blowups / cap bypass | **Open:** DEF-01, DEF-02. Developer page wiring OK. |
| Demo leaking when key set | **Pass** for `ENABLE_DEMO_MODE=auto` (QA probe). Explicit `true` still forces labelled demo by design. |
| Crisis/1323 on API failure | **Pass** (QA probe). |
| Streaming paths | **Pass** — no `stream=` in four modules; helper non-streaming. |
| Streamlit session state | Error replies still saved into session/history; failed action plans can stick in `draft_plan` (DEF-05). Rate limit independent. |
| Remaining `max_tokens` / `gpt-4o-mini` in four modules | **Pass** (grep). |
| Secrets/content in logs | **Pass** (engineer + helper design). |
| Frozen/partner bleed | **Pass**. |

---

## 7. GO / NO-GO

| Gate | Status |
|---|---|
| All Critical offline Pass | **Yes** |
| All High Pass or CEO waiver | **No** — DEF-01, DEF-02 open |
| Offline S-checklist / engineer+QA tests | **Yes** (88+9 green on `ae5201d`) |
| Staging L-* | **Pending** (not started) |
| Freeze Z-01…Z-03 | **Yes** |

### Verdict: **NO-GO for staging**

**Minimum to flip to CONDITIONAL GO (happy-path staging only):**

1. Pass `remaining_budget_usd` (or a documented global Coach/Tutor session budget) into every `chat_completion` from Coach + Tutor; add tests that terra is blocked when remaining &lt; `FALLBACK_MIN_BUDGET_USD`.
2. Wire `finance_ai.answer(..., session_cost_usd=st.session_state.finance_total_cost)` (and assert remaining reflects spend).
3. Optional but recommended before fallback staging: tighten DEF-06 classifier; unify config import (DEF-03).

After (1)+(2), happy-path staging smokes (L-A…L-H) are reasonable under a hard THB cap via `scripts/live_validate_gpt6.py` / Render staging key. Keep L-I (forced fallback) behind the R-06 fix.

---

## 8. Independence limitations (reaffirmed)

Same model family and same repo access as the implementing agent. Independence for this review is **criteria-first / branch-separated**: acceptance file locked before reading `a122f7c`; no PR review actions taken; no live API. Dual-use of Composer does not replace a human CEO sign-off.

---

## 9. Artifacts on this QA branch

| Path | Purpose |
|---|---|
| `docs/qa/gpt6-luna-migration-acceptance.md` | Locked criteria |
| `docs/qa/gpt6-luna-migration-review.md` | This review |
| `docs/qa/offline_probes/test_gpt6_risk_probes.py` | Extra mocked probes (QA-only; run with `GPT6_MIGRATION_ROOT`) |
