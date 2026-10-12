# Local AI capacity and operator task review

Original local proof was based on `main` at `c41c2f14`. The changes are now adapted onto
`feature/unsloth-local-model-import` at `e04b3102`, which has eight unique
commits and diverged from `main`. Validation below was repeated on the adapted
selected-file snapshot; deployment and live model inference remain unverified.

## Behavior

- Generation capacity remains 4 by default. `HOPEFX_AI_MAX_CONCURRENT` accepts
  1 through 24, with invalid values falling back to 4. Restart to apply it.
  Gateway authorization, provider selection and spending controls remain in force.
- Read-only orchestration shares a process-local pool: 24 worker reservations
  and 16 waiting slots. Reservations include dispatch time. These are not global
  limits across server processes or replicas. Generation capacity is separate.
- A timeout cannot stop an already running Python tool. Its reservation remains
  held until it physically returns; queued timed-out work is cancelled.
- Both orchestration entry points require an explicit boolean `allowed=True`
  before accepting tool output. Failed or refused work is incomplete evidence.
- Supervisor lists and six task mutation routes require creator ownership.
  Legacy tasks without ownership are hidden/refused. This intentionally also
  prevents an administrator from acting on another operator's task through these
  routes; it does not claim platform-wide authorization coverage.
- Optional `auto` generation routing chooses `fast` for narrow rewriting tasks
  without consequential keywords, otherwise `reasoning`. Explicit roles remain
  unchanged. This heuristic does not establish cost or latency savings.
- Agents & Teams shows operator jobs and stored task status. Missing capacity
  and graph measurements remain unavailable. Generation jobs interrupted by a
  restart have a distinct label. Other existing dashboard placeholders are
  outside this change; no claim is made that every dashboard value is measured.

## Executed evidence

Python 3.12, no provider credentials or broker calls:

```bash
python -m unittest discover -s tests/unit -p 'test_read_*.py' -v
```

All 15 tests passed. The suite exercises actual worker threads and the real orchestration graph with
a fake ToolBus. API scope tests execute extracted route bodies with mocked rate
limiting; they do not exercise HTTP, authentication middleware or storage.

Observed: 24 physical workers started; 16 submissions waited; the 41st was
refused; peak physical concurrency was 24. Waiting cancellation freed capacity,
running cancellation did not, and exception completion returned capacity.
Timeout retained the blocked worker's reservation and cancelled its waiter.

Failing-first comparison: the refusal-reporting and task-list privacy tests both
failed against unchanged base sources, then passed against this change. A copied
pool with waiting capacity deliberately increased to 17 failed the saturation
test because the 41st submission was accepted. Working sources were untouched
by those baseline/mutation runs.

## Limits

This workspace has a selected-file snapshot verified against the target branch
blob hashes. Unchanged blobs are not available locally. GitHub builds the commit
on the target branch tree, preserving its other files; this is not a full
runtime environment.

Full pytest, ruff, mypy, TypeScript checks, frontend build, browser inspection,
provider/broker integration and production readiness are unverified here. The
gate evidence command is attempted on this selected snapshot; missing unrelated
scripts/tests prevent a repository-wide clean result. New evidence references
are checked separately without presenting that as a full ledger pass.

Before any push, run the repository's complete checks in a full checkout with
its declared dependencies. This commit enables no live trading and makes no
claim that increased capacity resolves billing failures.
