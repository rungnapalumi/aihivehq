# AIHive Projects (demonstration module)

Interactive MVP demo of the **AIHive Projects** business unit: an AI-powered project marketplace connecting organizations and university students through real-world business projects.

> **Demonstration only.** Seeded fake organizations, students, and mentors. Forms store to `localStorage`. No real personal data, payments, or external AI API calls.

## Routes (static site)

| Path | Purpose |
|------|---------|
| `/projects/` | Landing + ecosystem + demo-mode entry points |
| `/projects/catalog/` | Filterable project catalog |
| `/projects/project/?id=P001` | Project detail |
| `/projects/company/` | Corporate portal |
| `/projects/student/` | Student portal + explainable matching |
| `/projects/consultant/` | AIHiveHQ consulting dashboard |
| `/projects/business/` | Illustrative financial model |

## Run locally (one line)

From the repository root:

```bash
cd site && python3 -m http.server 8080
```

Open http://127.0.0.1:8080/projects/

## Matching engine

Deterministic scoring lives in `projects/matching.py` (unit-tested) and is mirrored in `site/projects/assets/matching.js` for the browser demo.

Weights: Technical skills 35% · Project interests 25% · Availability 20% · Relevant experience 10% · Learning objectives 10%.

## Tests

```bash
unset OPENAI_API_KEY
PYTHONPATH=. python -m pytest -q projects/tests -m "not e2e"
```
