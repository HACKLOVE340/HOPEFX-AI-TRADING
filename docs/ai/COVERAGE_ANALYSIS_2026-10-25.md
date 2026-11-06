# Coverage analysis, 2026-10-25

**Question asked:** why is production test coverage low?

**Short answer.** The 70% gate is not measuring low coverage. It measures 21
packages, about 40% of the application's statements, and within those packages
coverage is high. The gap that matters is outside the gate: `api/`, `data_layer/`,
`security/`, `cache/` and the root modules, where a sizeable share of code is never
run by the unit suite. Nothing in the gate reports that gap today, so it looked
like good coverage.

## What was measured

Command: `pytest tests/unit -m "not slow and not e2e" --cov --cov-config=/tmp/cov_wide.rc`,
where `cov_wide.rc` is `.coveragerc` with `[run] source = .` and the same `omit`.
Result: **29,257 passed, 73 skipped, 1 xfailed, 0 failed**, in 2,370 s.

| Figure | Scope | Value | How obtained |
|---|---|---|---|
| Whole application | 974 files, 170,450 statements | **68.34%** (lines + branches) | measured, wide run |
| The CI gate's scope | 424 files | **79.83%** | reconstructed from the wide run's per-file data using the 21-package list and `omit` in `.coveragerc` |
| Share of statements the gate covers | | about 40% | `scripts/coverage_scope_report.py` |

Caveats. The wide run used `tests/unit` only. CI runs `tests/` with the same marker
filter, so CI's own number will be somewhat higher. The 79.83% is reconstructed,
not re-measured by the real gate, because a second full run was not needed to
answer the question. The CI gate is `--cov-fail-under=70`; it is still unchanged and
still passes.

## Where the gap is (wide scope, unit suite)

| Package | Statements | Missing | Covered |
|---|---|---|---|
| `api/` | 29,615 | 13,998 | 52.7% |
| `data_layer/` | 8,035 | 4,370 | 45.6% |
| root modules | 7,388 | 4,072 | 44.9% |
| `security/` | 5,576 | 2,823 | 49.4% |
| `charting/` | 1,446 | 1,008 | 30.3% |
| `cache/` | 1,708 | 952 | 44.3% |
| `payments/` | 1,872 | 871 | 53.5% |
| `notifications/` | 1,804 | 825 | 54.3% |
| `nocode/` | 1,000 | 610 | 39.0% |
| `utils/` | 1,415 | 603 | 57.4% |
| `risk/` (measured 94.0%), `ai/` 90.6%, `execution/` 88.1%, `brokers/` 87.8%, `ml/` 87.5% | | | 87–94% |

Forty files have no coverage at all (4,823 statements). The largest are
`cache/redis_manager.py` (398), `comprehensive_test_framework.py` (385),
`charting/nuclear_ai_chart_engine.py` (353), `analysis/patterns/pattern_detector.py`
(344), `nocode/ml_nodes.py` (282), `nocode/state_machine.py` (259), `forward_test.py`
(237), `security/vault.py` (227), `charting/websocket_server.py` (191) and
`social/advanced_copy_trading.py` (187).

The security-relevant ones are `security/vault.py` and `cache/redis_manager.py`.
`security/vault.py` now has a test file (`tests/unit/test_hsm_vault_software.py`,
7 tests, 49% of the file: the software path, not the hardware or cloud paths). It is
covered by a `GATE_EVIDENCE` entry, `vault_rejects_tampered_ciphertext`, verified by
injection on a copied tree.

## What was done in this change

- Added `tests/unit/test_hsm_vault_software.py` (7 tests, all passing).
- Added the `vault_rejects_tampered_ciphertext` gate entry.
- **Did not** change `.coveragerc`, the 70% floor, or the scope. The repository's own
  comment in `.coveragerc` says: if coverage drops, test the package that dropped,
  do not remove packages from the list or lower the floor. Widening the scope now
  would put the figure at 68.34%, below the floor, which is the trade the comment
  rules out.

## Owner decision

**Should the gate measure the whole application, and at what floor?**

1. **Recommended.** Keep the 70% gate on the current scope, and add `api/`,
   `data_layer/` and `security/` to `[run] source` one package at a time, each
   added only when its own measured coverage is at least 70%. Start with `security/`:
   the vault tests move it. This leaves the number honest at every step, and nothing
   is lowered.
2. Widen the scope now and set the floor at the measured value, 68%, then ratchet it
   up on each merge. Simpler to explain, but it lowers the floor the repository has
   committed to, which its own comment forbids. It needs an owner override.
3. Keep the scope and report only. Least work, but the gap stays invisible to the
   gate.

## How to reproduce

```
cp .coveragerc /tmp/cov_wide.rc  # then set [run] source = .
pytest tests/unit -m "not slow and not e2e" --cov --cov-config=/tmp/cov_wide.rc \
  --cov-report=json:/tmp/cov.json --cov-fail-under=0 -q
python scripts/coverage_scope_report.py
```

## Follow-up: measured modules and defects the tests found (2026-10-25)

Three modules that had no tests were given them, and the tests found real defects.
Coverage figures below are from `pytest` with `--cov` on these three modules only.

| Module | Before | After |
|---|---|---|
| `api/schemas.py` | 0% | 98.2% (`tests/unit/test_api_schemas_contract.py`, 11 tests) |
| `security/vault.py` | 0% | 56.6% (`tests/unit/test_hsm_vault_software.py`, 14 tests) |
| `cache/redis_manager.py` | 0% | 40.0% (`tests/unit/test_redis_cache_manager.py`, 16 tests) |

**Defects found and fixed**

1. **Cached DataFrames were never read back.** `_deserialize` passed the JSON string
   straight to `pd.read_json`, which in pandas 3 reads a string as a file path. Every
   cached market-data read returned `None` and missed silently. Fixed with `io.StringIO`.
2. **The vault could not decrypt its own data after a restart.** `_derive_key_software`
   drew a new salt on every start and wrote it to `salt.bin` but never read it back. A
   restarted vault derived a different key (`InvalidTag` on decrypt; reproduced).
   Fixed: the salt is read back when present.
3. **Passwordless vault regenerated its master key on every start.** Fixed: the
   persisted `master.key` is reused.
4. **`secure_erase` did not erase.** `bytes` are immutable, so the loop built new
   objects and the key stayed in memory. Fixed: the master key and cached KEKs are
   `bytearray`s zeroed in place. The docstring states the limit: copies inside the
   crypto library are not reachable.
5. **`rotate_keys` did not rotate keys.** A KEK is `HMAC(master, key_id)`, so clearing
   the cache changes no key material. The docstring claimed forward secrecy. The
   docstring is corrected, and a test pins that secrets still decrypt afterwards.

**Owner decisions (recommendations)**

- **Real master-key rotation.** Recommended: implement it as a re-wrap of every
  stored secret under a new master key, with a test. It touches stored credentials,
  so it needs explicit approval. Not done here.
- **Is the vault wired?** No production module imports `HSMVault`. Recommended: wire
  it into `security/key_manager.py` (which mentions it) once the fixes above are
  reviewed, or delete it. Its tests now prove what it does; nothing in production
  relies on it yet.

**Follow-up 2 (owner decisions 4 and 5, both approved as recommended):**

- `security/key_manager.py` now encrypts through `HSMVault`. The vault master is
  HKDF-SHA256 of `HOPEFX_MASTER_KEY`. Tokens are `v2:` envelopes. Legacy Fernet
  tokens still decrypt.
- Startup: the `key_manager` component is registered as required, right after
  `config`. Before this, the class had no production caller. Its production guard
  read `HOPEFX_ENV`, which no deployment sets (they set `APP_ENV`), so the
  "refuse to start without a key" check could never trigger. It now reads both.
- `KeyManager.rotate` and `APICredentialManager.rewrap_all` are real re-wraps and
  all-or-nothing. The old `rotate_key` swapped the key and re-encrypted nothing.
- The temporary development key was printed to the log. It no longer is.
- `scripts/gate_evidence.py --check` now resolves evidence for runtime-guard rows.
  Those rows were copied forward and never checked, so a broken reference passed.
- Gates: `production_key_refuses_to_start`, `root_key_rotation_is_all_or_nothing`.
  Both verified on a copied tree (guard reverted to `HOPEFX_ENV`: 4 tests fail;
  rotate made to skip bad tokens: 1 test fails).

**Safety control added:** `distributed_lock_refuses_a_second_holder` in
`docs/GATE_EVIDENCE.toml`, verified on a copied tree (removing `NX` fails two tests).

## Follow-up 3: `cache/` brought to 70% (2026-10-25)

Measured with branch coverage on the unit files that import the `cache` package
(`grep -lE "^\s*(from|import) cache(\.|\s|$)" tests/unit/*.py`), with
`/tmp/cov_wide.rc` and `--cov=cache --cov-branch`. The file set changes as tests are
added, so each row is a cumulative measurement on the set listed.

| Step | Files | `cache/` TOTAL |
|---|---|---|
| First measurement, after the market-data tests (includes `test_redis_client_policy.py` and `test_market_data_cache_write_through_and_warmer.py`) | 20 | 62.29% |
| + `test_redis_pool_singletons_and_borrow.py`, `test_stream_consumer_reprocess_pending.py` | 22 | 69.73% |
| + `test_redis_client_pipeline_and_lua.py` | 23 | **73.19%** |

Tests added: `test_market_data_cache_write_through_and_warmer.py` (15: write-through and
read-through, a failing store, warmer counts, background refresh stop),
`test_redis_pool_singletons_and_borrow.py` (19: TLS URL upgrade, pool and client
singletons, reset, borrow with one retry), `test_stream_consumer_reprocess_pending.py`
(11: poison-message dead-letter then ack, and ack even when the dead-letter write fails),
`test_redis_client_pipeline_and_lua.py` (16: pipeline batch, `pipeline_batch`,
`eval_script` EVALSHA, NOSCRIPT fallback).

Per module at 73.19%: `market_data_cache.py` 78.46%, `redis_client.py` 65.87%,
`redis_manager.py` 65.79%, `redis_pool.py` 96.90%.

Limits, stated plainly:

- The 70% figure is for this 23-file union. The full unit run can only add coverage,
  so it is a lower bound, but the full-suite number has not been measured on this branch.
- The earlier figure of 55.38% was from a different file set (33 files, not saved), so
  it is not comparable to the rows above.
- Still uncovered in `cache/`: the Sentinel and cluster connection paths in
  `redis_client.py` (lines 124–330), the `get_connection_mode` and `_get_or_create_fakeredis`
  branches, and the rate-limit and telemetry helpers in `redis_manager.py`.

## Follow-up 4: `security/` modules with production callers (2026-10-26)

Three modules that production code imports had no tests of their own.
Measured with branch coverage on the three new test files, `--cov-config=/tmp/cov_wide.rc`:

| Module | Before (wide run) | After | Tests |
|---|---|---|---|
| `security/llm_wrapper.py` | 0% | 100% | `tests/unit/test_security_llm_wrapper.py` (6) |
| `security/antivirus.py` | 0% | 37.4% | `tests/unit/test_security_antivirus_scan_and_quarantine.py` (14) |
| `security/global_fortress.py` | 24.5% | 42.3% | `tests/unit/test_security_global_fortress_actions_and_approval.py` (29) |

What the tests cover, and what they do not:

- **Fix approval gate.** `approve_fix` refuses an approve with no pending record (404), and
  the admin router refuses anonymous callers. Both are pinned. The gate is recorded as
  `fix_approval_requires_a_pending_record` in `docs/GATE_EVIDENCE.toml`. Both injections
  (removing the 404, and accepting any status) fail the 404 test on a copied tree.
- **Lockdown and actions.** Each action writes the Redis state it promises. Lockdown sets
  the flag and the block. A failing ArgoCD webhook does not undo the lockdown.
- **Quarantine.** Moves the file under the project root, is idempotent, and does not expose
  the OS error text.
- **Not covered:** the clamd and YARA layers of `antivirus.py` (lines 290–395, need the
  daemon or the rule files), the routes for scan and status, and the RL-agent loader in
  `global_fortress.py`.

**Observation, not changed here (owner input needed).** `approve_fix` marks a fix
`status: approved` even when the PR publish fails; the record then carries
`pr_status: error`. The approval is still recorded, and no PR exists. Whether an
approval with no PR should be recorded as approved is a product decision. The test pins the
current behaviour and the error is visible in the response. Recommended: store it as
`approval_failed`, so the approved list only holds fixes that reached GitHub.

**Not built: an operator entry point for root-key rotation.** `KeyManager.rotate` and
`APICredentialManager.rewrap_all` are implemented and tested, but nothing can run them
from an operator console. A CLI was considered and not written. The reason: rotation
re-wraps only the tokens it is handed, and no production code encrypts or decrypts through
the `key_manager` component today. The live secrets (`CONFIG_ENCRYPTION_KEY`, TOTP
secrets) are still under the Fernet path, which is item 4 and approval-gated. A CLI now
would rotate nothing live and would look like a working control. It should be built with
the item 4 migration, so the store list it rewraps is known and complete.

**Also verified this round:** `scripts/verify_skill_claims.py`: 54 claims checked, 0 stale.

## Follow-up 5: the five packages outside the gate, measured (2026-10-26)

The gate's `source` list (`.coveragerc`) leaves out `api/`, `data_layer/`, `security/`,
`cache/` and `charting/`. This follow-up measures them and tests two modules with
production callers. It does not bring any of them into the gate, because the gate's floor
still holds only with them out.

**Measurement.** Branch coverage, `--cov` on the five packages, on the 322 unit files that
import one of them (the method used in Follow-up 3). Unit marker `not slow and not e2e`.
Commit `83c17de` plus the two files added below.

| Package | Statements | Line coverage (this subset) |
|---|---:|---:|
| `api/` | 29,594 | 50.0% |
| `data_layer/` | 8,035 | 39.4% |
| `security/` | 5,517 | 57.3% |
| `cache/` | 1,709 | 75.1% |
| `charting/` | 1,446 | 46.4% |

**These are lower bounds, and the run was not green.** The subset run ended with 25 failed
and 74 errors, all in `support/`-importing and app-surface tests. `support.answering` is
present and `test_support_api.py` passes alone (39 passed), so the failures depend on
test order within the subset. The full unit suite passed on the same code without coverage
flags (29,419 passed, 0 failed). A green coverage run of the full suite has not been
measured, so no figure in this table is a gate figure.

**Tests added.**

- `tests/unit/test_nuclear_chart_engine.py` (23). `charting/nuclear_ai_chart_engine.py`
  had no test file, and `app.py` and `api/nuclear.py` call it on the live path. Covered:
  the singleton, broadcast callbacks (one raising callback does not stop the rest;
  removal is by identity), news injection (the unavailable-scorer refusal, recording,
  the 200-character truncation, and immediate broadcast only at the alert severity),
  the equity curve (drawdown, zero balance, cap), the gauge thresholds, and start/stop
  with a tick error. Every component getter is replaced, so nothing reaches a live service.
  Two injected defects were caught: a broadcast loop without the per-callback guard, and
  a drawdown measured against equity.
- `tests/unit/test_charting_indicators_math.py` (16). Known-answer tests for SMA, WMA,
  EMA (seed and smoothing constant), DEMA and TEMA (length and flat-series value), RSI
  (100 for rising, 0 for falling), Bollinger Bands (population standard deviation), OBV,
  and the indicator registry. Two injected defects were caught: the EMA constant
  `2/(p+1)` changed to `2/p`, and the OBV down-close sign flipped.

Alone, the two files raise `charting/indicators.py` from 31.4% to 43.2% line coverage, and
`charting/nuclear_ai_chart_engine.py` from no test file to 63.4%. Those figures are for
the two files alone, not added to the subset total.

**Gap, stated plainly.** Lifting the five packages to the 70% floor is roughly 46,000
statements of work. This follow-up adds a few hundred covered lines, measured per file
(the two figures above), and does not measure the total. The largest uncovered
blocks are `api/` (about 15,000 uncovered statements) and `data_layer/` (about 4,900).
Modules with production callers and no test file are the next targets:
`charting/websocket_server.py` (named in one test file only), `data_layer/validation.py`
(three tests, five callers), and `charting/nuclear_explainability.py` (0%).
`security/encryption.py` has no production caller at all, so it is not a target.

## Follow-up 6: the order dependency found, three real defects fixed (2026-10-26)

**The order dependency is a `sys.path` defect, now root-caused.** Follow-up 5 recorded
`No module named 'support.answering'` in subset runs without a cause. Three test files
(`tests/unit/test_backtesting_ext.py`, `tests/unit/test_execution.py`,
`tests/unit/test_validation.py`) inserted `Path(__file__).parent.parent`, which is the
`tests/` directory, at the front of `sys.path`. `tests/support/` is a package, so from
that point `import support` resolved to it instead of the top-level `support/` package,
and `support.answering` was missing. Reproduced: `test_backtesting_ext.py` then
`test_support_answering.py` gives **6 failed, 16 errors**; `test_support_answering.py`
alone gives **22 passed**. The three files now insert the repository root
(`parents[2]`), which is what they import from. `test_tests_dir_is_never_on_sys_path.py`
fails if any test module reintroduces the pattern, and passes after the fix. With the fix,
the same pair plus `test_support_api.py` gives **101 passed**.

**Defect: every failure in `DataValidator` was recorded and alerted twice.**
`validate_pipeline_input` and `validate_features` called `_record(result)` in the `except`
branch and again in `finally`. The history held two entries per failure and the Redis
alert was republished. Fixed by recording once, in `finally`.
`tests/unit/test_data_layer_validation_contract.py` pins this (both tests failed before
the fix). `data_layer/validation.py` coverage, measured with the pre-existing tests
alone, went from **42.40%** to **97.07%** with the new file.

**Defect: the nuclear WebSocket dropped every authenticated session.**
`charting/websocket_server.py` called `ws.accept()` in the endpoint and again in
`NuclearConnectionManager.connect`. The second `accept` is an ASGI protocol error. Measured
against a real uvicorn 0.54 server, the original module sent `auth_ok` and then closed the
socket (`ConnectionClosedError`). Server log: `RuntimeError: Expected ASGI message
"websocket.send" or "websocket.close", but got 'websocket.accept'`. The fixed module sends
`auth_ok`, then the snapshot, and stays open. The frontend (`useNuclearWS.ts`) consumes this
endpoint. From the code, a session that authenticated would be closed right after `auth_ok`
and the client would retry; this is inferred from the server and client code, not observed in a browser.

The same change fixes four smaller faults on this endpoint:

- The connection slot in the rate limiter leaked when registration failed, because the
  release sat inside a loop that the failure never reached. It is now released in a
  `finally` that covers the whole post-auth section.
- A JSON message that is not an object (an array, a number) raised `AttributeError` and
  dropped the session. It now gets an `INVALID_MESSAGE` reply.
- A non-string token raised before the `try` in `_validate_ws_token`. It is now refused.
- A non-numeric `vol`, `sentiment` or `n` raised `ValueError` and dropped the session. It
  now gets a `BAD_NUMERIC` reply, and non-finite floats are refused.

Fire-and-forget tasks in this module (the broadcast and the standalone engine's
`start()`) are now held in a module set through `_spawn`. asyncio keeps only weak
references to tasks.

`tests/unit/test_nuclear_ws_server.py` (32 tests) drives the endpoint through Starlette's
test client, with the JWT decode and the rate limiter replaced by fakes. Before the fix,
11 of its tests failed. Coverage of `charting/websocket_server.py` went from **0.00%** to
**92.22%** with the new file. The baseline (0.00%) was measured with the pre-existing tests alone.
The module is removed from the debt record in `docs/COVERAGE_UNMEASURABLE.txt`, as is
`charting/nuclear_explainability.py`, and `data_layer/validation.py` (97%).

**Module with no defect found: `charting/nuclear_explainability.py`.** It had 0% coverage.
`tests/unit/test_nuclear_explainability.py` (33 tests) pins the summary, the seven-step
trace, the severity tiers, the analogues, the feature ranking, the confidence breakdown and
the serialisation. Expected values are worked by hand from the formulas. Three injected
faults were caught: `exposure >= 0.3`, the exposure cap changed from 0.2 to 0.5, and the
analogue threshold changed from `>=` to `>`. Coverage is now **100%** of lines and branches.
The engine is reached through `NuclearAIChartEngine.inject_news_event` (called by
`connect_to_life.py`) and the snapshot path served by `api/nuclear.py`.

**Gate evidence.** Two `runtime_guard` rows are added to `docs/GATE_EVIDENCE.toml`:
`data_validation_failure_recorded_once` and `nuclear_ws_session_survives_auth`. Each was
verified on a copied tree by reintroducing the defect, with the named tests failing. The
checker resolves both references, and `scripts/gate_evidence.py --check` reports 41 of 41
proven, with 0 unproven.

**Partly fixed 2026-10-26, further fixed 2026-10-27 (was open: 47 fire-and-forget tasks).** The
unsafe pattern (`_t.add_done_callback(lambda _: None)`, which holds no reference to the task) was
found at 47 matches. Converted sites hold their task in a strong-reference set that the done-callback
discards from: a module-level `_HELD_TASKS` in most modules, or the engine's own `self._tasks` where
the engine already cancels its tasks on shutdown (`execution/async_engine.py`). Converted since
2026-10-26, each with tests: `connect_to_life.py`, `data/market_ingest.py`, `execution/async_engine.py`,
`brain/brain.py` (2 sites), `core/acceleration/__init__.py`, and the module-docstring example in
`data_feed/nuclear_streamer.py`. The ratchet in `tests/unit/test_background_task_references_only_fall.py`
is now 4, and the four matches that remain are `app.py` (2 sites), `trader_full.py` (1 site) and the
docstring example in `data/scheduler.py`. `app.py` cannot be measured by the per-module gate as things
stand: the gate pairs it with 217 test files and times out. `trader_full.py` measures 19%, and
`data/scheduler.py` 17%. Both need tests before conversion, because the gate refuses modules below 80%.

**Full unit suite.** `pytest tests/unit -m "not slow and not e2e"` on 2 CPUs, 31 minutes:
29,540 passed, 82 skipped, 78 deselected, 16 failed. The 16 failures were all in
`test_frontend_page_shell_ratchet.py`, and they were environmental: the checker refuses to run
without `frontend/node_modules/typescript`, which this sandbox lacked. After installing the
locked version (5.9.3, `--no-save`, lockfile untouched) the file passes, 19 of 19. The
`support/` tests that failed in subset runs pass in the full run. The run began before the
last WebSocket test additions and the formatter pass, so every touched file and the guard and
ratchet tests were re-run on the final tree: 476 passed, 9 skipped, 0 failed.

**Still open from this area:** `charting/websocket_server.py` now has a test file, but
`api/nuclear.py`'s HTTP routes are not covered by this follow-up. `data_layer/validation.py`
has five production callers; this follow-up tests the module, not those callers.
