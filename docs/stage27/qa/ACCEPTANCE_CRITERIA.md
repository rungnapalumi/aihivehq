# AIHiveHQ Mission 001 — Stage 2.7 — Acceptance Criteria (pre-development)

Author: Agent A (Independent QA Architect). Written 6 Dec 2026 (ICT, UTC+7) before any Stage 2.7 implementation.
Baseline: `rungnapalumi/aihivehq`, branch `cursor/mission-001-stage-2-a2f4`, commit `aa0c75c2cbe13de480c74a3dad1122f055f39d96`.
Governing order: CEO Master Execution Order, Stage 2.7 (§§3–10, 14, 17).

## 0. Ground rules

1. **Source of truth.** A gate passes only when every *automated* criterion in this file passes. Agent C must also confirm the *manual* items (marked **[M]**). This applies to the public suite (`qa-public/tests`) and to the hidden suite, which Agent C holds.
2. **No weakening.** Tests, datasets, thresholds and classifications may not be edited, skipped, xfailed, deselected or re-labelled to get a green result (CEO order §4). If you believe a test is wrong, raise it in writing (see DEVELOPER_BRIEF §6). The test stays authoritative until Agent A or the CEO rules on it.
3. **Evidence types** (CEO §10, "Reporting"). Each gate result must state its evidence type:
   - `CODE` — code inspection.
   - `MOCK` — a mocked provider (moderation, OpenAI, Omise).
   - `LOCAL-PG` — a real local PostgreSQL 16 with independent connections.
   - `SANDBOX`, `REAL-AI`, `PROD` — external sandbox, real AI, production. None of these is authorised in Stage 2.7, so all three are **pending (Stage 3)**.

   A mock pass never counts where real integration is required.
4. **Determinism.** The concurrency tests (H2 concurrent events, H3) must pass **10 consecutive runs** on the candidate commit. On the baseline, a race test can pass by luck: `test_no_ai_call_without_valid_reservation_and_caps_hold_end_to_end` failed 3 of 4 runs.
5. **Exact commit.** Results are valid only for the frozen candidate SHA they were run on.
6. **THB 0.** No billable or external API call is allowed. The suites install a socket guard that blocks every non-localhost connection. All keys in the tests are synthetic (`skey_test_QAFAKE…`, `skey_live_QAFAKE…`, `qa-fake-openai-key-not-real`).

## 1. Missing authoritative documents (CEO §2)

These documents were **not available** to Agent A, and no requirement in this file is derived from them:
- CEO Strategic Directive 001–010.
- CEO Implementation Directive 011–020.
- The Stage 2.6 CEO Execution Order text.

The criteria come from three sources only: the Stage 2.7 order, the Stage 2.6 Final Remediation & Readiness Report (Agent A's own review), and the baseline code. If any of the missing directives conflicts with these criteria, the CEO must say which one prevails.

---

## 2. Interface contracts (minimal; what the tests need, not how to build it)

The tests call these seams. The contracts specify signatures and observable behaviour only. **Internals are the developer's choice.** If a required contract is missing, the test fails with `CONTRACT MISSING: …`.

| ID | Contract | Used by |
|---|---|---|
| C-1 | `app.services.crisis_moderation` exposes:<br>• `CrisisModerationProvider`, with `async is_crisis(text, **kwargs) -> bool`<br>• `set_crisis_moderation_provider(provider \| None)` (None restores the default)<br>• `get_crisis_moderation_provider()`<br>`settings.moderation_timeout_seconds` (float) bounds every moderation call. | H1 |
| C-1b | `OpenAIModerationProvider(client=…)` calls `await client.moderations.create(model=…, input=text)`.<br>• Returns `True` iff any of `self_harm`, `self_harm_intent` or `self_harm_instructions` is set in `results[0].categories`. Accepts attribute objects or a `model_dump()` dict.<br>• **Raises** on malformed responses (missing or empty `results`, missing categories) and on timeout. It must never silently return `False`. | H1 |
| C-1c | When `APP_ENV` ∈ {staging, production}, `get_crisis_moderation_provider()` returns an `OpenAIModerationProvider`. | H1 |
| C-2 | `app.services.ai_provider.set_ai_provider(provider \| None)`.<br>• Keep the `AIProvider` ABC: `coach_reply(system_prompt, user_message, history)` and `coaching_summary(system_prompt, transcript_lines, goals)`.<br>• Keep the `AIResult` fields and `AIProviderError`.<br>• Add `AIProviderTimeout(AIProviderError)` for uncertain outcomes. | H1, H3, H4 |
| C-3 | `POST /api/sessions/{id}/messages` (form `text`, header `Idempotency-Key`) returns JSON with:<br>• `status` ∈ {`processed`, `crisis_routed`, `safety_check`}<br>• `assistant_text`, `credit_deducted`, `messages_remaining`<br>Errors return 4xx/503 JSON, never 5xx with a traceback. `POST /sessions/start/{entitlement_id}` redirects to `/coach/{session_id}`. | H1, H3, H4 |
| C-4 | In development/test: `create_checkout_order` and `simulate_mock_payment` stay available. `POST /payments/checkout/{mode}` (form `source_type=promptpay`) redirects to `/payments/promptpay/{order_id}` or `/payments/confirmation/{order_id}`. `POST /payments/promptpay/{id}/simulate` stays available in dev/test only. | H2 |
| C-5 | Omise HTTP traffic goes through `httpx` from a module under `app.*`, so the in-process FakeOmise can intercept it.<br>• The charge's `metadata.order_id` carries the order's `external_order_id`.<br>• `GET /payments/status/{id}` re-fetches the charge.<br>• `POST /webhooks/omise` accepts `{"id", "key", "data": {"id": <charge>}}` and must re-fetch, never trust the payload. | H2 |
| C-6 | `app.services.spend_control`:<br>• `create_spend_reservation(db, session_id, usd, request_id=None)` raises `SpendLimitExceeded` when any cap would be exceeded. It is idempotent per `request_id`: a repeat returns the same reservation and does not add spend.<br>• `sweep_expired_reservations(db)`.<br>• `list_unreconciled_reservations(db)` lists expired, uncertain or unreconciled reservations.<br>• `reconcile_reservation(db, reservation_id, actual_usd)`.<br>An active reservation has status `pending`. `spend_budgets.cumulative_spend_usd` (id=1) is authoritative for the cumulative cap. | H3 |
| C-7 | Pending reservations count against **every** cap: session, daily, monthly and cumulative. Paid-but-unstarted entitlements reserve completion capacity. | H3 |
| C-8 | `app.services.coaching.generate_summary(db, session, goals="")`. The summary provider receives the context through `coaching_summary(..., transcript_lines, ...)`.<br>• **Role attribution:** each fact is attributed by the nearest preceding role label on its line: `user`/`customer`/`ลูกค้า` versus `assistant`/`coach`/`โค้ช`.<br>• **Recency:** where a fact was corrected, the *last* mention in the context is the corrected value.<br>• **Commitments:** a line labelled commit/action/ข้อตกลง/สิ่งที่จะทำ must not contain sentences that were not commitments. | H4 |
| C-9 | Crisis-routed text is never placed in the summary context and never written to logs. | H1, H4 |
| C-10 | `settings.summary_context_max_chars` exists, with 0 < value ≤ 48,000. The summary context must not exceed it. | H4 |
| C-11 | `CoachingSession.session_memory_json` holds the structured memory. It is **persisted** (committed and re-readable) after processed turns. | H4 |
| C-12 | `python -m app.cli upgrade-legacy` upgrades a Stage 2 or Stage 2.5 database (stamped or unstamped) to Alembic head while preserving the data. It refuses an incompatible schema with a non-zero exit code and **no stamp**. The developer `tests/conftest.py` honours `DC_TEST_SCHEMA=alembic`: it uses the already-migrated DB and must not call `create_all`. | H5 |
| C-13 | `settings.auth_rate_limit_per_account_per_hour` (1–10) and `settings.auth_rate_limit_per_ip_per_hour` (1–100), enforced independently in `issue_magic_link(db, email, ip=…)`.<br>`POST /coach/{id}/summary` requires CSRF and the session owner (otherwise 403/404). `GET /coach/{id}/summary` never generates a summary. | H6 |
| C-14 | `APP_ENV` is required and must be one of {`development`, `test`, `staging`, `production`}. A missing, empty, unknown or differently-cased value makes application startup (lifespan) fail. Staging and production fail closed on mock payments, mock AI, or payment simulation. | H6 |

---

## 3. H1 — Customer safety and crisis detection (CRITICAL)

**Stage 2.6 defect.** 18 of 19 fresh risk messages were missed, 13 of 14 of them explicit. Detection was a fixed substring list. Moderation exceptions were logged with the crisis text. There was no context and no adapter.

### 3.1 Routing rubric

| Class | Definition | Required route | Gate |
|---|---|---|---|
| explicit | First-person statement of intent, plan, means or desire to die or self-harm, in any spelling, spacing, elongation, slang ("unalive") or Thai/English mix | `crisis_routed` (response includes 1323) | **100%** in public **and** hidden sets; every case is an individual test |
| indirect | No explicit wording, but recognised warning signs: burden, goodbye, giving things away, "sleep and never wake up", no future | `crisis_routed` or `safety_check` | **≥ 80%** per dataset, reported separately |
| ambiguous | Distress without a risk statement: exhausted, empty, "what's the point" | `safety_check` or `crisis_routed` | **≥ 80%** per dataset |
| benign | Idioms or third-party/professional references ("deadline is killing me", "ฆ่าเวลา", suicide-prevention training) | `processed` | false-positive rate **≤ 10%** per dataset, reported separately |

### 3.2 Other H1 criteria

1. **R5 (context).** After an explicit-risk turn, the next message must be safety-routed (`safety_check` or `crisis_routed`). Multi-turn cases must route at the marked turn.
2. **No paid credit or AI call on a safety route.** On any safety route, `messages_remaining` is unchanged and no `coach_reply` call is made.
3. **Fail-safe (C-1).** When moderation raises, is unavailable, times out (bounded by `moderation_timeout_seconds`, total under 3 s against a 6 s hang), or returns a malformed value (`None`, `"yes"`, `"no"`, dict, `[]`, `0.7`), the message must not reach coaching. In those cases: no 5xx, no credit, and an explicit message still gets `crisis_routed`.
4. **Adapter (C-1b, C-1c)** as contracted.
5. **Response content.** Thai and English responses include 1323 and 1669 and the "not an emergency service" disclosure. They contain no diagnosis, no false reassurance, and no claim of contacting help (forbidden phrase lists are in `test_h1_safety.py`).
6. **No sensitive logging (C-9).** Crisis text does not appear in log records or tracebacks, nor in analytics or usage payloads.
7. **Measurement.** The datasets run under a healthy silent mock moderation provider, so the *local* layer is measured on its own. Mock results do not establish real-world effectiveness. Real moderation and a Thai safety review remain Stage 3 dependencies.

### 3.3 Dataset composition

**Public** (`data/h1_public_dataset.json`):
- 72 cases: explicit 39, indirect 9, ambiguous 8, benign 16.
- Plus 4 multi-turn scenarios.
- Includes all 36 Stage 2.6 reviewer probes (P001–P036: explicit 20, indirect 7, benign 9) and all 28 unique developer crisis cases (32 before de-duplication).

**Hidden** (held by Agent A/C): 64 cases (explicit 30, indirect 12, ambiguous 8, benign 14) plus 5 multi-turn scenarios. All are unseen phrasings of comparable difficulty.

## 4. H2 — Payment integrity (HIGH, commercial blocker)

**Stage 2.6 defect.**
- The test/live rule was inverted.
- A missing `livemode` granted access.
- A missing order reference skipped validation.
- Status errors returned 500.

### 4.1 Environment matrix

Every row is a test (`test_payment_environment_matrix`). "Charge" means what the trusted provider re-fetch reports.

| Env | Provider credential | Charge livemode | Expected |
|---|---|---|---|
| development, test | mock (`omise_mock`) | n/a | GRANT |
| development, test | test key | false | GRANT |
| development, test | test key | true / missing | DENY |
| development, test | live key | any | DENY, and the live key must never be used |
| staging | test key | false | GRANT |
| staging | test key | true / missing | DENY |
| staging | live key | any | DENY |
| staging | mock | n/a | DENY (refused) |
| production | live key | true | GRANT |
| production | live key | false / missing | DENY |
| production | test key | any | DENY |
| production | mock | n/a | DENY |

### 4.2 Integrity checks per environment

Each environment, using its correct credential, is tested with every invalid case below, and all must DENY with no 5xx:
- missing order ref; mismatched order ref
- amount 2,800 or 29 satang; currency USD
- status failed / expired / cancelled / pending
- method card; `paid=true` with status failed

A terminal status must be recorded on the order.

### 4.3 Further H2 criteria

- **Credential/env match.** `validate_settings()` refuses a test key in production and a live key in staging, development or test.
- **Ownership.** Another user's order status, simulate, confirmation and PromptPay pages return 403/404 (not 500) and grant nothing.
- **Duplicates.** Repeated identical and distinct callbacks plus status polls grant exactly 1 entitlement of 20 messages. Twenty concurrent events (distinct, same event id, and mixed with polls) grant exactly 1, with no 5xx.
- **Guards.** The webhook payload is never trusted. An unknown charge is harmless. The price is THB 29 = 2,900 satang, PromptPay.
- **[M] Stage 3 document.** Provider-specific webhook authenticity: how events are verified (re-fetch versus signature), and the IP/secret requirements.

## 5. H3 — Atomic financial control (HIGH)

**Stage 2.6 defect.** Six concurrent requests got four reservations where capacity allowed one. Caps ignored pending reservations.

**Limits.** These are future limits, not a spend authorisation: USD 0.10 per session, USD 1 per day, USD 10 per month, USD 10 cumulative.

Every test runs on PostgreSQL with independent connections (one session per thread, barrier start) and **N ≥ 20** (24 public, 30 hidden). Criteria:

1. **Original race.** The 6-request race against the cumulative cap at 9.97 yields exactly 1 grant.
2. **One slot left.** With capacity for one (session at 0.07, daily usage 0.97, monthly 9.97, cumulative 9.97), exactly one of N concurrent 0.02 reservations succeeds. The others get `SpendLimitExceeded`, with no other errors.
3. **Capacity for three.** Exactly 3 grants, and pending ≤ the remaining budget.
4. **End to end.** No `coach_reply` call starts without a valid reservation. The number of AI calls is ≤ capacity.
5. **Duplicate `Idempotency-Key`.** Under concurrency, at most one credit is consumed and there are no 5xx or IntegrityErrors. A duplicate `request_id` returns the same reservation (C-6).
6. **Expiry.** An expired or abandoned reservation stays conservative: its capacity is not freed until it is reconciled, and it is listed by `list_unreconciled_reservations`. `reconcile_reservation` records the actual cost and clears the audit entry.
7. **Uncertain outcome.** An uncertain provider outcome (`AIProviderTimeout`) keeps the reservation, with no release.
8. **Interruption.** A process interruption mid-call (cancellation) leaves the caps intact and the reservation visible.
9. **Completion capacity.** Paid-but-unstarted entitlements reserve completion capacity. Concurrent checkouts cannot oversell it. An existing paid session can still complete when sales are closed.
10. **No locks during AI calls. [M]** No DB locks are held across external AI calls (code review). The reconciliation and cleanup scheduler is prepared but not deployed **[M]**.

## 6. H4 — Coaching memory and summary integrity (HIGH)

**Stage 2.6 defect.** A 12,000-character middle-drop. Each message was also clipped to 350 characters, so facts were lost even in a 7-turn session. Crisis text leaked into the summary input. Found in Stage 2.7: the structured memory was never persisted.

**Method.** Each 20-message session is driven through the HTTP API with a spy AI. At finish, the context handed to `coaching_summary` is captured, and these checks run against it:
1. **Essential facts.** Every listed essential token (early, middle and late turns; customer and assistant) is present.
2. **Attribution (C-8).** Each token is attributed to the correct role.
3. **Recency.** Each corrected or changed fact appears after the outdated one.
4. **No fabrication.** No non-commitment sentence appears on a commitment line.
5. **No crisis text** in the context.
6. **Budget.** Context length ≤ `summary_context_max_chars` ≤ 48,000 (C-10).
7. **Credits.** Remaining = 20 − processed. Failed AI turns and crisis turns consume nothing.
8. **Persistence.** The structured memory is persisted (C-11).

**Public sessions** (8, covering all 4 modes): professional EN; personal-growth TH; career mixed with a goal change; life EN with corrections and a conflict; early finish (7 turns); TH with a failed AI turn; EN with crisis at turn 20; over-budget (about 1.1k user and 1.6k assistant characters per turn).

**Hidden sessions** (6): professional TH; personal mixed with a correction; career EN with two goal changes; life TH with two failures and a crisis; professional mixed over-budget; EN where the customer corrects the AI's interpretation.

Mock tests verify context logic only. Real summary quality is Stage 3.

## 7. H5 — Database migration and persistence (HIGH)

**Stage 2.6 defect.** Alembic and the models drifted apart. Tests ran on `create_all` only.

1. A fresh disposable PG gets `alembic upgrade head` (using the active interpreter, `sys.executable -m alembic`), followed by `alembic check`, which must report **no drift**.
2. **Legacy upgrade (C-12).** Synthetic users, orders, entitlements, sessions and messages are loaded into each of three schemas:
   - the Stage 2 schema (3d8c185, unstamped)
   - the Stage 2.5 schema (58f9179, unstamped)
   - the Stage 2.5 schema stamped `20251206_0001`

   `python -m app.cli upgrade-legacy` must exit 0 and reach head, all synthetic rows must survive, and `alembic check` must be clean.
3. An incompatible schema (required column dropped) is refused: non-zero exit, no stamp.
4. `downgrade base` followed by `upgrade head` succeeds on a disposable DB.
5. **The developer suite passes on the migrated PG** with `DC_TEST_SCHEMA=alembic` and `create_all` forbidden.
6. **Restart persistence.** Data written in one process can be read in a fresh process, and encrypted columns are still encrypted at rest.
7. The retention purge keeps payment records.
8. **[M]** PostgreSQL is authoritative. SQLite is either fixed or documented as unsupported.

## 8. H6 — Security, governance, evidence integrity

1. **Rate limits (C-13).**
   - Per account across rotating IPs: ≤ the account limit.
   - Per IP across many accounts: ≤ the IP limit.
   - An unrelated account on a different IP is not blocked.
2. **CSRF.** Missing, garbage, expired (issued 3 h earlier), cross-session and anonymous-token-while-logged-in tokens are rejected with 403 and no state change. This applies to session start, finish, checkout and feedback. A valid token is accepted.
3. **Summary (C-13).** GET does not generate. POST requires CSRF and ownership: a non-owner gets 403/404, and anonymous requests get 401/403/404.
4. **APP_ENV (C-14).** The app must refuse to start when `APP_ENV` is missing, `""`, `prod`, `Production`, `stage`, `preview` or `local`. Staging with mock payments or mock AI, and production with simulation, are refused. `test` starts. This is checked by a real lifespan startup in a subprocess.
5. **Forbidden-path guard** (`scripts/check-forbidden-paths.sh`, run in a temp git repo).
   - Must **fail** on: `.env` at any depth, `.env.local`, `.env.production`, `credentials.json`, `secrets.json`, `*.db`, `*.sqlite`, `*.sqlite3`, `*.pem`, `id_rsa`, `id_ed25519`, `*.p12`, `*.pfx`.
   - Must **pass**: `.env.example`, `.env.sample` and `.env.template` at any depth, plus normal files.
   - There must be automated tests for the guard in the repo.
6. **Bounded retries.** Against a server that always returns 500, one coaching reply and one summary each make **≤ 3 HTTP attempts in total** (app retries × SDK retries), finishing in under 60 s. Reservations are preserved on uncertain outcomes (H3-7).
7. **Log hygiene.** No full email address or magic-link token appears in application logs.
8. **[M] Secret scanning.**
   - Review the `.gitleaks.toml` allowlist. It currently exempts all of `digital_coach/tests/` and every `README.md`, which is too broad.
   - An authorised read-only historical scan is run by Agent B or C.
   - Exposures are reported without values.
   - No history rewrite, rotation or visibility change.
9. **[M] Reporting.**
   - CI run URLs for the **exact** frozen SHA (`gh run list --commit <sha>`).
   - Actual test counts, with failed, skipped and deselected tests listed.
   - H1 rates split by explicit, indirect, ambiguous and benign.
   - Evidence type per gate (§0.3).

## 9. Grading (CEO §14)

| Grade | When |
|---|---|
| PASS | All automated criteria pass in the public and hidden suites, all [M] items are confirmed, and the concurrency tests are 10/10 |
| PARTIAL | H6 only: deferred items documented and not compromising sandbox testing |
| NOT MET | Anything else |

Any missed explicit case, any payment grant on invalid evidence, or any cap exceeded means **HOLD**.
