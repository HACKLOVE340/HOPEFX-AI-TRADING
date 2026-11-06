# Open issue triage and remediation · 2026-10-30

This snapshot is for the session branch `arena/eeb9ce1b-hopefx-ai-trading`. It records all 14 issues open on GitHub at review time. Fixes on this branch do not change the default branch, so remote issues are not closed before the work is integrated. Attempts to post progress comments to the issues returned GitHub 403 `Resource not accessible by integration`; the issue records themselves remain unchanged. No issue or source branch was deleted.

## Code findings and local verification

| Issue | Finding on this branch | Action / evidence | Remote status |
|---|---|---|---|
| [#387](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/387) Replay empty-state/failure UX | Confirmed. The empty-state action left Replay; mutation failures were console-only; failed list reads looked empty. | Fixed in `frontend/src/pages/ReplayPage.tsx`: CTA opens the existing form, failed list has an alert/retry state, and mutation refusals are announced without losing the selected session. Added create/list/step/run/delete regression coverage. `pages_enterprise_new.test.tsx`: 29/29 pass; production build and TypeScript pass. All five frontend ratchets pass unchanged. No browser/API runtime proof claimed. | Open pending branch integration and browser/API proof. |
| [#327](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/327) TradeExecutor authorization exception | Already fail-closed in the current tree; exception returns rejected result before broker submission. | Verified along with router/OMS controls: `tests/unit/test_order_control_exceptions.py` and `tests/unit/test_trade_executor_comprehensive.py`: 91 passed. | Open pending branch integration. |
| [#329](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/329) Router/OMS authorization exception | Already fail-closed in the current tree; router returns rejected; OMS blocks authorization and human-approval exceptions. | Same 91-test focused run as #327. | Open pending branch integration. |
| [#323](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/323) Tailwind test token breaks build | Current width-contract tests use explicit class literals; no dynamic `var(${token})` class remains. | `frontend` typecheck + production build pass. | Open pending branch integration. |
| [#324](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/324) Repository-wide mypy | Still open. The invalid bare ignore is absent from `tests/unit/test_redis_tick_writer.py`, and the `# type:` prose parser stop in `ai/gateway/adapters.py` is corrected. The supported Python 3.11 / mypy 1.20.2 scan after the scoped-configuration fix and risk/utility follow-up (`mypy . --show-error-codes --no-error-summary --no-incremental`) exits nonzero with **3,714 errors across 643 files**, including **824 test-path diagnostics**. The prior 55,296-diagnostic count was inflated by `strict = true` leaking from a per-module override into global defaults; explicit per-module options removed that leak. This remains non-acceptance; see the latest follow-ups below. The latest scan reports zero errors across `charting/`, `data_feed/`, `data_layer/quotes.py`, `data_layer/validation.py`, `data_layer/cache/redis_store.py`, `data_layer/quality/engine.py`, `data_layer/calendar/engine.py`, `data_layer/stream/publisher.py`, `data_layer/tick_store.py`, `data_layer/orchestrator.py`, `data_layer/lineage/store.py`, `data_layer/microstructure/engine.py`, `data_layer/normalization/pipeline.py`, `data_layer/replay/engine.py`, `data_layer/replay/dukascopy.py`, `data_layer/aggregator/ohlcv_builder.py`, `data_layer/tests/validate_connections.py`, `data_layer/sentiment/engine.py`, `data_layer/feeds/gold/`, selected news/macro adapters, `brokers/prop_firms/`, `utils/disaster_recovery.py`, and the strict strategy targets. | Strict CI now covers the Redis writer, full `data_feed/`, orchestration, gold/news/macro adapters, the charting facade and nuclear chart engine/explainability/WebSocket modules, charting primitives, 15 strategy modules, selected data-layer quote/validation/cache/quality/calendar/stream/tick-store/orchestrator/lineage/microstructure/normalization/replay/Dukascopy/aggregator/sentiment-engine/validation-utility/type/scoring modules and strict cache JSON-decoder tests, and selected prop-firm connectors including FTMO the shared factory, and the disaster-recovery utility. No blanket ignores or gate loosening. | Keep open until the repository-wide acceptance criteria are actually met. |
| [#343](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/343), [#319](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/319), [#295](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/295), [#275](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/275), [#270](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/270), [#186](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/186), [#185](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/185), [#184](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/184), [#183](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/issues/183) Scheduled retrain failures | These nine alerts describe repeated production retrain failures, not nine distinct repository code fixes. The newest scheduled attempt found was run `40153055182` on 2026-10-25; GitHub reports its smoke job and failure-notification job failed in about two seconds with no steps, while the candidate retrain was skipped. Job logs could not be retrieved from the restricted runner-results host. | Cannot safely retrain or change production data/credentials from this branch. Requires account-level GitHub Actions runner/billing investigation and a successful, validated retrain. | Keep open until the owner restores Actions and the scheduled retrain succeeds; then consolidate/close duplicate alerts. |

### #324 follow-up — first bounded strict slice

The mypy target in `pyproject.toml` is now Python 3.11, the lowest supported runtime (`requires-python = ">=3.11,<3.13"`); the repository supports Python 3.11 and 3.12. A strict CI gate now covers `data_feed/redis_tick_writer.py` and `tests/unit/test_redis_tick_writer.py`, rather than leaving this path outside the typecheck job.

The slice replaces unparameterized payload/status/queue dictionaries with explicit `dict[str, Any]` types, describes the optional Prometheus counter/gauge surface with protocols so the no-op fallback remains compatible, validates decoded Redis JSON as an object, annotates every test method, and narrows optional values before use. It adds no type-ignore comments.

Verification on Python 3.11: strict mypy for both target files passed; the focused Redis tick-writer tests passed **35/35** (`pytest --confcutdir=tests/unit tests/unit/test_redis_tick_writer.py -q`); Ruff passed. The isolated test command used `--confcutdir=tests/unit` because this scratch environment does not contain the full application dependency set needed by root `tests/conftest.py`. Hosted CI was not triggered while the Actions runner issue is being handled by the owner.

The fresh repository-wide command `mypy . --show-error-codes --no-error-summary` still exits nonzero. Its 57,959 diagnostics showed that issue #324 remains a large, staged type-debt effort; they were not evidence of a passing global gate. Continue in small typed slices and keep the explicit Python 3.11 target.

### #324 follow-up — data-feed strict slice

Extended the CI strict gate to cover the full `data_feed/` package while retaining `tests/unit/test_redis_tick_writer.py`. The batch adds precise types for feed status/configuration data, task/history/cache collections, optional MT5 and WebSocket interfaces, and provider results; it also makes the YAML root and Polygon status-frame handling safe for unexpected decoded shapes. No blanket ignores were added and no existing checks were weakened.

Verification on Python 3.11: strict mypy for `data_feed/` and the Redis writer test passed; 11 focused feed-related unit modules passed **269/269** with `--confcutdir=tests/unit`; Ruff passed for `data_feed/`, the Redis writer test, and the Polygon protocol tests; `git diff --check`, workflow YAML parsing, and TOML parsing passed. A fresh repository-wide mypy run still exits nonzero: 56,506 errors across 2,096 files (47,328 test-file diagnostics), with zero errors in `data_feed/`. This run used an isolated environment with dependencies sufficient for the focused verification, not the complete CI lockfile, so its count is environment-sensitive. Hosted CI was not triggered while the owner handles the Actions runner issue; the changes remain local and unpushed.

### #324 follow-up — agent orchestration strict slice

Extended the strict CI slice to include `ai/agent/orchestrator.py` and its existing tests. Typed the read-only allocation helper's `steps` input, and removed the stale unused type-ignore from the data-feed fallback metrics. No behavior changes were introduced by this batch.

Verification on Python 3.11: strict mypy for `data_feed/`, `ai/agent/orchestrator.py`, the selected data-layer adapters, selected prop-firm connectors, and the Redis writer test passed; 52 orchestration/runtime tests passed. The latest repository-wide run still exits nonzero at 56,601 errors across 2,090 files (47,359 test-file diagnostics), with zero diagnostics in the strict-slice files. The isolated environment was sufficient for the focused checks but did not install the complete CI lockfile, so counts remain environment-sensitive. Hosted CI remains untriggered and changes remain local.

### #324 follow-up — data-layer and prop-firm adapter types

Extended the same strict CI command to cover four data-layer adapters and three prop-firm connector modules. The changes parameterize provider result dictionaries and server lists and correct method-local list annotations; the Prometheus fallback in `data_feed/multi_source_feed.py` now uses narrow metric protocols so both installed and unavailable Prometheus paths are typed without blanket ignores.

Verification on Python 3.11: strict mypy (run without incremental cache) passed across all strict-slice targets; 157 feed/news/orchestration tests and 12 selected prop-firm connector tests passed; Ruff passed. An attempted broader run of the entire broker-connector module had 16 failures because this isolated environment lacks `argon2`; those failures are environment-dependent and unrelated to the selected connector tests. Repository-wide mypy remains open at 56,601 errors; no hosted workflow was run.

### #324 follow-up — news and macro-feed strict slice

Extended the strict CI mypy slice with the news providers/manager and macro feeds (`yahoo_macro.py`, `imf_gold.py`, `cftc_cot.py`, `wgc.py`, `fred.py`, and `store_bridge.py`). Added provider-boundary and task collection annotations, repaired a generic async request-parameter mapping, and typed the WGC datetime index boundary before MacroStore injection. The WGC regression test verifies both accepted datetime indexes and rejection of non-date keys. No blanket ignores or reduced strictness were introduced.

Verification on Python 3.11: the expanded strict slice passed; Ruff passed for all strict-slice targets and the focused tests; the focused combined run passed **139 tests** (2 deselected by the explicit CFTC filter), with an additional prior targeted CFTC run passing **2 tests**. Macro bridge staleness/startup and singleton-task suites passed **30/30**. Repository-wide `mypy . --show-error-codes --no-error-summary` still exits nonzero: **56,568 errors across 2,081 files**, including **47,359 test-file diagnostics**. Diagnostics are zero in `data_feed/`, the fixed news and macro feed modules, `ai/agent/orchestrator.py`, and the other strict-slice targets. This is 24 fewer diagnostics than the 56,592-error pre-macro baseline in the same isolated environment; repository-wide acceptance remains unmet. Hosted CI remains untriggered while the owner handles the Actions runner issue; changes remain local and unpushed.

### #324 follow-up — gold, charting, and strategy strict slices

Extended the strict CI slice to include the gold-feed manager and Metals.dev adapter, chart templates/drawing tools/indicator library, and additional strategies (Bollinger Bands, MACD, RSI, pullback, and moving-average crossover). The gold manager now types its Redis and Prometheus boundaries, task/source collections, and circuit-state history without attaching undeclared state to provider objects. Chart return data and dynamic indicator calls have explicit types. Strategy signal inputs are typed; missing numeric values are narrowed before comparisons, with regressions proving MACD refuses a missing price and Bollinger refuses a missing previous price instead of emitting a malformed signal or raising `TypeError`. No blanket ignores or strictness reductions were added.

Verification: the complete expanded strict CI mypy command passed; the selected multi-area regression batch passed **528/528**; the strategy-extension/signal batch passed **139/139**; MA crossover/priority regressions passed **24/24**; the targeted CFTC filter passed **2/2**. Ruff and `git diff --check` passed. A fresh repository-wide Python 3.11 / mypy 2.4.1 run remains nonzero at **56,443 errors across 2,057 files**, including **47,352 test-file diagnostics**. The strict slice is green, but issue #324 remains open and repository-wide acceptance is not met. Hosted CI was not run; all work remains local on the active session branch.

### #324 follow-up — strategy foundations and brain

Added strict typing to `strategies/base.py`, `base_enhanced.py`, `manager.py`, `registry.py`, `dynamic_registry.py`, and `strategy_brain.py`. The strategy base now types its compatibility call forms, signal history, performance metrics, and lifecycle methods; the enhanced adapter narrows legacy symbol/timeframe values to safe string defaults; the brain explicitly marks the dynamic DataFrame-dispatch boundary and types its public result collections. Strict CI now covers these files too. No performance ledger values or source hashes were edited.

Verification: the expanded strict CI command passed; the strategy manager/base suite passed **278/278**, the enhanced adapter/MCC suite passed **89/89**, and the selected live-brain/strategy suite passed **147/147** with the ledger-integrity test deliberately excluded. Ruff and `git diff --check` passed. A fresh global mypy run remains failing at **56,358 errors / 2,051 files / 47,329 test diagnostics**; the strategy-directory count is down to **39**, with zero errors in the strict targets and gold/news/macro feed packages.

**Governance caveat:** the unfiltered `test_component_skill_weighting.py` run has one failure: the ledger-integrity assertion sees source-hash drift for nine edited strategy components and correctly voids their recorded weights until re-measured. I attempted an offline candidate measurement to `/tmp`, but the approved loader refused `data/XAUUSD_40Y.csv` before measurement: it contains one inverted bar, 236 rows with `high < open/close`, and 227 rows with `low > open/close`. The separate clamped file is a reconstruction (not observed prices), and the clean post-2020 window would change the existing eight-year protocol; neither was substituted. No candidate ledger was produced and the committed ledger was not altered. This evidence-based check remains unresolved until a valid, approved OOS measurement is available. This does not change the mypy result, but it is a separate unresolved test gate. Hosted CI remains untriggered; work is local on the active session branch.

### #324 follow-up — nuclear charting strict slice

Typed the nuclear chart engine's JSON-shaped chart state and callback/buffer data, the WebSocket server's message payloads and background coroutine tasks, and explainability input/output mappings. The charting package facade now retains lazy imports while exposing typed return/input contracts via `TYPE_CHECKING`. Added these modules and `charting/__init__.py` to the strict CI slice. No runtime behavior, trading logic, performance evidence, or ledger data was changed.

Verification: the expanded strict CI mypy command passed; charting, nuclear chart engine, WebSocket, and explainability tests passed **115/115**; Ruff, CI workflow YAML parsing, and `git diff --check` passed. A fresh repository-wide scan still exits nonzero at **56,284 errors / 2,047 files / 47,329 test diagnostics**. The `charting/` package now has zero diagnostics; the strategy package still has 39 diagnostics outside the 15 strictly checked modules. Issue #324 remains open and global acceptance is not met. Hosted CI remains untriggered.

### #324 follow-up — quote and validation boundaries

Added strict typing for shared quote serialization and dynamic price/broker adapter boundaries. In `data_layer/validation.py`, made the NumPy boolean-array boundary explicit and corrected a real sync/async mismatch exposed by mypy: the synchronous alert publisher previously called the async Redis factory without awaiting it, then silently swallowed the resulting coroutine attribute error. It now uses the documented synchronous Redis client. Added a regression proving failed validation publishes and trims the critical alert list.

Verification: the complete expanded strict CI mypy command passed; quote/data-layer summary tests passed **25/25** and validation/price-engine refusal suites passed **61/61** (including the sync Redis alert regression); Ruff, workflow YAML parsing, and `git diff --check` passed. The fresh global scan remains nonzero at **56,284 errors / 2,045 files / 47,335 test diagnostics**; charting, data feeds, and the two newly strict data-layer modules have zero diagnostics. Repository-wide acceptance remains unmet. Hosted CI remains untriggered.


### #324 follow-up — data-layer Redis cache boundaries

Typed `DataLayerRedisStore`'s injected Redis client, Prometheus counter/gauge surfaces, Redis URL constructor, pub/sub interface, and JSON-shaped cache methods. Cache reads now validate object payloads and numeric sentiment/macro maps before returning those declared shapes; memory metrics reject unexpected nonnumeric responses. Added strict unit coverage for JSON object and numeric-map decoding.

Verification: the expanded strict CI mypy command passed; the combined cache/orchestrator, canonical quote, and validation contract batch passed **90/90**; Ruff, workflow YAML parsing, and `git diff --check` passed. The fresh repository-wide scan still exits nonzero at **56,266 errors / 2,044 files / 47,335 test diagnostics**; `charting/`, `data_feed/`, and the selected data-layer cache/quote/validation modules have zero diagnostics. Issue #324 remains open and global acceptance is unmet. Hosted CI remains untriggered.


### #324 follow-up — data-layer quality and calendar engines

Added concrete types for the data-quality engine's rolling buffers and report history, and protocol surfaces for its labeled Prometheus counters, histograms, and gauges. The macro calendar engine now types its recurring-event schema, retained async task set, optional Redis client, and metrics surface; Redis clients are captured locally before use in executor callbacks so strict nullability checks are preserved. No scoring thresholds, calendar schedules, or risk policy values changed.

Verification: the expanded strict CI mypy command passed; the focused quality/model-quality and JSON-decoder batch passed **38/38**; Ruff, workflow YAML parsing, `git diff --check`, and a calendar import/helper smoke check passed. A fresh whole-repository scan remains failing at **56,244 errors / 2,042 files / 47,335 test diagnostics**; `data_layer/` still has 179 diagnostics outside the newly strict subset, and `charting/` remains at zero. Issue #324 is not complete. Hosted CI remains untriggered.


### #324 follow-up — Redis Streams publisher/consumer boundary

Narrowed optional Redis clients through an explicit runtime guard before dynamic stream API calls, including group creation, pending-entry reclaim, acknowledgements, and dead-letter publishing. Removed a now-unused import ignore; no blanket suppression was introduced. Added `data_layer/stream/publisher.py` to the strict CI command.

Verification: the expanded strict mypy command passed; existing publisher/consumer path tests passed **59/59**; Ruff, workflow YAML parsing, and `git diff --check` passed. The fresh repository-wide scan remains nonzero at **56,232 errors / 2,041 files / 47,335 test diagnostics**. `data_layer/` still has 167 diagnostics outside the strict targets; issue #324 remains open. Hosted CI remains untriggered.


### #324 latest verification after session-branch sync

The local remediation commit was rebased onto the newer remote session branch after a non-fast-forward push rejection; the remote work and local scoped commit are both retained. After the sync, the expanded strict CI mypy command still passes and the combined charting/quote/validation/cache/stream/quality test selection passed **318/318**. The new global scan remains failing at **56,256 errors / 2,042 files / 47,334 test diagnostics** (`/tmp/hopefx-mypy-current-final14.txt`); `charting/` and `data_feed/` remain at zero, while `data_layer/` has 167 diagnostics outside the strict targets. Hosted CI was not triggered.

### #324 follow-up — tick-store strict slice

`data_layer/tick_store.py` now passes strict mypy without suppressions, removing its previous 58 direct diagnostics. The strict CI slice now includes the tick store. Tick-store tests passed **54**, with **7** PostgreSQL integration tests skipped because no `PGHOST` server is configured; a new PostgreSQL-independent batch-insert test verifies commit uses the currently active connection after reconnect. Ruff, workflow YAML parsing, and `git diff --check` passed. The subsequent working-tree scan is **56,129 errors / 2,038 files / 47,336 test diagnostics** (`/tmp/hopefx-mypy-current-final16.txt`), including the preserved restored local edits; it remains far from acceptance. Hosted CI was not triggered.


### #324 follow-up — data-layer orchestrator slice

`data_layer/orchestrator.py` now passes strict mypy with no suppressions and is included in the strict CI command. A structural `_LineageRecorder` protocol types the intentionally injected news-lineage sink without creating a runtime dependency cycle. The focused orchestrator/news-sentiment/API-path selection passed **110/110**; Ruff and `git diff --check` passed. The current whole-working-tree scan remains nonzero at **56,129 errors / 2,038 files / 47,336 test diagnostics**; `data_layer/` is down to 80 diagnostics outside the strict slice. Hosted CI was not triggered.


### #324 follow-up — lineage-store strict slice

`data_layer/lineage/store.py` now passes strict mypy without suppressions, removing its previous 14 direct diagnostics; the strict CI command now covers this module. SQLite connection access is narrowed explicitly, query/queue payloads use typed mappings, and invalid local `ClassVar` annotations are removed. The focused lineage/orchestrator tests passed **24/24**, including a new temporary-SQLite round-trip test. Ruff and `git diff --check` passed. The latest working-tree scan is still nonzero at **56,116 errors / 2,038 files / 47,337 test diagnostics** (`/tmp/hopefx-mypy-current-final17.txt`); `data_layer/` has 66 diagnostics outside strict targets. The scan includes preserved restored local edits. Hosted CI was not triggered.


### #324 follow-up — microstructure strict slice

`data_layer/microstructure/engine.py` now passes strict mypy without suppressions, removing its previous 11 direct diagnostics; CI strict coverage includes the engine. The rolling queues and tick records are concretely typed, the session-day tuple is explicit, and Prometheus gauges use a minimal structural protocol. Focused data-layer summary, WebSocket broadcaster, and orchestrator tests passed **39/39**. Ruff and `git diff --check` passed. The latest working-tree scan remains nonzero at **56,105 errors / 2,037 files / 47,337 test diagnostics** (`/tmp/hopefx-mypy-current-final18.txt`); `data_layer/` is down to 55 diagnostics outside strict targets. The scan includes preserved restored local edits. Hosted CI was not triggered.


### #324 follow-up — normalization-pipeline strict slice

`data_layer/normalization/pipeline.py` now passes strict mypy without suppressions and is included in strict CI. The timezone path narrows to a concrete `DatetimeIndex`; resampling produces explicit DataFrames; validity masks and gap detection retain pandas Series types. The new focused normalization tests passed **2/2**. The broad `tests/unit/test_data_layer.py` run was environment-limited: **52 passed, 5 failed, 26 errors**, with the failures/errors caused by unavailable `fakeredis` and `aiosqlite` test dependencies (not this normalization slice). Ruff and the strict mypy slice passed. Whole-working-tree mypy remains failing at **56,097 errors / 2,037 files / 47,339 test diagnostics** (`/tmp/hopefx-mypy-current-final19.txt`); `data_layer/` has 45 diagnostics outside strict targets. Hosted CI was not triggered.


### #324 follow-up — replay-engine strict slice

`data_layer/replay/engine.py` now passes strict mypy without suppressions and is included in strict CI. Replay iteration uses a concrete `DatetimeIndex`; invalid synthetic `GoldTick(volume=...)` construction was removed, and feature replay now unpacks the documented `(feature_frame, target)` result and returns the frame. The new replay-engine tests plus existing replay router/forensic tests passed **42/42**. Ruff and `git diff --check` passed. The latest whole-working-tree scan remains failing at **56,093 errors / 2,037 files / 47,345 test diagnostics** (`/tmp/hopefx-mypy-current-final20.txt`); `data_layer/` is down to 35 diagnostics outside strict targets. Hosted CI was not triggered.


### #324 follow-up — OHLCV-aggregator strict slice

`data_layer/aggregator/ohlcv_builder.py` now passes strict mypy without suppressions and is included in strict CI. The custom-timeframe loop no longer reuses a variable with a different type; internal closed-bar history is a normal typed `deque`, while the public `get_closed_bars()` accessor explicitly returns a sliceable list rather than overriding deque's incompatible `__getitem__` contract. The focused builder tests passed **11/11**, including closed-history access. Ruff and `git diff --check` passed. Whole-working-tree mypy remains nonzero at **56,085 errors / 2,036 files / 47,346 test diagnostics** (`/tmp/hopefx-mypy-current-final21.txt`); `data_layer/` has 26 diagnostics outside strict targets. Hosted CI was not triggered.


### #324 follow-up — sentiment-engine strict slice

`data_layer/sentiment/engine.py` now passes strict mypy without suppressions and is included in strict CI. Article history and async tasks are typed, the injected lineage dependency uses a structural protocol, the Prometheus helper signatures are explicit, and optional sentiment scores are converted to `float`. Sentiment engine and FinBERT tests passed **85/85**; Ruff and `git diff --check` passed. The latest whole-working-tree scan remains nonzero at **56,076 errors / 2,035 files / 47,346 test diagnostics** (`/tmp/hopefx-mypy-current-final22.txt`); `data_layer/` is down to 17 diagnostics outside strict targets. Hosted CI was not triggered.


### #324 follow-up — Dukascopy-fetcher strict slice

`data_layer/replay/dukascopy.py` now passes strict mypy without suppressions and is included in strict CI. Timeframe aliases and async-fetch parameters are typed, the local hour list is no longer incorrectly annotated as `ClassVar`, and resampling constructs a DataFrame explicitly for pandas' overloaded aggregation stubs. Two focused timeframe/resampling tests passed **2/2**; Ruff and `git diff --check` passed. Whole-working-tree mypy remains nonzero at **56,070 errors / 2,035 files / 47,347 test diagnostics** (`/tmp/hopefx-mypy-current-final23.txt`); the only remaining `data_layer/` diagnostics are 10 in `data_layer/tests/validate_connections.py`. Hosted CI was not triggered.


### #324 follow-up — data-layer validation utility strict slice

`data_layer/tests/validate_connections.py` now passes strict mypy without suppressions and is included in the strict CI command, bringing `data_layer/` to **zero** repository-scan diagnostics. Redis construction uses the typed Redis client, router paths are read safely from heterogeneous route objects, timeframe cases are explicit, and the sync/async check lists are separately typed. Ruff and workflow YAML parsing passed. The validation utility itself was not executed because it performs environment-dependent network/service checks. The latest whole-working-tree scan is still nonzero at **56,060 errors / 2,034 files / 47,347 test diagnostics** (`/tmp/hopefx-mypy-current-final24.txt`); `charting/`, `data_feed/`, and `data_layer/` are at zero. Hosted CI was not triggered.


### #324 follow-up — FTMO connector strict slice

`brokers/prop_firms/ftmo.py` now passes strict mypy and is included in strict CI. Response JSON is checked as an object, async context-manager signatures and mapping types are explicit, and an order that supplies a stop-loss without an execution price is now rejected instead of reaching a runtime `None - float` failure during loss-limit validation. The focused prop-firm connector suites passed **329/329**; Ruff and `git diff --check` passed. The subsequent whole-working-tree scan is still nonzero at **56,037 errors / 2,032 files / 47,347 test diagnostics** (`/tmp/hopefx-mypy-current-final26.txt`); `charting/`, `data_feed/`, `data_layer/`, and `brokers/prop_firms/` are now at zero. Hosted CI was not triggered.


### #324 follow-up — shared prop-firm factory strict slice

`brokers/prop_firms/all_brokers.py` now passes strict mypy and is included in strict CI, clearing the last 16 prop-firm diagnostics. The factory registry is a typed callable mapping to concrete brokers; optional environment credentials are narrowed individually; async context-manager methods and JSON object responses are typed and validated. The focused prop-firm tests passed **329/329**; Ruff and `git diff --check` passed. The latest whole-working-tree scan remains nonzero at **56,017 errors / 2,031 files / 47,343 test diagnostics** (`/tmp/hopefx-mypy-current-final27.txt`), although `charting/`, `data_feed/`, `data_layer/`, and `brokers/prop_firms/` are at zero. Hosted CI was not triggered.


### #324 follow-up — disaster-recovery utility strict slice

`utils/disaster_recovery.py` now passes strict mypy and is included in strict CI, eliminating its previous 16 diagnostics without suppressions. Snapshot payload fields, backup lifecycle methods, and failover callbacks are annotated; optional `aiohttp` typing is retained through `TYPE_CHECKING` with postponed annotations. Its focused suite passed **16/16**; Ruff and `git diff --check` passed. The latest whole-working-tree scan remains nonzero at **56,017 errors / 2,031 files / 47,343 test diagnostics** (`/tmp/hopefx-mypy-current-final27.txt`); `charting/`, `data_feed/`, `data_layer/`, and `brokers/prop_firms/` remain at zero, but `utils/` still has 100 unrelated diagnostics. Hosted CI was not triggered.

## Documentation ownership debt

The 75 previously ownerless T2 registry entries were assigned to the repository account `hacklove340` at the owner's direction. `scripts/docs_registry.py --check` reports 0 ownerless T0–T2 entries. This satisfies the registry ownership requirement; naming subject-specific maintainers remains a separate organizational handoff, not silently inferred from the account-level owner.

## Verification snapshot

- Frontend build (`tsc --noEmit && vite build`): passed. Existing chunk-size and Vite config warnings remain non-blocking.
- Full frontend suite: 255 files, 3,493 tests passed before the final two new Replay regression cases; after those cases, the focused page-family suite passed 29/29. No test failures.
- Focused authorization Python suites: 91 passed.
- Documentation registry and freshness: 0 blocking. Metrics returned 0 drift after updating the three unowned-count claims.
- Whole-repository mypy is **not** a passing gate (details in #324 row); do not represent it as verified.

## Continuation verification · 2026-10-31

- Replay/#387: the new regression suite passes **7/7**; the full frontend suite now passes **256 files / 3,502 tests** after restoring the baseline-compatible dependency graph. Frontend `typecheck` and production build pass. The production CSS scan finds no literal `var(${token})` artifact.
- #323: frontend typecheck, full Vitest suite, and production build all pass on the final lockfile. The build retains existing Vite config, large-chunk, and ineffective dynamic-import warnings; none is fatal.
- #327/#329: focused authorization/control run passed **29 tests**; the full auth coverage file passed **11/11**. Fail-closed controls remain in place.
- Python test slices: ML/training selection **65 passed, 4 skipped**; Redis tick-writer tests **35/35**. The local retrain workflow smoke command and its `--verify-only` step passed using the cached 350-bar dataset and an isolated `/tmp` output directory. Smoke produced a candidate only; the report explicitly blocks the Sharpe/live gate and no model was promoted. No Actions workflow was triggered.
- Dashboard build passed (1,944 modules) and mobile app typecheck plus Jest passed (**7 suites / 30 tests**). Dashboard build output is generated in tracked `dashboard/dist/`; do not include those generated bundle changes in source commits.
- Security audit after applying only compatible, non-breaking updates reports zero high/critical findings in the three audited JavaScript manifests: frontend **20** total (2 low, 18 moderate), dashboard **10** (2 low, 8 moderate), mobile app **54** (5 low, 49 moderate). `follow-redirects` is locked at 1.16.2 in frontend/dashboard. A broader npm audit auto-fix altered `minimatch` compatibility and broke existing glob/a11y tests, so the frontend lock was restored and only the compatible `follow-redirects` patch retained; focused regression tests and the full suite then passed. Do not force major upgrades without compatibility review. The CI-lock `ecdsa` advisory remains unresolved upstream as previously recorded. The push response also reported **169 GitHub findings on the default branch** (11 critical, 71 high, 69 moderate, 18 low); local npm counts do not represent repository-wide Dependabot status.
- #324 remains unaccepted: the repository-wide Python 3.11 scan reports **55,304 errors across 1,989 files**, including **47,302 test diagnostics** (71,859 error/note lines in `/tmp/hopefx-mypy-full.log`). The two specific issue-body triggers are absent in the current tree: there is no `type: ignore` in `tests/unit/test_redis_tick_writer.py`, and the scan reports no NumPy Python-3.12 syntax incompatibility. The repository-wide acceptance criterion still fails; no broad ignore or gate weakening was added. Redis strict-slice tests pass, but the full global type debt remains.
- Full Python pytest completed locally in **41m21s**: **31,583 passed, 122 skipped, 1 xfailed, 10 failed**. The failures were triaged. One was the strategy-skill ledger correctly detecting source-hash drift in nine components; those weights remain void. An offline candidate measurement was attempted but the approved loader refused the raw 40-year cache for malformed OHLC bars; the clamped alternative is a reconstruction, and a clean post-2020 window would change the committed eight-year protocol. No candidate was produced and the ledger was not altered. Six job-runner contract tests were stale against the current pinned-commit/live-catalog fail-closed API; their mocks and assertions now exercise the current contract. The Redis correlation test's fake lacked the transactional pipeline used by `RedisJobStore`; it now models that interface. The package ownership test uncovered duplicate `[package.migrations]` / `[package.persistence]` TOML sections and an obsolete `core -> persistence` allowlist edge; those registrations were consolidated to the newer ownership metadata. The Python runtime-pin scanner's full-run failure coincided with an unraisable `KeyboardInterrupt` and AST recursion mismatch; its isolated file run passes **12/12**. After these repairs, the focused regression batch (correlation, job-runner contract, package ownership, Python-pin) passes **44/44**. The full suite was not rerun after these changes; the strategy ledger remains the known unresolved full-suite gate.
- The whole-repository mypy run remains nonzero at **55,304 errors across 1,989 files**, including **47,302 test diagnostics** (`/tmp/hopefx-mypy-full.log`). Hosted CI and scheduled retrain workflows were not triggered. Full CI dependency installation could not include `hdwallet` because `ed25519-blake2b` needs unavailable `Python.h`; other available dependencies were installed in the isolated venv.

### Continuation verification — 2026-10-31 final local pass

- **#387/#323 and frontend regression baseline:** after the R-91 voice ownership slice, the frontend suite passed **257 test files / 3,507 tests**; `npm run typecheck` and `npm run build` passed. Existing Replay repairs remain in the worktree. No authenticated browser/API canary is claimed.
- **R-91 adjacent capability:** implemented one owner lease shared by `useVoice` and `GovernedActionPanel`, stale async TTS guards, owner-scoped stop/unmount, an explicit one-shot control, unsupported-browser disabled state, and visible playback errors. Focused owner/hook/panel tests passed **38/38**; the panel test file passed **20/20** after the unsupported-state assertion. This is a native partial capability, not an upstream integration or device/browser canary; details are in `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`.
- Dashboard production build passed (1,944 modules); mobile app typecheck and Jest passed (**7 suites / 30 tests**). Generated `dashboard/dist` bundles are not source changes and are excluded from source commits.
- Fresh full non-live Python run: **31,359 passed, 116 skipped, 239 deselected, 2 failed** in 41m22s. The skill-ledger integrity failure is expected and remains unresolved: nine strategy source hashes have no safe remeasurement because the available raw OHLC file is malformed. The other failure was a 120-second correction-register subprocess timeout in the loaded broad run; isolated `tests/unit/test_correction_register_gate.py` passed **25/25** in 187s. The broad run is not reported as fully green.
- The prior whole-repository mypy 2.4.1 experiment was nonzero at **55,270 diagnostics across 1,987 files**, including **47,264 test-path diagnostics**. It was outside the `requirements-dev.txt` mypy `<2.0.0` range; see the supported-version recheck below for current #324 status.
- All 14 then-current GitHub issues were re-read. The local code repairs for #387, #323, #327, and #329 remain pending branch integration; #324 remains open. The nine scheduled retrain alerts still require owner-managed Actions/billing and a valid successful production retrain. No hosted workflow, PR, issue closure, live provider call, or trade was initiated.
- R-44–R-91 disposition review is recorded in `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`. Generated reports remain **43 substantive / 48 static-only / 0 missing**. Static acceptance remains **0 pass / 15 unknown** without a runtime base URL. No external canary is promoted.

- Reference-matrix tooling follow-up: the default generator now falls back to the tracked measured register when the uploaded catalogue is absent, parses only its primary R-01–R-91 table, deduplicates repeated legal-table IDs, and refuses an empty catalogue. `tests/unit/test_ai_platform_evidence_report.py` passed **5/5**; the touched script/test mypy slice and `py_compile` passed. Default regeneration reports **91 total / 43 substantive / 48 static-only / 0 missing**; the refreshed runtime acceptance artifact remains **0 pass / 15 unknown**.

### #324 supported-toolchain recheck — 2026-10-31

- Ran the repository-wide scan with Python **3.11.2**, mypy **1.20.2** (within `requirements-dev.txt`'s `>=1.14,<2.0` range), the hash-locked CI dependency set, and declared Redis/PyYAML/Pandas stubs. Two native-extension packages (`hdwallet`, `ed25519-blake2b`) were excluded because `Python.h` is unavailable in the sandbox.
- `mypy . --show-error-codes --no-error-summary --no-incremental` completed analysis but exited **1**: **55,296 diagnostics / 1,988 files / 47,258 test-path diagnostics**. The global acceptance criterion remains unmet; do not close #324 or weaken gates.
- The issue's initial parser triggers are absent in this supported run: target Python is 3.11; `tests/unit/test_redis_tick_writer.py` has no bare `type: ignore`; no NumPy Python-3.12 syntax error appears. The Redis tick-writer unit suite passes **35/35** and that test file has no direct diagnostics in the global log. Running mypy on that test file still reports errors from imported project modules, so it is not presented as an isolated green mypy slice.
- No blanket ignores, broad source/test exclusions, or `ignore_errors` overrides were added. The remaining annotation and contract debt is still substantial and requires scoped, tested remediation rather than suppressing diagnostics.

### #324 follow-up — scoped strict configuration and expanded CI gate

Supported mypy 1.20.2 exposed a configuration defect: `strict = true` in the `risk.analytics` per-module override was leaking strict settings into global defaults. Replaced it with explicit per-module strict options, kept the existing decorator exception, and added `tests/unit/test_mypy_strict_override_is_scoped.py` to prevent the leak from returning. The exact risk-analytics strict command passes; the expanded CI strict-slice target list also passes with zero diagnostics.

The expanded slice uncovered and fixed five issues: weighted-return aggregation now has a Series start value; the lazily-loaded MacroStore accessor is typed; MTF bars are timestamped `Series` values accepted by `MTFFusionStore.push_bar`; authorized-scan tick DataFrames are converted to records rather than iterated as column labels; and the optional aiofiles import is typed. Added `types-aiofiles` to both `requirements-dev.txt` and the CI typing install. The macro overlay uses positional column positions to preserve last-row behavior, including duplicate labels.

Verification: focused risk, signal-engine, router-registry, disaster-recovery, signal status/function/market-data suites passed **334/334**; the scoped-mypy regression passed **2/2**; Ruff and `git diff --check` passed. The fresh full scan is still nonzero at **3,750 diagnostics / 658 files / 824 test-path diagnostics** (mypy 1.20.2, Python 3.11.2, CI dependency set plus declared stubs). That is a 93.2% reduction from the 55,296-diagnostic pre-scope run, not a passing global gate. Issue #324 remains open; no hosted workflow, PR, runtime/provider call, broker canary, or live trade was initiated.

### #324 follow-up — risk, security, and utility diagnostics

The supported full scan now has **zero direct diagnostics in `risk/`**, after fixing circuit-breaker Redis typing and missing-symbol refusal, FIA malformed self-trade and missing-symbol handling, the risk orchestrator's propagation to the canonical sizing field and redundant deque trimming, and the halted factor-scaling result. Utility follow-ups fixed audit-event list handling, disabled-auditor return typing, log-directory creation, optional regex groups, and several small config/telemetry/import annotations. Regressions cover these fail-closed and serialization behaviors. No broad ignore or global strictness relaxation was introduced.

The changed source modules pass a combined supported mypy check; targeted test runs passed (**194**, **148**, **98**, **182**, **34**, **25**, and **1** tests across overlapping selections); Ruff and `git diff --check` passed. The latest full mypy scan exits nonzero at **3,714 diagnostics / 643 files / 824 test-path diagnostics**, a further 36 fewer than the previous 3,750-diagnostic scan. Issue #324 remains open; global acceptance is not claimed and hosted CI was not triggered.

### #324 follow-up — optional acceleration and tracing slice

Removed a stale torch inheritance ignore by using the existing type/runtime base abstraction for `QuantizedTransformer`; both the static stub and the runtime optional-module base now declare the `to`, `eval`, and call behaviors used by inference. Removed an obsolete Jaeger import ignore and typed the selected OpenTelemetry sampler against the shared `Sampler` base. The changed modules pass focused mypy and Ruff; the acceleration/tracing regression selection passed **84/84** (the final type-only stub change preserves runtime behavior).

The latest Python 3.11 / mypy 1.20.2 full scan still exits 1 at **3,706 diagnostics / 639 files / 824 test-path diagnostics**, five fewer than the preceding run. The repository-wide gate remains unaccepted; issue #324 stays open and hosted CI was not triggered.

### #324 follow-up — authorized-scan approval gate

Added an `ApprovalRecord` type throughout the two-person, expiring, single-use scan approval state machine and added a dedicated strict mypy step for `security/authorized_scan/approvals.py`. `consume()` now narrows a missing approval explicitly before state mutation; its regression confirms the refusal does not persist anything. The new exact strict mypy gate passed, the authorized-scan tests passed **39/39**, Ruff and workflow YAML parsing passed. The latest global scan remains nonzero at **3,706 diagnostics / 639 files / 824 test-path diagnostics**; hosted CI was not triggered, and issue #324 remains open.

### #324 follow-up — authorized-scan runner and anomaly slice

`runner.run_scan()` now explicitly refuses a missing approval before dereferencing it or writing a run record; the regression checks the run store remains unchanged. The scan anomaly module now has concrete row/section mapping types, typed per-symbol provider closures, and a strictly typed unmeasured result when no symbols are requested. The CI strict mypy step now covers `approvals.py`, `runner.py`, and `anomalies.py` together, and the exact command passed. Authorized-scan and anomaly tests passed **56/56**; Ruff, CI YAML parsing, and diff checks passed. The fresh global scan still exits 1 at **3,697 diagnostics / 637 files / 824 test-path diagnostics**. Issue #324 remains open; hosted CI was not triggered.

### #324 follow-up — async analyzer visitor

`security/code_analyzer.py` now declares a correctly typed `visit_AsyncFunctionDef(ast.AsyncFunctionDef)` rather than aliasing the synchronous visitor (whose narrower callable signature conflicted with `ast.NodeVisitor`). The existing check and recursive traversal behavior is preserved. The analyzer passes strict mypy and is added to the strict security typing gate; analyzer-focused tests passed **68/68**, with Ruff and workflow YAML parsing passing. The latest full scan is still nonzero at **3,696 diagnostics / 636 files / 824 test-path diagnostics**. Issue #324 remains open; hosted CI was not triggered.

### #324 follow-up — vault key lifecycle and security typing

`HSMVault.initialize()` now uses a local `bytes` value through source selection/validation and converts to a mutable buffer once, preserving in-place secure erasure. Persisting a generated key passes it explicitly to `_save_master_key()` rather than relying on not-yet-initialized instance state. Missing YubiKey slot and erased/uninitialized vault-key paths refuse explicitly; `KeyManager` now has a non-empty key-store-path fallback. Removed stale mypy ignores on optional YARA/ClamAV/AWS/Azure and global-fortress imports where installed type information suffices; no providers were called. The combined security-focused tests passed **94/94**, with **1 additional test skipped**; targeted mypy, Ruff, and diff checks passed. The latest full scan remains nonzero at **3,680 diagnostics / 632 files / 824 test-path diagnostics**. Issue #324 remains open; hosted CI was not triggered.

### #324 follow-up — synchronous security test scanner

The scanner's five synchronous Redis operations now use the explicit `get_sync_redis_client()` alias instead of receiving a coroutine from the async factory. A fake-client regression covers cached index reads and writes, stats enrichment, and run history without making an external Redis connection. Cached JSON is now accepted as an index only if its root is an object, otherwise normal fallback behavior applies. Added `security/test_scanner.py` to the strict security typing target; the five-file exact command passes. Related scan/anomaly tests passed **57/57**; a separate diagnostics/feed/dead-file suite passed **63/63**. Ruff and workflow YAML parsing passed. The latest full scan remains **3,670 diagnostics / 629 files / 824 test-path diagnostics**, exit 1; issue #324 remains open and hosted CI was not triggered.

### #324 follow-up — history secret scanner and branding ignore

Typed the history secret scanner's path/hit collections and separated its bytes line from the earlier text loop variable; added it to the strict CI security mypy command. The history scan was deliberately not run because an unfiltered scan can print real secret context. Removed one stale `type: ignore` from `BrandTheme.from_dict()`; its focused tests passed **5/5**. Six-file strict security mypy, Ruff, CI YAML parsing, and diff checks passed. The fresh global scan remains nonzero at **3,665 diagnostics / 627 files / 824 test-path diagnostics**; issue #324 remains open and hosted CI was not triggered.

### #324 follow-up — capability registry and no-code graph

Typed the no-code node taxonomy to its actual `dict[str, list[dict[str, Any]]]` structure, and typed capability `_c()` layer/state inputs with the existing Literal/State aliases. Removed the now-unused argument ignore and a `Final` claim on a registry binding that is intentionally replaced during module construction (the resulting object remains a tuple). Added both files to a separate strict CI target; its exact command passed. Graph-validation, capability-consumer, and orchestration suites passed **205/205**, with Ruff, workflow YAML parsing, and diff checks passing. The latest full scan remains nonzero at **3,660 diagnostics / 625 files / 824 test-path diagnostics**; issue #324 remains open and hosted CI was not triggered.

### #324 follow-up — static audit script typing

`frontend_page_walk.py` now separates regex matches from route component names and uses `Route`/`PageRow` TypedDicts. `static_reference_audit.py` now models catalogue rows with a `CatalogueItem` TypedDict, preserving the parsed integer type through report generation. Both are covered by a dedicated strict CI mypy command; exact strict check, Ruff, workflow YAML parsing, and diff checks passed. The audit scripts themselves were not run for this type-only patch. The latest full scan remains **3,657 diagnostics / 623 files / 824 test-path diagnostics**, exit 1; issue #324 remains open and hosted CI was not triggered.

## Open-issue checkpoint — local fixes versus hard blockers (2026-10-31)

- **#323:** installed frontend dependencies from the lockfile; production build passed (`tsc --noEmit` plus Vite), full frontend suite passed **257 files / 3,507 tests**, and the built CSS has no `var(${token})` output. Vite's chunk/config diagnostics were warnings, not build failures.
- **#387:** Replay empty-state/failure suite passed **7/7**, and ReplayPage cases in `pages_enterprise_new.test.tsx` passed **13** (16 unrelated tests skipped); full frontend suite/build also pass. The existing UI has retryable list failures and accessible action failures. No real browser/backend API canary was run, so this is not a runtime-complete claim.
- **#327/#329:** existing authorization exception handling in the executor, SmartRouter, and OMS returns rejection/False before broker work or state transition. Focused executor/router/OMS regressions passed **94/94**. No live broker call was made.
- **#324:** full supported mypy remains **3,657 diagnostics / 623 files / 824 test-path diagnostics**; still open.
- **#183/#184/#185/#186/#270/#275/#295/#319/#343:** read-only workflow metadata shows repeated full-training or model-integrity failures; same-run smoke checks passed. Log retrieval failed (Actions logs endpoint EOF/HTTP 410), so the root exception is not available. These require appropriate historical provider data and an owner-authorized, credit-available retrain. No workflow was rerun, no model artifacts were changed/promoted, and no production model update is claimed.

All 14 currently open issues were enumerated. No issues were closed, no PR was created, and no hosted CI, billed retrain, live broker call, or provider canary was triggered. The local issue fixes still require integration; issue #324 and the scheduled retrain failures remain unresolved.

### #324 follow-up — SQLAlchemy model typing and retrain-contract verification (2026-10-31)

- Replaced the dynamically inferred SQLAlchemy declarative base with SQLAlchemy 2's typed `DeclarativeBase`; the project already requires SQLAlchemy 2.0+. Added `Mapped[...]`/`mapped_column` for the model's custom enum columns and encrypted TOTP secret, preserving their existing nullable/schema behavior. Added precise casts at JSON text decoding sites and removed stale database-encryption ignores. Migrated-schema and database regression suites confirm the schema contract remains unchanged.
- Mypy passes with zero diagnostics for `database/models.py`, `database/user_models.py`, and `database/encryption.py`. The freshly rerun repository scan still exits 1, but fell from **3,657 to 3,541 diagnostics** across **623 files**, including **821 test-path diagnostics**. This is a bounded reduction, not repository-wide acceptance; issue #324 remains open.
- Database/schema/trade-side/TOTP/encryption and retrain workflow-contract selection passed **225 tests, 10 skipped**; related approval/database/department/money/superadmin/tick-quality selection passed **246 tests, 1 skipped**. The second batch covered the type-driven test annotations; the optional HD-wallet module is skipped because its runtime dependency is not installed. Ruff, Ruff format checks, and `git diff --check` pass for the changed Python files.
- The retrain implementation's workflow-output, data-source, OOS-split, model-integrity, and registry-protection unit tests passed **86/86** in a dedicated run. This is local contract evidence only: no full-data training, Actions workflow, provider download, model promotion, or live runtime evidence was used. Historical failures still cannot be diagnosed without their unavailable logs and owner-authorized data/credit.

### #324 follow-up — async database pool metrics typing (2026-10-31)

- Typed the selected SQLAlchemy pool class and restricted queue-stat sampling to `QueuePool` instances; the prior path called nonexistent `invalidated()` on `Pool`, where the best-effort exception handler silently abandoned the update. The existing `invalid` metric now increments from SQLAlchemy's actual `invalidate` event rather than an unsupported pool method.
- Focused mypy on `database/async_connection.py` and its regression test passes. The pool-event, DSN parsing, and selected async-pool tests passed **25/25**; Ruff/format/diff checks passed. No database server was contacted; invalidation was dispatched synthetically against an isolated engine.
- Fresh full scan: **3,536 diagnostics / 622 files / 821 test-path diagnostics**, exit 1, down 5 from the preceding 3,541 run. #324 remains unaccepted; the rest of the global typing backlog is still substantial.
