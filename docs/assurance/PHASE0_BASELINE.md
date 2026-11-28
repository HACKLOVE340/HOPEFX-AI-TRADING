# Phase 0 — baseline as measured

- branch: `consolidate/arena-merge-2026-11-19`
- HEAD: `70241fc97 2026-11-20 fix(execution): a priceless confirmed fill is tracked unknown, alerted, and blocks its symbol`
- working tree at generation: 207 changed path(s)
- python: 3.12.3
- `.venv` present: False (rebuilt per sandbox)
- generated: 2026-11-20T10:43:23+00:00

## Instructions read

- `AGENTS.md` and the engineering instructions at the repository root and in `docs/`.
- `docs/audit/CORRECTION_REGISTER.md`, `docs/ai/MASTER_OUTSTANDING.md`, `docs/TESTING_TRACEABILITY.md`.

## Reproduce the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ci.txt   # drop hdwallet where Python headers are missing
.venv/bin/pip install pgserver redislite 'psycopg[binary]' alembic xgboost scikit-learn hypothesis
APP_ENV=test STARTUP_GATE=false .venv/bin/python -m pytest tests/integration -q
```

No claim in `docs/assurance/` is accepted without a command that produces it, and every
document here is generated from an artifact rather than typed.
