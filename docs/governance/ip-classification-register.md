# DRAFT — IP & repository classification register (Hybrid IP)

| Asset class | Examples in AIHiveHQ | Visibility target |
|-------------|----------------------|-------------------|
| Commercial product code | `digital_coach/`, payment logic, prompts | Private |
| Internal docs / finance | `docs/finance/`, Stage reports | Private |
| Marketing static site | `site/` homepage | Public (unchanged) |
| Legacy Streamlit coach | `aihive_coach/` | Public until migration |
| Open-source utilities | pytest, FastAPI deps (see license review) | N/A (dependencies) |
| Synthetic examples / education | `benchmarks/`, tutor items | Public |
| Historical SQLite artefact (removed) | `aihive_coach/aihive_coach.db` in git history (pre-Stage-2.0) | **Risk documented** — no recovery of row contents in Stage 2.6; classified synthetic by CEO; do not re-commit `*.db` (CI path guard) |