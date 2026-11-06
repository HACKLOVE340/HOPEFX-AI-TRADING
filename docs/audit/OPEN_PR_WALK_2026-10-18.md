# Open PR walk — 2026-10-18

Read-only review of the three open pull requests on `HACKLOVE340/HOPEFX-AI-TRADING`,
carried out on branch `arena/eeb9ce1b-hopefx-ai-trading`. Nothing was merged,
pushed to a PR branch, or closed. Each PR head was fetched into local refs
`refs/remotes/pr/<n>` and tested for merge conflicts with `git merge-tree`.

Method: `gh pr list`, `gh pr view --json files,statusCheckRollup`, `gh pr diff`,
and `git merge-tree --write-tree` against the branch HEAD (`f3bd1f1`, which
includes the access milestone, D5 2FA enforcement, and Stream B repairs). The
clone was unshallowed first. A merge-base check on the shallow clone gave false
"unrelated histories" results; those were discarded and re-run.

## Summary

| PR | Head → base | Size | Checks | Conflicts with this branch | Verdict |
|---|---|---|---|---|---|
| #388 `feature/kit-manifest-api` (draft) | → `main` | +1461/−80, 14 files | Many gates FAILURE (same gate set that fails on clean `main`) | 3 files, all generated/evidence (`.secrets.baseline`, `docs/GATE_EVIDENCE.toml`, `docs/REGISTRY.toml`) | Substantive and safety-conscious. Resolve evidence conflicts by regenerating; re-run gates. |
| #386 `feature/kit-console-identity` | → `main` | +361/−14, 10 files | Many gates FAILURE (same set) | 1 file: `frontend/src/store/index.ts` (also edited here for AI Hub nav) | Small. Needs a flow review: adds a governed-action panel to AI Core. Resolve the store conflict by hand. |
| #385 `codex/scale-concurrency-20261013` (draft) | → `arena/ba94b376-hopefx-ai-trading` | +1392/−122, 18 files | `component-proof` FAILURE; `Workers Builds` FAILURE; Snyk SUCCESS | 14 files, including `ai/memory/tiers.py`, `ai/tools/bus.py`, `api/safe_agent_platform.py`, `brokers/oanda_paper_clock.py`, `scripts/correction_register.py`, `docs/FRONTEND_COLOUR_DEBT.json`, `docs/ai/MASTER_OUTSTANDING.md` | Overlaps the same files this branch changed. Do not merge until rebased and reconciled. |

The gate failures on #386 and #388 match the failures on clean `main` that were
recorded earlier in this session (frontend, frontend-size-ratchet, coverage-gate,
correction-register, package-ownership). They are not introduced by those PRs.

## PR #388 — execution-kit manifest bridge

What it does, from the diff:

- `ai/job_runner_client.py` builds fixed job manifests for four kits (`report`,
  `backtest`, `walk_forward`, `monte_carlo`). Each has a pinned `kit_id`, handler
  digest, contract digest, artifact name, and parameters.
- A trust root is pinned in code: source repo, revision, tree digest, allowlist
  digest and fixture digest. `runner_commit` comes from the environment and is
  accepted only as a full 40-character lowercase SHA. The code says it does not
  normalise uppercase, short hashes or moving refs. That is the right behaviour.
- The live catalogue from the runner is compared with the pinned one, and the
  comparison fails closed if the trust root, kit list, runtime or `terminal`
  flag disagrees (`terminal` must be `False`).
- The runner URL and secret come from `AI_JOB_RUNNER_URL` and
  `AI_JOB_RUNNER_SECRET`, with an empty default. The client sends no secret to
  the browser (module docstring).
- The result provenance records `environment: "paper"`.

Points for the reviewer before merge:

1. `FIXTURE_SHA256` and `ALLOWLIST_SHA256` are hard-coded. Their values must match
   the runner repository at the pinned revision. The review did not verify them
   against the external repo (`HACKLOVE340/hopefx-ai-execution-kits`), which is
   outside this sandbox's allow-list.
2. `runner_commit` is read from the environment in some paths and passed as an
   argument in others. Check that every call site passes the pinned value rather
   than falling back to an unpinned one.
3. The PR changes `docker-compose.yml` and `deployments/docker-compose.hostinger.yml`.
   Check that the runner service stays disabled by default in both, consistent
   with the test `tests/unit/test_external_runner_remains_disabled.py`.
4. `.secrets.baseline` gained many entries. Those should be reviewed as real
   placeholders, not regenerated blindly, because `detect-secrets` allow-list
   pragmas are part of the hook.

## PR #386 — execution-kit identity in the Hub console

- Adds `GovernedActionPanel` to the AI Core page (`frontend/src/pages/AICore.tsx`).
  AI Core is admin-visible, not trader-facing, so this is not a trader AI page.
  It is still a visible UI change. The repo's rule is that major UI changes need
  `flow-prototype` approval before production implementation. Treat this as
  needing that approval, or confirm it is not major.
- Several new frontend tests: dead socket visibility, polling resume, watchlist
  TDZ, positions empty-vs-unknown. These are regression tests for real defects
  and are worth keeping even if the panel is reworked.
- Conflict with `frontend/src/store/index.ts` must be resolved by hand. This
  branch added the AI Hub entries there. Keep both sets.

## PR #385 — shared job liveness and support ownership

- Serialises support-ticket ownership (`support/tickets.py`) and adds shared AI
  job liveness and cancellation (`ai/jobs/runner.py`, `ai/jobs/store.py`). It
  adds Helm scale validation and a scale-concurrency workflow.
- Based on `arena/ba94b376-hopefx-ai-trading`, not `main`. It is 6,912 commits
  ahead of `main` and 1 behind, so it carries a long, separate history. Its
  merge into any line should be a deliberate choice.
- Conflicts with this branch in 14 files. The biggest risk is
  `api/safe_agent_platform.py` and `ai/tools/bus.py`, where this branch added a
  durable audit path and `require_durable_audit`. Both changes must be kept.
- `brokers/oanda_paper_clock.py` conflicts with this branch's F821 fix and restart
  reset. Keep both.
- `component-proof` is failing. Its log was not fetched in this pass.

## Recommended order

1. #386 first. It is the smallest. Get the `flow-prototype` decision on the AI
   Core panel, then resolve the one store conflict.
2. #388 next. Regenerate its evidence files on top of this branch, then check
   the runner trust-root digests against the external repository.
3. #385 last. It needs a rebase onto this branch with the durable-audit and
   paper-clock changes kept, and its `component-proof` failure investigated.

This walk did not run the PR test suites. The gate and test results above come
from the GitHub check rollup and from the conflict tests only.
