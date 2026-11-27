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
| 1 | RECORD the ten answers (answers file, directives 28-37, this queue, registry, a pointer at the top of the decision list) and correct the stale register figures in the gap analysis and the decision list | DONE | `ac8c5f681` (pushed in merge `56ca36d93`) | `python scripts/correction_register.py` prints 200 / OPEN 16 / FIXED 177; `RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE` FIXED; `python scripts/docs_registry.py --check` passes | The owner's original messages are not in the repo |
| 2 | T0-07 durable subscription state: processed Stripe webhook event ids and a trial end date, DB unique constraint, migration | DONE | "feat(billing): durable Stripe webhook replay guard and trial end date (T0-07)" | Migration `v2s3t4r5i6p7` adds table `stripe_webhook_events` (composite PK consumer+event_id = the DB guard) and `users.trial_ends_at`; `alembic heads` single (`v2s3t4r5i6p7`); `scripts/schema_migration_check.py --check` 76/76. `monetization/durable_state.py`; `SubscriptionManager.handle_stripe_webhook` and `POST /api/monetization/webhook/stripe` use it (an unrecordable event is not processed: RuntimeError / 503); `_plan_of_record` grants the trial plan (starter) only while `trial_ends_at` is in the future, never lowers `User.plan`; `grant_free_trial` refuses a second trial. `tests/unit/test_subscription_state_survives_restart.py` 7 tests: 6 failed on the pre-change tree (5 by the first run, the monetization-endpoint one by restoring the old `api/monetization.py`), 1 is a guard that passed before and after; the constraint test disables the Python read. 121 related test files: 2673 passed, 6 skipped. | No real restart of a running server was performed (a fresh `SubscriptionManager` stands in). PostgreSQL migration not run here (SQLite only). `tests/KNOWN_FAILURES.txt` lost one line (`test_refresh_rotation_is_idempotent.py::...test_a_stale_body_token_with_a_valid_cookie_succeeds`): the coverage hook found it passing; it passes on the pre-change tree too (with redislite running), so its cause is unrelated and UNVERIFIED. The `api/billing` Stripe path (`client.handle_webhook_event`) has its own handling and was not changed. Behaviour change: a trial now grants Starter through the plan gate (before, it granted nothing gated, since the gate reads only the database) |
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
