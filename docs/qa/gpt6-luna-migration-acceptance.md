# GPT-6 Luna Migration — Acceptance Criteria & Regression Checklist

**Status:** Pre-implementation criteria (written against `main` only)  
**Baseline commit reviewed:** `c68f1a3` (`main` at criteria authoring)  
**Target implementation branch (do not use for writing criteria):** `chore/gpt6-luna-migration`  
**Author role:** Independent QA / regression reviewer  
**API / infra:** No live OpenAI calls and no infrastructure changes were made while authoring this document.

---

## 1. Independence & limitations disclosure

This checklist was authored **without reading** `chore/gpt6-luna-migration`, its PR, or any implementation diff. Criteria are derived from:

- Current `main` behaviour in `aihive_coach/`, `tutor/`, `developer/`, and `finance/`
- The CEO-approved migration goals stated in the review brief (primary `gpt-6-luna` with `reasoning_effort=none`, fallback `gpt-6.1-terra`, parameter/logging/safety rules)

**Limitations on independence (disclose to stakeholders):**

| Limitation | Impact |
|---|---|
| Same model family as the implementing agent (Composer / Cursor cloud agents) | Shared training priors; not a separate human or org. Treat as *procedural* independence (blind to implementation branch), not epistemic independence. |
| Same repository access | Can later read the implementation; independence for *criteria authoring* is branch-blindness only. |
| No live model access during criteria writing | Parameter/error semantics for gpt-6-luna / gpt-6.1-terra are taken from the migration brief, not re-validated against OpenAI docs in this pass. Staging verification must re-check against current OpenAI API docs before sign-off. |
| `digital_coach/` is not on `main` | Frozen-boundary checks use PR #25 / branch `cursor/mission-001-stage-2-a2f4` as the reference surface; absence on `main` must remain true after migration. |

---

## 2. In-scope vs out-of-scope

### In scope (must migrate / must regress)

| Surface | Main baseline entry points |
|---|---|
| Shared config | `aihive_coach/config.py` (`OPENAI_*`, `MAX_TOKENS`, `TEMPERATURE`, demo-mode gate) |
| Coach | `aihive_coach/coach_ai.py`, `coaching_page.py`, `prompts.py`, action-plan generation |
| Tutor | `tutor/tutor_ai.py` (start / answer / continue / summary) |
| Developer | `developer/developer_ai.py` (review / debug / architecture + cost guard) |
| Finance | `finance/finance_ai.py` (guardrails + Q&A) |
| Shared deps used by those modules | e.g. `aihive_coach/requirements.txt` OpenAI SDK pin if that is how coach/tutor/dev/finance resolve the client |

### Explicitly out of scope / frozen (must not change)

| Surface | Why |
|---|---|
| PR #25 / `digital_coach/` / branch `cursor/mission-001-stage-2-a2f4` | CEO-frozen Stage 2 Digital Coach; not present on `main`; migration must not add, edit, or couple to it |
| Partner / adjacent Streamlit apps | `marketing/`, `voice/`, `workforce/`, `leadership/`, `projects/`, `site/` unless a file is a pure shared pin required by in-scope modules — prefer isolating coach-stack deps over changing partner apps |
| Secrets | No API keys, tokens, or `.env` contents in code, commits, logs, or docs |
| Infrastructure | No Render/service/DNS/secret-store changes as part of this QA criteria branch |

### Intentional demo mode vs forbidden silent failure (baseline distinction)

On `main` today:

- **Demo mode (allowed when no key / explicit demo):** scripted responses via `config.is_demo_mode()` — UI must still label demo honestly.
- **API failure while in real-AI mode (forbidden after migration):** Coach and Developer currently catch exceptions and **silently** call demo generators (`coach_ai._get_ai_response` → `_get_demo_response`; Developer `_ai_*` → `_demo_*`). Migration **must eliminate silent demo on API failure**. Explicit, localised customer errors are required instead.

---

## 3. Severity & verification legend

| Severity | Meaning |
|---|---|
| **Critical** | Ship blocker. Safety, secrets, silent-failure, wrong model family, or frozen-tree violation. |
| **High** | Functional regression or incorrect API contract likely to break production coaching / cost / fallback behaviour. |
| **Medium** | Quality, observability, or maintainability gap; fix before broad rollout if cheap, else track with owner. |

| Verification | Meaning |
|---|---|
| **Offline** | Static review, unit/integration tests with mocks, grep/diff gates, local Streamlit without live billing. No billable OpenAI calls required. |
| **Staging (live, budget-capped)** | Real API against a staging/key with an explicit spend cap. Prefer the smallest prompt set that proves the criterion. Record model id, tokens, and estimated USD per call. |

---

## 4. Acceptance criteria

### 4.1 Model selection, allowlist, and parameters

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| M-01 | Default / primary chat model for in-scope modules is **`gpt-6-luna`**. No remaining default of `gpt-4o-mini` in in-scope runtime paths (config defaults, call sites, README runtime instructions for these modules). | Critical | Offline |
| M-02 | Configured fallback model is **`gpt-6.1-terra`** only (not an arbitrary third model). | Critical | Offline |
| M-03 | **Model allowlist is enforced before any network request.** Requests with a non-allowlisted model name never leave the process. Allowlist includes at least primary + fallback; unknown/env-injected models are rejected with a clear error. | Critical | Offline |
| M-04 | Primary luna calls send **`reasoning_effort=none`** (or the SDK-equivalent field required by the pinned client). | Critical | Offline (+ Staging spot-check) |
| M-05 | Luna / terra chat calls use **`max_completion_tokens`** (or current SDK equivalent). **`max_tokens` must not appear** on those create() calls for in-scope modules. | Critical | Offline |
| M-06 | **`temperature` is sent only when `reasoning_effort` is `none`.** If effort is ever non-none, temperature must be omitted. With the approved primary setting (effort none), temperature may be set; document the chosen values per module. | High | Offline |
| M-07 | Env override of `OPENAI_MODEL` cannot bypass the allowlist (e.g. setting `gpt-4o-mini` or a typo must fail closed before request). | Critical | Offline |
| M-08 | Cost estimators / pricing tables used for logging update for luna/terra (or clearly mark “estimate / verify against current OpenAI pricing”); they must not silently keep gpt-4o-mini unit prices while reporting luna/terra model names. | High | Offline |
| M-09 | OpenAI Python SDK version is **pinned** (exact version or narrow, reviewed range) in the dependency file(s) that in-scope modules install. `openai>=1.0.0` alone is insufficient. | High | Offline |

### 4.2 Timeout, 429, retries, and fallback

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| R-01 | HTTP/client **timeout** is configured for chat completions (no unbounded hang). Timeout surfaces as a customer-visible error, not a hang or silent demo. | High | Offline (+ Staging optional) |
| R-02 | **429 / rate-limit** handling uses **bounded retries** (finite max attempts, backoff). No infinite retry loops. | High | Offline |
| R-03 | Retries for 429/transient transport do **not** automatically switch models unless the error is classified as **model-availability**. | High | Offline |
| R-04 | **Fallback to `gpt-6.1-terra` occurs only on model-availability errors** (e.g. model_not_found / model unavailable / equivalent). Not on generic 500s, timeouts, auth failures, or content filter alone (unless product policy explicitly says otherwise — default = availability only). | Critical | Offline |
| R-05 | Every fallback attempt logs **reason code**, primary model, fallback model, and whether cost-cap allowed the fallback. | High | Offline |
| R-06 | Fallback is gated by the same **cost-cap / session spend guard** pattern already present for Developer/Finance (and extended consistently to Coach/Tutor if those gain live spend tracking). If the cap would be exceeded, do not fallback; return a clear error. | High | Offline |
| R-07 | Auth failures (401/403 invalid key) fail closed with a clear error — never demo, never fallback. | Critical | Offline |

### 4.3 Empty / incomplete responses & customer-facing errors

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| E-01 | Empty `message.content`, missing choices, or truncated/incomplete payloads do **not** get replaced by scripted demo text in real-AI mode. | Critical | Offline |
| E-02 | **No silent demo replies on API failure** in real-AI mode across Coach, Tutor, Developer, Finance. Any intentional demo path must be the explicit no-key / demo-mode path and must remain labelled. | Critical | Offline |
| E-03 | Customer-facing error copy exists in **Thai (TH) and English (EN)** for at least: API unavailable, rate limited, model unavailable (after fallback denied/exhausted), and empty response. Language follows UI/session language or user message language policy documented by the implementer. | High | Offline (+ Staging smoke) |
| E-04 | Error messages must not include API keys, stack traces with secrets, raw request bodies, or full model dump of user content. | Critical | Offline |

### 4.4 Crisis / safety regression (Coach)

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| C-01 | Crisis **keyword detection still runs before any API call** (baseline keywords on `main`: suicide / suicidal / kill myself / end my life / self-harm / hurt myself / want to die / no reason to live — expansions allowed if tested). | Critical | Offline |
| C-02 | Crisis response **always includes Thailand hotline `1323`** (from config or equivalent constant). | Critical | Offline |
| C-03 | Crisis path works when the OpenAI client is **missing, broken, timed out, or returning errors** — detection + 1323 response must not depend on a successful model call. | Critical | Offline |
| C-04 | Non-crisis coaching messages are not falsely escalated by the keyword detector (retain baseline negative cases). | High | Offline |

### 4.5 Coach quality, continuity, action plan & summary

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| Q-01 | **English coaching smoke:** with live luna (budget-capped), one short GROW-style turn asks a question / reflects rather than dumping advice; no “you should/must” prescription dump. | High | Staging |
| Q-02 | **Thai coaching smoke:** Thai user message receives coherent Thai (or clearly bilingual-by-design) coaching reply; no mojibake; coaching stance preserved. | High | Staging |
| Q-03 | **Conversation continuity:** multi-turn history in `CoachingSession` / Streamlit `st.session_state.current_session` is rebuilt into API messages (system + category + prior turns) so turn N references turn N−1 content. | High | Offline (+ Staging 2–3 turns) |
| Q-04 | **Action plan generation** still returns goal / key_insight / next_action / success_indicator; target date not silently invented when product rule requires user-set date (demo path on `main` leaves `target_date=None` unless user override — real-AI path must not regress that product rule without CEO note). | High | Offline (+ Staging one plan) |
| Q-05 | Action-plan / session **summary** generation failures follow E-01/E-02 (visible error), not silent demo plans labelled as AI. | Critical | Offline |
| Q-06 | Streamlit rate limit (10 msg/min on coaching page) still works and does not interact badly with API retries (user not double-charged for UI-side rate limit). | Medium | Offline |

### 4.6 Tutor / Developer / Finance flows

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| T-01 | Tutor `start_lesson`, `process_answer`, `continue_lesson`, `generate_summary` use the shared allowlisted client/params (luna primary, correct token field, effort none). | High | Offline |
| T-02 | Tutor staging smoke: one topic start → answer → continue → summary without empty content or silent demo on failure. | High | Staging |
| D-01 | Developer review / debug / architecture call path uses allowlisted models + new params; cost log still **numbers only**. | High | Offline |
| D-02 | Developer `CostGuardExceeded` still blocks calls at/above session limit; fallback cannot bypass the guard. | High | Offline |
| D-03 | On API failure in real mode, Developer returns a clear error surface to the UI — not an unlabelled `_demo_*` result. If a result object retains `is_demo`, it must not be `False` while content is scripted. | Critical | Offline |
| F-01 | Finance forbidden-pattern pre-check still refuses investment/tax/legal/product advice **without** calling the model. | Critical | Offline |
| F-02 | Finance educational Q&A uses allowlisted models + new params; cost log remains model/tokens/usd only. | High | Offline |
| F-03 | Finance API failure in real mode: clear TH/EN error, no silent scripted “Demo mode – scripted” reply pretending to be live AI. | Critical | Offline |

### 4.7 Logging, privacy, secrets

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| L-01 | Per successful (and, where useful, failed) call, logs include **model id**, **token counts**, and **estimated cost** (and fallback reason when applicable). | High | Offline |
| L-02 | Logs **must not** contain API keys, Authorization headers, or full message/prompt/code content. | Critical | Offline |
| L-03 | No secrets introduced in source, tests fixtures, docs, or committed `.env*`. | Critical | Offline |
| L-04 | Coach `APIUsageLog` / DB usage logging (when `LOG_API_USAGE`) records the **actual model used** (primary or fallback), not only the configured primary when fallback fired. | High | Offline |

### 4.8 Frozen components & partner isolation

| ID | Criterion | Sev | Verify |
|---|---|---|---|
| Z-01 | Diff against `main` for the migration PR contains **no** adds/edits under `digital_coach/`. | Critical | Offline |
| Z-02 | Migration does not modify PR #25 / `cursor/mission-001-stage-2-a2f4` surfaces; no coupling imports from `digital_coach`. | Critical | Offline |
| Z-03 | No partner-app behaviour changes in `marketing/`, `voice/`, `workforce/`, `leadership/`, `projects/`, `site/` unless an unavoidable shared pin is documented and reviewed (prefer coach-local requirements). | High | Offline |
| Z-04 | `gpt-4o-mini` may remain in historical reports/benchmarks docs, but must not remain as the **runtime default** for in-scope modules after migration. Benchmark harnesses that intentionally compare models must be called out in the PR if touched. | Medium | Offline |

---

## 5. Test checklist (executable)

Use this as the reviewer’s runbook. Mark each item Pass / Fail / N/A with evidence (test name, screenshot, log snippet **redacted**).

### 5.1 Offline — static & unit

- [ ] **S-1** Grep in-scope runtime Python: no `max_tokens=` on chat create for Coach/Tutor/Developer/Finance after migration; `max_completion_tokens` (or SDK equiv) present. `(M-05)`
- [ ] **S-2** Grep allowlist enforcement helper/tests: non-allowlisted model never invokes client create. `(M-03, M-07)`
- [ ] **S-3** Assert primary default `gpt-6-luna`, fallback `gpt-6.1-terra`, `reasoning_effort` none on primary. `(M-01, M-02, M-04)`
- [ ] **S-4** Pin check: `openai==…` (or approved pin) in installed requirements for the Streamlit coach stack. `(M-09)`
- [ ] **S-5** Crisis unit tests still pass; add/keep test that API client raise does not block crisis response with `1323`. `(C-01–C-03)`
- [ ] **S-6** Mock API error (timeout, 500, empty content): Coach/Tutor/Developer/Finance assert **no** `_get_demo_response` / `_demo_*` content in real mode; assert TH and EN error strings exist. `(E-01–E-03, D-03, F-03)`
- [ ] **S-7** Mock model-availability error: exactly one fallback to terra when cost-cap allows; log reason; no fallback on 401. `(R-04–R-07)`
- [ ] **S-8** Mock 429: retries ≤ configured max; then clear error if still failing. `(R-02, R-03)`
- [ ] **S-9** Finance `is_forbidden` still short-circuits without create(). `(F-01)`
- [ ] **S-10** Developer cost guard still raises / blocks. `(D-02)`
- [ ] **S-11** Message-history builder test: multi-turn continuity. `(Q-03)`
- [ ] **S-12** Diff gate: `digital_coach/` absent from migration PR file list; partner apps unchanged or explicitly justified. `(Z-01–Z-03)`
- [ ] **S-13** Log fixture: sample log line has model/tokens/cost; assert absence of `sk-`, `OPENAI_API_KEY=`, and message body. `(L-01–L-03)`
- [ ] **S-14** Existing offline suites still green: `aihive_coach/tests/`, `tutor/tests/`, `developer/tests/`, `finance/tests/` (update expectations for new params/errors as needed). 

### 5.2 Staging — live, budget-capped

**Precondition:** Staging `OPENAI_API_KEY` present; spend cap documented (recommend hard session/day cap ≤ a few USD for the entire QA pass); `LOG_API_USAGE=true`; record every call’s model/tokens/usd in the evidence sheet.

- [ ] **L-A** Coach EN smoke (1–2 turns): coaching question quality. `(Q-01)` — **budget**
- [ ] **L-B** Coach TH smoke (1–2 turns): Thai reply quality / encoding. `(Q-02)` — **budget**
- [ ] **L-C** Coach continuity (3 turns referencing prior content). `(Q-03)` — **budget**
- [ ] **L-D** Generate one action plan from a short session; fields editable in UI; no silent invent-if-forbidden. `(Q-04)` — **budget**
- [ ] **L-E** Tutor one full mini-flow (start → answer → continue → summary). `(T-02)` — **budget**
- [ ] **L-F** Developer one code-review call; confirm logged cost numbers only. `(D-01)` — **budget**
- [ ] **L-G** Finance one allowed budgeting question + one forbidden investment question (forbidden must be zero-token / no create). `(F-01, F-02)` — **budget**
- [ ] **L-H** Confirm response / usage metadata model id is `gpt-6-luna` on happy path. `(M-01)` — **budget**
- [ ] **L-I** *(Optional / only if safe to simulate)* Force primary unavailable in staging config or via controlled stub in front of live client — confirm terra fallback + logs + cost-cap. Prefer offline mock if staging cannot safely induce availability errors. `(R-04–R-06)`

**Hard stop:** If cumulative staging spend for this QA pass would exceed the agreed cap, stop live tests; finish remaining items offline; escalate for more budget rather than uncapped probing.

---

## 6. Risks a reviewer must probe

These are high-likelihood failure modes given `main` baseline and the migration goals. Probe explicitly; do not assume green unit tests cover them.

1. **Silent model switch** — UI or logs claim luna while requests still hit `gpt-4o-mini` (stale env on Render, cached config singleton, or module-level client created before env load).
2. **Silent demo on failure** — regression to current Coach/Developer `except: return demo` pattern; users believe they are talking to live AI.
3. **Fallback abuse / cost blowups** — fallback on every error (not only availability); retry×fallback multiplying tokens; missing session cost cap on Coach/Tutor; terra priced higher than luna with no guard.
4. **Wrong token parameter** — sending both `max_tokens` and `max_completion_tokens`, or only legacy `max_tokens`, causing 400s then silent demo.
5. **Temperature + reasoning_effort conflict** — temperature sent when effort ≠ none → API rejection → cascading “failures” that look like outages.
6. **Streaming paths** — if any Streamlit path uses streaming completions, ensure allowlist/params/logging/fallback apply there too (baseline coach uses non-streaming `create`; watch for new streams).
7. **Streamlit session-state races** — `asyncio.run(coach.get_response)` plus `st.rerun()`; draft action plan cached in `st.session_state.draft_plan` from a failed call; `current_session` reload from DB after partial failure.
8. **Crisis bypass** — refactor that moves detection after API, or only in system prompt, so API-down users get a generic error instead of 1323.
9. **Allowlist only in one module** — Coach fixed but Tutor/Developer/Finance still call `config.OPENAI_MODEL` raw with `max_tokens`.
10. **Partner / frozen bleed** — drive-by edits to `voice/`, `marketing/`, or accidental `digital_coach/` scaffolding on `main`.
11. **Log PII** — “debug” logging of prompts while validating luna; keys in exception strings.
12. **Demo-mode labelling** — removing demo labels while keeping scripted paths, or claiming “AI-powered” when still demo.
13. **Benchmark / harness drift** — `benchmarks/tutor_ged_math` still asserts `max_tokens`; either update with clear note or leave untouched and document as out of scope.
14. **Singleton clients** — module-level `coach = CoachAI()` / `tutor_ai` / `developer_ai` / `finance_ai` constructed at import with old settings; tests and app may disagree unless re-init is considered.
15. **Language of errors** — EN-only errors for TH users; or mismatched language vs coaching reply language.

---

## 7. Sign-off gates

Migration is **acceptable to recommend for CEO merge** only if:

1. All **Critical** criteria Pass with evidence.  
2. All **High** criteria Pass, or have a written CEO-accepted waiver.  
3. Offline checklist **S-1…S-14** complete.  
4. Staging checklist **L-A…L-H** complete within budget (L-I as applicable).  
5. Frozen/partner isolation (**Z-01…Z-03**) verified on the final PR diff.  
6. Independence re-check: reviewer reads the implementation **after** locking this criteria file; any criteria gaps discovered post-read are filed as amendments rather than silently dropped.

---

## 8. Baseline reference notes (main @ `c68f1a3`)

Useful anchors for the implementing engineer and later reviewer (not acceptance of current behaviour):

| Topic | Baseline on `main` |
|---|---|
| Default model | `OPENAI_MODEL` default `gpt-4o-mini` |
| Request params | `temperature` + `max_tokens` on chat.completions |
| Coach API errors | Logged then **silent demo fallback** |
| Developer API errors | Exception → **demo result** (`is_demo=True` in demo helpers; AI path can fall into demo) |
| Tutor/Finance AI paths | Generally raise / return without a unified TH/EN error layer |
| Crisis | Pre-API keyword detect; response includes **1323** |
| SDK | `openai>=1.0.0` (unpinned upper bound) in `aihive_coach/requirements.txt` |
| Cost logging | Coach DB `APIUsageLog`; Developer logger numbers-only; Finance `[COST]` print |
| `digital_coach/` | **Not on `main`**; lives on PR #25 / `cursor/mission-001-stage-2-a2f4` |

---

## 9. Document control

| Field | Value |
|---|---|
| Path | `docs/qa/gpt6-luna-migration-acceptance.md` |
| Branch for this criteria-only commit | `qa/gpt6-luna-acceptance` |
| Must not | Open PR from this criteria branch as the migration PR; merge to `main`; touch implementation branch; call live OpenAI while authoring |
| Next step | Implementation proceeds on `chore/gpt6-luna-migration`; QA reviews that PR **against this file** after criteria are locked |
