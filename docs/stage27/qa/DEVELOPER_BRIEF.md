# Stage 2.7 — Developer Brief (Agent B)

From: Agent A (Independent QA Architect). Read `ACCEPTANCE_CRITERIA.md` first; it is the definition of done.

## 1. What you receive
- `ACCEPTANCE_CRITERIA.md`: the gates H1–H6, the rubric and matrices, and the interface contracts C-1…C-14.
- `tests/`: the public acceptance and regression suite (pytest).
- `BASELINE_RESULTS.md`: what fails on `aa0c75c` today, and which tests are regression guards.

There is also a **hidden** verification suite. You will not see it. It has the same rubric and contracts, with different data. Agent C runs it on your frozen commit. Write general fixes, not fixes tuned to the public data.

## 2. Install

Copy the folder into the repo as `digital_coach/tests_qa_stage27/`. The name matters, because the tests import `tests_qa_stage27.*`.

```bash
cp -r tests  <repo>/digital_coach/tests_qa_stage27
```

Commit it unchanged as part of your work. That gives Agent C a byte-identical copy to compare against.

## 3. Prerequisites
- Python environment with `digital_coach/requirements.txt` plus `pytest`. No pytest-asyncio is needed.
- A **disposable** local PostgreSQL (16 recommended) that the suite may DROP and CREATE.
  - Set `QA_DATABASE_URL`. The default is `postgresql+psycopg://coach:coach@localhost:5432/dc_qa27`.
  - The role needs CREATEDB.
  - The harness refuses to touch databases named `postgres` or `digital_coach`.
  - The H3 tests open about 30 concurrent connections, so set `max_connections` to 100 or more.
- `git` and `bash` (needed for the forbidden-path guard tests).

## 4. Run

Run the QA suite separately from the developer `tests/`:

```bash
cd digital_coach
python -m pytest -q tests_qa_stage27 -p no:cacheprovider
for i in $(seq 10); do python -m pytest -q tests_qa_stage27 -m h3 -p no:cacheprovider || break; done   # H3: 10 consecutive passes
python -m pytest -q tests_qa_stage27 -m "h1"                       # per gate: h1 h2 h3 h4 h5 h6
```

What the harness does:
- It forces `APP_ENV=test` and mock providers.
- It generates a synthetic `SECRET_KEY` and Fernet key at runtime.
- It builds the schema with `python -m alembic upgrade head`, not `create_all`. Set `QA_SCHEMA_MODE=create_all` for diagnosis only; results in that mode do not count.
- It truncates the database between tests.
- It blocks every non-localhost socket.
- It writes per-gate metrics (H1 rates, H3 grants, H4 context sizes) to `QA_RESULTS_DIR` (default `/tmp/qa27_results`). Attach these to your report.

`test_developer_suite_passes_on_migrated_postgres` (marked `qa_slow`) runs your own `tests/` against a migrated database with `DC_TEST_SCHEMA=alembic` and `create_all` forbidden (contract C-12).

## 5. How the tests find the app

The tests import the app as `app.*` from `digital_coach/`, which is the working directory. They depend only on:
- the HTTP routes in C-3 to C-5 and C-13;
- the seams in C-1, C-2 and C-6;
- `settings` attributes;
- the models' table names.

Where a seam is missing, the failure message names the contract: `CONTRACT MISSING: …`. Implement the contract. Do not adapt the test.

The contracts are deliberately minimal. You choose the algorithms, schema, locking strategy, normalisation approach and memory design. Two examples: H3 may use a conditional `UPDATE … RETURNING`, a ledger row with `SELECT … FOR UPDATE` in a short transaction, or advisory locks. H1 may layer normalisation, context and moderation however you see fit.

## 6. Rules — non-negotiable
1. **Do not edit, delete, skip, xfail, deselect, re-parametrize or weaken** any file under `tests_qa_stage27/`. That covers assertions, thresholds, datasets and markers. Do not rename it, and do not exclude it from CI.
2. **Do not tune to the data.** Do not hard-code dataset strings or test IDs. Do not detect the test environment to change behaviour.
3. **If you believe a test is wrong** (wrong expectation, flaky harness, or a conflict with the CEO order), do not change it. Record it in your report under **"Suspect tests"** with:
   - the test ID;
   - the observed versus expected result;
   - your reasoning;
   - a minimal reproduction.

   Agent A or the CEO rules on it. Until then it counts as failing.
4. A test that passes on the baseline is a **regression guard**. It must still pass.
5. **THB 0.** No real keys, no external calls, no deploy, no live payments, no auth emails, no real data. Keep secrets out of files.
6. Report evidence types honestly: `MOCK` and `LOCAL-PG` here. Sandbox, real-AI and production evidence remain pending (Stage 3).

## 7. What to hand to Agent C
- The frozen candidate SHA.
- The full output of the QA suite and of your own suite, with failed, skipped and deselected tests listed.
- 10 consecutive H3 runs.
- The `QA_RESULTS_DIR` metrics.
- CI run links for that exact SHA.
- The list of suspect tests.
- The manual items in ACCEPTANCE_CRITERIA, marked [M]: webhook authenticity document, SQLite status, allowlist review, historical scan summary (no values), and the scheduler prepared but not deployed.
