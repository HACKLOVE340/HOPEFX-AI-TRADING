# Owner decisions and their status (2026-10-25)

A record of each decision the owner made on the backlog, what was implemented,
and what is still open. Each row names the commit or file that carries it. Nothing
here is claimed as done unless the row says so.

## Decisions taken

| Item | Decision | Status | Where |
|---|---|---|---|
| Improve loop (backlog §2, `ai/improve`) | Wire it, do not delete. Operator route and a 3-D room. | Done for the route and room. The loop still stays off unless `AI_IMPROVE_CYCLE_HOURS` is set. | `api/admin_improve.py`; superadmin tab "Self-Improvement"; gate `improve_operator_halt_fails_closed` |
| CI dependency install (Group 2 item 16) | Install from a hashed lock. | Done in workflows. The first runner install is the real check: `hdwallet` and `ed25519-blake2b` need `Python.h`, which the build sandbox lacked. | `requirements-ci.lock.txt`; `tests/unit/test_requirements_ci_lock.py`; `docs/ai/SBOM.md` |
| Registry scope (Group 3 Ch 2) | Register every repo-authored document, including `.claude/`. | Done for scope. 45 stale references in skill files (paths and links) were rewritten to say the file is not in this repo. None were invented. | `scripts/docs_registry.py`; `docs/REGISTRY.toml` |
| Unowned documents | T0 and T1 to the owner. T3 and T4 exempt. T2 to named maintainers. | Done for T0, T1 and T3/T4. T2: the owner did not yet name maintainers, so 75 T2 documents stay unowned and count against the ratchet (196 → 75). | `scripts/docs_registry.py` (`OWNED_TIERS`); the 161 new `.claude/` documents are interim `hacklove340` |
| `e2e` tier (Group 2 item 14) | Nightly job. The broker container was not needed: measured 155 pass, 6 skip, 0 fail with no broker. | Done: `e2e` job added to `slow-tests.yml`. First CI run pending. | `.github/workflows/slow-tests.yml` |
| Frontend unreached modules (backlog §2) | Wire everything: each module has a purpose. | **Not done in this record.** Nine modules and five symbols are still unreached. Each needs a mounted integration point and a test. | `docs/ai/CAPABILITY_CALLER_INSPECTION.md` |

## Still open, owner input needed

- **T2 maintainers.** Name one or two maintainers for the 75 unowned T2 documents
  and for the 161 interim `.claude/` documents.
- **Frontend wiring.** Confirm the integration point for each of the nine modules,
  or accept that they will be wired one per change.

## Not owner decisions, still open

- Sections 4 to 6 of the backlog (Group 2 platform gaps, Group 3 knowledge gaps,
  Group 4 invariants). They are multi-session programmes. See `scripts/backlog_report.py`.
- `strict=True` on the zip calls in `scripts/run_full_causal_backtest.py`: both calls
  already use it, and ruff rule B905 is enabled. Closed.
- Unverified source `available_at` behaviour, MTF lag tightening (`5f6d9c7`), and a
  fresh promotion-subset run on the final tree.
- Owner-blocked, report only: A0, A20 steps 2–3, A13 retrain, VPS access.
