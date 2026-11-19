# Phase 0 — baseline as measured

- branch: `arena/366e09af-hopefx-ai-trading`
- HEAD: `e22b3c0 2026-11-19 fix: the gate of record was firing on a branch with no commits, and CI's own typecheck step had one error`
- working tree at generation: 31 changed path(s)
- python: 3.11.2
- `.venv` present: True (rebuilt per sandbox)
- generated: 2026-11-19T13:03:16+00:00

## Instructions read

- `AGENTS.md` and the engineering instructions at the repository root and in `docs/`.
- `docs/RELEASE_GATES.md`, `docs/BLOCKER_LEDGER.md`, `docs/OUTSTANDING_ENGINEERING.md`,
  `docs/CORRECTION_REGISTER.md`, `docs/TESTING_TRACEABILITY.md`.

## Reproduce the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ci.txt   # drop hdwallet where Python headers are missing
.venv/bin/pip install pgserver redislite 'psycopg[binary]' alembic xgboost scikit-learn hypothesis
APP_ENV=test STARTUP_GATE=false .venv/bin/python -m pytest tests/integration -q
```

No claim in `docs/assurance/` is accepted without a command that produces it, and every
document here is generated from an artifact rather than typed.

