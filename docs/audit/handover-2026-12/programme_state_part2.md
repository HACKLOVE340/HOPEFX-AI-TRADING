# Programme state 2 (four ordered tasks, 2026-12-04)

## Task 1 — CI sharding: PUSHED 0f9e0a09d (verified via ls-remote)
- tests.yml + ci.yml: test matrix python x shard[0..7]; new `coverage` job combines and gates 70%; coverage-gate needs coverage.
- scripts/ci/shard_tests.py (pytest plugin + --verify + --plan), scripts/ci/test_durations.json (run 47250410883 logs).
- Local: 8 shards collected 41,385 items / 2,055 files, none lost/twice. tests/unit/test_ci_test_sharding.py 23 pass.
- Pre-existing failures (also on base): test_the_lint_gate_passes_as_ci_runs_it, test_the_repo_still_has_no_high_severity_findings, test_ci_still_executes_zero_steps (tripwire: CI now runs steps).
- Slow tests are slow locally too: test_backlog_report/test_capability_callers ~34s per test call locally (>120s on runners -> timeouts).
- TODO: watch hosted run for 0f9e0a09d; report per-job; Cloudflare check.

## Checkpoint 2026-12-04 (after usage reset)
- Remote head 1d430b2fd (ls-remote verified). Commits: 0f9e0a09d T1, 4ff425ed9 T2, 3e0be2946 T3 (ruff ratchet), a0b837068 T1 fix (--cov-fail-under=0 per shard; COVERAGE_FILE exemption), 1d430b2fd T1 fix (manifest `completed` at sessionfinish + verifier refuses unfinished; durations re-measured from run 47288838320, 2055 files).
- Run 47288838320 (0f9e0a09d): all 16 shards failure (15 finished; 3.12 shard 6 cancelled at 60 min, test_correction_register_gate.py ~39 min). Coverage jobs success: 82.26% (3.11), 77.58% (3.12, partial — verifier defect now fixed). Coverage gate (>=70%) skipped. Gate M failure (expected). Gate B (one job) failure: COVERAGE_FILE (fixed). 160 failing node ids/49 files pre-existing rot: list in scratchpad/ci47288838320/failing_files.txt. Cloudflare Workers Builds: failure, log unread (dashboard link only).
- Task 3 DONE (pushed 3e0be2946). wt-ci removed. wt-ruff still exists (remove at end).
- Next: watch run for 1d430b2fd; Task 4.

## Checkpoint: Task 4 committed locally 66c59c3f6 in /tmp/wt-ruff (NOT yet pushed: waiting for run 47319785208 on 1d430b2fd to finish so the push does not cancel it)
- volume.py, volume_setup.py, 3 scripts, Placement.backup_partner, tests/unit/test_vault_volume_layer.py (43 pass on 3.12), docs + MASTER_OUTSTANDING §A29 (owner_decisions 22).
- Next: when run 47319785208 terminal -> record results; push 66c59c3f6; ls-remote; remove /tmp/wt-ruff; final report.

## FINAL 2026-12-04: all four tasks pushed. Remote head 08ff94ef8 (ls-remote).
- 66c59c3f6 Task 4 vault volume layer; 08ff94ef8 docs (run 47319785208 results).
- Run 47319785208 (1d430b2fd): 16/16 shards finished (none on coverage floor), 173 failing ids/59 files pre-existing; Coverage jobs NOT STARTED (billing). Run 47326190307 (66c59c3f6): jobs refused (billing).
- wt-ruff removed. Failing lists: scratchpad/ci47288838320/failing_files.txt, scratchpad/ci47319785208/failing_ids.txt
