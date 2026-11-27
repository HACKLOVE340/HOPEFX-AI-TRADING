# Platform work queue (from the owner's 2026-11-27 answers)

Status: a living queue (tier T2). It tracks the work the owner's answers in
[`OWNER_DECISIONS_ANSWERED.md`](../../research/2026-11-27/OWNER_DECISIONS_ANSWERED.md) unblock, one item per
commit, each pushed to `claude/brave-hamilton-f9ih9s` as soon as it is done. If a session stops, the next one reads
this file from the remote tip and continues from the first item that is not DONE.

Conventions:

* Status is DONE, BLOCKED, SKIPPED, IN PROGRESS or TODO.
* This file is updated in the same commit as its item. A commit cannot contain its own hash, so an item's row names
  its commit by subject when it lands, and the hash is backfilled in the next item's commit.
* Evidence is a command and its result. Anything not executed here says UNVERIFIED.
* Hard limits for every item: live trading stays disabled (DIR 17); no risk gate, kill switch, auth control,
  staleness or drift check is weakened; every behaviour change ships with a test that failed on the tree before it.

Baselines on the tip this queue started from (`0764f8d5a`, run with `PATH=/tmp/ci-venv/bin:$PATH`):
`ruff check .` 383 errors; `ruff format --check .` 245 files; 45/45 gates proven; correction register
`200 findings · OPEN 16 · PARTIAL 2 · OWNER 3 · UNVERIFIED 2 · FIXED 177`.

## Items

| # | Item | Status | Commit | Evidence | UNVERIFIED |
|---|---|---|---|---|---|
| 1 | RECORD the ten answers (answers file, directives 28-37, this queue, registry, a pointer at the top of the decision list) and correct the stale register figures in the gap analysis and the decision list | DONE | "docs(owner): record the ten 2026-11-27 answers and open the platform queue" | `python scripts/correction_register.py` prints 200 / OPEN 16 / FIXED 177; `RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE` FIXED; `python scripts/docs_registry.py --check` passes | The owner's original messages are not in the repo |
| 2 | T0-07 durable subscription state: processed Stripe webhook event ids and a trial end date, DB unique constraint, migration | TODO | | | |
| 3 | T0-02 route policy by category; lower the ceiling to the measured count; list the 13 for the owner | TODO | | | |
| 4 | T0-05 performance provenance labels; interim capital-at-risk notice on copy trading | TODO | | | |
| 5 | T0-03 legal FACT drafts (data map, AI Act table, retention matrix, AML facts, counsel questions) | TODO | | | |
| 6 | T1-02 pinned owner account: fail-closed protected config key, no value in the repo | TODO | | | |
| 7 | T1-04 Twelve Data terms for XAUUSD intraday; the "any data provided" admission rule | TODO | | | |
| 8 | T0-06 camera evidence retention DESIGN (build gated on the DPIA and counsel) | TODO | | | |
| 9 | CLOSE-OUT: record T1-01 and T0-09, full verification, final numbers | TODO | | | |

## Owner actions with nothing for an agent to do

* **T1-01:** fix the GitHub account billing so hosted CI can run. Hosted CI has never run on this branch.
* **T0-09:** the owner has confirmed the first Mixamo artifact link is private. The repository cannot verify it.
* **T1-02:** set the pinned owner account to `Hopefx` in the deployment environment and confirm it is a superadmin
  with a TOTP step-up enrolled (item 6 names the key).

## Questions back to the owner

* Which one or two markets should counsel review first? (T0-01 was answered "All", recorded as unscoped.)
* Is copy trading in scope for a software-vendor launch? (T0-01 A says it stays off; T0-05 B keeps it visible.)
