# Phase 0 — baseline as measured

- branch: `arena/366e09af-hopefx-ai-trading`
- HEAD: `e22b3c0 2026-11-19 fix: the gate of record was firing on a branch with no commits, and CI's own typecheck step had one error`
- working tree at generation: 31 changed path(s)
- python: 3.11.2
- `.venv` present: True (rebuilt per sandbox)
- generated: 2026-11-19T13:03:16+00:00

## Instructions read

- `AGENTS.md` and the engineering instructions at the repository root and in `docs/`.
- `docs/audit/CORRECTION_REGISTER.md`, `docs/TESTING_TRACEABILITY.md`.
- Corrected 2026-11-29: this list also named RELEASE_GATES, BLOCKER_LEDGER and
  OUTSTANDING_ENGINEERING documents under `docs/`, and the register under `docs/` rather than
  `docs/audit/`. No such documents exist in this repository at any commit, so they were not
  read. The outstanding-work list is `docs/ai/MASTER_OUTSTANDING.md`; gate evidence is
  `docs/GATE_EVIDENCE.toml`.

## Reproduce the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ci.txt   # drop hdwallet where Python headers are missing
.venv/bin/pip install pgserver redislite 'psycopg[binary]' alembic xgboost scikit-learn hypothesis
APP_ENV=test STARTUP_GATE=false .venv/bin/python -m pytest tests/integration -q
```

No claim in `docs/assurance/` is accepted without a command that produces it, and every
document here is generated from an artifact rather than typed.
