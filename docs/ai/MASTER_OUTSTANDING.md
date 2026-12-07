# What is left to build, fix or pick

**Tier:** T2 — canonical reference · **Owner:** hacklove340 · **Status:** living; §B baseline measured 2026-09-08; dated evidence continued through 2026-10-10

> **Updated the same day** when the complete Group 4 document (Volumes I–XX)
> arrived. What it changed is in §F. It did not shrink this list; it added two
> constitutional Articles, one new High item, and one new control.

This is the single place that answers "what is outstanding". It has two halves and
they are not equally trustworthy, so they are separated:

* **§A — Decisions only the owner can make.** 25 of them; A32 (2026-12-07) records the owner's merge order, community, chat-model, presence and housekeeping decisions; A31 (2026-12-06) records the owner's merge, order-safety, research and approval decisions and the open work they leave; A30 (2026-12-04) lists, in one place, every decision open at the usage-limit handover; A29 (2026-12-04) records the owner's storage-volume decisions, A28 (2026-12-04) records ten owner decisions taken that day, A27 (2026-11-17) is open as this is written, and the last three decided were A6, A16 and A17 on 2026-10-24. Nothing below them
  moves until they are picked, and each is stated with what it costs either way.
  This read "Four of them" until 2026-09-13, when there were already seventeen —
  a reader who trusted it would have believed the owner's queue was a quarter of
  its real size. `scripts/doc_metrics.py --check` now counts the `### A<n>.`
  headings and blocks on the difference, so it cannot drift again. The numbering
  is not contiguous: A2 and A3 no longer appear.
* **§B — Work.** Ranked, with the measurement behind each item.

> **The numbers in §B go stale.** They were measured on 2026-09-08. Re-run
> `python scripts/backlog_report.py` for the current ones — that command reads
> the registries, the specifications and the code, and its answer is always
> today's. A list typed into a message is wrong the moment somebody acts on it.
> This document holds the *shape* of the backlog; the report holds the numbers.

---

**Fixed 2026-11-03: the council votes on all nine departments, and two panels stopped lying about why.** The AI council screen reported six departments as "measured, no council rule yet" and three as unmeasured. Both halves were wiring defects, and both are closed:

* **Six departments had readings and no rule.** Only `scan_secrets` was interpreted, so Risk & Compliance, System Ops ×3 and Memory were counted and discarded and the synthesis ran over three readings out of nine. All nine actions now carry a rule with a stated, overridable ceiling (`COUNCIL_*_CEILING_PCT`). Unavailable or shape-less readings stay `unknown`; none defaults to `clear`.
* **Markets & Execution was unreachable by construction.** `query_broker_status` never read the broker `init_broker` installs on `app_state`, so a connected paper broker answered `broker_unavailable`. It now reports connection and mode.
* **Data Ops was looking in the wrong place.** It read an `app_state` attribute nothing sets and declared the process blind, while `data_layer/quality/engine.py:dqe` — the singleton the feeds validate into — held the per-source health. `stale_sources` also read a key the engine never emits (`stale` for `is_alive`), so it always answered "nothing is stale".
* **Twelve live capabilities had a real importer and no consumer registration** (84 → 72 unknown reachability). Registered by verified import, re-checked by AST in `tests/unit/test_capability_consumers.py`.

**Fixed 2026-11-03 (second pass): reachability is measured for all 233 rows — 229 `pass`, 4 `not_applicable`, 0 `unknown`, 0 `fail`.** The 47 residual rows were not one defect but three, and each was closed on its own terms. None was downgraded; no row's declared state changed; no check was loosened.

* **Thirty-six rows cited a table instead of the function production calls.** `modes.*` cited `modes.ts:market_analyst` while `PresencePanel` imports `readMode`; `workspace.priority_tiers`/`load.background_collapse` cited `SPAN_BY_PRIORITY`/`COLLAPSE_ABOVE` while `PresenceStage` imports `place`; `load.cross_surface_summary` cited `RELATIONS` while `PresencePanel` imports `summarise`; `voice.*` cited the dictionaries while `useVoice` imports `pronounce`/`readVoicePreferences`; `a11y.contrast_measured` cited `contrastRatio` while `SurfaceView` imports `surfacePalette`; `a11y.screen_reader` cited `LiveRegionRegistry` while `PresenceCore` imports `liveRegions`; the `jobs.*` family cited `JobRunner`/`DEFAULT_MAX_CONCURRENT`/`RedisJobStore`/`DelegationLedger` while production imports `get_runner`, `QueueFull`, `build_from_env`, `run_isolated`, `get_ledger`; `monitor.quiet_hours` cited `QuietHours` while the department imports `decide`; `memory.*` cited `RELATIONS`/`ForgetResult` while production calls `graph.edge_count` and `governance.forget`; `sec.secrets` cited `register_known_secret` while the gateway imports `scan_output`; `perf.latency_measurement` cited `record_call` while `ai/gateway/client.py` calls `audit.record_high_impact_call`; `improve.vault` cited `FLOOR` while three improve modules call `protected.review`; `trading.broker_status` cited a package while `hopefx_engine.py` imports `OrderLifecycleManager`. The capability was reached; the citation named the implementation instead of the entry point. `docs/ai/CAPABILITY_CALLER_INSPECTION.md` carries the full table.
* **Two checker blind spots, closed by reading the code rather than by relaxing the rule.** `imports_locator()` now resolves relative imports (`from .runner import …`, `_package_of`/`_resolve_relative`), and follows exactly one package re-export hop (`from ai.debate import analyse_trade`, `_reexports`) because that is how `ai/debate`, `ai/vault`, `ai/notify` and `execution` present their API. `_self_reach()` recognises a route-decorated handler as reached (`vision_interpret` has served `POST /vision/interpret` since D6 and was called dead because nothing in its module wrote its name twice). The hop is capped at one and the decorator list is the router's own (`get`/`post`/…), so neither can make a capability reachable by definition.
* **The rows that genuinely had no production caller were wired, not relabelled.** `ai/departments/markets_execution.py` gained `shadow_place_order`/`shadow_cancel_order` tools over `ai/execution_shadow` (which imports no broker and no OMS), closing `sec.execution_controls`. `POST /api/safe-platform/supervisor/trade-argument` renders `analyse_trade` at a caller-chosen `explain` register and correlates an optional move, closing `trading.thesis_counter`, `trading.explainability`, `trading.correlation` and `core.adaptive_depth` — the depth module had been re-exported and never called. `ai/agent/orchestrator.py:track` now publishes through `TaskLifecycle` (`ai/bus/lifecycle.py`), so illegal transitions are refused instead of published twice, closing `bus.streaming_partials` and `bus.lifecycle_events`. `frontend/src/hub/a11yRuntime.ts` audits the live document against the same contract the source scan holds and is mounted once in `PresenceCore`, closing `a11y.contract_enforced` (9 new vitest cases). `PresenceStage` consumes `recogniseGesture`/`pointingAt` from `hub/gestures.ts`, closing `input.pointer_gestures` and `input.pointing_resolves`.

**What keeps this honest.** Every one of the 228 registered consumers is re-resolved by AST import in `tests/unit/test_capability_consumers.py`; `readiness()` reports `unknown` for a live row with no consumer (asserted on a synthetic row, so finishing the backlog cannot fail the test), and `not_applicable` is reserved for the four §4 roll-ups, which are derived by `layer_state()` and have no consumer by design. A row that turns green without an importer is still the F176 defect this registry exists to prevent.

**Fixed 2026-11-03: the defensive-intelligence panel stopped reporting 466 unknowns and started reporting six models.** `GET /api/ai-core/defensive-intelligence` printed `drift: unmeasured` / `calibration: unmeasured` beside every capability row — 233 rows, twice, which is what a broken panel and a healthy one look like at the same time. Drift and calibration are model properties, so the endpoint now carries a `models` block: `ml/drift_detector.py` per monitored model (currently 6, all `reference_insufficient` — 0 measured out-of-sample probabilities against the 100 needed, which is a measurement, not a clean bill of health) and `ai/core/calibration.py` (what each agent stated against what happened). Rows say `not_applicable` and point at it; `DefensiveIntelligencePanel` renders the block. `ml/drift_monitor.py` carries the same rule: an empty report is `unmeasured` rather than `green`, and the reference is labelled `measured`/`approximated` with the approximated features named. `AI_CONCERNS_AUDIT.md` dossier `drift-reference` is closed.

**Built 2026-11-03: the AI Presence command center, and what it still does not know.** The approved composition is wired into `/ai-core` (`frontend/src/hub/presence/`, documented in `docs/ai/PRESENCE_COMMAND_CENTER.md`). It is recorded here rather than only in the changelog because two of its panels are honest about a gap that is not a rendering gap:

* **Agents** — *closed:* `/presence` now carries `agents.value.running` from the job pool (`agent_health(runner=get_runner())`), with `job_pool` and a `job_pool_unmeasured` reason when the runner is absent, and `PresencePanel` passes it into `PlaneFacts.activeAgents`. A client-observed running job also counts; an empty stream never claims an idle pool.
* **Market** — *closed:* `/presence` carries `market.value.symbol`, the symbol the quote arrived with (`null` when none has) beside `requested_symbol`, and the panel shows the measured one. It previously defaulted to `XAUUSD` with no quote behind it, which is the ticker equivalent of an idle pool nobody watched.

The plane also stopped trusting its own watchdog alone: the endpoint's `market.value.freshness` reaches `PlaneFacts.feedFreshness`, so a process that has never received a tick cannot read the feed as fresh while the data layer reports an outage.

Neither is faked: an unmeasured pool and unquoted symbol still render their reason, and `frontend/src/test/presence_agents_and_market_are_measured.test.tsx` holds both directions. The panel field's other states (`refused`, `locked`, `stale`, `error`, `empty`, `loading`) are exercised by `frontend/src/test/presence_command_center.test.tsx`.

**Fixed 2026-11-03: four API surfaces that resolved on paper and failed on the wire.** All four were found by running the dev server and asking it, not by reading it.

1. **Two compatibility aliases answered 307 then 404.** `core/compat_router.py` sent `/api/market-data/live` to `/api/trading/price/XAUUSD` and `/api/calendar/events` to `/api/calendar`; neither path has ever been mounted. Both now target routes that exist (`/api/trading/prices`, `/api/calendar/upcoming`). The unit test could not see it because it compared the redirect to the same hand-copied map the docstring carried — it proved the code agreed with its own comment. `TestEveryTargetIsAReachableRoute` resolves each target against the route table `register_routers()` builds, with a negative control; restoring the old targets makes exactly one test red. Four aliases that could never execute were removed with them (`/api/nuclear/status`, `/api/performance/metrics`, `/api/admin/users`, `/api/superadmin/overview` each duplicate a canonical route at the same path); `/api/admin/users` additionally pointed at `/api/admin/all-users`, which does not exist.
2. **`/hyperopt/*` was advertised and unreachable.** `core/startup_factories.py::init_hyperopt` mounted the router during startup, after `core/page_routes.py` installs the SPA catch-all, so Starlette dispatched the catch-all and answered `{"detail": "No route for GET /hyperopt/strategies"}` while the OpenAPI schema still listed the four paths. Measured: `/hyperopt/strategies` 404, `/api/hyperopt/strategies` 403 from its own gate. The factory now verifies `app.py`'s `/api/hyperopt` mount and reports a failure instead of mounting a second, unreachable copy; the bare paths left the schema. `tests/unit/test_hyperopt_routes_are_reachable.py` carries the five-line FastAPI repro.
3. **Readiness reported ready for a process that could not authenticate anyone.** `core/health.py::readiness_probe` (the probe `k8s/k8s-deployment.yaml` targets) swallowed the Redis connection error, although the same call reads `lockdown:active`; `api/health.py::_check_redis` set `critical` from `APP_ENV`, so outside production a dead Redis was a warning, while `_check_ready_sync` already refused an open redis breaker. Both now refuse — `/ready` returns 503 `redis_unavailable`, the component is critical everywhere. Measured with Redis stopped before the fix: login 200, every authenticated GET 503, `/ready` 200. `tests/unit/test_readiness_refuses_without_the_auth_store.py`, two of six red on the old code.

4. **`ruff check .` and `TestCodeAnalyzerClean` were red on a clean checkout.** `scripts/fetch_approved_market_exports.py` held 59 lint errors (E701/E702/E401 — 58 joined statements and one multiple-import line) and two nan_leak matches that are boolean-mask counts. `ruff format` reflowed the file (AST-verified identical apart from the E401 import split) and both matches carry the analyzer's `intentional` marker with the reason (a `duplicated()` mask, and a mask over a frame `normalize_frame()` has already dropna'd). Base was red in three places before this: `ruff check .` (59), `tests/unit/test_fixes.py` (2 failed), `scripts/verify_skill_claims.py` (1 stale). All three are green now — 0 lint errors, 21 passed, 54 claims/0 stale — and nothing was suppressed without a stated reason.

5. **Two readiness tests still asserted the contract the fail-closed fix reverses.** One reasoned that a Redis outage must not evict every pod, and passed; it now asserts 503 `redis_unavailable` and carries the reason in its docstring — revocation and the lockdown flag both live in the store, so a pod that cannot read it can neither authenticate nor see a lockdown. The other pointed `REDIS_URL` at a closed port to keep Redis off the readiness path; the path is real now, so it supplies a client. The class's positive controls also stopped relying on an ambient Redis: on a workstation without one they were green only while some other process happened to listen on 6379.

6. **The diagnostics Redis probe reported a healthy Redis as `critical`.** `security/diagnostics.py` closed its client with `await client.close()`; redis-py removed the asyncio `close()` in 6.0 (installed: 6.4.0; the method is `aclose()`), so the teardown raised `AttributeError` inside the probe's own `except Exception`, and the operator report named an outage that did not exist while the connection leaked. One helper, `_aclose_redis()`, now does the teardown and logs its failures instead of reporting them as the verdict. Measured both ways: the three unit tests went `critical` → `ok`/`error` as expected, and a live `_check_redis` against a running Redis returns `ok` with the namespace map. Gate row `diagnostics_redis_probe_teardown`.

7. **The scheduled backup snapshotted whichever database the process had opened.** `run_backup()` read `database.connection._db_manager` before `DATABASE_URL`, so a worker — or a test session — that had opened any manager backed that file up regardless of configuration. Reproduced by order alone: `test_scheduled_backup_verifies.py::test_the_result_carries_the_verification` passed on its own and failed once a module that opens the ORM was imported first. The order is now argument → `DATABASE_URL` → manager, `_db_manager_url()` makes the fallback pinnable, and two tests fix it in place. Gate row `backup_target_is_the_configured_database`.

8. **`GET /api/news/sentiment/{symbol}` reported a missing sentiment engine it did not need.** `score.polarity` and `score.label.value` were read inside the same `try` as the "install textblob or vaderSentiment" fallback, so a `score`-shaped object, a bare float or a mapping produced `0.0 / neutral` plus a note naming a dependency that was installed. `_normalise_sentiment()` accepts those shapes and derives the label from the sign when none is given; the fallback now only speaks for an absent engine. Three red tests in `tests/unit/test_news_router.py` went green with the change, 53 pass in the file.

9. **The walk-forward RL trainer reloaded its own artefact without a provenance gate.** `ml/train_rl_nuclear.py` wrote a fold checkpoint under `ml/rl_models/` and then read it back through a bare `PPO.load(...)`. The ratchet counts that as an ungated loader — a `.zip` load executes arbitrary code — and it was the single remaining regression against a baseline of zero (four tests in `test_model_provenance_ratchet.py`). `train()` now returns the model it just trained, and the fold is evaluated in memory with the same loop; `scripts/model_provenance_report.py --check` reports 0 ungated loaders, 0 unlisted artefacts. This also cleared `test_model_integrity_check_is_not_fail_open`, which had been failing on a runtime artefact (`ml/saved_models/anomaly_weighter.pkl`) that no longer exists in the tree.

10. **A test trained an anomaly model into the repository.** `test_api_exception_leak_fixes.py::test_fit_store_error_not_leaked` patched `_get_live_store`, which `/api/ml/anomaly/fit` no longer calls, so it held only while no OHLCV was reachable; on a full run the shared store had bars, the request trained, and the run persisted `ml/saved_models/anomaly_weighter.pkl` into the tree. Six model-provenance assertions then failed for a reason unrelated to the code under test, and `git status` could not show the cause because `.pkl` files there are gitignored. The fixture now points `_ANOMALY_MODEL_PATH` at `tmp_path` and the test supplies synthetic bars plus a failing `fit`; the artefact was removed.

Documentation corrected in the same pass: `docs/LOCAL_DEVELOPMENT.md`, `docs/QUICKSTART.md` and `docs/INSTALLATION.md` said Redis was optional for local development and could be disabled by clearing `REDIS_URL`. Revocation is checked per request and fails closed, so without Redis the app authenticates nobody; all three now say so. Gate rows added: `readiness_requires_the_auth_store`, `compat_alias_target_must_resolve`.

**Docs corpus reconciled (2026-11-03, second pass).** The 12 documents that were on disk with no registry entry now have one, `scripts/docs_registry.py` reports **clean**, and the dated production records (`docs/production/{arena-disposition,blocker-ledger,release-gates,runtime-validation,system-map}.md`, `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`) are registered as the T3 dated records they say they are — which also ends the five freshness findings they raised, because a T3 record is correct at its date by definition and the checker scopes itself to the authority tiers. The one collision the import created (`readme`, claimed by the repository README and by the Dukascopy study's supplemental README) was resolved by naming the second one for what it is.

**Second pass, 2026-11-03: the remaining reds and the two failing gates.**

* **`core/email_webhook.py` is measured now.** Its `.coveragerc` exclusion said no unit test imported it; `tests/unit/test_email_webhook_signature.py` then did, and the honesty test that re-checks that ground went red. Measured with the entry lifted it was **27.66%** — three cases over the signature verifier, nothing over the handler. `tests/unit/test_email_webhook_endpoint.py` (20 cases: both verification modes, missing key, missing headers, wrong key, signature over different bytes, invalid JSON, single-object payload, all four suppressing event types, idempotent writes against a real SQLite file, and the database-failure path) brings it to **96.81%**. The entry is lifted from `.coveragerc`, from the test's `DELIBERATE` list and from `docs/COVERAGE_UNMEASURABLE.txt`.
* **`test_change_records` ×2 no longer depend on the clone.** Both read `HEAD~1..HEAD` of whatever repository they were run in, so a shallow clone — CI's default `actions/checkout`, and this sandbox — produced an empty range and the function was right to say so. The class now builds two commits in a temporary repository and points `change_records.ROOT` at it, which tests `from_git` on a full clone and a shallow one alike.
* **The CI format gate is green.** `ruff format` over the 19 files it reported, each verified AST-identical before/after: `api/ai_core.py`, `api/ml_ops.py`, `api/superadmin/{broker_management,overview,users}.py`, `core/acceleration/__init__.py`, `core/analytics/realtime_heatmap.py`, `core/event_bus.py`, `core/position_reconciler.py`, `core/signal_engine.py`, `data_feed/{multi_source_feed,redis_tick_writer}.py`, `ml/{ab_baseline,continuous_learning,pipeline,run_training,train_advanced,train_with_macro}.py`, `strategies/base_enhanced.py`. The `ruff format --check` step in `ci.yml` now reports 415 files already formatted.
* **Gate E passes, with `core/event_bus_legacy.py` recorded rather than silenced.** It joins `KNOWN_UNWIRED` under "built, not yet wired", with the reason it stays: superseded by the wired `core/event_bus.py`, imported only by its own test, kept because nothing is deleted here and because adopting its zero-copy path is a throughput decision with a live blast radius. Gate E's own honesty tests (reason length, no placeholder, entry exists, entry not since wired) all pass.
* **Gate D fails for a substantive reason, and should.** `ml/saved_models/registry.json` documents its own active version (`xgb_horizon5_v3`, pointing at `advanced_oos.pkl`) as having **no edge**: on clean `XAUUSD_40Y.csv` features it scores 0.534 against an always-up base rate of 0.5578, and the entry says "Do not use 0.5734 as a bar to beat". `ml/verify_model` asks for `trade_evidence.json` — a per-trade ledger of at least 600 cost-reconciled trades bound to the artifact's sha256 — and would certify a Sharpe of 1.0 from it. Writing that file from this model would manufacture the promotion case the registry itself refuses. The gate stays red until a model that survives the base-rate gate exists.

**Still red at HEAD.** One test, red on the base commit:

* *`test_component_skill_weighting`.* The committed ledger's ten strategy weights are void — "source changed since measurement" — and re-measuring is blocked upstream: `scripts/measure_component_skill.py` loads `data/XAUUSD_40Y.csv` through `fetch_gold_ohlcv`, whose strict A0 gate refuses the committed file for `1 inverted bars (high < low); 236 rows where high < open or high < close; 227 rows where low > open or low > close`. Repairing the dataset (or accepting it with `TRAIN_ALLOW_CORRUPT_HISTORY=true`, which measures weights on bars the repo calls corrupt) is a data decision, so the ledger stays stale and the weights stay void — which is the safe direction.

Also observed once and not reproduced: `test_account_isolation.py::test_one_broker_instance_merges_everything_into_one_position_per_symbol` failed in one full run and passed in isolation and in a 3,200-test prefix run of every `test_a*.py` file. Recorded rather than explained.

**Gate matrix at HEAD after the second pass.** A, B, C, E, F, G, H, I, J, K, M, broken-imports, doc metrics and gate evidence pass. **D** fails on the missing trade ledger, for the reason recorded above.

 `python scripts/ci/gate_e_dead_files.py` fails on one file: `core/event_bus_legacy.py` — a 248-line zero-copy event bus that no production module imports (`core/event_bus.py` is the wired one), though `tests/unit/test_core_event_bus_legacy.py` does import it, so it is tested rather than exercised. The gate offers two resolutions: wire it, or move it out of a guarded package. Neither is a judgement this pass should make on the owner's behalf — deleting a module with its own test suite, or recording it as accepted debt, is a decision about whether that prototype still has a future. Recorded here rather than allowlisted, because adding an entry to `KNOWN_UNWIRED` without that decision would turn a real signal off. Everything else in the structural gate set passes (A, B, C, F, G, H, I, J, K, L, broken-imports, doc metrics, gate evidence).

**Fixed 2026-10-28: all-unmeasured ensemble prediction is absent.**
`ml/models/ensemble.py::_combine_predictions` previously returned numeric `0.0`
when model members existed but every member had no measured history. That value
could be mistaken for a real prediction and violated the repository rule that
unmeasured evidence is absent, not zero. The method now returns
`EnsemblePrediction.prediction = None` for this state, while preserving the
existing empty-input sentinel and all measured/mixed-member behavior. The public
array conversion preserves `None` with object dtype. Pinned by
`tests/unit/test_ensemble_unmeasured_model_has_no_weight.py` and the adjacent
ML model suites: **219 passed, 1 skipped**.

## Community foundation — 2026-12-07 (owner decision: finish Community, foundation first)

**Done, with tests that failed on the pre-change router** (`tests/unit/test_community_foundation.py`:
33 of 35 failed against `origin/main`'s `api/community_chat.py`; the 2 that passed exercise the new
store directly):

* **Durable storage.** Rooms, members, messages, reactions, DMs, reports, sanctions and the moderation
  log are database tables (`database/community_models.py`, migration `cm1a2b3c4d5e`, store
  `api/community_store.py`). Every row carries `tenant_id` (`COMMUNITY_TENANT_ID`); room ids are unique
  per tenant. History is paged oldest-first with a `before` cursor. A database outage is 503; nothing
  falls back to process memory. **Existing Redis rooms and messages are not imported** — the migration
  starts empty.
* **Limits.** 4,000 characters (422 naming the limit), 5 attachment references, flood control counted
  in rows across workers (burst 5/10 s, rate 30/60 s, room posts and DMs together; 429 + `Retry-After`),
  reactions from a fixed allow-list, `reply_to` stored and refused (422) unless it names a message in
  the same room.
* **Moderation.** Report a message (once per reporter, never your own); a queue scoped to the rooms the
  caller moderates; mute and ban per room or global, optional expiry, lift; slow mode; moderator delete
  needs a reason and leaves a tombstone. Every action writes `community_moderation_actions` (actor,
  target, room, message, report, reason, time) in the same transaction — proven by making the audit row
  unwritable and seeing the sanction roll back. Moderators are explicit: room owner/moderator members,
  or a platform moderator granted by a superadmin (`POST /api/chat/moderation/moderators/{id}`; see the
  owner decisions below). Nobody sanctions, lifts, resolves a report on, or grants moderation to themselves.
* **Privacy.** A DM to an unknown user is 404, to yourself 422, and a failed user lookup is 503 (fail
  closed). The DM pair is two columns, so `("a_b","c")` and `("a","b_c")` cannot collide.
  `/api/chat/online` returns display names only. "support" resolves to each customer's own room,
  readable by them and support staff (an explicit grant, below); the WebSocket keys on the resolved room. A private room
  is readable only by active members; an invitation must be joined; a moderator reading a private room
  is logged and does not become a member.
* **Membership, search, mentions.** Invite / join / leave / remove / room moderators; search filtered
  to readable rooms inside the SQL; an `@username` mention notifies the user only if they can read the
  room; DMs and invites notify the recipient.
* **Fan-out.** Redis pub/sub across workers, each frame delivered once per worker; a ban, a removal or
  leaving a private room closes the target's sockets (close 4403). Measured with a second process
  publishing through a real local `redis-server`, including a Redis restart that the subscriber
  survives (`tests/unit/test_community_fanout_through_real_redis.py`) — two processes on one host, not
  two deployed API workers. Without Redis it is per process; `GET /api/chat/community/status` says so and
  reports whether this worker's subscriber is connected.
* **Second pass (review of the first commit).** A community moderator who is not support staff could
  read support conversations through the report queue; a globally banned user could still DM; leaving
  a private room left the socket subscribed; the subscriber had no reconnect; the DM-pair CHECK was
  `user_low < user_high`, which a PostgreSQL collation could disagree with (now `<>`). All fixed. Against
  the first commit 4 of the 6 new tests failed; the DM-pair test passes on SQLite either way (SQLite
  cannot show the collation difference), the cross-worker evict test exercised code that already
  existed, and the real-Redis test failed at its "connected" wait — so it shows the subscriber now
  works across processes and survives a restart, but does not by itself isolate the missing reconnect.
* **Third pass.** The community `GET /status` was registered under `/api/chat` after the assistant's
  `GET /api/chat/status` (`api/chat.py`), so it was never reachable; it is `GET /api/chat/community/status`
  now, and a test refuses any (method, path) the two routers share. A customer's first support open
  inserted a room with a random id, so the page's three simultaneous requests could create two rooms,
  after which every lookup raised and that customer's support was 503 for good; the id is now
  derived from the owner and a lost insert re-reads the winner (both tests failed first). The production wiring
  (`default_store()`, the real `UserDirectory`, the Alembic-built tables) is exercised by
  `tests/unit/test_community_on_the_migrated_schema.py`. **PostgreSQL was not run.**
* **Owner decisions of 2026-12-07, built the same day** (directives 106 to 108, §A32 item 13). Tests:
  `tests/unit/test_community_staff_powers_are_granted.py` — 26 of its 31 failed with the implementation
  stashed (tagged stash `owner-decisions-impl-20261207`, tests kept in place); the 5 that passed are
  positive controls (a granted moderator acts, a superadmin moderator sanctions staff, self-sanction and
  self-grant of a moderator are refused, a moderator grant does not open support rooms).
  1. *Explicit grant only.* `community_moderators` gained `kind` (`moderator` | `support`) in its primary
     key (migration `cm1a2b3c4d5e`, unmerged, edited in place). No account role carries either right:
     `Caller.is_staff`, `PLATFORM_MODERATOR_ROLES` and `SUPPORT_STAFF_ROLES` are gone, so a leftover use
     fails instead of granting. The two are separate: a moderator grant does not open support rooms, a
     support grant does not moderate. Routes, all `require_role("superadmin")`:
     `POST /api/chat/moderation/moderators/{id}[/revoke]`, `POST /api/chat/moderation/support-staff/{id}[/revoke]`,
     `GET /api/chat/moderation/grants`. Each grant and revoke writes `grant_<kind>` / `revoke_<kind>` to
     `community_moderation_actions` in the same transaction. **Bootstrap:** only a superadmin grants or
     revokes; granting gives the granter nothing. The store refuses a non-superadmin too (`set_grant`), not
     only the route. **Self-grant (directive 109):** a superadmin may grant ITSELF either right only with a
     TOTP code (`totp_code`) verified at that moment, plus the session's 2FA claim. The code goes through
     `core.step_up._default_second_factor` → `AuthService.verify_totp_for_user` (the account's own secret,
     ±1 time step ≈ 90 s, each step single-use via `auth.totp_replay`), so the session claim alone, a spent
     code and an old code are refused. The grant row and its audit row carry `self_approved` (never NULL);
     `GET /api/chat/moderation/grants?self_approved=true` lists them, standing in for ADR 0060's weekly
     review list, which is not built. Self-REVOKE was already refused before this decision and still is.
     Tests: `tests/unit/test_community_self_grant_needs_a_fresh_totp.py` (14; 7 failed on `23ab42adc`,
     the other 7 are refusals the blanket rule already gave, kept as guards), against the real
     `AuthService` over SQLite with an encrypted TOTP secret.
  2. *Only a superadmin sanctions staff.* `store.sanction` takes a required `target_role` (no default);
     the route looks the target up through `_known_user` (unknown 404, directory failure 503, no row
     written). A mute or ban on an admin or superadmin account, global or per room, needs the caller to be
     a superadmin AND hold the moderator right for that scope; otherwise 403 `staff_target`. Self-sanction
     is still refused first.
  3. *A global ban keeps support open.* No ban reaches the user's OWN support room: `resolve`, `list_rooms`
     (shows only that room), `search` (only that room) and the WebSocket all keep it; a global eviction
     skips that room's socket. A sanction scoped to a support room is refused (422 `support_room`). A
     globally banned user can no longer READ DMs either (`GET /api/chat/dm/{id}` 403); sending was
     already refused. Nobody can DM a globally banned user (403 "cannot receive direct messages",
     which does not name the ban): a stored DM notified them with its first 200 characters. That test
     failed first on `a68d68766` (200 and the notification sent).
  Existing tests that assumed admin-by-role were changed to grant first: `test_community_foundation.py`,
  `test_community_store_rules.py`, `test_community_cross_worker_and_privacy.py`,
  `test_community_on_the_migrated_schema.py` (also asserts the new primary key and the grant audit rows on
  the Alembic-built schema), `test_community_chat_private_rooms.py` (asserts 404 before the grant) and
  `test_user_resources_are_owner_scoped.py::test_an_admin_moderates_only_with_a_grant`.
* **Codex review of PR #438 (2026-12-07)**, eight findings, each fixed test-first (red on a
  `git archive` copy of `84f20b565`):
  1. *A revoked grant closed no socket* (4826819711). A socket is authorised once when it subscribes, so
     a former support agent kept receiving a customer's support-room frames, and a former moderator a
     private room's. `_revoke` now awaits `_fanout_reauthorise`: every room the user holds a socket in is
     re-checked through `resolve()` on this worker and, via a `reauthorise` envelope, on the others; the
     refused ones are closed with 4403, a failed check closes too. Their own support room, public rooms
     and private rooms they belong to stay open. `tests/unit/test_community_revoked_grants_close_sockets.py`
     (5 of 9 failed on `84f20b565`; the 4 that passed are positive controls).
  2. *Flood control was check-then-insert* (4826819730). Concurrent sends from one user each counted
     under the limit and all inserted. `post` and `send_dm` now take `_sender_lock` inside their
     transaction before counting: `pg_advisory_xact_lock` keyed by tenant and sender on PostgreSQL
     (released by the commit), a per-sender process lock elsewhere. Reproduced on SQLite (8 sends held
     between count and insert wrote 8 against a burst limit of 3; now 3, with 5 refused 429).
     **PostgreSQL was not run:** that branch is pinned by the statement it issues. The same lock also
     closes the identical race in slow mode.
  3. *A globally banned user could create rooms* (4826819749, 4826819800), public or private, which
     everyone else then saw listed. `create_room` refuses with 403 `banned`, as `send_dm` does. A ban in
     one room does not.
  4. *A pending invite could not be accepted from the UI* (4826819769, 4826819822). `list_rooms` listed
     only active memberships, and ChatPage ignored the notification's `?room=` link. A pending private
     room is now listed to the invitee with `"invited": true` (a ban still hides it); ChatPage opens the
     room `?room=` names when it is listed, marks a pending room "Invited", and shows a "Join room"
     button that calls `POST /rooms/{id}/join`. It loads no history, sends no read mark and opens no
     socket for a pending room, since all three answer 404 until the join. Tests:
     `tests/unit/test_community_pending_invites_are_listed.py` (the listing test failed on `84f20b565`;
     5 guards passed there too) and
     `frontend/src/test/community_pending_invites_and_room_switches.test.tsx` (6 of 7 failed there).
  5. *Default-room seeding raced across workers* (4826819784, 4826819841): the loser's insert raised
     IntegrityError outside the route's error mapping (500). Each default room now commits on its own;
     a duplicate key means another worker made it, and theirs is kept.
  6. *A send answered after a room switch landed in the new room* (4826819857). ChatPage now applies a
     send's saved message only while its room is still the active one, and a failed send restores its
     draft only into the room it was written for. Same vitest file as 4.
  7. *Removal kept the room-moderator role* (4826819870): a removed moderator re-invited (or re-joining
     a public room, or leaving and re-joining) came back as moderator. `remove_member`, `leave` and
     `invite` now set the role to `member`; moderation needs a new appointment.
  8. *`post()` did not re-check access* (4826819901): a send already past the route's check still wrote
     after a removal or ban. `post` now re-runs `resolve()`'s rule (`CommunityStore._access`, shared by
     both) in its own transaction and answers 404. A ban that commits while that transaction is open can
     still be missed: this narrows the window to one transaction, it does not lock the membership row.
  Tests for 2, 3, 5, 7 and 8: `tests/unit/test_community_store_write_path_is_rechecked.py` (12 of 14
  failed on `84f20b565`; the 2 that passed are positive controls).
* **Independent review of PR #438 at `743d1adef` (2026-12-07)**, each fixed test-first (red on a
  `git archive` copy of `743d1adef`):
  1. *Two Alembic heads once merged.* main gained `7f896d29f196` (PR #433) with the same parent as
     `cm1a2b3c4d5e`. origin/main merged in; `cm1a2b3c4d5e` now revises `7f896d29f196`; one head;
     upgrade, downgrade and re-upgrade run on SQLite.
  2. *Rule 2 hole.* A room-scoped sanction took its authority from room ownership, and the staff check
     asked only for the superadmin role, so a superadmin with no moderator grant banned an admin in a
     room it owned. A staff target now needs the superadmin role AND the moderator grant in every scope.
  3. *The moderator grant leaked private rooms.* A platform moderator could invite anyone into anyone's
     private room (the invitee then read its history; only the moderator's own read was logged) and
     appoint its moderators. Inviting now needs an active owner or moderator MEMBERSHIP of the room
     (`_is_member_moderator`), appointing needs the owner, and every invite writes an `invite` audit row.
  4. *A lost evict or reauthorise envelope left sockets open on other workers.* Each socket now re-runs
     `resolve()` every `COMMUNITY_WS_RECHECK_S` (30 s, the heartbeat) and closes with 4403 when its room
     no longer resolves; the re-check writes no access row. A failed publish of either envelope logs
     ERROR. Revocation therefore reaches every worker within one interval at worst.
  5. Also fixed: a room moderator can no longer ban or mute the room's owner in it (409); a globally
     muted user cannot create rooms, and nobody can create more than `COMMUNITY_ROOMS_PER_DAY` (10) a
     day (429); a platform moderator's report-queue read of a private room writes the same
     `private_room_access` row a direct read does; `delete`, `react` and `report` re-check access in
     their own write, and `react` refuses a muted user; ChatPage drops a late frame from the socket of
     the room just left (compared by socket, since `support` resolves to another id).
  Tests: `tests/unit/test_community_room_authority_is_not_borrowed.py` (14 of 18 failed; the 4 that
  passed are positive controls), `tests/unit/test_community_sockets_are_rechecked.py` (3 of 4 failed;
  the positive control passed), and the last test in
  `frontend/src/test/community_pending_invites_and_room_switches.test.tsx`.
  `test_community_store_rules.py` expected a platform moderator appointing on the owner to reach the
  owner check (409); it is now refused first (403).
* **Second independent review of PR #438 at `30e0989dc` (2026-12-07)**, each fixed test-first (red on a
  `git archive` copy of `30e0989dc`):
  1. *A banned moderator kept the moderation routes.* The report queue, resolving a report, lifting,
     listing sanctions, the action log, the global branch of `sanction` and store-level `invite` never
     checked the caller's own ban, and a room ban left the membership active with role `moderator`. So
     a moderator banned from a private room read what was said there AFTER the ban through the report
     queue, and a globally banned platform moderator kept banning people and reading every room's
     queue. Now `_is_platform_moderator` is false while the caller is globally banned,
     `_is_member_moderator` (so `_is_room_moderator`) is false while banned in that room or globally,
     `_moderated_room_ids` is EMPTY (not "every room") for a globally banned caller and drops rooms the
     caller is banned from, `/moderation/me` follows it, and a room ban demotes a room moderator to
     member (lifting the ban does not restore the appointment). This changes authorization logic.
  2. *A failed periodic re-check looked like an eviction.* A brief database error sent `evicted` plus
     4403, so ChatPage cleared the room, said "You no longer have access" and never reconnected. A failed
     check now closes with 1013 (`WS_RECHECK_FAILED`) and no frame (still fail-closed), the same in the
     revoke re-check; the per-socket interval is jittered +/-20%; ChatPage reconnects with backoff
     (1 s doubling to 30 s, jittered) on any close except 4403, 4404 and 4001.
  3. *A globally or room-banned user could be invited*, and the notification named the private room.
     Now 403 "This user cannot be invited." (`recipient_unavailable`, the ban is not named), with no
     invite row and no notification.
  4. *A too-short reason burned a self-grant's TOTP code* before its 422. The reason is checked first.
  5. *An anonymous `/ws/chat/support` socket created a support room* before being refused (only with
     `WS_AUTH_REQUIRED=false`). It is now refused before resolving, and nothing is written.
  Tests: `tests/unit/test_community_banned_moderators_lose_moderation.py` (18 of 20 failed; the 2 that
  passed are positive controls), the last test in `test_community_self_grant_needs_a_fresh_totp.py`, the
  last two in `test_community_sockets_are_rechecked.py`, and
  `frontend/src/test/community_chat_socket_reconnects.test.tsx` (2 of 3 failed; the 4403 guard passed).
  `test_community_revoked_grants_close_sockets.py` expected a socket whose room cannot be checked to
  close with 4403; it now expects 1013 and no frame.
* **Third independent review of PR #438 at `5ef7cb812` (2026-12-07)**, each fixed test-first (red on a
  `git archive` copy of `5ef7cb812`):
  1. *A room-banned PLATFORM moderator kept moderating that room.* The second-review fix covered
     room-banned membership moderators and globally banned platform moderators, not this combination:
     `_is_room_moderator` returned yes from the platform grant (which checks only a global ban) before
     looking at the room ban, and `_moderated_room_ids` returned `None` ("every room"). He read the
     room's post-ban reports through the queue, resolved them with `delete_message`, lifted its
     sanctions, and listed its sanctions and log rows. Now `_is_room_moderator` requires no active ban in
     the room for platform moderators too, and `_moderated_room_ids` returns an explicit `RoomScope`
     (`everywhere` minus `excluded` for a platform moderator, plus room-less global rows; exactly
     `included` otherwise; empty for a globally banned caller). The `None` sentinel is gone; its three
     callers (reports, sanctions, actions) and `is_moderator_anywhere` read the scope. Every other
     place the platform grant gives authority was re-audited: `_access` checks the ban first; the global
     sanction and global lift branches need no room and are covered by `_is_platform_moderator`'s global
     ban check; every room-scoped path goes through `_is_room_moderator`.
  2. *A globally banned owner could appoint room moderators by calling the store directly* (the route
     already refused). `set_room_moderator` now checks the owner's ban in its own transaction.
  3. *A reconnect whose check raised answered ROOM_NOT_FOUND/4404*, which ChatPage treats as final, so
     one failed check after a 1013 ended retries. It now closes 1013 again; 4404 is kept for a real
     not-found.
  4. *`WS_AUTH_REQUIRED` turned socket auth OFF for `1`, `yes`, `on`* (both readers compared to exactly
     `true`). `api/ws_live.py::ws_auth_required` is now the one parser: only `0`/`false`/`no`/`off`
     disable it, unset or empty keeps it on, an unrecognised value keeps it on and logs a WARNING. The
     production guard in `ws_live.py` uses the same parser. Fourth review follow-up: the startup safety
     report (`core/safety_config_report.py`) kept its own list (`false`, `0`), so `off`, `no` and
     `' Off '` turned auth off while the report said it was on; it now asks `ws_auth_required()` itself
     (`SafetyFlag.unsafe_check`). The production guard read `APP_ENV` without stripping, so
     `'production '` skipped it; it now strips. Tests: the last three groups in
     `tests/unit/test_ws_auth_required_fails_closed.py` (off/no/' Off ' and the guard failed first).
  5. `api/community_chat.py` is in the coverage gate's `LARGE_MODULES` (600 s): 10 paired test files,
     96 s of a 100 s budget, 85% measured. The 80% floor is unchanged.
  Tests: `TestARoomBanEndsPlatformModerationOfThatRoom` and `TestABannedOwnerCannotAppoint` in
  `test_community_banned_moderators_lose_moderation.py`, the reconnect test in
  `test_community_sockets_are_rechecked.py`, `tests/unit/test_ws_auth_required_fails_closed.py` (its
  helper cases failed on import; the behavioural red is a tokenless client let in under `1`/`yes`/`on`),
  and `test_coverage_gate_large_module_budget.py::test_community_chat_gets_the_long_budget`.
* **Frontend (minimal).** ChatPage still reads the nested `message` frame; it now replaces a message
  in place on `message_deleted`, keeps one copy when its own echo arrives, renders tombstones as
  "Message deleted" / "Message removed by a moderator", clears the room on `evicted`, and shows the
  server's refusal text (too long, slow mode, muted). History is oldest-first, which matches how the
  page appends.

**Still open:**

* **Ban eviction has a small race (follow-up).** A ban commits, then the route schedules the eviction;
  a frame fanned out between the two still reaches the banned user's socket. The per-interval
  re-check bounds it; nothing closes it exactly.
* **Room creation limit is per user per 24 h, not per tenant.** Many accounts can still create many
  rooms; say if a tenant-wide cap is wanted.

* **Self-revoke is refused.** A superadmin cannot revoke its own grant (another superadmin must). This
  predates directive 109, which asked that self-revoke "stay allowed as before"; it was never allowed, so
  it was left refused. Say if it should be allowed.
* **No weekly self-approval list.** ADR 0060's weekly list and digest do not exist; Community self-grants
  are queryable at `GET /api/chat/moderation/grants?self_approved=true` and in the moderation log.
* **Not covered by decision 2 (rules as written, say if they should change):** a moderator can still
  delete a staff account's message and remove a staff account from a private room it moderates; lifting
  a sanction on a staff account needs only the scope's moderator right.
* **OWNER DECISION — does a global mute leave the user's own support room open?** A global MUTE blocks
  posting and reacting in their own support room, while a global BAN leaves it open (directive 108).
  Raised again by the second independent review; unchanged, the coordinator will ask the owner.
* **OWNER DECISION — a room moderator can demote a peer.** One room moderator can room-ban another for
  1 minute; the ban demotes the target to member, and the demotion persists after the ban expires.
  Recorded by the third independent review; unchanged.
* **OWNER DECISION — platform moderators can ban each other.** One platform moderator can globally ban
  another non-staff platform moderator, which ends that one's moderation while the ban lasts (a
  superadmin recovers it). Unchanged.
* **OWNER DECISION — `set_grant` does not check whether the calling superadmin is banned.** Superadmin
  trust sits above community bans; recorded only. The fourth independent review ran a concrete chain on
  `c13bbe470`: superadmin A, globally banned by superadmin B, granted an accomplice the moderator right;
  the accomplice lifted A's ban; A then revoked B's moderator grant. So a banned superadmin can undo
  their own ban and strip the superadmin who imposed it. Say if a ban should bind `set_grant`.
* **No per-user WebSocket connection cap or connect rate limit (follow-up, backlog).** Predates this PR;
  only the per-room cap (500) exists.
* **Daily room cap (follow-up).** `COMMUNITY_ROOMS_PER_DAY` counts the user's support room too, and the
  count is not locked against concurrent creates (two simultaneous creates can both pass).
* **A public-room owner cannot be room-sanctioned (follow-up).** The owner guard refuses every room
  sanction of the owner, so only a global ban reaches them.
* **The report-queue audit row is written on every GET (follow-up).** A moderator polling the queue
  writes one `private_room_access` row per private room per poll; consider once per room per interval.
* The support queue in `api/support.py` (`_OPERATOR_ROLE`) is still role-based; only the Community
  support rooms moved to an explicit grant. On deploy, a superadmin must grant support staff, or no one
  reads customers' Community support rooms.
* Frontend: ChatPage reads the same `message` frame (pinned), but there is no UI yet for reporting,
  the moderator queue, sanctions, slow mode, sending invites, search, `message_deleted` tombstones or the
  `evicted` frame. Listed for the pages agent.
* The existing Redis data is not migrated; a deployment that wants it needs a one-off import.
* Known limits, not fixed: an anonymous socket (`WS_AUTH_REQUIRED=false`) to `support` creates an empty
  support room row per attempt; `/online` does one
  user lookup per online user; flood control serialises one sender's sends with a process lock when
  the database is not PostgreSQL, so several workers sharing a SQLite file are not serialised against
  each other (production is PostgreSQL); each moderator read of a private room writes an audit
  row (a report-queue read of a private room now writes one too).
* Answered 2026-12-07 (directives 107 and 108, built above): only a superadmin sanctions staff; a global
  ban keeps the user's own support room.
* Other first-write races (a duplicate report, reaction or first mark-read arriving together) answer
  503 once instead of 409; the database keeps one row.
* `api/community_chat.py` is measured now: 84% in the pre-commit gate (2026-12-07, after the review
  tests above), so it left `docs/COVERAGE_UNMEASURABLE.txt`, where it had been since before this work.
* Migration `cm1a2b3c4d5e` now follows PR #433's `7f896d29f196` (re-pointed when #433 merged, which
  itself follows #425's `c8h9a0t1c2v3`); `alembic heads` shows one head, `cm1a2b3c4d5e`.

## Perception providers — 2026-11-09

Real providers now back `ai/perception/` when optional packages and pinned weights are present (`ai/perception/providers.py`, `ai/perception/weights.py`, evidence `docs/audit/evidence/perception-providers-2026-11-09.json`). Crosswalk rows 3.8.11, 3.8.12, 3.8.16, 3.8.17, 3.8.18 and 3.10.15 updated. Still open:

- **Owner decision — toxicity data licence.** The Davidson repository is MIT, but the tweet text is third-party content under X/Twitter terms. The provider is marked `needs_review`; decide whether it may be trained and served, or replace the corpus.
- **Hand-gesture and facial-expression accuracy is unmeasured.** Only blank frames have been run. Both are heuristics over mediapipe landmarks, not trained classifiers.
- **Hate-speech label is weak** (F1 0.41); toxic F1 0.96 is inflated by the 83% toxic class balance (AUC 0.98 is the honest figure).
- **Detection has no mAP**; checked on two public sample photos and noise only. Detector-to-tracker (3.8.17) not evaluated on video.
- **OCR measured on synthetic text only**, not on real chart screenshots.
- Not in `requirements.txt`, the lock or the Dockerfile; nothing in production calls a provider except `register_available()` at startup.

## Learning loop WP-2/3/4 — 2026-11-08

Closes the code half of audit P0-2 and P2-3 (`docs/ai/AI_UNIFICATION_AUDIT.md`):

- **WP-2** `ai/learning/outcomes.py`: a decision gets a label only after its
  horizon, from bars in `(decided_at, horizon_end]`. The resolver filters again
  whatever the bar source returns. The verifier must not be the producer.
  Recording is idempotent and refuses a relabel. Reads are per tenant.
- **WP-3** `ml/loop/datasets.py`: datasets for ML direction, RL reward, the
  ensemble weighting (one P(up) column per component) and assistant rerank
  pairs. Each component sees the others' contemporaneous outputs as features.
  The split is purged and chronological with an embargo, and each split is
  sha256-bound. `overlap()` reports any leak.
- **WP-4** `ml/loop/promotion.py`: one decision record covering
  `experiment_tracker` and the skill ledger, plus the registry through
  `ModelRegistry.promote`, whose gates still run. A challenger needs the
  base-rate rule and an AUC-lower-bound margin over the incumbent. Approval
  must come from a human who is not the proposer. A tampered artifact, a loss
  or a missing approval is refused.
- `scripts/learning_cycle.py` is the entrypoint a schedule can run. It proposes
  only.

Evidence: 22 tests (`test_outcome_resolver.py`, `test_loop_datasets.py`,
`test_loop_promotion.py`) pass with `--noconftest` on Python 3.13. They were
checked against mutations: letting a bar at or after the decision through, and
dropping the eligibility reasons in `promote`, each make tests fail.

**Still open:**
- ~~No production caller writes `StoredDecision` rows yet.~~ **Closed
  2026-11-09** — see "Decision capture" below.
- Trainers arrive in WP-5 (`ml/trainers/`). Until then the cycle stops after
  resolution.
- The cycle schedules only the `ml_direction` consumer.
- A promotion to `registry.json` still needs a current WP-1 model. It also needs
  the registry's own gates to pass.
- The tests have not been re-run on 3.11 or 3.12.

## Decision capture for the learning loop — 2026-11-09

- `ai/learning/decision_capture.py`: every signal-engine decision (executed,
  refused or failed) is written as one `StoredDecision` per component
  (`strategy_brain`, `ml_model` when a measured P(up) exists, `signal_engine`
  final), all at one `decided_at`, plus a price mark. Append-only stdlib SQLite
  (`LEARNING_CAPTURE_DB`, default `data/lineage/loop/captured_decisions.sqlite`),
  tenant-scoped (`LEARNING_CAPTURE_TENANT`, default `platform`), horizon
  `LEARNING_CAPTURE_HORIZON_S` (3600), off with `LEARNING_CAPTURE_ENABLED=false`.
- `core/signal_engine.py::_execute_and_capture` captures AFTER
  `_execute_if_approved` returns (which now returns `executed` /
  `refused:<reason>` / `failed:order_error`), in a thread with a 2 s timeout;
  any capture error is ERROR-logged and swallowed. No gate changed.
- Labels come from later captured marks only, through `OutcomeResolver`'s
  `(decided_at, horizon_end]` filter.
- Admin job `learning_resolve` runs `scripts/learning_cycle.py --from-capture
  --stages resolve,datasets` — never trains, approves or promotes.
- `GET /api/ai/presence/signals` `learning_loop` block reports captured,
  resolved, pending and last-cycle time once data exists.
- Evidence: `tests/unit/test_learning_decision_capture.py` (7, fail on the
  pre-change tree, pass after; `--noconftest`, Python 3).

Still open: no automatic schedule (the job is operator-started); the admin job
child gets a scrubbed env, so a non-default `LEARNING_CAPTURE_DB` is not seen
by it; marks are taken at signal-tick cadence, so a horizon shorter than the
tick interval stays pending; `HOPEFXDecisionEngine` has no production
constructor and assistant answers carry no direction/horizon, so neither is
captured (assistant feedback already feeds `assistant_rerank`); the
`ai/ledger/decisions` presence entries are unchanged.

## Assistant without a model, feedback reranker, governed chat agent — 2026-11-08 (audit WP-7, WP-8, WP-13)

From `docs/ai/AI_UNIFICATION_AUDIT.md` §9.

* **WP-7 closed (code).** With no reachable model, chat answers from
  `ai/assistant/retrieval.py`: cited extractive sentences, labelled "Answered
  by local retrieval, not a language model", abstaining when idf-weighted term
  coverage is below 0.5; the one matching read-only lookup runs as the user.
  `/api/chat/status` reports `fallback.mode = "retrieval"`,
  `is_language_model: false`. Measured on 10 hand-written platform questions:
  recall@3 1.00, MRR 0.90; 4 of 4 off-topic questions abstain
  (`tests/unit/test_retrieval_assistant.py`). Known weak spot: "What is my
  account balance?" without a signed-in caller quotes a prop-firm guide line
  about account balance; with a caller the `account_balance` lookup answers.
* **WP-8 built, not yet in use.** `ai/assistant/rerank.py` learns from feedback
  labels; on SYNTHETIC feedback with a real preference it lifts held-out MRR
  0.69 → 1.00, and on label noise it is refused (held-out MRR not improved).
  No platform feedback has been recorded on retrieval answers yet, so it is
  off (`MIN_EVENTS` = 40). Feature numbers from all tenants train one model —
  an owner call if per-tenant ranking is wanted.
* **WP-13 closed.** `ai/agent/specs/chat.py` registers and approves the chat
  orchestrator (read-only tools, owner ≠ approver) at startup; live chat passes
  `agent_id`. A tool outside the spec is denied and shown as a failed lookup
  (`tests/unit/test_chat_agent_is_governed.py`). The approver is a platform
  principal, not a human: whether a named human must approve it is §A-type
  owner decision.

## GitHub CI replaced by local CI evidence — 2026-11-08

GitHub Actions jobs do not start while the owner's billing is blocked, so no
hosted run can be cited. Until billing is restored, CI evidence is
`python scripts/local_ci.py` on a clean tree: per-job PASSED / FAILED /
UNMEASURED results on every local interpreter, hash-chained records in
`docs/audit/evidence/local-ci/` (`--verify` recomputes the chain), optional
HMAC with `LOCAL_CI_SIGNING_KEY`. It is self-attested unless signed and does not
reproduce the postgres/redis services, coverage floors, mypy, security scanners
or e2e jobs (`docs/LOCAL_CI.md`). Register rows may become `VERIFIED_EXISTING`
only through a `local-ci:<commit>:<test file>` reference that verifies. Owner
decision outstanding: restore GitHub billing, or accept local evidence as the
release gate.

## AI concerns audit — 2026-11-04

`AI_CONCERNS_AUDIT.md` carried eighteen dossiers, each one a finding of the shape
this repository keeps finding: a control that exists, is documented accurately,
and never refuses anything. Ten are now closed with a test that supplies the
defect, a `docs/GATE_EVIDENCE.toml` row, and a mutation proving the row's test
can fail. Eight are `partially_fixed`, and each one names its own remainder
below rather than leaving a reader to assume there is none.

**Closed, with the evidence each one cites.** Full detail, including the root
cause and what was ruled out, stays in `AI_CONCERNS_AUDIT.md`; this is the index.

* **drift-reference** — the monitor rebuilt its reference window from the feed it
  was judging, and an empty report read green. `DriftReport.reference_status` is
  now `measured`/`approximated`/`unmeasured`, and nothing-checked is
  `unmeasured`. `tests/unit/test_drift_monitor.py::TestReferenceProvenance`.
* **tool-approval** — approval was advisory on the tool path.
  `tests/unit/test_ai_tool_permissions.py`.
* **gateway-auth** — the gateway checked that a key existed, not whose it was.
  `tests/unit/test_gateway_auth.py`.
* **trading-pause** — `api/trading.py::_check_trading_paused` read the flag
  through `ConfigStore.get()`, which swallows a store outage and returns its
  default, so an unreachable store read as "not paused". It now asks for the
  value *and* whether anything answered. Row `engine_pause_gate_fails_closed`;
  `tests/unit/test_pause_gate_is_fail_closed.py`.
* **fixed-jobs** — rows `shared_ai_job_owner_and_cancel`, `ai_job_terminal_truth`
  and `admin_job_start_requires_an_audit_row`: a start whose audit did not commit
  is refused before `_spawn`.
* **risk-state** — `MonteCarloRiskEngine.add_asset` never fitted the copula, so
  `calculate_portfolio_risk` returned all zeros from its own first guard with two
  assets added. Row `risk_copula_fitted_on_add_asset`.
* **online-learning** — a leading gap in the 24-bar window was zero-filled,
  inventing a price of zero; it is now refused.
  `tests/unit/test_ml_online_learner.py`.
* **order-intent** — the intent is written before the broker is asked, and a
  write that fails stops the order. `tests/unit/test_order_intent_journal.py`,
  `tests/unit/test_order_intent_reconciliation.py`.
* **kill-switch** — deactivation requires the configured token and an audit
  record. Row `kill_switch_deactivation_token`.
* **calibration-store** — rows are durable, bounded and attributed:
  `model_version`/`feature_hash` columns with an idempotent migration, and
  `assess()` names the models a rate covers and says when a rate was pooled
  across them. Row `calibration_history_is_durable_and_bounded`.
* **eval-provenance** — the promotion gate compares the candidate and the case
  set now, because `_serving_candidate()` reads `ModelRegistry.active_version()`
  and `/evals/run` binds the report at creation. An unbound 0.99 refuses
  `candidate_unresolved`; so does every promotion on this tree, whose registry
  pointer is `quarantined`. Row `eval_report_is_bound_to_its_candidate`.
* **generated-code** — two doors, both shut:
  `strategies/dynamic_registry.py::_sandbox_marker_is_genuine` accepted an
  environment marker without checking `argv[0]`, and `brain/llm_agent.py` loaded
  model-authored Python in-process. Rows
  `generated_code_compiles_only_in_the_sandbox_process` and
  `agent_never_loads_model_authored_code_in_process`.

**The eight remainders, stated plainly.**

| Dossier | What is actually still missing |
|---|---|
| `ai-audit` | The AI Core header now reports acknowledgement rather than configuration, and a job start is refused when its audit does not commit; nothing yet alarms on a sink that is installed and failing |
| `authorized-scan` | Two halves on committed data; the scope check is code, the target authorisation is an owner artefact |
| `contaminated-model` | `ml/saved_models/registry.json` still points at a quarantined artifact; that is the owner's pointer to move |
| `inference-contract` | The contract is in `docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md`; `PredictionResult` does not carry its fields |
| `model-load-gate` | The age gate refuses inference; the artifact it refuses is the owner's to retrain |
| `recurring-task-inventory` | Closed 2026-11-04: `ai/schedules.py` + `GET /safe-platform/schedules` list every recurring task with its live interval and spend character; what remains is the owner's budget decision, which the inventory states it cannot make |
| `runner-network` | The data plane is now on an `internal: true` bridge with Postgres and Redis off `default` (pinned in both deployments), and nothing is published; what remains is the external runner itself, which has no source, image or auth contract in this repository to review |

**Verification after this pass.** `pytest tests/unit`: 31 009 passed, 118
skipped, 1 xfailed, 0 failed, with the owner-gated skill-ledger test deselected by
name (it fails identically before this work). `gate_evidence --check`: 48 gates, <!-- doc-metrics: historical, measured 2026-11-04 -->
48 proven. `scripts/gate_mutation_probe.py`: nine mutations, every cited test file <!-- doc-metrics: historical, measured 2026-11-04 -->
name (it fails identically before this work). `gate_evidence --check`: 49 gates,
49 proven. `scripts/gate_mutation_probe.py`: nine mutations, every cited test file
red under its own. `docs_freshness`, `docs_metrics` and `docs_registry`: 0
blocking.

**Not done, and deliberately.** The five `OWNER` entries in
`docs/audit/CORRECTION_REGISTER.md` are untouched: a venue, a billing account, a
retrain, a credential rotation and a scope decision are not repository changes.
`DENSITY-CANNOT-REACH` is the register's only `OPEN` item and is not closed here.

## Verification pass — 2026-11-04 (BOPS rows 5, 7, 12, 15)

**What this pass closed.** Four BOPS rows that were recorded as partial or missing,
each with a control that can fail:

| Row | What shipped | Evidence |
|---|---|---|
| 7 — memory per workspace, across channels | `workspace_id` + `channel` on every entry, narrowed reads, `recall_across_channels`, `memory_ops.recall_workspace` | ADR 0033 · 19 cases · gate row `memory_is_scoped_to_a_workspace_and_a_channel` · mutation `memory_workspace_scoping` **PROVEN** |
| 15 — zero retention | `ai/gateway/retention.py` per-leg posture, enforced on `call_sync`, `stream_sync` and `embed_sync`, cache bypassed, refusals named | ADR 0034 · 14 cases · gate row `zero_retention_is_enforced_on_the_legs` · mutation `retention_requirement_is_enforced` **PROVEN** |
| 12 — draw and edit pictures | Verified the workbench generates text; `image_generation_status()` answers from the adapters and `/chat/capabilities` reports images per capability instead of implying otherwise | 6 cases in `test_image_capability_is_a_probe_not_a_claim.py` |
| 5 — voice in the app | The memory half is measured (a dictated turn is attributed); the browser round-trip is **not** claimed, because no microphone exists in CI | BOPS row 5 |

Row 11 was the gap nobody had closed: the per-schedule decision was enforced by
each loop separately, and an operator could not see the set. `ai/schedules.py`
(served at `GET /safe-platform/schedules`) now lists all ten recurring tasks with
the interval the running code applies, whether each spends model calls, whether
it dispatches work that does, and the function that starts it — 19 cases, gate
row `recurring_tasks_are_visible_and_priced`, mutation
`recurring_tasks_are_visible_and_priced` **PROVEN**. The owner's decision is now
a choice between named rows instead of a search through eight files.

**Measured this pass.** `pytest tests/unit` at commit `5300591`: **31 312 passed,
1 failed**, 49m05s, with the owner-gated skill-ledger test deselected by name (it
fails identically before this work). The failure was
`test_the_baseline_covers_every_packaged_model`: `advanced_oos.dc7454d8b0ca.pkl`
was on disk and absent from the committed integrity baseline, so the baseline that
gates `pickle.load` did not cover every artifact the machine would load. Fixed by
regenerating it with the repository's own `ml._record_checksums()`, and the seven
test files that read that baseline re-ran green (**142 passed**). Two things worth
noting rather than hiding: the regenerated file drops a stale
`rl/hopefx_ppo.zip` key because the top-level generator is deliberately
non-recursive and `rl/` keeps its own baseline, and the newly listed artifact is
gitignored like every other `.pkl` here, so this baseline is a per-machine
artefact check rather than a shipped manifest.

Earlier runs of the same suite were green at every commit of the pass: `6cd6663`
(31 192), `ed74327` (31 193), `6d0e581` (31 212), `853239f` (31 224). `adr --check`: 37 records, 37
outcomes, 26 observed, 11 pending. `gate_evidence --check`: 41 discovered gates, 41
proven, and every runtime-guard row resolves its evidence — this pass added a
runtime-guard row (`department_state_is_measured_not_typed`) that is validated
but not counted in the 41, because the 41 are the gates discovery can see.
`gate_mutation_probe`: 35 tuples, of which thirty-three were proven over the
whole list at `9b8cbca` rather than the new ones only, then the 34th (the spec's
department table) and the 35th (the import's provenance line) each proven alone
after it.
The tool refuses to start from a dirty tree and restores every file. One of them, the venue
recorder's, first reported `mutation anchor appears 0 times`: the entry had been
written with eight spaces of indentation against a line with four. It refused to
test nothing, which is why the other thirty mean something. The
frontend was re-measured twice: **263 files / 3 566 tests** at `41f07da` (nothing
in it had changed, and the doc says so rather than implying a re-verification
changed something), then **264 files / 3 575 tests** after the recurring-tasks
panel landed, with `npx vite build` clean.

**Measured for the AI-SCOPE pass (2026-11-04, at `9b8cbca`).** `pytest tests/unit
-k "department or correction_register or ai_scope or gate_evidence or adr_ or
docs_registry_ or doc_metrics"` — the set that can see these files — **433
passed, 16 skipped** in 5m13s. The full sweep was not re-run; the last one stands
at `b17bfaf` (31 312 passed, 1 owner-gated failure) and is not claimed here as
fresh. `correction_register --check`: **105 findings · OPEN 0 · PARTIAL 1 ·
OWNER 3 · UNVERIFIED 0 · FIXED 101**, document agrees — the OWNER count fell from
four to three and FIXED rose from 100 to 101, because `AI-SCOPE` is now measured.
`docs_registry --check`: 716 documents, 25 without an owner against a baseline of
75 (both new records were given an owner rather than inflating the baseline).
`doc_metrics --check`: 13 living documents, 47 stated figures, 0 drifted.
`docs_freshness --check`: 0 blocking. The department figures in this pass were
re-derived rather than carried forward, and the re-derivation disagreed with the
working notes: **18 departments, 79 declared actions, 49 implemented, 9 running**
— not the 97/67 quoted while the change was being written. The derived figure is
the one that is quoted everywhere now, because it is the one a test re-measures.

**Measured for the spec-table pass (2026-11-04, at `40fd71b`).** The department
figures moved into the document that started this thread: `AI_CORE_SPEC.md` §13c
is one generated row per department, and
`tests/unit/test_ai_core_spec_department_table_matches_the_code.py` re-derives
every row and every headline figure from `DEPARTMENTS`, with four negative cases
so the gate is testing the agreement rather than the regex. Writing it caught
`corporate_finance`, which still said "draft-only: deterministic skills wired, the
rest declared" while five of its six actions had handlers — a sentence copied from
the other Business Operations departments when all six were stubs. `-k
"departments or ai_core or correction_register or ai_scope"`: **466 passed, 7
skipped** in 4m44s. `doc_metrics` 0 drifted, `docs_freshness` 0 blocking,
`docs_registry` 0 blocking (793 documents, 0 unowned against a baseline of 0),
`correction_register` 105 · OWNER 3 · FIXED 101, document agrees.

The full unit sweep was started at `e3a640b` and **stopped at 10%** (no failures
to that point) because it was running at roughly ninety minutes on two vCPUs. That
is a partial run and is labelled as one; the last complete sweep remains
`b17bfaf`. Nothing in this pass is claimed on the strength of the partial run.

**`DATA-STALE-HISTORY` is closed, by an import and by nothing else.**
The block was that the newest cached bar was 2026-03-25 and this build reaches no
market-data host, which made "refresh the history" sound like something only the
owner could arrange. `scripts/import_price_history.py` turned it into a merge —
any CSV exported from anywhere is validated bar by bar, appended only where it is
newer than the cache, backed up, and recorded with its source path and sha256,
refusing an inverted or out-of-envelope bar, a duplicated day, and an export
overlapping the cached range beyond its boundary day. On 2026-11-04 it was used:
**187 bars covering 2026-03-26..2026-10-30**, so the file the gate reads now ends
six days ago instead of 225. The probe closed the finding by itself, which is the
point of it being a measurement.

Two things are recorded beside that closure rather than after it. The provenance
names `/tmp/export.csv` and **no vendor**, so the bars' origin is recorded, not
verified — the register prints that caveat inside its own evidence line instead of
reporting a clean bill of health, and a test pins that it does. And fresh data did
not produce a servable model: see `MODEL-166-DAYS-OLD`.

**The retrain the owner asked for was run fifty-eight ways and refused every time, on quality.**
This is the one register entry where the honest answer is "no" rather than "not yet". With the
history current, a 6y/2y horizon-5 candidate reached OOS accuracy **0.5549** against a same-window
majority baseline of **0.5549**, balanced accuracy 0.5000, AUC 0.495 (lower bound 0.487), and
predicted **UP for 100% of samples**. A leakage-safe sweep of thirty-plus configurations — ranked on
purged chronological CV, the winner frozen and evaluated once — reached OOS accuracy **0.4534**
against the same baseline, AUC 0.4582 with a moving-block lower bound of 0.3782 and p=0.99999
against the majority class. A 56-scenario ablation across horizons 1/3/5/10, filtered and unfiltered
targets and seven feature families recorded **0 metric passes**: two scenarios cleared the AUC
condition and missed the accuracy condition, two did the reverse, and the best of them — horizon 10,
volatility family, 28 features — ranks at AUC **0.5981** (0.5141..0.6848) and still finishes **2.3
points below always-up** (0.5577 against 0.5803), with the prior shift flagged and p=0.86 against the
majority class. All three archives are `evaluated_not_promoted`, and registering any of them would
have made the age gate green by putting a coin-flip with a bias in front of real orders.

The conclusion is narrow and worth stating plainly: on daily price-derived features over this
window, the ranking that exists is not convertible into accuracy above the base rate, and the
promotion gate asks for both. So `MODEL-166-DAYS-OLD` stays OWNER with a better question than it
had. Not "will someone retrain" — answered fifty-eight times — but which of three the owner wants:
a feature set carrying information this one lacks (funding, positioning, venue flow), trade-level or
account-operational evidence a directional classifier cannot produce, or a deliberate policy change
with its reason written down. Re-running the same search is not on that list.

**The multi-symbol adaptive model is the fifty-ninth to sixty-first attempt, and the asymmetric
objective is the sixty-second — none promoted, and the last one refuted its own premise.**
Purged expanding walk-forward over eight symbols, `evaluated_not_promoted`:
baseline features **0.5081** against a same-window majority baseline of **0.5214** (AUC 0.5040,
lower bound 0.4990), macro+institutional features **0.4994** against the same 0.5214 (AUC 0.5015,
lower bound 0.4963). Six of eight symbols then seven of eight sit below their own constant
predictor. The drag is concentrated rather than uniform — BTCUSD −5.41 pp and GBPUSD −2.08 pp
contribute about equally to a pool in which BTCUSD is a sixth of the rows, so dropping the worst
symbol would not fix the pool. What the macro set bought is ranking and not accuracy: gold's AUC
goes 0.5095 → **0.5365** with a lower bound of **0.5174**, and USDJPY's goes to 0.5179 with a lower
bound of 0.5010 — the only two per-symbol AUC lower bounds above a half in the whole run — while
both still sit under their own always-up baseline on accuracy.

**The macro report was a day older than the code that was supposed to have produced it.** Those
figures read 0.5124 / 0.5033 and a gold lower bound of 0.5076 in the previous pass, taken from
`walk_forward_report.json` as committed. Re-running the committed trainer — deterministic, and
confirmed by reproducing the baseline candidate's 0.5081 / 0.5040 exactly — produces 0.4994 /
0.5015 instead, because the report predated the per-symbol calibration-tail change that landed
with it. The committed numbers were not wrong when written; they were no longer reproducible. Both
reports were regenerated from the committed code, and the deck quotes the reproducible figures and
says which ones it replaced. The asymmetric objective then priced the two directional
mistakes per symbol from each fold's fit window instead of typing priors: a false long costs
**1.00** of a missed entry in gold, **0.96** in bitcoin, **0.77** in ethereum, **0.95** pooled, so
the cost-optimal threshold lands at 0.499, 0.491, 0.436 and 0.486. The asymmetry the experiment
was built on is four percent between gold and crypto, smaller than the fold-to-fold variation, and
no arm beats the 0.5480 baseline at either threshold: the adaptive ensemble gains 2.1 points
(0.4964 → 0.5173) by moving off 0.5, the symmetric booster scores exactly the baseline by
predicting UP for 100% of rows, and the asymmetric objective breaks that habit at a cost of 2.5
points (0.5225). Decision rule: keep. Objective: not a substitute for ranking. That decision is
recorded as [ADR 0038](../decisions/0038-directional-costs-are-measured-per-symbol-and-the-decision-threshold-follows-the-measurement.md)
— measure the costs, let the threshold follow the measurement, do not reweight the fit — and the
walk-forward report now carries the answer for the eight-symbol candidate itself rather than for a
three-symbol proxy: `cost_threshold_view`, scored on each fold's measured costs and persisted with
`oos_predictions.csv.gz` so it can be re-derived. Its verdict is another refusal. Pooled accuracy
0.5081 → **0.5034** at a mean threshold of 0.5003 (measured false-long ratio 1.00), and 0.4994 →
0.4976 for the macro variant. Per symbol the rule helps where the ratio is furthest from 1 and
nowhere near enough: bitcoin 0.4999 → 0.5135 against a 0.5540 baseline. The talk and the two
figures are `docs/ml/presentation-multisymbol-adaptive.md` and `docs/ml/figures/`, drawn from the
archived reports by `scripts/plot_multisymbol_findings.py`.

**Both debts the previous pass left are now paid, in one run each.** `pytest tests/unit` over
the whole tree: **31 397 passed, 115 skipped, 2 xfailed, 0 failed in 48m00s** at `97d1959` —
the first complete sweep since `b17bfaf`, and the nine failures it surfaced are fixed above
rather than deselected. `scripts/gate_mutation_probe.py` over **the whole list, all 37 tuples,
in one run**: 37 PROVEN, 0 unproven, exit 0, tree clean afterwards — so the previous pass's
"35 tuples, most proven over the whole list and the last two proven alone" is now a single run with
nothing carried forward, and the two rows added in these passes (the asymmetric objective, and the
candidate scored at its own break-even) are among the 37.
The two xfails are the 2 known ones: an existing owner-gated ledger case and Gate M's positive
control, which is strict and named to `docs/AB_ML_VS_BASELINE.md`.

**The 2026-11-05 history refresh moved every baseline, and three committed artefacts still
encoded the old window.** The import appended 187 bars (newest 2026-10-30, recorded in
`data/XAUUSD_40Y.provenance.json`), which is a fix, and it invalidated three things that were
true of the data it replaced. (1) **Gate M now fails**: on 756 refreshed OOS bars the ML scores
0.5833 against the trend rule's 0.5952, a lift of **−0.0119**, so `ml/saved_models/ab_baseline_report.json`
records `ml_beats_baseline: false`. The gate was left failing — the CI job `gate-m-ml-edge` still
enforces it, the unit test that runs the same A/B is `xfail(strict=True)` naming
`docs/AB_ML_VS_BASELINE.md` §"Re-measurement 2026-11-05", and the numbers are in that document
including the awkward part: the ML is **less accurate and more profitable** (Sharpe 3.03 against
2.86, mean return per trade 0.00553 against 0.00523). A gate that reads only accuracy cannot see
that, which is the same argument the asymmetric-loss work made from the other direction.

**The one number in that report that flattered the model has now been walked forward too.**
`ml_as_filter` — the rule's trades taken only when the ML agrees — scored 0.617 with a Sharpe of
3.89, and it had been quoted nowhere while the failing gate was quoted everywhere, because one
supported the decision already taken and the other did not. `scripts/measure_ml_filter_walkforward.py`
re-ran the same A/B across six anchored windows (252 OOS bars each, horizon 5): the filter beat the
rule on trade Sharpe in five of six and on mean return per trade in five of six, and the ML *alone*
beat the rule's accuracy in three of six — the −0.0119 above, seen from the other side. The sixth
window is the one where the rule was already losing and the filter made it worse. Nothing was
promoted on it and no gate moved: the accuracy floor is unchanged, `gate-m-ml-edge` still fails,
and ADR 0041 records why — re-scoping Gate M to risk-adjusted return after seeing the result it
would admit is the owner's call, not an engineer's. Report: `ml/saved_models/ab_filter_walkforward.json`;
write-up: `docs/AB_ML_VS_BASELINE.md` § "Walk-forward 2026-11-05".

**The data path had four faults that all presented as "nothing works".** The multi-symbol tick
feed — the only thing that prices the seven non-gold symbols — was never instantiated or started;
provider keys were copied at construction and a symbol with no configured source had its poll task
exit at startup, so adding a key changed nothing; `start()` ran six external feeds inline at
fifteen seconds each against a sixty-second app startup budget, so an offline box never finished
starting the data layer at all; and the chart asked the price engine and Yahoo while
`data/approved_sources/ohlcv` held ~70,000 hourly bars per symbol back to 2015 unread. All four
are fixed and pinned (`docs/architecture/DATA_PATH.md`, ADR 0042): the price path starts first and
bounded, credentials are read at poll time, the exports serve every symbol labelled
`historical_only` with `as_of`, `/api/data-layer/tick` answers with a `reason_code` instead of a
shrug, and `api/ws_live` reads the feed's quote surface. Measured here with no keys, no Redis and
no network: `start()` in 0.8 s, EURUSD 1h returning 300 bars to 2026-10-30, 5,000 bars spanning
208 days, and `no_source_configured` naming the variable to set.

**The client had four lists of its own.** Six symbols where the allowlist holds
eight, so `AUDUSD` and `USDCHF` could be traded but not charted; `1m`/`5m`/`15m`
offered on every candle surface although the exports hold no minutes, so three of
six buttons were dead ends; `1w` and `1M` — the two that show years — absent; and a
flat 300-bar request in the terminal, which is about a fortnight of an hourly
series. `historical_only`, `as_of`, `diagnosis` and `history-coverage` were all
produced by the server and read by nobody, so history drew under a live-styled
price and four different reasons for a silent feed all read `STALLED`. The menus
are now read from the deployment itself (`frontend/src/lib/chartCoverage.ts`, ADR
0043), bundled bars carry `HISTORICAL · ends <date>`, and a missing tick names its
reason code and the variable to set. Sub-hourly timeframes are marked rather than
removed, because a deployment with an intraday provider does serve them. The
health grid now lists the multi-symbol feed too, per symbol, which is where
"nothing moves" was invisible.

**The trade strip was a fifth list, and it was the trader's.** ADR 0043 made the
chart menus ask the deployment; the terminal's symbol cards kept a hand-copied
twelve "mirroring" the feed config while the catalogue held seventeen and the
feed config fifteen — all three, under the rule the page's own comment stated,
agreeing only by coincidence of the day. The strip is now derived from
`GET /api/trading/symbols` (the list the order path accepts), the slash rule is
code instead of prose, and the offline default is pinned to the catalogue,
order included, because digits 1–9 select by index (ADR 0044). Moving the list
also unmasked the F1 matrix's Trade row: it had been passing only because the
page crashed before rendering in full-suite runs, and the identical-render
finding — Trade looked the same with the backend up or down — was real at HEAD.
The strip now marks an unreachable catalogue beside the cards it affects.

**The presence was wearing a different interface than the one the owner
approved.** For three days `/ai-core`'s idle plane was a procedural panel-stack
with a canvas-drawn head — a composition switched in on 2026-11-03 — while the
approved artwork sat in the tree unused, and the artwork itself was one print
behind the owner's current version. ADR 0045 puts the picture back as the
presence's face, swaps the artwork file for the 2026-11-06 print, re-measures
every overlay onto it, retires the five pedestal buttons the new print removed
(a control over an element that is not in the picture is a dead control), and
makes the print's own "SUMMON ANY WORKSPACE" band a real summon control. The
chamber survives as a caller-selectable composition; the drawn head no longer
renders in the picture composition at all.

**The order gate had frozen at eight instruments while the terminal grew around
it.** Found by re-running the full unit suite: one backend test still parsed a
frontend array that ADR 0043 had deleted, which aborted collection outright —
and repairing that parser honestly exposed the real defect underneath. The
shipped gate permitted the old eight; the strip and the order ticket offer the
twelve the price channel broadcasts; a default deployment therefore refused
XAG/USD, XPT/USD, NZD/USD and USD/CAD at commit — the recorded ETHUSD failure
with four more names, pre-existing and invisible because the old test looked
at the chart picker's list, which happened to equal the gate. ADR 0046 anchors
the gate to the broadcast set (equality enforced both directions), grows the
default to twelve, and pins the three configured-but-unbroadcast indices by
name instead of leaving them hidden in a regex that could not spell them.

**"The adapter exists" was true of a class nothing in production constructs.**
F61/F107's close-out tested `AsyncOANDAConnector`; `BrokerFactory` hands
`BROKER_TYPE=oanda` the synchronous `OANDAConnector`, which had no
`place_market_order` — so every OANDA deployment kept refusing at startup while
the register recorded the adapter as written, and the concrete-connector
autospec sweep never saw the class because its base was `object`, not
`BrokerConnector`. Fixed 2026-11-06: the sync connector gained the adapter
(same side refusal, same wire fields, same `MarketOrderResult`), `BrokerConnector`
as its base swept it into the executor contract tests, and the factory's
product — not an alias — is now what the tests pin, for all 22 registered
broker names. The `known_gap = {"oanda"}` exemption fired and was removed the
way its docstring promised. What remains of the finding is exactly what it
says: venue evidence — one practice order through
`scripts/record_venue_evidence.py oanda`, which needs OANDA practice
credentials and nothing else.

**The order ticket's offline dropdown was the last hand list, and it is no
longer.** `OrderEntryForm` imported nothing and carried five symbols of its
own — a list nobody verified, agreeing with the gate's old eight only by
omitting four instruments the deployment prices (ADR 0047). It now reuses the
strip's verified fallback: one offline default, one verification path, from
the catalogue through the broadcast set to the gate. The pattern from 0043 is
finally closed everywhere it appeared: no surface of this platform carries a
hand-maintained list of instruments.

**Oil and the indices are tradeable, and the instrument chain is now equal at
every link.** ADR 0048 closes the `KNOWN_UNBROADCAST` pin from 0046: the feed
config, the broadcast set, the order gate, the catalogue, the trade strip and
the ticket's fallback all hold the same fifteen instruments, enforced in both
directions. Doing it honestly cost two things the easy version would have
kept: the catalogue's `US500` and `UKOIL` entries, which nothing anywhere
could price (a catalogue entry is a claim that the platform trades it, not
that the instrument exists in the world), and three client normalisers that
would have sliced `NAS100` into the nonsense pair `NAS/100` — one of them
under a test asserting exactly that, "six chars — documented limit". The slash
rule now lives once, in `toSlashSymbol`: six letters split, everything else
passes through. Venue-side tradability of CFD indices at a live broker remains
a venue question, recorded in the decision.

**The presence picture came to life — by contract, not by decoration.** The
owner put the live screenshot beside the intent and named the gap: truth
without behaviour. ADR 0049 specifies the life before drawing it — five rules,
the first of which is the whole design: the presence is alive exactly as much
as the evidence is alive. Five evidence channels (presence, model route,
agents, risk, market) now flow as light filaments from panel to core, derived
from the same inputs the presence state derives from; a channel that changes
sends a visible pulse and the core flares; the figure breathes with the
derived intensity; the speech core runs only on a measured speaking flag; a
dead system empties the canvas instead of animating an outage; reduced motion
is absolute and the parallax moves the whole frame so no control drifts. The
one decorative number in the engine — the speech envelope — is written down,
bounded, and gated, because the line between presentation and fabrication
should be a documented line, not a vibe.

**The one synthetic number is gone; the paper venue cannot price its own
fills.** ADR 0050 demoted the speech envelope to a documented fallback: the
cloud TTS element is owned, therefore analysable, therefore measured — the
presence core now tracks the RMS of the voice the operator actually hears,
polled on a lane no React component re-renders for. And the gap register's
§25 contract (paper execution quote provenance) now holds on this branch too:
the paper runner no longer promotes the broker's seed table into synthetic
ticks (a quoteless runner idles; a quote without a provider timestamp is not
a quote), the order request carries the quote's own bid/ask/timestamp/source,
and the paper FIXRouter judges that evidence at the door — mid-only, non-
finite, inverted, untrusted, future, or stale quotes are refused fail-closed
without halting the router, and fills are priced only through the broker's
timestamp-aware observe_tick gate. The risk manager refuses NaN and infinite
equity, prices, and quantities at the choke point, where `nan <= 0` used to
wave them through to a minted approval token.

**The whole figure answers, and the owner's own write-ups now govern the
work.** The `eeb9ce1b` line was merged (additive paper-costs, holdout and
evidence work; the §25 domain kept as this branch's registered
implementation), and the owner's presence scope — recorded 2026-10-16 on the
`340fc2bc` line as `ACTIVE_PRESENCE_VOICE_HANDOFF.md` — was read and applied:
ADR 0051 gives the figure an energy anatomy (spine←presence, arms←agents,
legs←market, halo←model route), so the whole body reacts to measured
evidence and visibly dims where a channel is dead, with the measured voice
loudening the spine. The handoff's forbidden things are still forbidden — no
invented lip sync, no unseen rig — and its requested-but-unbuilt things
(reviewed gold rig, transformations, real-device canaries) are recorded as
open governed work in `audit/CROSS_BRANCH_INTENT_REVIEW_2026-11-06.md`
rather than claimed.
(2) **The component-skill ledger could not be re-measured at all**, and that predates the
refresh: `scripts/measure_component_skill.py` asked `fetch_gold_ohlcv` for 40 years, and the
plausibility gate refuses any window reaching the 441 impossible bars in 2001-2011, so the
committed ledger had drifted from the strategy sources changed in `ff381e8` with no way to
regenerate it short of overriding the gate. It now loads the documented clean span (7 years) and
has been re-measured on it: **28 components, one with skill** — `SMCICTStrategy`, weight 0.0026,
AUC 0.5124 with a Bonferroni bound of 0.5026 over m=11. That is the first non-zero weight in the
ledger, and 0.0026 is not a mandate to trade on it. (3) `test_the_committed_series_reports_itself_stale`
asserted the 40Y file was months old; it is six days old now, so the assertion moved to the 5Y
extract, which is genuinely 226 days old, and a new test pins what the refreshed file must say
about its own import. Separately, `ml/cached_series.py::describe()` crashed with `AttributeError`
on any file whose provenance sidecar is a list rather than an object — which is the shape
`import_price_history.py` writes — so the one caller asking what happened to the data got a
traceback instead of an answer. It reads both shapes now.

**The last `PARTIAL` is waiting on one order, and the recorder for it exists.** The block
is that the newest cached bar is 2026-03-25 and this build reaches no market-data
host, which made "refresh the history" sound like something only the owner could
arrange. `scripts/import_price_history.py` turns it into a merge: any CSV exported
from anywhere is validated bar by bar, appended only where it is newer than the
cache, backed up, and recorded with its source path and sha256. It refuses an
inverted or out-of-envelope bar, a duplicated day, and an export overlapping the
cached range beyond its boundary day — two versions of one day is a manual
decision, not a merge rule. The trainers' own integrity check is untouched: an
import that would introduce a malformed bar is refused here rather than found by a
training run that will not start.

**The last `PARTIAL` is waiting on one order, and the recorder for it exists.**
`F61/F107` cannot close by reading source: the OANDA adapter is written, maps
sides and is guarded at both startup paths, and none of that proves the venue books
the side asked for — `_units()` treats an unrecognised direction as SELL, so the
claim being made is "the side came back", not "an order went through".
`scripts/record_venue_evidence.py` places one minimum-size order through whichever
adapter is named — oanda, paper, alpaca, binance, bybit, ibkr, because the owner
asked for every connected venue — and refuses a live account, an unidentifiable
account type, a side it cannot normalise, and a booked side that disagrees. A
hand-placed order can be recorded with `--from-json`, marked `by-hand`, and does
not close the finding.

**F95 has a preflight, and the sandbox fails it.** `scripts/ci/runner_preflight.py`
measures a candidate machine against the runbook's table and prints the `config.sh`
line with the `hopefx` label; the tests read the minimums back out of that table so
the script and the document cannot disagree. Run here on 2026-11-04 it reports **2
vCPU, 3.8 GB RAM, 14.5 GB free** — below all three rows, which is the measured
reason the sweep takes 45–50 minutes. The runner still needs a machine; nothing in
this repository can supply one.

**`BALANCE-SOURCE-SPLIT` closed by deleting the human from the middle of it.** The
finding had one step left for months and that step was not code: seed the ledger
from broker figures only an operator could read, then flip
`WITHDRAWAL_DEBITS_LEDGER`. Owner decision 2026-11-04: reconcile automatically
from whatever broker is connected. So `get_balance` seeds the ledger on the first
read, from the figure the broker just gave, citing
`reconciliation:broker:<ClassName>`; a second read writes nothing, and a figure no
source established is never seeded. The withdrawal gate stopped reading a global
flag and now resolves per account — an explicit env value wins either way,
otherwise an account with ledger history is debited against it and an account
without keeps the legacy path instead of being refused against rows that do not
exist. `ADR 0036`, outcome observed.

Three defects came out of rewriting the tests that pinned the old contract, which
is the part worth recording: the "flag defaults to off and nothing is debited" case
failed in exactly the place it mattered (a funded account writing a debit row with
no flag set), `ledger_authoritative` stayed hardcoded `False` in the response that
had just taken the ledger's number, and the register probe needed its second half
before it could claim `FIXED` — with `api/payments.py` unreadable it still reports
`PARTIAL`.

**`SEC-ROTATE` closed, by making it measurable rather than by asserting it.** Both
credentials are recorded as rotated on 2026-11-04 in
`docs/security/CREDENTIAL_ROTATIONS.toml` — the superadmin credential with where it
lived and who confirmed the superseded value stopped working, the Vercel token with
its deletion. The probe reads that file, checks the tree **first** (a `vck_`-shaped
value anywhere still reports `OPEN`, because that is an exposure and not a
documentation gap), and closes the finding itself. The runbook used to ask for the
record in prose here; a record only a person can read can only be closed by a
person declaring it, which is how a rotation becomes a memory.

**`MODEL-166-DAYS-OLD` was worked and did not close, because the fit was never the
problem.** The owner chose retrain-and-register, and the retrain ran
(`scripts/retrain_horizon5.py --years 6 --oos-years 2`): horizon 5, 224 features,
OOS accuracy 0.5488 over a holdout ending 2026-03-18. `promote()` refused it with
`StaleTrainingDataError` — the newest cached bar is 2026-03-25, 224 days old
against the 30-day limit the gate applies to `data_end`. Three further gates refuse
it too (0.5488 below the 0.60 floor, no base-rate or AUC bound measured, no P&L
reconciliation snapshot). The artifact is registered as a staging candidate and
kept at `ml/saved_models/candidates/advanced_oos.73c9958fc098.pkl`; the shipped
bytes and the authoritative registry entry are untouched, so the platform still
ships the 131-day-old model and still refuses inference on it. **New finding
`DATA-STALE-HISTORY`** names the real blocker, with a probe that reads the last bar
of each cached history (not its mtime) against the same `MODEL_MAX_AGE_DAYS` the
registry gate uses, so a refreshed file turns both green together. What closes it
is a backfill from a reachable data source, not another training run.
`docs/ml/CANDIDATE_2026-11-04.md` is the worked record.

The runbook was also wrong in a way only running it reveals: it documented
`scripts/retrain_model.py --timeframe H1`, which has no local H1 file and falls
back to Yahoo Finance, which is unreachable here. Corrected to the offline path,
with the `--csv` form for the RF/XGB pair and the reason a retrain is not a
promotion.

**The capability screen's four remaining rows were read.** `capability_callers.py`
flags a live capability whose symbol is never named a second time; it found four,
and all four are false positives of symbol matching — a route handler the router
calls (`vision_interpret`), a helper its own module calls (`pointingPoint` from
`trackFromHands`), a class its factory builds (`AppSurface` via `describe_app`),
and a record its own function constructs (`CycleReport` in `run_cycle`, behind an
opt-in loop). Each inspection is recorded with a proof — a substring that must
still be in a file — so a rename expires the explanation and `--check` fails. The
screen still counts all four as flagged; only the "needing inspection" number
dropped, from 4 to 0. `--check` was previously an argument that did nothing, and
now returns non-zero on an uninspected row or a stale proof. Gate row
`capability_caller_explanations_expire` with its mutation.

**A gate caught this pass's own work, which is worth recording.** The new
`/safe-platform/schedules` endpoint shipped without a capability row, and
`test_ai_control_plane_authorization.py::test_every_endpoint_is_classified`
failed the full sweep on it. The row was added as `_VIEW` (the inventory reports
and cannot start, stop or re-time anything) and the suite went green at
`6d0e581`. That is the control doing the job it was built for, found by the suite
rather than by a reviewer. `correction_register --check`: 105 findings · OPEN 0 · PARTIAL 1 · OWNER 4 ·
FIXED 100. `docs_registry`: 793 documents, 0 unowned. `doc_metrics --check`: 48
figures, 0 drifted. `docs_freshness --check`: 0 blocking. `verify_skill_claims`:
56 claims, 0 stale, and the documented skill count is now checked against the
directories on disk (71; `ls` shows 74 and three are not skills).

**Dependency warnings, read rather than quoted.** `pip-audit` on the CI lock: 2
advisories in 1 package (`ecdsa 0.19.2`, no fix published), reached through
`hdwallet`. `npm audit` on the installed frontend tree: 20 advisories, 18
moderate and 2 low, all dev tooling, 0 critical. The owner has three options and
no default: `docs/audit/2026-11-04-dependency-advisories.md`.

**Still queued, and that is the measurement.** The self-hosted workflow ran on
this push and went **queued** in 4 seconds with no runner registered; the run
before it stayed queued 50m55s and was cancelled by the next push's concurrency
group. `gh run list` shows both. That is F95's remaining half and a machine, not
a commit.

## Verification pass — 2026-10-21

**Capability count corrected by code.** `ai/hub/capabilities.py` declares 233 rows
`live`. `verify()` resolves 233 of 233 evidence locators, which checks that a file or
symbol exists and nothing more. `readiness()` measures production reachability: **7 pass,
226 unknown** (the 7 are `workspace.nl_commands`, `agents.orchestrator`,
`vision.source_selection`, `ui.schema_driven_panels`, `ui.layout_engine`, `ui.accessibility`,
`legacy.cognitive_stream`). The honest reading is 233 declared, 7 reachable, 226 unmeasured.
The "233 live" headline in `backlog_report.py` is a declaration count, not a runtime fact.

**Fixed:** `ml/drift_monitor.py` Gaussian fallback is seeded per feature
(`zlib.crc32(feat_name)`), so PSI and KS no longer vary between runs. Pinned by
`tests/unit/test_drift_monitor.py::test_gaussian_fallback_is_deterministic_across_runs`, which
fails on the unseeded code and passes on the fix.

**Fixed 2026-10-21: scan runner unreachable in production.** `core/router_registry.py` now mounts the authorised scan router at `/api/superadmin/scans` and wires its tick provider. Before this, the production app (`python app.py`) had no scan endpoints: the only mount was in `api/server.py::create_api_app`, which production never calls. Measured by a request: unauthenticated `GET /api/superadmin/scans/targets` returned 404 before and 401 after. Pinned by `tests/unit/test_authorized_scan_is_mounted_in_production.py` (red before the change, green after; also asserts every scan route depends on `require_superadmin_2fa`). Router, auth-coverage and superadmin tests: 970 passed. Gate A: passed.

**Correction 2026-10-21:** an earlier note said the `/api/v1/superadmin/*` mirror returned 503. That was the server still starting (and a TestClient without lifespan). On a restarted live server `/api/v1/superadmin/scans/targets` returns 401, the same as `/api`, and `/api/v1/health` returns 302 once ready. `/api/v1/superadmin/ai/summary` returned 404 and is not investigated.

**Fixed 2026-10-21: corrupt scan-store files were overwritten.** `security/authorized_scan/store.py` read a corrupt JSON file as empty, logged nothing, and the next write (runner or API) replaced it. Reproduced before the fix: a corrupt `findings` file read as `[]` and was overwritten. Now a corrupt file raises `ScanStoreCorrupt` and is logged; a missing file still reads as empty. Pinned by `tests/unit/test_authorized_scan_corrupt_store.py` (two of three red on the old reader, all green after). All 81 authorised-scan tests pass. The kill switch already failed closed on corrupt state and is unchanged.

**Still open from PR #370 (not fixed):** kill-switch clear writes its audit line through the logger after the state change, not into a durable store. Choosing the durable store and ordering is a design decision, so it is recorded here, not changed.

**Refusal contract — closed 2026-10-21 (AGENTS.md rule 2: unmeasured is absent, never zero).** A refused model prediction is `None`, never a neutral 0.5, at every producer that can refuse: `core/signal_engine.py` (`_predict_advanced`, `_predict_basic`, `_compute_ml_probability`, the LSTM blend), `ml/advanced_predictor.py` (`_neutral`), `ml/lstm_signal_layer.py` (`_neutral`), `ml/inference_engine.py` (the fallback result; a predictor exception or absence now abstains with `predictor_failed` / `predictor_unavailable`, instead of blending a 0.5), `ml/live_inference.py` (`AdvancedModelPredictor.predict_proba`, all refusal returns; `predict_signal` returns neutral with `probability: None`), `ml/robust_predictor.py`, `ml/regime_conditional.py`, `ml/signal_features.py`, `analysis/chart_analysis.py`, and `brain/hopefx_brain.py` (an absent XGBoost or LSTM probability is never blended; `BrainDecision.ml_probability` is nullable). Consumers: `_run_signal_filter` refuses an absent probability before any gate (runtime guard, `docs/GATE_EVIDENCE.toml` row `refused_probability_never_trades`); sizing returns zero; `SignalEvent.probability`, GraphQL `Signal.probability` and the order intent are nullable; the decision engine treats a refused ML view as an explicit fail-closed veto, as before, not as a confidence of 0.0. Evidence: `tests/unit/test_refusal_is_none_not_neutral.py` (11), `tests/unit/test_typed_events.py` (14), and 350 related unit files green (8,888 passed). **Coverage slice (2026-10-22), same contract.** The per-module coverage gate blocked the producer slice on three touched modules. Tests were written to lift them above 80% (gate run, `scripts/pre_commit_coverage.py`: `ml/robust_predictor.py` 90%, `ml/regime_conditional.py` 89%, `execution/paper_runner.py` 95%). Tests: `tests/unit/test_robust_predictor_branches.py` (34), `tests/unit/test_regime_conditional_live_paths.py` (24), `tests/unit/test_paper_runner_signal_paths.py` and `tests/unit/test_paper_runner_loop_paths.py` (21 and 21 new). Writing them surfaced real defects, fixed in the same slice: (a) `RobustPredictor.fit` could never train: feature engineering drops warm-up rows but labels, weights and regimes were not cut to match, so every fit raised an inconsistent-length error; (b) `RobustPredictor` walk-forward trained fold 0 on zero rows; (c) `RobustPredictor._estimate_return` gave a bearish call a positive expected return (the sign was counted twice); (d) sample weights were not trimmed with the embargo; (e) `RegimeConditionalModel.predict_live` fell back to probability 0.5 and proceeded when `predict_proba` raised, which is a neutral signal; it now refuses; (f) `predict_live` and `predict_with_orchestrator` refusals returned 0.5 probabilities and class-0 predictions; they now return `None`. The coverage hook is now `require_serial: true` in `.pre-commit-config.yaml`: pre-commit ran its batches in parallel on the 2-core runner and a module at the end of a batch blew its fixed 60 s budget (19 s alone). The threshold is unchanged. Neither `RobustPredictor` nor `RegimeConditionalModel.predict_live` / `predict_with_orchestrator` has a production caller in the signal path (`RobustPredictor` is re-exported and used by `scripts/measure_component_skill.py`; `RegimeConditionalModel` is imported by `ml/signal_filter.py`), so the defects were latent, not live. **Closed 2026-10-22 (same branch, same contract).** (1) `ml/advanced_predictor.py` `_rl_predict`: HOLD and any action outside the 3-action contract now abstain (`None`) instead of voting 0.5; the ensemble already drops an absent leg. Guard: `tests/unit/test_rl_leg_abstains_not_neutral.py`, injected defect 4 red, `docs/GATE_EVIDENCE.toml` row `rl_leg_abstains_not_neutral`. (2) `ml/regime_conditional.py`: a missing tick is `data_quality = None`, which refuses (`quality_gate_passed: False`, `probability: None`); it no longer passes as 1.0. Injected defect 2 red; row `regime_unmeasured_quality_refuses`. (3) `RegimeConditionalModel.predict_proba` starts from NaN and raises if any row has no model, so no neutral 0.5 can leave the function; `tests/unit/test_regime_predict_proba_refuses_unscored_rows.py`. (4) `core/decision/HOPEFXDecisionEngine.py`: a veto with no measured probability records `ml_probability = None`, not 0.0. **Closed 2026-10-22 by owner decision (fall back to base confidence).** The field's default is now `None`. Sizing and the executor use `base_confidence` when no measured probability exists (`HOPEFXDecisionEngine._sizing_probability`; gate row `unmeasured_ml_sizes_on_base_confidence`; injected defect 1 red). Previously an unmeasured view sized to the 0.01 floor through the risk clamp. Explicit ML refusals and disagreement vetoes still stop the trade. (5) `ml/shared_serving.py` (shared RL, from `6758522eb`): the default artifact loaders used bare `PPO.load(path)` / `joblib.load(path)`, which the provenance gate correctly reported as an ungated deserialisation. Each loader now reads the artifact once, checks its bytes against the manifest digest, and deserialises those same bytes (`_verify_integrity`). Row `shared_rl_artifact_digest_at_load`; injected defect 2 red. (6) `alembic/versions/7e3a9c2f6b41_shared_rl_serving_pointers.py` lacked the `create_all()` guard, which reopened `MIGRATE-OVER-CREATEALL`; the guard is added and the register agrees again. (7) `ml/shared_serving.py` imported `ai.learning` (forbidden `ml -> ai` edge); `ServingPointerConflict` now lives in `ml` and `ai` imports it. (8) `ml/shared_serving.py` `_policy_confidence` returns `None` when the policy cannot be read or scores non-finite, not 1/3; `SharedRLDecision.confidence` is nullable. (9) Veto (4) is guarded by `docs/GATE_EVIDENCE.toml` row `decision_veto_ml_probability_absent`; injected defect (`None` back to `0.0`) 1 red. **Coverage, same branch.** On the gate's own test selection, `ml/shared_serving.py` measures 82% and `ai/learning/experience_store.py` 87% (gate threshold 80%). Tests added: `tests/unit/test_shared_rl_serving_refusals.py` (50: manifest, path, artifact, timeframe, review, market-state and signal-feature refusals) and `tests/unit/test_experience_store_refusal_paths.py` (4). `test_shared_rl_serving.py` now imports the store directly, so the gate selects it for that module. **Closed 2026-10-22 by owner decision (absent, not 0.5).** `ml/models/ensemble.py` `_calculate_model_confidence` returns `None` for a model with no performance history. Such a model takes no weight in the combination or in `_update_weights`, and the ensemble confidence is `None` when no member is measured. Tests: `tests/unit/test_ensemble_unmeasured_model_has_no_weight.py`, `tests/unit/test_ml_extended.py`, `tests/unit/test_ml_models.py`. **Closed 2026-11-04, the two items that note left open.** `_combine_predictions` no longer returns `0.0`: an ensemble with no members reports `prediction=None`, `confidence=None`, `volatility_factor=None` and `consensus="unmeasured"` (it said `divergent`, which is a word about agreement between models that were never asked), and an ensemble whose members are all unmeasured now reports `volatility_factor=None` instead of `0.0` — zero volatility is a measurement of a steady ensemble, not the reading you get for an empty one. `tests/unit/test_ensemble_unmeasured_model_has_no_weight.py` carries both cases. `ml/regime_conditional.py` reports `sentiment_score` and `macro_impact` as `None` when `get_ml_features()` does not send them, instead of `0.0`, which read as a neutral news reading that was never taken; a measured `0.0` still passes through as `0.0`, and the sentiment shrink is 1.0 (no nudge) for an absent reading. `sentiment_score`/`macro_impact` are optional payload keys in both `predict_live` and `predict_with_orchestrator`; `_rounded()` and `_sentiment_scale()` carry the rule. The 0.5 that remains in `HybridEnsemblePredictor` is a shrink of measured legs toward neutral when they disagree, not an absent value, and stays recorded as a calibration choice. Freshness gate (A0) is unchanged.

**Verified 2026-10-21 — three audit findings, measured rather than repeated.** (1) `ml/live_inference.py` class labels: the audit said column 1 is always read; the code resolves `labels.index(1)` and refuses any label set other than {0, 1}. Pinned by `tests/unit/test_live_inference_resolves_the_positive_class.py`; reverting to column 1 makes the reversed-order test fail. (2) `ai/gateway/audit.py` in-memory ring: high-impact calls are refused without a durable sink (measured: `AuditPersistenceUnavailable`). The ring is the low-impact path only and is labelled `in_memory_ring_buffer`; low-impact records do not survive a restart. Accepted by design, unchanged. (3) `strategies/dynamic_registry.py` `exec`: gated by `_DYNAMIC_STRATEGY_EXECUTION_ENABLED = False` (module constant), and behind the dry run. Unchanged. **Recorded, not changed:** `ml/live_inference.py` returns `0.5` on refusal. `0.5` is a neutral value that looks like a measurement, which conflicts with 'unmeasured is absent, not zero'. Changing it changes the return contract for every caller, so it needs a decision.

**Fixed 2026-10-21: online learner zero-filled leading price gaps.** `ml/online_learner.py::_extract_features` filled a gap in the first bar of the 24-bar window with 0.0, inventing a price of zero. It now refuses the sample (returns None), as width mismatch already does. Interior gaps are still forward-filled (causal). Pinned by `TestLeadingGapsAreRefusedNotZeroFilled` in `tests/unit/test_ml_online_learner.py`; red before the change, green after. 177 related tests pass. Measured stale in the same audit section, unchanged: feature padding and truncation (refused, see `test_width_mismatch_is_refused_instead_of_padded_or_truncated`) and the whole-window label (the target is now the next bar, with timestamp de-duplication).

**Verification pass 2026-10-21 — measured results at the current branch head.** Backend `pytest tests/unit -m 'not slow and not e2e'`: **28,028 passed, 78 skipped, 0 failed** (the first full run this pass had 10 failures; each traced to a change or a stale baseline and was fixed, see the commits). Frontend `vitest run`: **237 files, 3,340 tests passed**. `tsc --noEmit`: exit 0. `npm run lint` (`eslint .`): exit 0, with 2 warnings left in place (`AIChat.tsx` hook dependency, `AIIntelligence.tsx` unused `AgentRow`). `doc_metrics --check`: 0 drifted. `gate_evidence --check`: 41 of 48 proven. Correction register: **104 findings · OPEN 2 · PARTIAL 6 · OWNER 5 · UNVERIFIED 0 · FIXED 91**. Stale-probe fix: `REFUSAL-AS-FAILURE` now reads the viewer role instead of assuming `admin`; the role is `superadmin`, and the 403 handler is measured. <!-- doc-metrics: historical, measured 2026-10-21 -->
**Verification pass 2026-10-21 — measured results at the current branch head.** Backend `pytest tests/unit -m 'not slow and not e2e'`: **28,028 passed, 78 skipped, 0 failed** (the first full run this pass had 10 failures; each traced to a change or a stale baseline and was fixed, see the commits). Frontend `vitest run`: **237 files, 3,340 tests passed**. `tsc --noEmit`: exit 0. `npm run lint` (`eslint .`): exit 0, with 2 warnings left in place (`AIChat.tsx` hook dependency, `AIIntelligence.tsx` unused `AgentRow`). `doc_metrics --check`: 0 drifted. `gate_evidence --check`: 41 of 49 proven. Correction register: **104 findings · OPEN 2 · PARTIAL 6 · OWNER 5 · UNVERIFIED 0 · FIXED 91**. Stale-probe fix: `REFUSAL-AS-FAILURE` now reads the viewer role instead of assuming `admin`; the role is `superadmin`, and the 403 handler is measured.

**For the owner (not changed):** (1) Testimonials were removed from the landing page on 2026-10-20 in `97a5b3744` as unverifiable. They are not restored; restore only with sourced, dated testimonials. (2) `ml/live_inference.py` returns 0.5 on refusal (see above). (3) The register's `DENSITY-CANNOT-REACH` (1,244 sizes) needs the codemod with `--anchor ultra`, which changes the two non-default tiers. (4) `BALANCE-SOURCE-SPLIT` (P1, money) needs deposits to credit the wallet ledger before `get_balance` can read it. (5) Dependabot alerts need token scope.

**Still open (owner decisions or not yet verified):** the contaminated active model pointer (A0);
`exec` of model-authored code in `strategies/dynamic_registry.py`; the in-memory audit ring in
`ai/gateway/audit.py`; the FIX router REST path after explicit reject / FIXOrderNotSent / open
circuit, which needs review against the INV rules.

## Remediation pass — 2026-10-19

Branch `arena/eeb9ce1b-hopefx-ai-trading`, on top of `f3bd1f1`. Numbers and
transcripts live in `evidence/flows/truth-remediation-2026-10-19/`, not here.

**Fixed in this pass**

- `/signals/sentiment` fallback now reads `orchestrator.get_sentiment_summary()`.
  It previously called a function that does not exist, so it always returned the
  neutral default. Covered by `tests/unit/test_signal_sentiment_route_uses_orchestrator.py`.
- Engine signals ingested in the same second for the same symbol shared an id and
  overwrote each other in the active set. Ids are now unique (uuid4). Regression test:
  `TestEngineSignalIdentity` in `tests/unit/test_signals_router.py`, which fails on the old id.
- `api/signals.py` coverage raised from 67.4% (on `f3bd1f1`) to 80.7%, which the
  pre-commit per-module gate requires for any commit that touches the file.
- `ml/live_inference.py`: an unresolvable registry entry in the digest-mismatch check is
  logged at warning level instead of being skipped silently.
- Gate G escape-hatch tests now patch the one-line empty `KNOWN_VIOLATIONS` form the gate
  ships with; the old patch would have truncated the gate file.
- Regressions the data-layer rewiring had introduced. Production code now uses
  the `data_layer.orchestrator` seam, as gate G requires. The tests that patched
  the old internal location now patch the seam. Dotted monkeypatch strings and
  `import ... as` both resolve to the `MarketDataOrchestrator` instance, not the
  module, so those tests load the module with `importlib.import_module`.
- Super Admin route fixtures now carry the two-factor claim. A role-only override
  reaches a gate the routes no longer use.
- Deploy workflow (`.github/workflows/deploy.yml`): manual dispatch is bound to
  four required evidence inputs (`verified_commit`, `verified_run_id`,
  `verified_artifact_id`, `verified_artifact_digest`). The drift-preservation
  block had a syntax error and wrote its patch to a path it then used as a
  directory. That is fixed. The duplicate `envs:` key that dropped `DEPLOY_SHA`
  is fixed. The deploy job now reads the verified commit, not the dispatch ref.
  The gate precedence is parenthesised. The runbook is updated to match.
- Kubernetes workload images are digest templates filled by `release.yml`.
  `k8s/argocd-app.yaml` now uses the Helm-native digest parameters (see
  `docs/ai/AI_HUB_DECISIONS.md`, 2026-10-19).
- Frontend page-shell ratchet needs the frontend's installed dependencies. Install them
  with `npm ci` from the lockfile in the frontend directory. This was an environment gap,
  not a code defect.

**Still open**

- The 2026-10-18 AI Hub endpoints, `/ai-core` and AI Operations, were reviewed
  against `340fc2bc`. `docs/audit/AI_HUB_REVIEW_2026-10-19.md` records that
  branch's policy. Merging that branch would reverse the Super Admin Hub gate
  unless it is ported first.
- `rea doctor` reports `healthy: false` because the optional binary-analysis
  engines (Hopper, Ghidra, IDA, jadx, kuna) are not installed. Source import and
  graph comparison do not use them.
- Q5 (hardware) remains unanswered by the owner.

## AI Hub access boundary — 2026-10-18

**Landed on this branch:** the AI Hub is Super Admin only, on the server and in
the UI (AI_HUB_DECISIONS D5). Tests: `tests/unit/test_ai_hub_is_superadmin_only.py`
and `frontend/src/test/ai_hub_is_superadmin_only.test.tsx`.

**Still open, not assumed closed:**

- Two-factor on Hub endpoints. `require_superadmin_2fa` exists in
  `api/superadmin/_shared` and is not applied to `/api/ai-core/capabilities/app`
  or `/telemetry`. Deferred by the owner's scope for this milestone.
- `SuperAdminGuard` still discloses that the route exists (audit §4.4).
- WebSocket AI job events: checked 2026-10-18. Each frame is addressed to the job's
  own operator (`ai/jobs/progress.py:publish`), and `ai_jobs` is a private channel
  that needs an explicit subscribe (`api/ws_live.py`). No cross-user leak found.
  Whether a trader should see their own AI Assistant job updates is not decided.

## Shared-state scale package — 2026-10-13

The first institutional-scale package is described in
[`docs/runbooks/shared-state-scale.md`](../runbooks/shared-state-scale.md):
atomic support claims and holder-only transitions, shared AI owner leases and
cancellation, redacted retryable job-state outages, and Helm prerequisites before
multiple API replicas. Focused tests cover SQLite, actual runners, synthetic
Redis and a real local Redis service, plus rendered chart refusals. PostgreSQL
cases are provided for an isolated service and remain unverified in the local
sandbox. This is a reviewable implementation package, not a completed platform
or a production capacity certificate. Remaining six-area gates are listed in
that runbook; the existing backlog and owner decisions remain authoritative.

## Cross-repository integration gates — 2026-10-10

The control-plane/runner boundary now has local negative evidence. The shared
test refuses arbitrary execution fields and signed manifests changed to
`network=enabled` or `environment=live`; runner state corruption is reported as
non-durable, and restart recovery persists `interrupted` before another reader
can claim success. AI approval binding tests refuse changed parameters,
requesters, scopes, forged references and bare booleans. Exact test paths and
commands are in `docs/audit/2026-10-10-cross-repository-integration-gates.md`
and `/home/ubuntu/audit-work/fix-reports/10-integration-gates.md`.

This evidence is local and synthetic. It does not prove that a deployed
control-plane caller reaches the runner, or that a deployed container enforces
network namespaces, read-only mounts, cgroups/PID limits, seccomp, image
provenance or restart recovery. The runner remains paper/local-only; broker
connectivity, credentials, live trading and production deployment remain open.

## FIXRouter paper-mode live-fallback refusal — 2026-10-10

`execution/fix_router.py:FIXRouter._route` now treats `PAPER_TRADING=true` as a
paper-only policy: an absent paper broker or any paper-send exception is terminal,
latches the current router halted, and attempts a breach notification. Notification
failure is logged without enabling FIX or OANDA REST. Fake FIX and OANDA routes
were configured in the order regression so their non-use is measured, and a
separate startup test proves paper mode never calls `_init_fix`. The non-paper
branch inside `FIXRouter` retains its explicit FIX-first/OANDA REST route; this
does not by itself certify that the live application starts this router.

Fail-first proof: three injected refusal cases failed against the original code
because OANDA REST was called; a separate startup assertion failed because paper
mode still invoked `_init_fix`. The focused router suite passes **13/13** under
the repository's pytest configuration. The evidence is registered in
`docs/GATE_EVIDENCE.toml`. This latch is process-local: this change does not prove
shared durable halt state, restart recovery, or coordination with an independent
router process when breach publication is unavailable. It closes only the
paper-to-live fallback finding; durable/restart handling for ambiguous FIX
outcomes, durable order-intent journaling, risk-state publication, and the VPS
runner/network remain open.

All route calls in these tests use local fakes; no live broker, external order,
secret, or deployment was used.

## FIX ambiguous-submission immediate retry guard — 2026-10-10 (partial)

`FIXAdapter.send_order` now distinguishes a known pre-send refusal, a parsed
zero-fill venue rejection, and an outcome that may have reached the venue.
`FIXRouter._route` keeps REST fallback for a proven non-send or confirmed
zero-fill rejection, but a timeout/exception after the send path starts—or a
rejection with nonzero/invalid fill quantities—latches the current router,
reports the ClOrdID, and refuses replacement orders. Alert delivery failure
does not clear that local latch. The caller's `client_order_id` is passed through
to FIX; a generated ID is used only when the request has none.

The failing-first timeout injection reached the sender and demonstrated the
original OANDA retry; the no-session positive control still used REST. The
focused FIX adapter/router/execution suites pass **333 tests, 1 skipped** under
the repository pytest configuration. The pre-commit-selected coverage is **97%**
for `fix_adapter.py` and **90%** for `fix_router.py`; the router's prior debt
entry is retained below as a resolved historical note. Evidence is registered in
`docs/GATE_EVIDENCE.toml`.

This is **not durable reconciliation**: `FIXRouter` does not write a fail-closed
intent before submission, and its unresolved-ID set/latch is process-local. The
separate `TradeExecutor` journal is best-effort and is not wired into this route;
`PositionManager` reports unresolved intents but does not provide a shared
cross-venue retry block. Restart recovery and broker-order reconciliation remain
open. Runtime scope is also bounded: `run.py` starts `PaperRunner` for paper mode
(which constructs `FIXRouter` while paper mode blocks live FIX), and starts
`HopeFXEngine` in live mode. This change does not establish that the live AI
order path uses `FIXRouter`; that routing boundary needs a separate reviewed
implementation decision. All tests used local fakes only.

## Broker order-status capability gap — 2026-10-07

Audit item 7b has two parts. The manager now classifies an absent/non-callable
`get_order` method and an explicit `NotImplementedError` as
`BrokerCapabilityError`, without recording a venue failure or triggering
failover. Actual lookup failures remain broker failures. The focused regression
was observed failing on the original manager and passing after the change using
standard-library unittest in a partial source snapshot. Full pre-commit and
pytest remain unverified there.

The OANDA `GET /orders/{orderID}` adapter and practice-account round-trip
remain owner-blocked with item 7. This manager-side change does not claim live
order-status support or authorize live trading. See `docs/audit/TODO.md` §7b.

## Shared paper market-tick bridge — 2026-10-07

The canonical paper broker is connected and its account restore checked before the
engine advertises readiness. Seed prices are not treated as feed ticks. A fresh,
timestamped quote marks the same broker used for fills and stop/target exits,
the execution tick cache and the position tracker even before an H1 bar closes.
Only measured broker closures with matching opening-order lineage, symbol, side,
exposure and entry price remove tracker positions; disagreement is logged for
reconciliation. Brackets test the executable bid for long exits and ask for
short exits.
Data-layer enrichment requires matching symbol, valid quote shape and its own
fresh source timestamp. Source ticks cannot be refreshed by enrichment, and
older or replayed paper quotes cannot trigger brackets after newer quotes. A cached
enrichment tick cannot suppress a newer feed quote.

Four reviewer-driven regression assertions failed against the draft before the
fixes (stale enrichment, timestamp preservation, opposite-side deletion and
out-of-order bracket closure). The local scoped bridge suite has 18 passing
cases and the related execution suite 32 passing cases. The changed test file
passes Ruff; the two production files retain exactly 66 existing Ruff findings
from the branch baseline, with no added finding. Compilation passes.
Full repository pre-commit and integration checks cannot be run in the partial
source snapshot and remain pending under the owner's explicit verification
handoff. Redis multiworker restore and timestamp ordering, full feed/browser/venue behavior,
and durable tracker reconciliation still need end-to-end proof. Model edge is unproven;
live signals remain off. See `tests/unit/test_shared_paper_tick_bridge.py` and
`evidence/flows/shared-paper-ticks/command-transcript.json`.


## Paper account-query quote and closure continuation — 2026-10-07

Account queries and fill-time feed refreshes now send candidate quotes through the
same broker acceptance checks as event ticks. A rejected feed quote cannot
rewrite the account mark, settle a bracket or supply the directional fill price.
Boolean quote fields also refuse. The broker retains query-time bracket closure
evidence by trade ID until the shared engine matches its opening identity,
closes tracker exposure and acknowledges that exact trade; unmatched closures
remain flagged for reconciliation.

Five follow-up regressions failed locally before these repairs: malformed and
stale account-query quotes, wrong-symbol directional fill, boolean quote and a
query-time close lost on the next tick. The combined bridge suite has 23 passing
cases; the related execution suite has 32. Changed tests pass Ruff, compilation
passes, and the two production files retain the branch's 66 pre-existing Ruff
findings with no additions. See `tests/unit/test_shared_paper_tick_bridge.py`
and `evidence/flows/shared-paper-query/command-transcript.json`.

Pending closure evidence and tick ordering remain process-local. Redis
multiworker/restart durability, unmatched-closure retention and full feed/venue
integration still require proof; full repository pre-commit is pending under
the owner's explicit verification handoff. Live signals remain off.

## AI/ML final-verification continuation — 2026-10-06

Continuation of repair program #12, preserving the newer branch commits rather
than reopening the 233 AI Hub rows. The source repairs through `bf7de870` cover:

- immutable registered model version identities;
- cancelled retraining, failed-monitor recovery, shutdown cleanup, and concurrent startup;
- measured-only OHLCV drift references and retry after missing startup history;
- exact verified shadow payloads and qualified, unchanged emergency rollback;
- admin registry changes reaching the real integrity-checked serving reload.

Audit details are in
`docs/audit/2026-10-06-model-registry-version-identity.md`,
`docs/audit/2026-10-06-continuous-learning-task-lifecycle.md`,
`docs/audit/2026-10-06-continuous-learning-reference-recovery.md`,
`docs/audit/2026-10-06-registry-verified-snapshot-and-rollback.md`, and
`docs/audit/2026-10-06-admin-model-serving-handoff.md`.

The combined focused local execution reported **75 passed, 1 deselected in
7.27s**. The deselected shipped-bundle check needs `current.pkl`, absent from the
local text-source snapshot; it is not certified as passed. These selected tests
do not certify a complete deployment or every backend/frontend test.

At `bf7de870`, CI run `37479172334` and Security run `37479172409` were retried.
Their new jobs again reported `steps=null` and `logs_url=null`. CodeQL run
`37479172282` reported workflow success, but both analysis jobs reported failure
with the same absence of execution evidence. None is counted as an executed
source/test/analysis pass or as a demonstrated source failure.

**#12 remains open.** Full hosted CI, deployed brokerless-paper/AI end-to-end
proof, actual Redis multiworker failover and recovery, pending evidence durability,
broader performance-drift production reachability, real model/provider latency,
and real device/venue validation still require their own evidence. Genuine
directional edge, missing eligible artifacts, and owner-only activation decisions
remain separate from wiring fixes. No promotion threshold, trade-evidence gate,
risk control, or live-trading authorization was weakened; no real-money trading
was enabled.

## Generated strategy activation repair — 2026-10-06

The notification role, registry identity, MovingAverage live contract and OHLCV
bridge were repaired at branch head 205bd730. This follow-up closes generated
strategy reachability without weakening live controls. Active dynamic versions
record the scope that was actually authorised and start their compiled instance.
Runtime uses the same candles-history contract exercised by the mandatory dry
run. Generated strategies reach the canonical StrategyBrain -> risk -> execution
path only when both activation scope and deployment broker are paper.
Candidate-less generated code is refused at live scope; live still requires the
validated-candidate evidence and explicit human approval boundary.

The registry remains memory-only and reports durable=false,
cross_worker_coherent=false and storage=memory_only. Redis/multiworker restart
proof, deployed browser paper proof, model/provider latency, physical
voice/vision devices, live-venue behavior and hosted CI remain runtime
verification items. No live activation or model promotion is certified here.

## AI and trading runtime repair — 2026-10-06

Warm workers now read durable memory from SQL; correction, deletion, session
clearing and proposal decisions cannot resurrect cached facts. Storage outages
report unavailable. Jobs persist real admission and progress, release capacity
when workers finish, and preserve cancellation/timeout against late results.
Legacy order callers now share canonical authorization, risk and kill-switch
checks. Missing safety controls refuse execution. Signal callers preserve
brackets and count only measured fills. Pending acknowledgements and unverified
execution never increment fill counters or publish fictitious trades; partial
fills report actual quantity. Broker normalization no longer substitutes requested
quantity or price for execution measurements. The executor keeps reconciliation
intent for uncertain replies and retains provisional-price tracking when real
quantity is confirmed. Chart, order-entry and voice callers retain those
states instead of announcing full success.

AI preparation now avoids repeated readiness probes within one routing decision
and repeated role resolution within one brief. Policy remains fresh per decision.
Timed-out/cancelled chat planners cancel their asynchronous waiter and do not
start another final generation. The controlled preparation benchmark is evidence
of less overhead, **not measured local or hosted model inference speed**. Ordinary
chat remains buffered; an already-running synchronous provider call may finish.

A forward merge revision joins the SQL-memory and tick-time migration heads;
existing revisions are unchanged. Isolated SQLite migration replay and repeated
upgrade pass. The missing cone-math import is repaired without changing weights
or model-promotion thresholds. The registry remains 233 live, 0 staged, 0 planned;
that registry measurement does not certify every production runtime path.

Evidence and explicit remaining limits:
`docs/audit/evidence/ai-trading-2026-10-06.json` and
`docs/audit/evidence/ai-performance-2026-10-06.json`. Real venue/device/model-speed
proof, actual Redis multiworker outage recovery, full hosted CI, broader runtime
caller/feed-outage proof, missing model artifacts and directional-edge research
remain open. No live activation or model promotion is certified by this patch.

## Broker-free personal paper lifecycle — 2026-10-05

Personal paper accounts resolve without a shared broker or external credentials.
Orders, open positions, balance/equity, partial/full closes and closed outcomes
come from the authenticated user's account. Opposite fills reduce, flatten or
reverse exposure; realized history includes both entry and exit commission.
Price-engine callbacks enforce stored stop-loss/take-profit protection and
preserve quote timestamps. The size gate reads the user's paper quote when the
shared engine is absent. Standard risk assessment uses each paper account's
starting capital and equity rather than the shared engine baseline. Configured
limits, the deployment-wide halt and CVaR gate remain enforced. Failed paper-account creation refuses shared-book
fallback; measured zero balances stay zero. Redis restores orders, brackets,
entry fees and closed outcomes, and paper working state has no expiry.

The normal order route is market-only; it rejects limit/stop requests with 422
instead of silently filling them at market. The advanced-order route retains
its separate lifecycle. Broker status distinguishes an offline simulation from
an active market-data feed. Personal paper fills now require a fresh market-data quote by default;
`PAPER_RAISE_ON_STALE=false` explicitly permits static offline demos. Cash balance
changes on realized P&L or fees; open marks change equity. Personal performance,
weekly counts, equity curves and exports derive from the same account as Positions
and Recent Trades. Closed trades alone count as performance trades. The startup
signal loop may execute orders only when `ENGINE_AUTOSTART=true` as well as
`SIGNAL_ENGINE_AUTO_TRADE=true`. Memory-only accounts do not survive restart.

Verification and remaining limits are recorded in
`docs/audit/evidence/paper-lifecycle-2026-10-05.json` and the visibility follow-up
in `docs/audit/evidence/paper-visibility-2026-10-05.json`. This change does not certify
the alternative paper engine, multi-worker coherence, atomic recovery during
a Redis outage, full CI, deployed browser behavior, or live trading.

## ML retrain candidate validation repair — 2026-10-06

The weekly and quarterly retrain workflows now distinguish a smoke validation
from a real candidate retrain. The real jobs are labelled by the clean window
they actually execute (6 years with a 2-year OOS holdout), rather than claiming
a 50-year run while passing `--years 6 --oos-years 2`.

A new fail-closed candidate gate,
`scripts/ci/gate_candidate_model.py`, evaluates the exact
`advanced_oos.pkl` / `advanced_oos_meta.json` emitted by that workflow run.
It refuses missing artifacts, stale `data_end`, missing/non-finite metrics,
failure to beat the same-window majority-class baseline, an OOS AUC confidence
lower bound at or below 0.5, or a failed trade-level Sharpe gate. Gate M remains
a separate regression test of the general ML pipeline and is no longer treated
as proof that a newly trained candidate itself has edge.

The gate now inserts the repository root on `sys.path` itself, so running it bare — the way a developer runs every gate in `scripts/ci/` — reports the candidate it could not find instead of `ModuleNotFoundError: No module named 'ml'` (2026-10-13; F-61 in `audit-2026-10/FINDINGS.md`).

Evidence: `tests/unit/test_candidate_model_gate.py`. GitHub-hosted retrain jobs
observed on 2026-10-04 still show zero executed steps before the training jobs
are reached; that runner/account execution condition remains external runtime
evidence, not a model-training failure, and must not be reported as a completed
retrain.

**Multi-instrument candidate pipeline — 2026-11-06.** Both full-retrain
workflows now refresh and verify the eight approved D1 histories in
`data/approved_sources/manifest.json`, train isolated six-year candidates with
two-year OOS windows, and bind candidate metadata to the approved-source and
artifact SHA-256 values. The workflow also uploads a deterministic review-only
bundle (`scripts/ci/package_model_bundle.py`) after readiness passes; its
manifest explicitly says provenance is unauthenticated and activation is not
eligible. It does not register or activate models. This is training coverage,
not a measured edge or promotion result. Per-symbol atomic registry activation,
authenticated trade evidence and P&L reconciliation, persistent VPS storage
outside the deployment checkout, deploy serialization, and verified serving
reload remain open. See `docs/runbooks/model-bundle-promotion.md`. No live-trading
setting or active model was changed.

## Order-control exception repair — 2026-10-05

Issue #329 is repaired in the proposed change, pending review and full CI.
`SmartRouter.route_and_execute` now rejects an order with
`unauthorized:check_failed` if the authorization facade raises.
`OrderLifecycleManager.submit_order` returns `False` before `PENDING_NEW`
or async submission when authorization or human approval raises. Exception
logs record the error class rather than its potentially sensitive message.

Evidence: `tests/unit/test_order_control_exceptions.py` injects runtime, import
and attribute failures in off, monitor and enforce modes, checks the injection
ran, and asserts zero submission calls and unchanged OMS state. Existing
monitor-mode findings and successful approvals retain their established
behavior. This repairs exceptions escaping the facade; it does not change
the facade's existing internal exception/feature-flag policy. Full CI and
live-broker validation remain unverified. See `docs/GATE_EVIDENCE.toml`.

---

## Startup and paper-history repair — 2026-10-05

The proposed repair changes paper engine startup from implicit opt-out to
explicit opt-in: `ENGINE_AUTOSTART` defaults to `false`. Live retains its extra
activation requirement. Market data and the internal paper broker can still
initialise without starting autonomous trading. Explicit paper opt-in remains
tested. Existing runtime/deployment overrides must be checked when deploying.

The broker settings page was reading `/api/broker/status` as a flat record,
although the API returns `broker: {broker_type, connected, ...}`. The nested
object became the selected broker type, showing external credential controls
even for paper. It now reads the contract and keeps saved account selection
independent from deployment connectivity. No external credentials are needed
for the internal paper simulator.

`HopeFXEngine` logs fills to `monitoring.trade_logger` CSV files; personal pages
read per-user broker state/database history, while the P&L module expects an
`_fill_history` that this engine does not populate. The new Superadmin →
Trading Engine table reads the persisted shared-engine log via the protected,
audited `/api/superadmin/trading/engine/fills` route. It labels that account
explicitly and does not expose its book on personal endpoints. It survives
logger/server restarts while the log directory persists.

Remaining: legacy shared fills have no user attribution and cannot safely be
assigned to a personal account. The existing P&L calculation bridge and
per-user autonomous-engine lifecycle remain incomplete. The Resume endpoint
only clears a pause flag; it does not start an idle engine. This change does
not claim those workflows complete or validate a running deployment.

Evidence: `tests/unit/test_api_process_declares_its_trading_role.py`,
`tests/unit/test_engine_fill_history.py`,
`frontend/src/test/broker_settings_contract.test.tsx`, and
`frontend/src/test/engine_fill_history.test.tsx`.

---

## §A — Decisions to pick

These are not blocked on engineering. They are blocked on someone deciding.

### A0. The model the platform ships exceeds its 30-day freshness limit, and the gate blocks it *(new, 2026-09-14; evidence refreshed 2026-10-11)*

> **Owner decision 2026-11-17 (OD-002) — a new feature set, and the age finding
> stays open.** The owner chose features carrying information the current set
> lacks (funding, positioning, venue flow) over raising `MODEL_MAX_AGE_DAYS` or
> re-running the same search. Recorded with its evidence in
> `docs/HOPEFX_MASTER_PROJECT_REGISTER.md` §11.1–11.2. Two measured facts shape
> what "retrain now" means: the served artifact's sha-bound `trained_at` exceeds
> the 30-day limit while the newer committed `advanced_oos.pkl` has no registry
> row at all, so the freshness probes measure UNVERIFIED rather than an age; and a
> provider fetch is not reachable from this sandbox, so the new features cannot be
> built on bundled data. `_data_recency_check` refusing a stale `data_end` is the
> guard this entry asked for, and it still fires.

> **Owner answers 2026-10-24 — partly answered, still blocked.**
> * **Provider:** "Any key should be able to do that with proper route and guidance." No provider is named, so none is chosen here. The live config enables Twelve Data (commit `237e5c7`), and its key variable is `TWELVE_DATA_API_KEY`. Open: a named provider, plus the route and guidance the owner mentioned.
> * **Credential location:** the host `.env` on the VPS. `.env` is git-ignored (`.gitignore`), so the key is never committed.
> * **Still blocked:** the fresh XAUUSD feed, and therefore the A13 retrain.
> * **Training universe (owner, 2026-10-24):** widen training to a multi-symbol universe, keep trading unchanged until the models pass the gate. Done: one list in `ml/symbol_universe.py` (14 symbols, data-layer form), read by `ml/run_training.py`, `ml/hourly_trainer.py`, `scripts/retrain_model.py` and `core/startup_factories.py`. `.env.example` lists the same set. `SIGNAL_ENGINE_SYMBOLS` is unchanged. Tests: `tests/unit/test_training_universe.py`.
> * **Not yet true:** the committed `HISTORICAL_CSVS` in `ml/run_training.py` names EUR, GBP, BTC, ETH and futures files that are not in git (`data/` holds only XAU files). Those symbols need a provider fetch on the VPS before they can train. Retrain not run.

> **Owner chose retrain, 2026-09-24. The plan is
> `docs/audit/plans/2026-09-24-a0-model-retrain.md`.** The key finding:
> **retraining on the bundled data would not produce a current model.** The
> newest offline XAUUSD bar is 2026-03-25, and the macro CSVs also end then.
> A retrain would pass the 30-day age gate while learning the same market
> window, which is the mtime loophole again. The plan adds a guard first: the
> registry records the date the training data ends, and refuses to promote a
> model whose data is older than `MODEL_MAX_AGE_DAYS`.
> **Owner-only blockers:** a source for XAUUSD spot data from 2026-03-26 onward
> (OANDA/MT5 credentials or a licensed export — *2026-12-04: brokers are execution-only, so a licensed source; see §A28*), matching macro data, approval
> to register and deploy, and a retrain schedule under 30 days.
>
> **Why there is no edge: investigated 2026-09-24, see
> `docs/audit/2026-09-24-a0-no-edge-investigation.md`. This changes what A0 is.**
> - **The labels are correct.** All 1,190 match an independent recomputation.
> - **The dry run's 0.387 is a base-rate shift, not skill.** Gold went up on 50%
>   of training bars and 65.5% of OOS bars, and the model called "down" 84.5% of
>   the time, driven by raw price-level features. Always-up scores 0.655.
> - **There is no signal underneath.** AUC is about 0.50 on every model tried,
>   including tiny baselines, and matches training on shuffled labels.
> - **The incumbent's recorded 0.5734 is base rate plus leakage.** 37% of
>   `XAUUSD_50Y.csv` from 2016 onward is fake flat bars priced at the month's
>   mean close. On clean data the incumbent scores 0.534 against always-up at
>   0.558.
> - **So the platform has not had a working model; the stale-age block hid
>   that.** Recent data alone will not create an edge. It is needed only to pass
>   the age gate.
>
> **Recommended fixes, in order:**
> 1. Promote only a model that beats always-up, with an AUC confidence bound
>    above 0.5.
> 2. Retire 0.5734 as the comparison bar.
> 3. Keep the 50Y file out of training and detect fake flat bars.
> 4. Retrain on 26 years of clean data plus new bars.
> 5. Fix the feature defects.
> 6. Fix the unfiltered label.
> 7. Define the OOS split by date.
> 8. Report balanced accuracy and base-rate baselines.
>
> Each fix names a test that fails today.
>
> **Fixes 1–3 landed 2026-09-25.**
> - **Fix 1: promotion requires skill over the base rate.** `promote()` refuses
>   with `NoSkillOverBaseRateError` unless OOS accuracy is strictly above the
>   always-majority baseline on the same window and a 95% moving-block
>   bootstrap AUC lower bound (blocks of 5 = the label horizon, 1,000
>   resamples) is above 0.5. A missing metric is a refusal. The rule lives in
>   `ml/oos_skill.py`, and `oos_eval_advanced` now computes and records the
>   metrics. `tests/unit/test_promotion_requires_skill_over_base_rate.py`:
>   32 of 36 red before the fix.
> - **Fix 2: 0.5734 is retired as the bar.** `retrain_with_ticks.py` had been
>   comparing against a key the report never contains, so its bar was always
>   0.0. The superadmin model API now reports `baseline_accuracy` and
>   `beats_base_rate`. The four registry entries for `dc7454d8` now record the
>   0.5516 baseline, the leakage flag and the clean-data figures, and the three
>   stale metric sets are kept under `superseded_metrics`. No sha256, file,
>   state, trained_at, sharpe or n_trades value changed, and `verify_model`
>   passes.
> - **Fix 3: fake bars stay out.** `data_layer/validation.py::detect_synthetic_bars`
>   is the new check. Training refuses a window with more than 20% flat bars:
>   clean data measures 3–7%, and the 50Y file measures 36–52%. The default
>   loader never selects `XAUUSD_50Y.csv`.
>
> **Fixes 5–8 landed 2026-09-25.** 47 tests in `tests/unit/test_a0_*.py`,
> 44 red before the fix.
> - **#5 features.** The `ri_*` features are no longer constant 0.
>   `inst_poc/vah/val` are replaced by `inst_*_dist_atr`, so no feature now
>   correlates above 0.9 with close.
> - **#6 labels.** The label drops its last `horizon` bars.
> - **New look-ahead fixed:** swing levels were used 5 bars before they could
>   be confirmed.
> - **#7 OOS by date.** The OOS window is set by date (`split_oos_by_date`)
>   and purged.
> - **#8 reporting.** Every report carries balanced accuracy and base-rate
>   baselines (`ml.oos_skill.base_rate_baselines`).
>
> **Two live-path defects fixed alongside:**
> - (1) The active model was scored with 93 of its 193 features zero-filled.
>   `ml/feature_set.py` (`FEATURE_SET_VERSION = 2`) now refuses a model built
>   on another feature set before scoring, with `FeatureSetMismatchError`.
>   `InferenceEngine` abstains with `feature_set_mismatch`.
> - (2) A failing predictor left the probability at 0.5, and the online blend
>   turned that into a **LONG** signal. It now abstains.
>
> **Retrain on clean 26-year data, after all fixes: still no edge.** OOS runs
> 2018-03 to 2026-03 (1,791 rows). Accuracy is 0.5717, equal to always-up;
> balanced accuracy is 0.50 and AUC 0.500, and the model predicts up on 100%
> of bars. The promotion gate refuses it. **The pipeline needs a modelling
> rethink (features/target), not more data.**
>
> **2026-10-08 promotion-boundary repair:** The same skill gate now refuses
> finite but impossible accuracy or AUC lower bounds above 1.0, in addition
> to its existing missing/non-finite and majority-baseline checks. Both
> 1.01 inputs were accepted in the pre-fix regression run; the focused
> standard-library tests now pass, including a valid candidate. See
> `tests/unit/test_oos_skill_probability_bounds.py` and `docs/GATE_EVIDENCE.toml`.
> Full registry promotion and pre-commit gates remain unverified in this
> partial workspace.
>
> **2026-10-08 statistical-gate follow-up:** `ModelRegistry._gate_check`
> now refuses absent, non-finite, out-of-range or non-numeric OOS accuracy
> and p-values before promotion; a Sharpe verdict must be a real boolean.
> Registration and metadata bootstrap no longer turn the string `"false"`
> into a passing Sharpe verdict. Seven focused regression tests include a
> direct `promote()` refusal for NaN p-value and a valid gate-opening case;
> full suite and pre-commit remain unverified in the partial workspace.
>
> **2026-10-08 recency follow-up:** `data_end` after the current UTC date
> is now refused as unproven recency, before any candidate becomes active.
> `test_future_training_data_is_not_fresh` failed on a future date reported
> as `-1 days old`, then passed with a direct promotion refusal. Full suite
> and pre-commit remain unverified in this partial workspace.
>
> **2026-10-08 serving-provenance repair:** Registration no longer truncates
> fractional or boolean timeframe seconds and target-horizon bars into valid
> integers. The serving gate also refuses fractional/non-finite timeframe
> metadata. `test_model_provenance_whole_bars.py` failed on the old conversion
> and passes for the refusal and a valid whole-number contract. This verifies
> the registry boundary locally; a real model serving round trip remains open.
>
> **2026-10-08 threshold-config follow-up:** Non-finite or out-of-range
> `REGISTRY_MIN_OOS_ACC` and `REGISTRY_MAX_OOS_PVAL` values now make the
> statistical promotion gate refuse a candidate. Before this repair, NaN
> disabled the corresponding comparison, while an over-1 p-value cap could
> admit a weak significance result. The regression failed first and now
> passes; a valid configured gate still opens. Full suite and pre-commit
> remain unverified in this partial workspace.
>
> **Still open:**
> - ~~The live scorer builds only base features, so a new model would still
>   face zero-filled extended features unless it uses
>   `build_extended_features`.~~ **Fixed 2026-09-25** by the
>   prediction-component audit below:
>   `ml.features_extended.build_inference_features` is the training builder,
>   used by both live scorers. Test:
>   `test_live_scorer_builds_extended_features_instead_of_zero_filling_them`.
> - ~~`train_final_model`'s 80/20 split has no purge gap.~~ **Fixed 2026-10-06.**
>   `ml.train_advanced._purged_holdout_split` removes a gap equal to the
>   forward-label horizon before the final holdout, and `train_final_model`
>   records `purge_gap` / `purged_rows` in its metrics. The dated OOS split
>   also purges the same horizon. Evidence:
>   `tests/unit/test_a0_oos_split_by_date.py` plus the final-model tests.
>
> **Prediction-component audit, 2026-09-25 → 2026-10-01:
> `docs/audit/2026-09-25-prediction-component-audit.md`.** The owner asked
> that every prediction component work, use the right inputs and be used,
> with nothing removed. 29 components and 3 aggregators were inventoried by
> execution. **Every component is kept. Each one's influence is now its
> measured out-of-sample skill over the base rate**
> (`ml/component_skill.py`, ledger `ml/component_skill_ledger.json`, written
> by `scripts/measure_component_skill.py` and verified by its `--check`).
> That weight is 0 until `ml.oos_skill.skill_over_base_rate_check` passes. It
> is never a constant and never a floor.
> - **`StrategyBrain`'s win-rate weighting is gone.** It started every
>   member at 0.5 and floored each at 0.1, so a strategy with no skill
>   always voted. Weights now come from the ledger, bound to each strategy's
>   source file. All 4 production members weigh 0. `strategy_performance`
>   is still tracked and reported.
> - **Live-path defects fixed test-first:**
>   - The live scorer zero-filled 93 of 193 features. This closes the "still
>     open" bullet above: `AdvancedModelPredictor` now builds
>     `build_extended_features`, and only the 3 retired `inst_poc/vah/val`
>     features are missing, which the feature-set refusal covers.
>   - The paper engine's `AdvancedPredictor` bypassed the staleness gate
>     (it used mtime) and the feature-set refusal, and abstained "flat" on
>     every call.
>   - The hybrid ensemble served a constant 0.5532 built from three failed
>     legs.
>   - `InferenceEngine` served a scorer that never scored. It also blended
>     the online learner at a fixed 30% and applied a ±0.022
>     sentiment/order-flow nudge by constant.
>   - `HOPEFXBrain` acted on single legs at fixed fractions. It blended its
>     own LSTM copy at `LSTM_SIGNAL_WEIGHT`. It fed its edge selector ADX 0
>     and RSI 50 on every bar. It boosted confidence ×1.15 / +0.10 by
>     constant.
>   - Nuclear signals were executed on their own 30-tick approval.
>   - **The authoritative decision engine's Phase 2 never read the model's
>     direction.** A model saying SHORT at 0.8 approved a BUY at 0.8. A model
>     that disagrees now filters the signal (`ml_disagrees`). An unskilled
>     model may lower confidence but not raise it.
> - **Measured on clean 2018–2026 data, nothing has usable skill.** 10 of 11
>   strategies fail. SMC/ICT passes by a hair and weighs 0.0025. Every ML
>   component is refused or unmeasured. The decision layer therefore
>   abstains and says why (`/api/decision/status` → `component_skill`).
> - **No gate was loosened.** Vetoes, dampers and filters still act at
>   weight 0. Weight 0 only removes a component's power to add conviction.
>   No model artifact, registry entry or manifest changed.
> - **Still open:** see the audit's "Still open" list.
>   - `MovingAverageCrossover` can never signal (owner decision, with A18).
>   - SMC/ICT and ITS8OS receive floats where they need bar dicts.
>   - Signal-engine path 3 feeds 9 features to a 193-feature model.
>   - The edge selector has no cone input.
>   - `ml.mtf_features._rsi` reads an all-up window as 50.
>   - Phase 2's store blends mix scales.

> **Target research, 2026-09-25: `docs/audit/2026-09-25-a0-target-research.md`.**
> It tested 52 variants on clean data: OOS 2018-03 to 2026-03, purged yearly
> refits, a block bootstrap, 5bp costs, Bonferroni correction over all 52,
> and a deflated Sharpe for strategies. Script:
> `scripts/research/a0_target_research.py`.
> - **No directional formulation has skill** at 5, 10, 20 or 60 bars. The best
>   AUC is 0.530, with a CI that includes 0.5.
> - **No trend, macro or repo strategy beats buy-and-hold** after costs. All 8
>   repo strategies have Sharpe −0.16 to −0.62 relative to it.
> - **The only signal is volatility.** An EWMA forecast gives OOS R² +0.24
>   (5d) and +0.32 (20d), p < 1e-4, and replicates on 2010–2018. The large-move
>   "wins" are that same volatility.
>
> **Second spike, 2026-09-25: `docs/audit/2026-09-25-direction-research-2.md`.**
> 64 more variants (regime-gated direction, meta-labelling the 8 repo
> strategies, calendar effects, cross-asset lead-lag, tail asymmetry, an
> all-signal ensemble) — 116 tested in total. **Nothing passes** the
> combined bar (Bonferroni-corrected significance, beats always-majority
> with an AUC lower bound above 0.5, and replicates on 2010-18).
> - **One lead, not yet usable:** daily returns show a small negative
>   autocorrelation (reversal). It drives the ensemble's only near-miss, but
>   its AUC on the return a one-bar-lagged strategy can actually trade is
>   0.500, and it fails the repo's own pass bar. Logged as a shadow member —
>   weight 0, tested once on data after 2026-03-25 — not traded.
> - **Found: the live combiner itself is broken.** `strategies/strategy_brain.py`
>   weights members by raw win rate and floors every member at 0.1, which
>   rewards nothing in a market that rose 54% of days. Being fixed now as
>   part of the prediction-component audit below: weight = the lower bound of
>   measured OOS skill over the base rate, 0 for everything tested so far.
> - **Data that would most likely help, in order:** intraday XAUUSD with a
>   known close time (settles whether the reversal is real or a sampling
>   artefact), real yields, longer macro history, CFTC positioning, real
>   gold-ETF flow data (`data/macro/gold_etf_flow.csv` is GLD's price, not a
>   flow — `ml/macro_features.py` and `ml/signal_scorer.py` consume it as
>   one), implied vol/skew, macro event history, COMEX volume/OI, and
>   physical-market premiums.
>
> **Recommendation:** stop building direction models. Use a calibrated EWMA
> volatility forecast in risk sizing and stop distance, judged by a VaR
> backtest (Kupiec and Christoffersen tests), not by Sharpe. **Owner decision
> needed** on whether to repurpose the ML layer this way.

> **Consequence:** the incumbent has no measured AUC bound, so it can return
> only through `rollback()`, never through `promote()`. That is the intended
> strictness.
>
> **Plan Tasks 1–6 done, 2026-09-24.**
> - **The guard.** `ml/model_registry.py::promote()` now refuses a model with
>   `StaleTrainingDataError` when its training data ends more than
>   `MODEL_MAX_AGE_DAYS` ago, or when that date is missing.
>   `tests/unit/test_registry_refuses_stale_training_data.py` was red on the
>   pre-fix code. The current active entry, `xgb_horizon5_v3`, loads and
>   verifies as before, and rollback is not gated.
> - **Dry run.** A candidate was trained end to end on Python 3.12, from
>   `XAUUSD_40Y.csv` for 2020-09 to 2026-03, with yfinance blocked. It is
>   poor: walk-forward accuracy 0.474 (AUC 0.483), out-of-sample accuracy
>   0.387 (AUC 0.499), and the Sharpe gate refused it on too few trades. The
>   new guard refused to promote it. **The retrain pipeline has no edge on
>   current features even before the data problem, so recent data alone may
>   not produce a promotable model.**
> - **Model files untouched.** The committed artifacts match their sha256
>   snapshot, and 11 of 11 manifest entries verify.
> - **Defects found, all three fixed test-first the same day:**
>   - (1) `rollback()` now restores `current.pkl` from `file`, the field
>     `register()` writes, as a relative link.
>   - (2) There is now one state vocabulary, `"active"` (`STATE_ACTIVE`).
>     `ml/verify_model.py` is unchanged. Readers go through `is_active_state()`,
>     which also fixed three things: `promote()` leaving two entries active,
>     the Sharpe circuit breaker never retiring the shipped model, and the
>     superadmin page labelling it "staged".
>   - (3) `retrain_horizon5.py` now takes `--cached-csv` (default the clean
>     `XAUUSD_40Y.csv`) and `--output-dir`/`RETRAIN_OUTPUT_DIR`, and never
>     downloads.
>
>   `tests/unit/test_registry_rollback_restores_pointer.py` runs an end-to-end
>   register → promote → rollback → verify. The shipped artifacts' sha256 are
>   unchanged. **New, still open:** ~~`retrain_horizon5.py --smoke` writes no
>   `advanced_oos.pkl`, so the smoke step in `retrain.yml` has only ever passed
>   on the committed file.~~ **Fixed 2026-09-25.** `train_advanced.py --smoke`
>   had been forcing `--oos-years` to 0, so the OOS evaluation that writes
>   the artifact never ran. Both retrain workflows now smoke-train into
>   `${{ runner.temp }}/retrain-smoke` and verify that directory with
>   `--verify-only`, which loads the new artifact, scores rows, and checks
>   that its feature-set version and metrics were recorded. 13 new tests,
>   including an end-to-end smoke run; the committed artifacts are untouched.

**Not a new defect — a fact the old gate was hiding, and it is now load-bearing.**

`_check_model_staleness()` measured the artifact's filesystem **mtime**. That made
deploying a stale model the way the staleness gate got cleared: a clone, a
`docker build`, a `cp -r` or a restored backup all rewrite the timestamp, so the
check that exists to stop the platform trading on an out-of-date model passed
*because the out-of-date model had just been copied*. Reproduced on a disposable
file before the fix:

```
90-day-old artifact           -> stale=True   age=90.0
same bytes, timestamp touched -> stale=False  age=0.0        (no retraining)
```

Age now comes from a timestamp bound to the artifact's **sha256** in
`ml/saved_models/registry.json`, so it is a property of the bytes. Measured
against the committed artifact:

| | |
|---|---|
| provenance (`trained_at` on the authoritative registry entry) | **2026-06-26** |
| measured age | **about 107 days as of 2026-10-11** |
| `MODEL_MAX_AGE_DAYS` | 30 (default) |
| historical clone mtime reading | **0.69 days on 2026-09-14** |
| `STALE_MODEL_BLOCK` | true (default) — so **inference is refused** |

The active authoritative entry's `trained_at` is the timestamp used for the
current age measurement; older non-authoritative rows that share the digest do
not override it. The 2026-09-14 snapshot's 167-day/earliest-version prose was
incorrect and is superseded by the measured 2026-06-26 training timestamp. The
artifact remains beyond the 30-day limit, so the fail-closed owner decision
still stands.

**Three ways out, and all three are yours:**

| Option | What it means |
|---|---|
| **Retrain and register** | The intended path. `python scripts/correction_register.py --id MODEL-166-DAYS-OLD` measures the shipped artifact, so it closes itself |
| **Change the limit deliberately** | 30 days may be wrong for this strategy. Change it *with the reason recorded* — an ADR, not an env var nobody can trace |
| **Run with `MODEL_MAX_AGE_DAYS=0`** | Only in a deployment that is not trading. It disables the check, it does not satisfy it |

**What is not an option:** raising the limit or weakening the check to get
trading back. That restores exactly the behaviour the fix removed, and the next
person to read the gate will believe it.

### A1. Backup and restore — how much recovery is enough? *(partly delivered)*

**Delivered in Phase R1**, because it did not need the decision: `database/restore.py`
verifies before it restores and refuses six ways a backup arrives worthless, and the
round trip is proven by execution — SQLite in the fast suite, a real `pg_dump`
restored into a real PostgreSQL 16.13 database with matching checksums in the
integration suite. `celery_app.database_backup` now verifies what it wrote.
`docs/runbooks/database-restore.md` is the 3am procedure.

**Building it found two live defects a survey could not have:**

* **SQLite backups of a WAL database restored to nothing.** Committed rows live in
  the `-wal` sidecar; the backup copied the main file alone. Reproduced by
  execution. The nightly job logged success every time. **Any SQLite backup taken
  before 2026-09-08 is suspect** — the runbook carries a sweep that finds them,
  and `--verify` refuses them by name.
* **`pg_dump` was buffered entirely in memory** before writing, so a
  production-sized database would have exhausted the worker mid-incident.

**Still yours to pick, and now the only thing blocking the rest:**

| Question | Why it cannot be defaulted |
|---|---|
| **RPO** — how much data may be lost? | Today it is **24 hours by schedule, not by decision**. That number came from a cron entry, not from anyone weighing it |
| **RTO** — how long may a restore take? | Decides whether snapshots are enough, or whether this needs WAL archiving and point-in-time recovery |

**DECIDED 2026-10-24 — RPO 24 hours, RTO 4 hours. Snapshots stay; point-in-time recovery is not built.**
The owner's answer was `rpo24-rto4`. The 24-hour RPO matches the existing nightly
schedule, which is now a decision and no longer only a cron entry. Whether a
verified snapshot restore finishes inside 4 hours has not been measured on a
production-sized database. That measurement is open, and it is what would decide
whether WAL archiving is needed. The schedule and runbook are not changed here.

Those two answers decide whether PITR gets built. Everything else in this item is
done and tested.

### ~~A2. `data/` ÷ `data_layer/` — where does new market-data code go?~~ · **DECIDED 2026-09-09 — ADR 0013**

> Split by role, as a rule rather than a refactor: `data/` owns streaming and
> serving, `data_layer/` owns access, `market_data/` owns broker-side feeds.
> No code moves. The reasoning below is kept as the record of why it was open.

**The measurement.** `data_layer/` is 19,610 LOC with 86 production importers;
`data/` is 6,259 LOC with 20; `market_data/` is 4,031 with 6. All three are live.
**The boundary between them is documented nowhere.**

**The cost of not deciding:** it already caused one defect class — contributors
were told to put tick-feed and depth-of-market work in `data_layer/`, which
splits one subsystem across two packages. The holding position (extend whichever
package the module already lives in, and say which in the PR) is workable but
guarantees the split widens.

**Recommendation:** decide it as a one-paragraph ADR, not a refactor. The
refactor can wait; the rule cannot.

### ~~A3. Nightly `slow` and `e2e` runs — pay the CI minutes or not?~~ · **DECIDED 2026-09-09 — ADR 0014**

> Nightly, not per-PR. Measured: **209 tests** carry those markers and have
> never gated anything. The reasoning below is kept as the record.
>
> **Status 2026-10-26: built.** `.github/workflows/slow-tests.yml` runs the
> `slow` job and the backend `e2e` job (`tests/e2e`, 161 tests) on a nightly
> cron at 03:17 UTC, and on demand. The reference at the end of this section
> that says no nightly exists is out of date. The Playwright job in `ci.yml`
> (`e2e`) is a different suite, and it stays on every push and pull request. It
> is a required input to deployment evidence (`scripts/ci/verify_deploy_evidence.py`
> requires every CI job to succeed). Moving it to nightly would weaken the deploy
> gate, so it was not moved.

**The measurement.** Both markers are skipped in CI, always. Process isolation
(`ai/jobs/isolation.py`) is specified in detail and **exercised by nothing that
runs**. So is a good deal of the e2e surface.

**Either way costs something:** running them nightly costs CI minutes; not
running them means the isolation guarantees are claims. This needs a decision,
not a default — the default is already in force and it is "never run them".

### A4. Does Group 2 own deterministic auto-remediation?

**The line drawn** in Group 2 Chapter 16 is *"does it require a hypothesis?"* —
auto-rollback on an error-rate breach is a threshold (Group 2); auto-rollback on
an anomaly score is inference (Group 1). It has not yet met a borderline case.
Not urgent. Recorded so the first borderline case is decided rather than drifted.

### A5. The frontend colour codemod — do we spend 2–3 sessions to revive three features?

**Not a design question.** The design system is already chosen and correct:
twelve semantic tokens in `frontend/src/index.css`, a working `ThemeContext`, a
user-facing light/dark/system control, and `tailwind.config.ts` wired for
`[data-theme="dark"]`. Nothing needs deciding about *what* the colours should be.

**What needs deciding is whether to pay for the wiring.** 8,021 hardcoded hex
literals across 202 files (measured — `python scripts/frontend_colour_ratchet.py
--check`), almost all inside inline `style={{…}}` objects, which cannot
participate in a cascade. Until they are tokens:

* the light/dark toggle changes nothing on screen — it is a dead control;
* a white-label tenant's brand colour cannot reach the product it brands;
* five different greys keep drifting apart as "muted text".

| Option | Cost | What it leaves |
|---|---|---|
| **Do the codemod** — map 210 literals onto the 12 tokens, add a `[data-theme="light"]` block | 2–3 sessions, one large mechanical diff across 202 files | Three features alive; a themeable product |
| **Leave it** | nothing now | Ship with a toggle that does nothing and a white-label feature that cannot brand. Both currently *look* delivered, which is the part that costs later |
| **Partial** — tokens only in the pages a white-label tenant actually sees | ~1 session | Branding works where it is sold; the toggle stays dead elsewhere |

**Already done and not waiting on this decision:** the ratchet
(`scripts/frontend_colour_ratchet.py`, in pre-commit, 26th gate in
`GATE_EVIDENCE.toml`). The number can no longer grow, so the codemod is worth
doing whenever it is done, and stays done afterwards. Full evidence in §E26.

### ~~A6. Two paper-trading engines, and an import decides which one runs~~ · **DECIDED 2026-10-24 — delete the fallback, fail loudly**

> **Done 2026-10-24.** The 623-line in-package `PaperTradingBroker` and its simulation constants are removed from `brokers/__init__.py`. The `paper_trading` import is unconditional, so a broken standalone engine stops the import instead of substituting a second engine. `tests/unit/test_which_paper_broker_runs.py` now asserts the loud failure; its fallback injection was verified on a copied tree (the test fails when the fallback is restored). 275 focused broker tests pass.


`brokers/__init__.py` defines a 623-line `PaperTradingBroker` at lines 280–902,
then at line 1274 rebinds the name:

```python
try:
    from brokers.paper_trading import PaperTradingBroker as _PTB

    PaperTradingBroker = _PTB
except Exception as _exc:
    logger.warning("PaperTradingBroker import failed: %s", _exc)
```

Normally the local class is unreachable — measured: no package attribute points
at it, and `create_broker("paper", …)` builds `brokers.paper_trading`'s. But it
is not dead code. Block that import and the same call builds the local one
instead, announced by a single WARNING:

```
PaperTradingBroker import failed: simulated: brokers/paper_trading.py is broken
create_broker('paper') -> brokers.PaperTradingBroker
```

So the platform carries two paper-trading engines with different fill
simulation, different slippage, different commission accounting and different
persistence, and which one runs depends on whether an import succeeded. Nobody
has characterised how their results differ, and a paper P&L is what the live
decision is sized against.

**What needs deciding is which one is the paper broker.**

| Option | Cost | What it leaves |
|---|---|---|
| **Delete lines 280–902** and let a failed import fail loudly | ~1 session, plus whatever `create_broker` should do instead | One engine. A broken `paper_trading.py` becomes an error instead of a silent substitution |
| **Keep the fallback and characterise it** | 2+ sessions — the two engines need a differential test before either can be trusted | Two engines, known to agree, and a WARNING nobody reads |
| **Leave it** | nothing now | A failure mode that changes which trading engine runs and says so once, at WARNING |

**Why this is here and not just done:** deleting 623 lines removes a fallback,
and removing a fallback is a behaviour change on the money path. Found while
raising `brokers/__init__.py` for the coverage-floor programme — the class
accounts for most of the module's uncovered 28%, and testing an engine that
only runs in an uncharacterised failure mode is the wrong order of work.
`brokers/__init__.py` therefore stays in `docs/COVERAGE_UNMEASURABLE.txt` with
this decision named, which the programme allows: "to the floor **or to a stated
decision**".

---

### A7. Which of our own model artifacts do we actually know the identity of?

Prompted by a framing the owner brought on open-weight versus open-source
models: weights alone are the finished product, not the recipe. Pointed inward,
at a repository that **commits** its models and trades on them, it asks whether
our own artifacts are open-weight to us or open-source to us — and the first
thing that question exposes is not reproducibility, it is identity.

**Owner decision 2026-11-17 (OD-001) — asked, answered, not executed.** The
question was built on the correction register's claim that the registry's
`xgb_horizon5_v3` names bytes a clone cannot ship. That claim is false at
`50a1c3c`: `advanced_oos.dc7454d8b0ca.pkl` is tracked and hashes to exactly the
recorded digest, and `python -m ml.verify_model` fails only on the absent
`trade_evidence.json`. The identity gap runs the other way — the artifact this
report cannot name is the shipped `advanced_oos.pkl` (`900b33a9…`), which carries
no registry row and scores below its own majority baseline, so it is not a
promotable answer either. Nothing was promoted; the decision is re-put to the
owner against corrected evidence in `docs/HOPEFX_MASTER_PROJECT_REGISTER.md`
§11.1, and the stale prose in `scripts/correction_register.py` was fixed in the
same session.

Measured — `python scripts/model_provenance_report.py`, `APP_ENV=production`:

```
LISTED BUT ABSENT: 1 · MISMATCH: 2 · NOT LISTED: 7 · ok: 8
```

*(Re-measured 2026-09-13. This block read `NOT LISTED: 2 · ok: 13` and was
stale: the report's scope now includes the committed `GCF/` and `XAU_USD/`
artifacts that the fourth bullet below already described as self-baselining, so
they are counted rather than assumed. The mismatch count is unchanged, which is
the number the owner decision turns on.)*

* ~~**Two committed artifacts no longer hash to their recorded digest** —
  `ml/saved_models/feature_scaler.pkl` and `ml/saved_models/stacking_ensemble.pkl`.~~
  **RESOLVED 2026-09-13 — see §A8.** Git history settled which side was wrong
  without anyone having to guess: the manifest never described any committed
  version of either file, and the bytes on disk are a named, deliberate
  regeneration. Both re-recorded; `_verify_checksum` under `APP_ENV=production`
  went False → True for each, verified by execution.
* ~~`model_checksums.json` lists `lstm_signal.pt`, which is not committed.~~
  **RESOLVED 2026-09-14.** Entry removed — it is a training target of
  `scripts/train_lstm_signal.py`, not a shipped artefact. The manifest now has
  11 entries for 11 files, all verifying in production, asserted by
  `tests/unit/test_model_artifact_manifest_gate.py`.
* `ml/saved_models/rl/hopefx_ppo.zip` and `ml/rl_models/nuclear_decision_ppo.zip`
  are in no baseline at all.
* Four of the five model directories **self-baseline in production**:
  `_bootstrap_allowed` exempts any directory that is not the packaged one. That
  exemption is right for `ML_MODEL_DIR`, where an operator's retrain job writes
  and no shipped baseline can exist. It is wrong for `GCF/`, `XAU_USD/`, `rl/`
  and `rl_models/`, whose contents are committed — there, the check establishes
  its reference from the artifact it is meant to verify.
* **Two of the fourteen modules that load a model artifact reach any integrity
  check**, and they reach different ones. There are two systems —
  `ml._verify_checksum` against `model_checksums.json` (fail-closed in
  production) and `_verify_integrity` against `registry.json` (fail-open by
  documented design). `ml/inference_engine.py`, named in CLAUDE.md as the live
  inference entry point, reaches neither.

**The exemption is not theoretical, and measuring it tripped it.** Writing this
entry, `ml._verify_checksum` was called directly on three artifacts with
`APP_ENV=production`, to see what the gate would say. It did not merely answer.
Because `_bootstrap_allowed` exempts every directory that is not the packaged
one, the call *wrote three new trust baselines* — into
`ml/saved_models/GCF/`, `ml/saved_models/XAU_USD/` and `ml/rl_models/` —
recording as canonical whatever happened to be on disk at 23:34 on 2026-09-11.
They were deleted, not committed: committing them would have settled the third
question below by accident, in the direction of "whatever a session found is now
the reference". A check that establishes its own baseline is not a check, and
the easiest way to see that is to watch it happen.

**The decision is not "go fix the hashes."** Recomputing a mismatched digest to
match the file destroys the only evidence that the two ever disagreed, and
`scripts/resave_models.py` will do exactly that if pointed at this. What needs
deciding:

| Question | Why it is the owner's |
|---|---|
| For the two mismatches — is the **file** current and the record stale, or the record right and the artifact substituted? | Only the person who ran the retrain knows. The answer decides whether to re-record or to restore. |
| Should committed subdirectories lose the self-baselining exemption? | Tightening a gate is allowed without instruction, but this one would start refusing loads that succeed today. |
| One integrity system or two? | `model_checksums.json` and `registry.json` are different records with different failure stances over overlapping files. |
| Do the other twelve loaders need a check, or are they off the money path? | `ml/inference_engine.py` plainly is not. The rest need triage before work. |

**Already done and not waiting on this decision:**

`scripts/model_provenance_report.py --check` is now a **ratchet**, wired into
pre-commit and registered in `GATE_EVIDENCE.toml`.
`docs/MODEL_PROVENANCE_DEBT.json` records today's twelve ungated loaders and
seven unlisted artifacts, and neither list may grow. It does **not** block on
the two mismatches or on the existing twelve — both are decisions above — so it
answers none of the questions in the table while making sure the hole stops
growing while they are open. Two of its eight tests assert what it deliberately
does *not* refuse, so the exemptions cannot be quietly tightened into a gate
that settles A7 by attrition, and one keeps `ml/inference_engine.py` named in
the debt until it is genuinely fixed.

`scripts/model_provenance_report.py` measures all three surfaces and repairs
nothing. `tests/unit/test_model_provenance_report.py` puts each bad condition on
disk and asserts the report names it, so its numbers are numbers it could have
printed differently, and two more tests assert the report writes nothing — it
must not become the thing it reports on. Four mutations were run against it,
including one that makes the report call the writing gate: it recreated the same
three baseline files, and the tests caught it.

**Genuinely third-party weights** are a much smaller surface than the phrase
"our AI" suggests: the LLM vendors in `ai/gateway/vendors.py` — Moonshot,
DeepSeek, Qwen, Mistral, Groq, xAI, OpenRouter, Together — are **hosted APIs**,
so no weights are downloaded and the open-weight question does not arise; what
governs them is each vendor's terms, not a model licence. The one downloaded
open-weight dependency is `ProsusAI/finbert` via `sentence-transformers` in
`data_layer/sentiment/engine.py`. Its licence is recorded nowhere in this
repository, which is worth fixing whatever is decided above.

---

### A8. The advanced risk engine reports zero risk, and its kill switch cannot fire

**Closed 2026-10-22 (owner: fix now).** `add_asset` now refits the copula on the recorded return history after each asset. Guard: `tests/unit/test_montecarlo_copula_fitted_on_add_asset.py` (4 tests, including a kill-switch test that trips on a real VaR breach). Injected defect (refit removed): 2 red. Gate row `risk_copula_fitted_on_add_asset`.

`MonteCarloRiskEngine.add_asset` is the only public way to put an asset into the
engine. It fits a GARCH model and records the returns column. **It never fits
the copula.** `calculate_portfolio_risk` then hits its own first guard —

```python
if not self.garch_models or not self.copula.marginals:
    return RiskMetrics(var_95=0.0, var_99=0.0, cvar_95=0.0, ...)
```

— and returns all zeros. Measured, using nothing but the public API:

```
after add_asset x2:
  garch_models     ['EURUSD', 'XAUUSD']
  copula.marginals {}
  risk -> RiskMetrics(var_95=0.0, var_99=0.0, cvar_95=0.0, cvar_99=0.0,
                      volatility=0.0, max_drawdown=0.0, tail_risk=0.0,
                      correlation_stress=0.0)
  violations       []
  kill switch      False

after e.copula.fit(e.historical_returns) by hand:
  var_95 = -0.000375   cvar_95 = -0.000459
```

The guard's comment says it returns zero metrics "when no assets have been
added". Two assets *had* been added. The condition it tests is not the condition
it describes, and the difference is the whole defect.

Downstream, `_check_limits` compares `0.0 < -0.02`, `0.0 < -0.03` and
`0.0 < -0.10`. All three are False, always. So `_trigger_kill_switch` is
unreachable through the public API — the purest form of the
`hopefx-dead-controls` first sub-shape, a guard that can never open.

**A second, smaller one in the same class:** `self.limits` declares
`"tail_risk": 3.0` and `_check_limits` never reads it. Three of the four
declared limits are enforced. The unenforced one is the tail-risk limit, which
is precisely the limit that exists to catch what VaR misses.

**What needs deciding is whether this engine should work or go.**

| Option | Cost | What it leaves |
|---|---|---|
| **Fit the copula lazily** in `calculate_portfolio_risk` from `historical_returns` | ~1 session incl. tests | An engine that computes. But `CopulaRiskModel.fit` runs `stats.johnsonsu.fit` per column — expensive, and it can fail to converge on real returns, inside what is now a risk call |
| **Make `add_asset` refit the copula** each time | similar | Simpler to read; O(n²) fitting as assets are added |
| **Delete the engine** | ~1 session of removal | No production module constructs it. `core/acceleration/gpu_engine.py` re-exports it and nothing else does |
| **Leave it** | nothing now | A risk engine that answers "no risk" and a kill switch that cannot fire, both of which currently *look* implemented |

**Why this is not just fixed:** no production module constructs
`MonteCarloRiskEngine` or `RealTimeRiskMonitor`, so this is latent rather than
live — and "make the risk engine compute different numbers" is not a change to
take without the owner, even when the current numbers are zero. Deleting it may
well be the better answer, and that is not a call for a coverage task.

**Already done and not waiting on this decision:** `core/risk/__init__.py` no
longer ships a stale copy of the engine (`a84bcf58`), and
`GARCHModel.forecast` no longer returns a volatility of exactly zero on a
non-stationary fit — it had two failure modes selected by whether `omega` was a
Python `float` or an `np.float64` from `fit`.

---

### A9. Three encodings of "which spellings mean long"

> **Decided and resolved 2026-09-25 — owner chose one vocabulary, enforced at
> persistence.** Executing real inserts against SQLite and a real PostgreSQL
> 16 server proved this was not a style inconsistency: every current
> trade-persist path was failing against the DB's `orderside`
> ENUM('BUY','SELL') — `brokers/__init__.py` and `brokers/paper_trading.py`
> passed a raw `OrderSide` enum member, `scripts/seed_demo_trades.py` wrote
> lowercase 'buy'/'sell', and relying on the model's declared
> `server_default="unknown"` hit a NOT NULL violation because no migration
> ever added that default to the real column. **Paper trades were not being
> saved.**
>
> `core/side.py::normalise_side()` is now the one function that produces a
> side value — it accepts every spelling found (buy/long/sell/short in any
> case, enum members by value or name, `OrderSide.BUY`-style text) and
> raises on anything else, never defaulting. `database.models.TradeSide` runs
> it on every ORM write, so `Trade.side` cannot diverge from the DB's enum
> again. `server_default="unknown"` is gone. Readers (`Trade.to_dict`,
> `__repr__`, the position reconciler, `brokers.base.Position`, the position
> repository's net-exposure query) were fixed to match.
> `tests/unit/test_trade_side_is_one_vocabulary.py`: 29 failures on the
> pre-fix tree.
>
> **Found on the way:** `brokers/__init__.py`'s `_persist_trade_record` sits
> on a class that is replaced at import and garbage-collected, so that path
> cannot run in production at all. Fixed anyway, and now pinned unreachable
> by a test. `_trade_log_from_db` in `api/pnl_dashboard.py` also cannot run — it
> raises earlier on `TradeRepository(_db)` — left alone as out of scope.

`database.models.Position.side` is a free-text `String(10)`. Three places in
this repository independently answer the question "does this value mean long?",
and they do not agree:

| Where | Encoding | Covers |
|---|---|---|
| `database/repositories/position_repository.py:147` | SQL `case` | `"long"`, `"buy"` |
| `brokers/base.py:207` | `_SIDE_BUY_ALIASES` | `"BUY"`, `"LONG"`, `"buy"`, `"long"` |
| `core/position_reconciler.py` | `_LONG_SIDES`, added today | `"buy"`, `"long"`, case-insensitively |

Before today the reconciler's answer was `== "buy"` alone, and a long stored as
`"long"` had its unrealized P&L written to the database with the sign inverted.
That is fixed. The duplication is not, and it is the same shape that produced
two `PaperTradingBroker` classes (§A6) and two risk engines (`a84bcf58`): one
fact, several copies, drifting apart at different rates.

**What needs deciding is where the answer lives.** The reconciler cannot simply
import `brokers/base.py` — that executes `brokers/__init__.py`, the whole broker
package with its optional-SDK guards, and inverts the core-to-brokers
dependency. So the options are:

| Option | Cost | What it leaves |
|---|---|---|
| **A neutral module** both can import, under `core/` and free of broker imports | ~half a session, three call sites | One encoding. The SQL case still has to mirror it by hand, because it runs in the database |
| **Constrain the column** to an enum at the schema level | a migration, plus every writer | The question stops existing. Most work, most durable |
| **Leave three copies** and test each | nothing now | They drift again, and the next divergence is another inverted number |

**Why this is not just done:** picking where a shared constant lives is an
architecture decision, and `CLAUDE.md`'s canonical-directory table is the sort
of thing it would need a line in. Raised from Task 5e of the coverage-floor
programme, which found the defect it caused.

---

### A10. The position reconciler prices XAUUSD off Yahoo Finance, and skips the cycle when it cannot

> **Decided and resolved 2026-09-24 — owner chose "read `data_layer.orchestrator`".**
> `_get_price` now reads `data_layer.orchestrator.orchestrator.get_latest_tick()`
> and returns `tick.mid`. `XAUUSD` resolves through the orchestrator's gold-alias
> fallback. An unreachable feed or empty tick logs ERROR
> (`RECONCILE_PRICE_UNAVAILABLE`) instead of DEBUG. No yfinance ticker was added.
> The position is still skipped for that cycle, but the skip is now visible.
> `tests/unit/test_position_reconciler_gates.py::TestGetPrice` pins this,
> including a test that fails if yfinance is ever consulted. The text below
> describes the state before the fix.

`PositionReconciler._get_price` is the only price source the reconciliation loop
has:

```python
import yfinance as yf
ticker = yf.Ticker(symbol)
hist = ticker.history(period="1d", interval="1m")
if not hist.empty:
    return float(hist["Close"].iloc[-1])
except Exception as _exc:
    logger.debug("Suppressed exception: %s", _exc)
return None
```

Two things follow, and the second is the serious one.

**It is the wrong feed.** This platform has `data_layer/` — an orchestrator, a
tick store, feed adapters — and a live price engine in `data/`. The reconciler
reaches past all of it for a free equities API, using the platform's own symbol
spelling. Yahoo does not quote `XAUUSD`; its gold tickers are `GC=F` and
`XAUUSD=X`. No translation happens here.

**A `None` skips everything.** `_reconcile_once` does:

```python
price = await self._get_price(pos.symbol)
if price is None:
    continue
```

So a symbol the feed cannot price gets no P&L update, no drift comparison
against the broker, no contribution to the aggregate book value that the
reconciliation invariant checks, and no exposure figure. The position is simply
absent from the cycle. The only trace is one `logger.debug`, which is off in
production.

That is the first `hopefx-dead-controls` sub-shape wearing a feed: the guard
below it can never open, because the value it guards on never arrives. The
reconciler is constructed in production at `core/startup_factories.py:2829`, and
`stats` would report cycles climbing and `mismatches` at zero — a healthy-looking
counter for a loop that reconciled nothing.

**What needs deciding is which feed the reconciler uses.**

| Option | Cost | What it leaves |
|---|---|---|
| **Read `data_layer.orchestrator`**, the canonical market-data surface | ~1 session, plus deciding what a stale tick means to a reconciler | One feed, the platform's own, with the staleness machinery already built |
| **Keep yfinance and map the symbols** | ~half a session | A second market-data path, a third-party dependency on the reconciliation loop, and rate limits |
| **Leave it** | nothing now | A reconciliation loop that may be skipping every position while its cycle counter climbs |

**Whatever is chosen, the `logger.debug` should be an ERROR** — a reconciler that
cannot price a position is not a debug-level event. That much is not a design
question, but it is not changed here either, because raising the level without
fixing the feed would turn a silent no-op into a log flood, and the two belong
in one commit.

**Already measured, not fixed:** `tests/unit/test_position_reconciler_gates.py`
covers all three `_get_price` outcomes, including the one where the whole cycle
is skipped, so the behaviour is pinned while the decision is open.

---

### A11. `outbox_events.idempotency_key` has two schemas, and the code only works under one

> **Decided and resolved 2026-09-24 — owner chose "enforce UNIQUE".** Migration
> `a6b7c8d9e0f1` (revises `z5a6b7c8d9e0`) adds `uq_outbox_events_idempotency_key`,
> so the database now enforces what the ORM model already declared. If duplicate
> keys already exist, the migration **refuses to run** (a `RuntimeError` naming the
> count and a sample of the keys) instead of deleting rows. An operator must
> reconcile duplicates by hand before upgrading such a database. NULL keys stay
> unconstrained. This is proven against a schema built by `alembic upgrade head`,
> not `create_all()`: `tests/unit/test_outbox_idempotency_key_unique_migration.py`.
> **Found on the way, fixed the same day:** on a SQLite database built from
> migrations, `outbox_events.id` **and `crypto_payments.id`** did not
> autoincrement, so every ORM insert failed with `NOT NULL constraint failed`.
> Both tables were created by `b2c3d4e5f6a7`, before `r1s2t3u4v5w6`'s table
> list. Migration `b7c8d9e0f1g2` (revises `a6b7c8d9e0f1`) fixes both. It
> preserves existing ids and is a no-op on PostgreSQL, where the column already
> compiles to `BIGSERIAL`. `tests/unit/test_outbox_and_crypto_payments_autoincrement_migration.py`
> was red before the fix and green after.
> **Still open, found by the same work:**
> - (1) ~~`api/payments.py::_save_payment` catches a failed insert, logs at
>   WARNING and carries on.~~ **Fixed 2026-09-24. Owner chose fail-closed.**
>   `_save_payment` now catches only `SQLAlchemyError`, logs at ERROR, and
>   raises `PaymentNotPersistedError`. `POST /api/payments/crypto/address` then
>   returns **503** with no address or amount. The HD index for ETH/USDT
>   is left skipped, never reused. `tests/unit/test_crypto_payment_unpersisted_is_not_issued.py`
>   was red before the fix. **Found alongside it, both fixed 2026-09-25:**
>   - `api/billing.py::create_crypto_order` swallowed the same failure. It now
>     checks `db_set` and returns 503 with no address or amount
>     (`tests/unit/test_crypto_order_unpersisted_is_not_issued.py`).
>   - **Every BTC deposit request got the same address (HD index 0), for every
>     user.** A new `BitcoinClient` was built per request and picked its index
>     from an always-empty list. **ETH/USDT were broken too:** their counter was
>     read once and incremented in memory, so separate workers reused indices.
>     ETH and USDT_ERC20 also derive the same path from one mnemonic but had
>     separate counters, so ETH index *n* and USDT index *n* were the same
>     address. `payments/crypto/address_generator.py` now reserves every index
>     from one shared counter under an exclusive OS file lock: it re-reads,
>     advances and fsyncs before handing the index out. ETH and USDT share
>     it, and BTC draws from it. A corrupt or regressed counter refuses to issue
>     rather than restarting at 0. The payment record now stores the derivation
>     index and path (migration `c8d9e0f1a2b3`).
>     `tests/unit/test_crypto_deposit_address_is_unique_per_payment.py` has 15
>     tests, all red before the fix, and the multi-process ones go red again with
>     the lock disabled.
>
>   **Owner action needed:**
>   - (a) Every BTC payment already issued shares one address, and early
>     ETH/USDT payments may share addresses. Reconcile deposits to those
>     addresses by amount and time.
>     **Tool:** `python scripts/crypto_address_collision_report.py --database-url <prod URL>`
>     is read-only (SQLite `mode=ro`, Postgres `READ ONLY` transaction) and
>     reads both the `crypto_payments` table and the billing order store. It
>     lists every address used by more than one payment, flags ETH/USDT-ERC20
>     mixes, and exits 1 if it finds any. The local dev database has 0
>     payments; the production run is the owner's.
>   - (b) The counter is per host. Running more than one host needs a database
>     sequence or a shared counter.
>   - (c) `bitcoin.py::_load_mnemonic` still accepts a throwaway wallet in
>     staging, so funds sent there are lost on restart.
> - (b)–(d) **Fixed 2026-09-25.** Production runs `replicas: 3` (HPA to 12)
>   with `API_WORKERS=4`, and each pod kept its own counter file, so
>   cross-pod address reuse was live.
>   - On PostgreSQL, indices now come from per-chain sequences
>     (`crypto_hd_index_btc`, `_eth` shared by ETH and USDT_ERC20, `_trc20`;
>     migration `d9e0f1a2b3c4`), each seeded past every index already
>     recorded. Any sequence error refuses to issue; it never falls back to
>     the file. SQLite and dev keep the file lock.
>   - The wallet loaders refuse a throwaway mnemonic unless `APP_ENV` is
>     development or test. Unset `APP_ENV` counts as production.
>   - Both crypto routes issue through one function, `issue_deposit_address`,
>     and both persist index and path.
>   - 46 new tests, including tests against a real PostgreSQL 16.
>
>   **Owner must configure before deploying:**
>   - (1) `BITCOIN_MNEMONIC`, `ETHEREUM_MNEMONIC` and `TRON_MNEMONIC` in
>     staging and anywhere `APP_ENV` is unset.
>   - (2) Copy the highest counter file from every pod to the host that runs
>     `alembic upgrade head`, or point `HOPEFX_CRYPTO_COUNTER_PATH` at it, so
>     the sequences start past it. Pre-2026-09-25 billing orders recorded no
>     index.
>   - (3) Address issuing returns 503 until the migration has run.
>
>   ~~**The full migration chain cannot run on a fresh PostgreSQL.**~~
>   **Fixed 2026-09-25.** Five migrations broke on Postgres. The upgrades in
>   `x3y4z5a6b7c8` and `y4z5a6b7c8d9` used a boolean default of `text("0")`,
>   now `sa.false()`. The downgrades in `v1w2x3y4z5a6`, `p1q2r3s4t5u6` and
>   `1b0666c43575` dropped objects that were absent or left enums behind.
>   `alembic/env.py` runs the upgrade in one transaction, so no Postgres
>   database can have applied the broken DDL, and the SQLite schema is
>   unchanged. `outbox_events.id` and `crypto_payments.id` are now
>   BigInteger in the models too.
>   `tests/unit/test_migration_chain_runs_on_postgres.py` needs
>   `TEST_POSTGRES_URL`. It skips loudly without one, and CI sets
>   `HOPEFX_REQUIRE_POSTGRES=1` so that a skip becomes a failure. The
>   runbook's §6a covers building from scratch.
>
>   **Decided and fixed 2026-09-25 — owner chose "refuse to start".**
>   - A failed or unverifiable upgrade now logs CRITICAL and raises
>     `SchemaRefused`. It is a `SystemExit`, so it reaches the existing
>     `os._exit(1)`, the pod crash-loops, and nothing serves on a broken
>     schema. Head is never stamped, and `create_all()` runs only in
>     dev/test.
>   - A Postgres database that claims head but lacks the `crypto_hd_index_*`
>     sequences is also refused (`database/schema_state.py`).
>   - `scripts/start_prod.sh` now runs `alembic upgrade head` instead of
>     `create_all()`.
>   - `/ready` returns 503 `schema_unverified`, and `/health` reports a
>     `schema` component.
>   - Runbook §6a covers recovering a database the old behaviour already
>     stamped.
>   - `tests/unit/test_failed_migration_refuses_to_start.py` has 30 tests; 21
>     failed before the fix.
>
>   **Both fixed 2026-09-26.**
>   - (a) `k8s/k8s-deployment.yaml` and `deployments/k8s/deployment.yaml`
>     readiness probes now target `/ready`, not `/health`; liveness stays on
>     `/health`. `test_readiness_probes_target_ready.py` parses every
>     manifest and would fail if one regressed.
>   - (b) `create_admin.py`/`create_superadmin.py` no longer force
>     `APP_ENV=development`; they defer to `current_env()` like the rest of
>     the platform, so an unset `APP_ENV` is production and refuses to build
>     schema locally.
>
>   **Also found and fixed:** the repo-wide scanners (the gateway-bypass
>   check, the superseded-component check, and 9 more tests plus 8 CI
>   scripts) were walking the whole directory tree with `rglob`/`os.walk`,
>   which reached worktree copies other agents were working in under `.claude/`
>   during this session and produced false failures. They now read only
>   `git ls-files` via `scripts/repo_scan.py::iter_tracked_files`.
>
>   The text below describes the state before the fix: when the upgrade
>   failed at startup, `core/startup_factories.py` stamped the database at
>   head and ran `create_all()`. So any Postgres first booted since 2026-09-10 may report
>   head having run no migration: no `crypto_hd_index_*` sequences (address
>   issuing then refuses with 503) and 32-bit ids. Runbook §6a has the SQL
>   that detects this. The recommendation is to stop stamping head after a
>   failed upgrade and refuse to start instead.
>
>   Four non-PK column widths were checked against the migrations, measured
>   on real PostgreSQL, not just three as first thought. **Fixed 2026-09-25:**
>   `accounts.user_id` → `String(50)` and `users.kyc_rejection_reason` → `Text`
>   in the models, matching the DB. `trades.status` was never actually
>   drifted — both sides already render the same `tradestatus` enum.
>   `trades.side` was deliberately **not** widened: the DB's
>   `orderside` ENUM(BUY,SELL) is a real constraint, and executing real
>   inserts proved it is already the only thing catching every current
>   trade-persist path, all of which write the wrong shape (a raw enum
>   member, or lowercase text) — see A9 below, which fixes those writers
>   instead of loosening the column. Recorded in `KNOWN_COLUMN_TYPE_DRIFT`
>   pending that fix.
>   **Also fixed 2026-09-25:** `tick_data.timestamp` — TIMESTAMP WITHOUT TIME
>   ZONE in the migrations vs `DateTime(timezone=True)` in the model. Verified
>   by execution first: both real writers already construct aware UTC
>   datetimes, so the column was widened to TIMESTAMPTZ
>   (migration `f2a3b4c5d6e7`, explicit `AT TIME ZONE 'UTC'`, not dependent on
>   the server's timezone setting). **Found on the way:** on the pre-fix naive
>   column, the production driver (psycopg2) silently dropped the timezone and
>   wrote wall-clock time, correct only because the server's `TimeZone` setting
>   happens to be UTC — a latent bug the fix removes rather than merely
>   works around.
> - (2) The ORM models declare these ids as `Integer`, while the migrations use
>   `BigInteger`. So a Postgres schema built by the `create_all()` startup
>   fallback in `core/startup_factories.py` gets 32-bit `SERIAL`.
>
> The text below describes the state before the fix.

`database/models.py:1263` declares the column with `unique=True`. The migration
that adds it to an existing table —
`alembic/versions/n1o2p3q4r5s6_add_journal_subaccounts_billing_profiles.py:237`
— adds it without:

```python
(sa.Column("idempotency_key", sa.String(128), nullable=True),)
```

So `outbox_events` has one shape if the database was built by
`Base.metadata.create_all` (tests, a fresh deployment) and another if it was
built by migrations (any upgraded environment). Nothing compares them.

It decides whether live code runs. `OutboxRelay._relay_batch` skips a duplicate
by looking for *another* row with the same key that is already published:

```python
already = (
    session.query(OutboxEvent)
    .filter(
        OutboxEvent.idempotency_key == row.idempotency_key,
        OutboxEvent.published_at.isnot(None),
        OutboxEvent.id != row.id,
    )
    .first()
)
```

Under a UNIQUE column two such rows cannot exist, so `already` is always `None`
and the branch is unreachable by construction. Under the migrated shape it
works as written. Found by a test that inserted two rows with the same key and
died on an `IntegrityError`.

**What needs deciding is which shape is correct**, and that is a question about
what the key is for:

| Option | Cost | What it leaves |
|---|---|---|
| **UNIQUE is right** — the database rejects the duplicate at write time | a migration adding the constraint, plus handling `IntegrityError` at every `write_outbox_event` call site | Duplicates impossible. The relay's skip branch is then dead code and should be deleted rather than left looking load-bearing |
| **Non-unique is right** — duplicates are tolerated and the relay de-duplicates | a migration dropping `unique=True` from the model | The relay branch is live and is the mechanism. Fresh deployments stop differing from upgraded ones |
| **Leave it** | nothing now | Two schemas, one of which silently disables a de-duplication guard, and no test that would notice |

**Why this is not just done:** it is a migration either way, on a compliance
audit table, and which direction is correct depends on whether a duplicate
`idempotency_key` is an error to refuse or a condition to absorb. That is the
owner's call.

**Already done:** `tests/unit/test_outbox_relay_against_a_real_db.py` covers
both shapes — one test asserts the `create_all` constraint exists, another
builds the migrated shape and drives the skip branch through it — so whichever
way the decision goes, the behaviour under both is pinned.

---

### A12. Two latent defects in `ml/signal_features.py`, both about a number changing meaning

Raised together because neither has a production caller — `ml/regime.py` imports
only `FeatureVector` — and both are the same species: a value that keeps its
name while changing what it means.

**`volume_trend_{p}` depends on how much history you passed.** It is
`mean(volumes[-p:]) / mean(volumes[-2p:-p]) - 1`, and `extract_features` admits
any series of at least `max(lookback) + 10` bars — 60 for the defaults
`[5, 10, 20, 50]`. For `p = 50` the denominator slice `[-100:-50]` then clamps
to whatever exists. Measured on identical rising volume:

```
 60 bars -> +0.2871   (numerator 50 bars, denominator 10 bars)
 80 bars -> +0.3493   (numerator 50 bars, denominator 30 bars)
100 bars -> +0.4016   (numerator 50 bars, denominator 50 bars)
```

Same market, three answers. A model trained on long windows and served from a
short buffer is fed a different feature under the same column name — train/serve
skew, arriving silently.

**`confidence` is documented `# 0 to 1` and is not bounded.**
`SignalEnsemble.predict` computes `abs(probability - 0.5) * 2`, and
`_get_model_prediction` takes whatever `predict()` returns. A regressor is under
no obligation to return 0–1, so a model answering 2.5 yields a confidence of
4.0. Anything sizing a position off that reads four times the stated maximum.

**What needs deciding.** Both fixes change behaviour:

| | Option | What it costs |
|---|---|---|
| volume_trend | require `2 * max(lookback)` bars | `extract_features` starts returning `None` for 60–99 bar inputs it accepts today |
| | compute the denominator over the bars available and name the feature for it | the feature stops being comparable across window lengths, which is the honest version of what it already does |
| confidence | clamp the probability to [0, 1] at `_get_model_prediction` | a model returning 2.5 is silently truncated rather than flagged — arguably it should raise |
| | raise on an out-of-range probability | a live ensemble starts throwing where it used to return a number |

Availability versus correctness on a feature path, twice. The owner's call.

**Already done:** `tests/unit/test_ml_signal_features.py` pins both, each in a
class whose docstring says it is recording the behaviour rather than blessing
it, and each with an assertion message telling the next reader to update this
entry if the behaviour changes. The suite also holds the property that matters
most in a feature module — causality: appending future bars must not change any
value computed earlier, asserted per indicator.

---

### A13. A causal guarantee asserted by two layers and disclaimed by the third

Three modules describe the same mechanism. The bottom one is honest; the two
above it are not, and they cite each other.

**`data_layer/orchestrator.py::get_ml_features` — the producer, accurate:**

> Causal guarantee (IMPORTANT — partial):
>   - HONORED by `as_of`: sentiment, macro calendar, temporal features.
>   - NOT honored (always reflect CURRENT live state): microstructure,
>     tick-quality, and FRED macro features…
>   Consequently, calling this with a PAST `as_of` … leaks present-time
>   micro/tick/macro data into a row labeled causal — look-ahead bias.
>   **Do NOT use the micro/tick/macro features in a causal training or
>   walk-forward pipeline.**

**`ml/features_extended.py::add_data_layer_features` — the consumer:**

> `as_of` : If provided, only use data available at this timestamp
> (**causal guarantee for backtesting**).

**`data_layer/replay/engine.py` — the caller:**

> **Causal guarantee** — … The ML pipeline's `add_data_layer_features(as_of=cursor)`
> **enforces this at the feature level.**

So the replay engine names the consumer as its enforcement, the consumer
advertises a guarantee, and the producer states in terms that three of its
feature groups do not provide one. `backtesting/replay_connector.py` wires the
replay engine into `BacktestEngine`.

**And the injection is constant regardless.** `get_ml_features()` returns a dict
of scalars — one moment's reading — and each is assigned `d["dl_x"] = scalar`,
which pandas broadcasts to every row. Measured with a live orchestrator
returning non-zero values, on a 500-bar frame spanning 2023-01-01 to 2023-01-21:

```
dl_spread      first=0.35   last=0.35   distinct=1
dl_macro_vix   first=17.9   last=17.9   distinct=1
36 of 36 dl_ columns constant
```

Two consequences. Within one frame, 36 zero-variance columns cannot inform a
split and contribute nothing. Across frames built at different moments, the
constant becomes a proxy for *when the frame was built* — concatenate a Monday
and a Tuesday batch for training and `dl_macro_vix` tells the model which batch
a row came from.

**What needs deciding.**

| Option | Cost | What it leaves |
|---|---|---|
| **Make the injection per-row** — reconstruct each feature point-in-time from stored history | large: the orchestrator would need point-in-time reads for micro/tick/macro, which it says it does not have | Features that mean what their name says, and a real causal guarantee |
| **Drop the non-causal groups** from any training path and keep them live-only | ~1 session | Honest features, fewer of them. The replay engine loses its claim and should stop making it |
| **Correct the two docstrings** and leave the behaviour | hours | The code is unchanged but nobody is misled into training on it. Minimum honest action |
| **Leave it** | nothing now | Two documents asserting a guarantee their own foundation disclaims, above a backtest path |

**Why this is not just fixed:** the third option is safe and I could have taken
it, but correcting a docstring to say "these features are not causal" without
deciding what happens to the pipeline that consumes them would leave a
contradiction of a different kind — a backtest path knowingly fed non-causal
features. The three belong in one decision.

**Already done:** `tests/unit/test_ml_features_extended_data_layer.py` pins the
constancy, the per-call variation across moments, `as_of` reaching the
orchestrator, and the NaN/inf scrub, each with an assertion message pointing
back here if the behaviour changes.

---

**DECIDED 2026-10-24 — drop the non-causal groups from training, then retrain.** Done in part:

* `ml/advanced_predictor.py::_build_features` takes `include_data_layer` (default `True`).
  `AdvancedPredictor.update`, the only training path that reached the micro, tick and
  FRED groups, passes `False`. If the model lists those columns in its stored feature
  names, `_align_features` fills them from the training means. If it does not, they are
  absent. Inference (`predict`) is unchanged.
* Offline training (`ml/continuous_learning.py`, `ml/shared_learning.py`) calls
  `build_extended_features`, which has no data layer. It never took these groups, so
  nothing changes there.
* Gate row `training_excludes_non_causal_features`. Tests:
  `tests/unit/test_training_path_excludes_non_causal_features.py`.

**Not done, and why:**

* **Retrain.** It needs the fresh XAUUSD data from A0, which has no provider yet.
* **The replay engine** (`data_layer/replay/engine.py`) still injects the constant
  groups into backtests. Its causal claim is not yet withdrawn. A backtest is not a
  training path, so this needs its own owner call.
* **Live inference still injects the groups** into the current deployed model. That
  is what the owner asked for ("must not change live inference"). The model switches
  only when it is retrained.

### A14. Three gaps in the pre-trade gates, found while covering `execution/engine.py`

> **Decided and resolved 2026-09-24. Owner chose fail-closed.**
> `_check_margin` and `_check_leverage` now treat `ValueError` as malformed
> account data and block. With a broker attached, both now **refuse** an order
> that has no usable price instead of skipping. When the STP module is
> unavailable, `_check_self_trade` logs at ERROR
> (`[SELF_TRADE_PREVENTION_UNAVAILABLE]`, naming the order) instead of DEBUG.
> **Owner follow-up, same day: the order is now also BLOCKED in that case**
> (fail closed, reason `[SELF_TRADE_PREVENTION_UNAVAILABLE]`). STP is imported
> lazily from `risk/self_trade_prevention.py`, so this fires only on a broken
> deploy or an exception inside STP itself, which is exactly when fail-open used
> to switch the control off silently. **Availability effect:** a market order whose price was never filled
> from the data layer is now refused rather than traded. The tests in
> `tests/unit/test_execution_engine_gates.py` that recorded the old behaviour now
> assert the refusals, and they fail on the pre-fix tree. The text below
> describes the state before the fix.

The engine carries seven checks between a signal and a broker. They are well
built and they fail closed — six mutations against them all die. These three are
what the coverage work turned up around the edges.

**1. `_check_margin` raises `ValueError` where it promises to block.** Its
docstring says "any unexpected exception from the broker API blocks the trade
rather than allowing it through". The handlers cover `(AttributeError,
TypeError)` and `(RuntimeError, OSError)`. A non-numeric string — the shape a
malformed JSON account payload actually takes — makes `float()` raise
`ValueError`, which is neither:

```
_check_margin(...) -> ValueError: could not convert string to float: 'not a number'
```

`_check_leverage` has the identical pair of handlers and the same `float()`
calls. **Whether `execute()` compensates is not established.** In every
configuration tried, an earlier data-layer gate blocked first and the margin
check was never reached, so the question could not be answered from outside.
`execute()` does document "Returns ExecutionReport — never raises", so it may
well hold; it was not demonstrated.

**2. An order with no price skips both the margin and the leverage gate.** Both
compute `notional = price * quantity` and return early when it is not positive:

```python
if notional <= 0:  # _check_margin
    return None
if price <= 0:  # _check_leverage
    return None
```

The comment justifies it — the margin impact of an order you cannot price is not
computable, so blocking would be a false positive. The condition that produces
it, though, is price enrichment having failed: no data layer, no tick feed.
Measured: the same order, same account with `margin_available=0` and
`margin_used=1,000,000`, is blocked with a price and permitted without one.

**3. Self-trade prevention is off whenever its module is unavailable.**
`_check_self_trade` catches `(ImportError, AttributeError, TypeError,
RuntimeError)`, logs at **DEBUG**, and returns `None` — which means allow. The
docstring states the choice ("Non-fatal on STP unavailability"), so it is
deliberate; the level is the problem. DEBUG is not emitted in production, so a
market-abuse control being off leaves no trace an operator would see. This is
`hopefx-dead-controls` sub-shape 4 verbatim.

**What needs deciding.**

| | Option | Note |
|---|---|---|
| 1 | Add `ValueError` to both handler tuples | Small and strictly fail-closed. The only reason it is not done here is the programme's rule against behaviour changes inside a coverage commit |
| 2 | Block an unpriced order instead of skipping | Turns a missing price into a refusal to trade — safer, and a availability change on the market-order path |
| 2 | Require enrichment to succeed before the gates | Moves the decision earlier, same trade |
| 3 | Raise the STP swallow from DEBUG to ERROR | Explicitly allowed by CLAUDE.md ("Raising a log level is not weakening"). Needs no decision beyond noticing |

**Already done:** `tests/unit/test_execution_engine_gates.py` pins all three —
the `ValueError` as it is, the priced/unpriced contrast on the same account, and
the STP fallthrough — each with a docstring saying it records the behaviour
rather than endorses it.

---

---

### A15. The attack feed on the security dashboard can only ever read zero

**Closed 2026-10-22 (owner: wire it).** Recorder: the default rate limiter (`core/middleware.py`, `_record_rate_limit_attack`) records each 429 as `event_type: "rate_limited"` with ip, method and path. Successful requests pay nothing; a recorder failure never changes the response. `api/security_dashboard.py` now forwards `record_attack_event` into the same store and reports `feed_status: "active"` (`"unknown"` only when the monitor is down). **Scope:** the feed records rate-limit rejections only. Failed logins, invalid JWTs and SQLi probes are not recorded; widening the event set is a separate owner decision. Guard: `tests/unit/test_security_monitor_feed.py::TestRateLimitRejectionIsRecorded` (3). Injected defect (call removed): 1 red. Gate row `rate_limit_rejection_feeds_attack_monitor`.

`GET /api/security/attacks` backs the KPI strip on `SecurityDashboard.tsx`. Both
stores behind it — `security.monitor._event_buffer` and
`api.security_dashboard._attack_log` — are written by exactly one function each,
and **neither function has a caller anywhere in the repository**:

```
$ grep -rn "record_attack" --include="*.py" . | grep -v ./.venv
./api/security_dashboard.py:96:def record_attack_event(...)     <- a different function
./security/monitor.py:31:def record_attack(event) -> None:      <- the definition
```

`record_attack_event`'s own docstring says *"Called by middleware / auth
rate-limiter to record an attack."* Nothing calls it. The endpoint's buffers therefore
read empty regardless of real attacks. It now returns `feed_status: "unwired"`;
the dashboard shows an unknown total and "Feed not connected" rather than
presenting that empty buffer as zero actual threats. Recorder wiring remains
F273.

**Why recorder wiring remains open.** Three questions have to be answered
before anything is recorded, and none has a defensible default:

| Question | Why it cannot be defaulted |
|---|---|
| **Which events count as attacks?** | Failed logins, 429s, invalid JWTs and SQLi probes have wildly different base rates. Pick wrong and the feed is either empty or unreadable |
| **Where does the recorder run?** | Middleware sees every request and costs on every request; the auth rate-limiter sees only the interesting ones and misses unauthenticated probes |
| **What does it cost per request?** | This is the request path of a money-moving system. A deque append is free; anything that touches Redis on the hot path is not |

**Holding position:** the buffer's semantics are pinned by
`tests/unit/test_security_monitor_feed.py` (newest-first, bounded, a total that
keeps counting past the window it can hold), so the day it is wired the
behaviour is already specified. The feed remains unwired; the API and
dashboard now state that explicitly. A real attack count still requires the
owner's event policy and a production recorder, followed by runtime proof.

### ~~A16. Which router owns the lockdown path, and should clearing it reach Redis?~~ · **DECIDED 2026-10-24 — the dashboard owns `/api/security/lockdown`**

> **Done 2026-10-24.** `api/security_dashboard.py` serves `GET /lockdown`, `POST /lockdown` and `POST /lockdown/clear`. `security/global_fortress.py` no longer registers them (F274). Lift clears `lockdown:active` in Redis (Part 1, 2026-10-22). `tests/unit/test_lockdown_actually_locks_down.py` passes (23 tests).


**Part 1 closed 2026-10-22 (owner: lift clears Redis).** `LockdownManager.lift` deletes `lockdown:active` (`security/lockdown.py::_clear_redis_lockdown`). A Redis failure is logged at error level and does not undo the in-process lift. The dashboard's clear endpoint calls `lift`, so it now clears Redis too. Guard: `tests/unit/test_lockdown_actually_locks_down.py::TestLiftClearsTheRedisKey` (3). Injected defect: 3 red. Gate row `lockdown_lift_clears_redis_key`. **Part 2 closed 2026-10-22 (owner: the dashboard owns it).** `security/global_fortress.py` no longer registers `GET /lockdown` or `POST /lockdown/clear`; `api/security_dashboard.py` serves `/api/security/lockdown` and `/lockdown/clear`, and both clear Redis through `LockdownManager.lift`. The brain's `/blocked-ips` route stays. A second registration can no longer win by import order (F274).

Fixing F272 — the admin lockdown switch that reported success and moved nothing
— surfaced two things that are ownership questions rather than defects.

**1. `lift()` does not undo what `trigger()` did.** What actually stops traffic
is `HOPEFXBrain.trigger_full_lockdown`, which sets `lockdown:active` in Redis
with a 3600-second TTL; `core/health.py:204` reads that key and fails the pod's
readiness probe. `LockdownManager.trigger` fires it.
`LockdownManager.lift` has no matching call, so clearing the lockdown through
the dashboard flips the in-process flag and leaves the Redis key set until the
TTL expires — the pod can stay out of the load balancer for up to an hour after
an operator has declared the incident over.

**2. Two routers claim `/api/security/lockdown`.** `api/security_dashboard.py`
and `security/global_fortress.py` both use `prefix="/api/security"` and both
define `GET /lockdown` and `POST /lockdown/clear`. Measured on the real app
(1,327 routes) in the default configuration, only `api.security_dashboard`
serves them — `security_brain` is behind `F.init_security_brain` and off — so
there is no live collision today. **Enabling that flag creates one**, and which
handler wins depends on registration order rather than on anyone's intent.

The two are one question: if the dashboard owns the path, its clear must reach
Redis, and `global_fortress`'s duplicate routes should go. If the brain owns it,
the dashboard's lockdown endpoints should go. Leaving both is the only option
that is certainly wrong, and it is the current state.

Recorded as F274. The asymmetry is asserted rather than left implicit —
`test_lifting_does_not_reach_the_brain` fails with *"unexpected — update F274,
the asymmetry is gone"* if someone closes it without updating the record.

### ~~A17. The Breakout strategy has never emitted a signal, and now can~~ · **DECIDED 2026-10-24 — off until backtested on committed history**

> **Done 2026-10-24 (guard only).** `FEATURE_STRATEGY_BREAKOUT` now defaults to off, and its status is EXPERIMENTAL. Breakout is still registered at startup, because the regime mapping names it, but it is disabled unless the flag is on. A disabled strategy emits no signals (`StrategyManager` skips it), and the strategy list shows it as disabled. `strategies/` cannot import `config/`, so `strategies.manager.breakout_enabled()` mirrors the flag's env rule, and a parametrised test pins the two to agree for every spelling. **Still open:** the backtest of the fixed logic over committed history has not been run, so the strategy is not yet cleared to enable. Old Breakout backtests remain non-evidence. Guard test `tests/unit/test_breakout_is_off_by_default.py`; gate row `breakout_off_by_default` (injection verified on a copied tree).


`strategies/breakout.py` and the unrelated `BreakoutStrategy` at
`strategies/manager.py:377` both measured their range over a window that
**included the bar being tested**, which makes `current_high > resistance` false
by identity. Both breakout branches in both classes were unreachable. Measured
before the fix: 4,000 random OHLC frames through the first produced
`{'HOLD': 4000}`; 3,000 through the second produced `{'none': 3000}`. A 20-bar
range broken to 130 was reported as *"Consolidating: 100 < 129 < 130"*. Fixed
under F275.

**The decision is not whether to fix it — it is what to do with the fixed
strategy.** A strategy that emitted nothing has just started emitting:

| What has never happened | Why it matters now |
|---|---|
| Its signals have never been seen in paper or live | There is no baseline to compare a bad week against |
| `lookback_period=20` and `breakout_threshold=0.02` / `0.001` have never been exercised | The parameters were never tuned, because nothing they gated could fire |
| Its backtests have never had a trade in them | Every "Breakout" backtest a user has run returned a flat curve. Those results are not a performance record; they are a record of the defect |

**Recommendation, and it is the owner's to accept or reject:** treat this as a
new strategy on its first deployment rather than a restored one — backtest it
over the committed history before it is enabled anywhere, and do not carry
forward any prior "Breakout" backtest result as evidence of anything. The two
classes should probably also not both be called `BreakoutStrategy`; that is the
same name-collision shape as `PortfolioManager` in F158, and it is why the
defect had to be found twice.

### A18. Two mean-reverting strategies that cannot take profit at the mean

> **Decided 2026-09-24: owner chose to thread position state into the
> strategies. Resolved in backtesting only; the live path is still open.**
> `backtesting/strategy_adapter.py::BacktestStrategyAdapter` now sets
> `strategy.position` from its own confirmed fill on the prior bar before each
> `generate_signal`, so there is no look-ahead. The mean-reversion and RSI-50
> exits now fire in backtests. `tests/unit/test_reversion_exits_now_fire.py` was
> red on the pre-fix adapter and green after. **Every earlier backtest baseline
> for these two strategies is stale.** **Live: not wired, because the live path
> cannot reach an exit (traced by execution, 2026-09-24).** Only
> `core/startup_factories.py::init_strategy_brain` builds these strategies live,
> and it builds `RSIStrategy` only; `MeanReversionStrategy` is never built live.
> Three facts make a live `.position` inert. Nothing ever `.start()`s the
> strategies, so `StrategyBrain.analyze_joint` skips them as not RUNNING. The
> dict `generate_signal` path it uses has no exit branch. And `analyze()` carries
> no price, so `on_bar` discards any signal. **Live strategy signals are
> therefore off entirely, entries included.** All three facts are pinned by
> `TestTheLivePathCannotReachAnExitEvenWithAPosition`. **Owner decision needed:**
> whether to switch on live strategy signals at all. That turns on entries from
> four strategies that have never produced one — a much larger change than
> adding exits. **Owner, 2026-09-24: leave live signals off until A0 is fixed**
> (a current model is registered), then re-baseline these strategies before
> deciding. The text below describes the state before the fix.

`strategies/mean_reversion.py` and `strategies/rsi_strategy.py` both carry exit
branches gated on `self.position == "LONG"` / `"SHORT"`. Both classes declare
`self.position: str | None = None` and **neither ever writes it**, so the exits
cannot fire in production. `BaseStrategy` maintains `self.positions` — plural, a
list. The only singular `.position` assignments outside `tests/` belong to
`backtesting/strategy_adapter.py`, which is the adapter's own state and never
reaches inside the strategy it wraps. F276.

Consequence: mean reversion buys the lower band and holds to the *opposite*
band rather than taking profit at the mean; RSI buys below 30 and holds past 50
to 70. Both are materially different strategies from the ones their code
describes.

**The decision is where position state should live**, and it is not a one-line
fix either way:

| Option | What it costs |
|---|---|
| Thread live position state into the strategy | Strategies are stateless by design and `execution/position_tracker.py` owns positions. This couples them, and a strategy that is wrong about its own position is worse than one that has none |
| Move the exit rule into `backtesting/strategy_adapter.py` and its live equivalent | Keeps strategies stateless, but the exit rule then lives away from the strategy that defines it, and the adapter currently only understands flat/long |
| Delete the branches | Honest, and makes the strategies what they already are: band-to-band rather than band-to-mean. Changes nothing at runtime |

The third is the only one that changes no behaviour, which is an argument for it
as an interim step — but it also throws away the stated intent, so it should be
a decision rather than a tidy-up.

**Also folded in here: `RSIStrategy` now emits SELL where it previously emitted
nothing.** F277 fixed a `calculate_rsi` that returned **50** — neutral — for any
window with no down bars, so the overbought branch could not fire during a clean
uptrend, while a clean downtrend correctly returned 0 and the oversold branch
did fire. The bias was one-directional. The fix is what the definition gives
(100 for a lossless window), but the threshold has never been exercised against
a real one-sided rally, so treat the first sustained uptrend as new behaviour.

### A19. Four decisions in `strategies/manager.py`, the package's most-imported module

Found covering it from 31.7% to 90.6%. All four are measured. F285 is fixed
below; the other three remain open because they change a number the platform
reports or trades on.

**1. A mean-reversion stop on the wrong side of its own entry (F286, HIGH).**
The stop is anchored to the band, not the fill: `stop_loss = lower * 0.99` on a
buy whose entry condition is `current < lower`. It is correct only while the
entry sits inside the band's 1% buffer; gap further than ~20 points below it on
XAUUSD and the stop lands **above** the buy entry, which a broker rejects or
fills at once. Measured over 3,000 ranging windows: **990 broken, 887 correct** —
wrong on ~53% of the signals it produces. `MeanReversionStrategy` is preloaded by
default.

| Option | What it costs |
|---|---|
| `min(lower * 0.99, entry * 0.99)` | Smallest change, but it alters the stop *distance*, and every downstream risk model sizes the position from that distance |
| Anchor to the fill (`entry * (1 - r)`) | Coherent by construction; discards the band as the risk reference, which is what the strategy is arguably about |
| Refuse the signal when the stop would invert | Fails closed and trades less; the 53% become no-trades rather than bad trades |

**2. The brain cannot read this manager (F283, HIGH).** `_route_strategy` does
`set(list_strategies())` on a list of dicts, raises `TypeError`, swallows it at
DEBUG and returns a hardcoded `candidates[0]`. Extracting `row["name"]` fixes the
mechanism and **still matches nothing**, because the manager registers
CamelCase (`MeanReversion`) and the brain's table is snake_case
(`mean_reversion`). The decision is which spelling wins — the third encoding
mismatch in this package after §A9.

**3. `max_drawdown` can report 200% (F284).** It divides by cumulative P&L
instead of equity. A percentage needs capital in the denominator and P&L does not
carry it, so the choice is: report drawdown in currency, take a starting-capital
input, or keep the fraction and document that it is P&L-relative.

**4. ~~`profit_factor` is `float("inf")` with no losses (F285).~~ Fixed
2026-10-07.** It is now `None` until a gross-loss denominator exists, and a
finite ratio after losses. The focused unittest failed on `inf` before the
change, then passed with strict JSON serialization; the existing strategy
manager tests were updated to the new contract. Full pytest and pre-commit
remain unverified in the partial workspace.

### A20. Fiat wallet ledger — decision accepted, rollout pending

> **Owner answer 2026-10-24 — opening entry per account (the recommended option).** One reconciled opening entry per account, taken from the last balance users were shown. A report of every change is produced before anything is posted.
> **Not implemented in this pass.** Remaining steps, in order: (1) a read-only reconciliation report; (2) the posting step, run by the operator against production; (3) only then, the switch of the displayed balance to the ledger. Until step 2 has run, the displayed balance stays as it is. Flipping it first would show $0 to users with pre-ledger funds.

**Decision:** ADR 0021 (2026-09-18) chose `WalletManager` as the money ledger.
Before that decision, no production path called its credit or debit methods;
`wallet_transactions` was empty, so AML's daily withdrawal count and volume
rules and the health aggregation could only read zero. That was the historical
**WALLET-DEAD** finding, not the current wiring state.

**Built:** a confirmed Stripe `payment_intent.succeeded` credits the wallet,
with `uq_wallet_txn_user_reference` preventing duplicate credit on replay.
`POST /payments/withdraw` calls `_screen_withdrawal_for_aml` and can debit the
wallet behind `WITHDRAWAL_DEBITS_LEDGER`. The outcome record for ADR 0021 reports
`WALLET-DEAD` and `AML-UNREACHED` as FIXED on their probes; its six-withdrawal
test made the AML daily-count rule refuse the sixth with 403. See
`docs/decisions/outcomes/0021.md` and
`docs/audit/plans/2026-09-18-wallet-becomes-the-ledger.md`.

> **DECIDED 2026-12-06 (owner):** the ledger is the balance authority, after a reconciliation against broker and payments;
> then switch the `/billing/balance` display and enable `WITHDRAWAL_DEBITS_LEDGER`. Until then withdrawals stay off the
> ledger. Directive 80; open work item in §A31.

**Still open:** the debit flag defaults off. `/billing/balance` reads the broker
account or subscription manager, not the wallet. Existing balances need a
reconciliation and an authoritative display source before enabling debits;
this is `BALANCE-SOURCE-SPLIT`, and ADR 0021's outcome remains pending. No fiat
disbursement is configured or queued. The route's AML screen refuses an
unavailable gate when `APP_ENV` is unset, production, or unrecognised; only
explicit development has the local pass-through, subject to
`HOPEFX_REQUIRE_AML_STRICT`. The payment webhook's HMAC check likewise refuses
a missing secret outside explicit development, even with
`CRYPTO_WEBHOOK_VERIFY=false`. These controls do not establish a completed
production withdrawal or a signed-off money path.

### A21. Deployment: seven dead artifacts, two generators, and what SIGTERM should mean *(new, 2026-10-01; all five items decided and done 2026-10-22)*

The deployment consolidation (§E60) made one guide per target and fixed what it
could prove. Five things need an owner, because each has more than one honest
answer.

1. **Remove seven artifacts that belong to no supported path?** **Decided 2026-10-22 by owner: make them work on a supported path, not remove them.** Each is fixed or delegates to the supported path, as listed in `DEPLOYMENT.md` → *Supporting artifacts (fixed 2026-10-22)*. Checked statically (`tests/unit/test_deployment_alternates_fit.py`, 25 tests); the image build, `docker compose config` and `start.bat` on Windows are not executed here. The original question follows. Listed with the
   measurement against each in `DEPLOYMENT.md` → *Supporting artifacts (fixed 2026-10-22)*. Earlier wording: *Not part of any supported
   path*: root `deploy.sh`, `deploy.py`, `deployment_guide.py`,
   `docker/docker-compose.yml`, `deployment/docker-compose.yml` +
   `deployment/Dockerfile`, `quickstart.py`, `scripts/start_dev.bat`. Nothing
   was deleted. `quickstart.py` and `deploy.py` are named in
   `tests/unit/test_dead_file_detection.py`'s allow-list, which would change
   with them.
2. **One production `.env` generator or two?** **Decided 2026-10-22 by owner: `scripts/bootstrap_env.py` is the single generator.** `deployments/gen_env.sh` and `deployments/vps_bootstrap.sh` now delegate to it; neither generates a secret itself (`test_vps_env_generators_agree.py`, 15 tests). Done with it: the generator now fills `HOPEFX_MASTER_KEY`, `HOPEFX_ENCRYPTION_KEY` and `CONFIG_SALT` (empty in the template; the shell copies filled them, so the single generator would have shipped a `.env` that does not boot), and double-quotes template values that contain spaces (`APP_NAME=HOPEFX AI Trading` made `set -a; source .env` in `scripts/preflight.sh` run `AI` as a command). The shell wrappers keep the verification pass and derive `.env.paste.txt` and `.env.paste.min.txt` from the generated `.env`. `vps_bootstrap.sh` keeps `COMPOSE_PROFILES=standalone-proxy`, its one difference. `.env.production.example` is still read by tests and is not deleted. Gate row `production_env_generator_fills_required_keys` (injected defect: 9 errors; restored).
3. **`DB_ENCRYPTION_KEY` on an existing deployment.** **Decided 2026-10-22 by owner: ship a re-encryption step.** Done: `scripts/rotate_db_encryption_key.py --enable --new-key NEW` encrypts every value stored in the clear, dry run by default, one transaction, verified before commit. It refuses (exit 1) on any ciphertext-shaped value no key opens. Measured while building it: the lockout depends on length. A stored value longer than the minimum ciphertext length is read back as ciphertext and returns `None` with a key set; a shorter value reads back unchanged. `--enable` therefore encrypts regardless of length, and a base32 secret is recognised as plaintext by its alphabet. `DEPLOYMENT.md` and `docs/ONBOARDING.md` now give the procedure in place of "do not add it by hand". Tests: 27 in `test_rotate_db_encryption_key.py`, including the lockout reproduced before enabling. Gate row `db_encryption_enable_encrypts_plaintext` (injected defect: 3 red; restored).
4. **What should SIGTERM do?** **Decided 2026-10-22 by owner: halt, then exit cleanly; a restart stays halted until an operator resumes.** Done in `risk/manager.py::_on_shutdown_signal`. It halts first (which persists the halt file and fires the kill switch), then passes the signal to the shutdown handler that was installed before it. With none installed, it restores the OS default and re-delivers the signal. It no longer calls `sys.exit` inside the handler, which a server loop could swallow (the cause of the "keeps serving" measurement). `_restore_halt_state` re-applies the halt on startup. Tests: `test_risk_sigterm_halts_then_exits.py` (5). Gate row `risk_sigterm_halts_then_exits` (injected defect: 2 red; restored).
5. **`deployments/docker-compose.hostinger.yml` says "GENERATED from docker-compose.yml".** **Decided 2026-10-22 by owner: drop the claim and maintain the file by hand.** Done: the header says HAND-MAINTAINED; `ALERTMANAGER_PAGERDUTY_KEY` is now passed to alertmanager there, as in the root file. `tests/unit/test_hostinger_compose_drift.py` (4) fails if the `ALERTMANAGER_*` variables of the two files differ, or if the PagerDuty key is missing from either.


### ~~A22. Hosted AI models are blocked until a superadmin saves the egress policy~~ · **DECIDED AND DONE 2026-10-02 — seed for local dev only**

> `scripts/bootstrap_dev.py::seed_ai_egress_policy` saves `{"llm_local_only": false}`
> when NO policy is saved, under `APP_ENV` development/dev/local/test only,
> recorded as `changed_by="bootstrap_dev"` plus a SUPERADMIN audit entry. It never
> overwrites a saved policy (an operator's "local only" survives a re-run) and is
> refused under any other `APP_ENV`. `bootstrap_env.py`, `gen_env.sh`,
> `bootstrap_prod.py` and `vps_bootstrap.sh` do not seed: production stays
> fail-closed until a superadmin saves. **Evidence:** a real dev bootstrap, then
> `run.py --mode api` with an `ANTHROPIC_API_KEY` → `GET /api/chat/status` reported
> `egress.state = hosted_allowed`, and an admin generation was dispatched to the
> Anthropic leg (it failed at the transport, as the key was fake). Production half:
> `bootstrap_prod.py` run under `APP_ENV=production` with the same key leaves the
> reasoning chain `["ollama"]`, state `local_only_unsaved`.
> `tests/unit/test_dev_bootstrap_seeds_the_egress_policy.py` (12; 7 fail on the
> pre-fix tree). The options as they were posed are kept below.
>
> *Added 2026-11-25 — [ADR 0064](../decisions/0064-hosted-model-egress-an-assistant-code-sandbox-cpu-torch-in-the-default-image-and-an-eval-call-budget-lane.md):*
> the owner authorizes hosted frontier models to serve through the gateway.
> **This changes nothing by itself:** production stays fail-closed until a
> superadmin saves the egress policy; gateway audit, spend ceilings and the
> no-training-on-personal-data rule stay; whether hosted-model output may be
> trained on (O4) is still OPEN. Not built.


Since 2026-09-28 the gateway fails closed: with no saved platform configuration
(fresh install, restored DB, missing row) every role resolves to the local
Ollama leg only, whatever API keys are set. That is correct and stays. What it
means in practice, measured 2026-10-01 on a dev server with no saved policy:
every AI page answered from the local model, and a deployment with an
`ANTHROPIC_API_KEY` but no Ollama would have had **no AI at all** while a key
sat in the environment. `/api/chat/status`, `/api/brain/health` and the AI
Assistant page now say so in words (`egress.state = local_only_unsaved`).

* **Keep it** — the operator saves Platform Configuration once (AI Core or
  Settings) with "local only" off. Costs one step per deployment; nothing leaks
  by default.
* **Seed a saved policy at bootstrap** (`scripts/bootstrap_dev.py` /
  `bootstrap_env.py`) — hosted models work out of the box, but the decision to
  allow egress is then made by an installer rather than by a person.

### ~~A23. AI Strategy is a "professional" page and an admin-only endpoint~~ · **DECIDED AND DONE 2026-10-02 — open to the plan**

> `POST /api/brain/generate-strategy` is now gated by `require_plan("professional")`
> (admins bypass, as on every plan gate), then `ai_quota(cost=3, feature="chat")` —
> one generation is up to three model calls, sharing the chat allowance — then a
> pre-flight `ai.gateway.budget.check(user.sub)` (429 with the reason). **Found on
> the way:** generation was billed to the shared operator `"strategy-agent"`, so
> the per-operator spend ceiling could not bound any one user; it is now billed
> to the caller's `sub`, as chat already was. Each request writes one
> `AI_STRATEGY / generate_strategy` entry through
> `ComplianceManager.log_ai_strategy_request` (the single hash-chain writer):
> who, chain role, provider/model, summed cost, model calls, outcome — including
> refusals; the prompt is fingerprinted, never stored.
> `tests/unit/test_auth_gates.py` now asserts the plan reason instead of a bare
> 403 (the old pin held the wrong gate in place).
> `tests/unit/test_ai_strategy_is_open_to_the_plan_it_is_sold_at.py` (9; 7 fail
> pre-fix). **Live:** a free trader → 403 `PLAN_LIMIT_EXCEEDED`; admin → 200.
> **Not proven live:** a professional trader, because the only grant reachable
> without Stripe — superadmin `PATCH /users/{id}/plan` — writes `User.plan`,
> which `require_plan` does not read (it reads the in-memory
> `subscription_manager`; see `monetization/activation.py`'s storage note). That
> split predates this change and affects every plan-gated route; see §A25.


`/ai-strategy` is plan-gated to `professional` in `navConfig.ts`, and
`POST /api/brain/generate-strategy` requires role `admin` (each generation is up
to three paid model calls; `tests/unit/test_auth_gates.py` pins it). A
professional, non-admin user can open the page and every generation returns
403. The page now shows the server's reason ("Role 'admin' required") instead of
"Request failed with status code 403", but the mismatch is a product decision:

* **Keep admin-only** and hide or label the page for non-admins; or
* **Open it to the plan** behind the per-user AI quota (`core/ai_quota.py`) and
  the gateway's spend ceiling — the controls that already bound chat.

The gate was not changed.

### ~~A24. Model-written strategy code: generation is gated, deployment is not~~ · **DECIDED AND DONE 2026-10-02 — a dry run must pass**

> `backtesting/strategy_dry_run.py` runs inside
> `DynamicStrategyRegistry.register_strategy`, **before** the in-process compile —
> the one choke point every route that registers code goes through
> (`deploy-strategy`, `/api/dynamic-strategies/register`, no-code
> `deploy_template`). It compiles the exact source through the registry's own
> namespace in the shared sandbox (scrubbed env, no network, rlimits, wall-clock
> kill) and drives it through `BacktestStrategyAdapter` +
> `backtesting.engine_config.BacktestEngine` over the most recent 500 bars of
> committed clean XAUUSD history (held out: the generator only sees live
> candles). Refused unless every bar runs without raising, ≥1 order is placed,
> net return after costs ≥ 0% and drawdown ≤ 25% (env may tighten; floors of
> −10% / 50% cannot be configured past). It does not consult
> `LLM_CODE_EXECUTION_ENABLED`. **Three defects found proving it:** the
> registry's builtins had no `__build_class__`, so **no class ever compiled** —
> every deploy, template and `/register` failed, and no test noticed because
> every registry test faked the registry; `_compile_strategy` built
> `StrategyConfig` without its required `timeframe`, fell back to a dict, and
> every `BaseStrategy` subclass died on `self.config.name`; and the sandbox's
> 512 MiB address-space limit **hangs** the engine's native libraries (now a
> bounded per-call `address_space_bytes`). The first two were the only thing
> keeping those routes from executing unrun code — so they were repaired
> together with the gate, never alone. **Live:** a strategy that raises →
> `dry_run_failed` ("raised on 499 of 500 bars — ZeroDivisionError"); a 10/30 MA
> strategy → passed (18 orders, +49.7%, max DD 9.6%) and ACTIVE; a trader → 403.
> The AI Strategy page announced "deployed" for every HTTP 200, refusals
> included; it now shows the server's message.
> `tests/unit/test_generated_strategy_must_pass_a_dry_run.py` (18, all fail
> pre-fix), `frontend/src/test/ai_strategy_deploy_says_what_happened.test.tsx` (3).
> **Behaviour change to re-verify:** `/api/nocode` template deploys and
> `/api/dynamic-strategies/register` can now succeed — behind a passing dry run —
> where they always failed before. Remaining decisions: §A25.


`LLM_CODE_EXECUTION_ENABLED` (default **false**) stops `brain/llm_agent.py`
from executing generated code, so with it off the generator now returns the
code checked **statically** (parse, sandbox import/call screen, `GeneratedStrategy(BaseStrategy)`
with `analyze` and `generate_signal`) and labelled `execution: "static_only"` —
never presented as run or backtested. But `POST /api/brain/deploy-strategy`
hands the same code to `strategies/dynamic_registry.py`, which `exec()`s it
in-process (restricted builtins, admin-only) **regardless of that flag**. So the
flag that keeps model code out of the trading process covers generation and
not deployment.

* **Make deploy honour the same flag** (or run its compile in `ai/sandbox`) —
  consistent, but deployment of generated strategies stops by default; or
* **Keep deploy as the deliberate human step** — an admin reviews the code and
  chooses to deploy; document that the flag governs generation only.

Not changed: tightening it would switch off a working feature without a
decision, and loosening the generation gate was never on the table.

### A25. What §A22–A24 surfaced that only the owner can decide *(new, 2026-10-02)*

1. **Two plan stores.** `require_plan` reads `subscription_manager` (in memory,
   lost on restart); the superadmin plan control writes `User.plan`. A comped or
   manually upgraded customer is refused by every plan gate. Make `User.plan`
   authoritative, or add a subscriptions table.

   **DECIDED 2026-10-24 — `User.plan` is authoritative.** Done: `require_plan`
   reads `User.plan` through `monetization/subscription.py::_plan_of_record`. It
   fails closed to `free` on a missing user, an empty plan or an unreadable
   database. The in-memory store no longer grants a plan. Both paid write paths
   already set `User.plan`: `monetization/stripe_live.py::_update_user_plan` and
   `monetization/activation.py` (which logs "PAID BUT NOT ACTIVATED" when the user
   row is missing). Tests: `tests/unit/test_plan_gate_reads_user_plan.py`. Gate
   row: `plan_gate_reads_user_plan` in `docs/GATE_EVIDENCE.toml`. The subscriptions
   table is not built, because a trial still has no expiry (see
   `api/billing.py`, near line 717). That is a separate gap, recorded there.
   **CLOSED 2026-11-27 (owner T0-07 = A):** the trial end date is durable
   (`users.trial_ends_at`, migration `v2s3t4r5i6p7`), granted once, and read by
   `_plan_of_record` (starter while unexpired, never lowering `User.plan`); the
   Stripe replay guard is durable (`stripe_webhook_events`). No subscriptions
   table, by decision. Evidence:
   `tests/unit/test_subscription_state_survives_restart.py`.
2. **The generator is told to write code deployment cannot load.** Its system
   prompt says to `import pandas`, `ta` and `strategies.base`; the registry's
   namespace has no `__import__` and injects `np`, `BaseStrategy`, `Signal`,
   `SignalType`, `StrategyConfig` instead. So prompt-conformant code is refused
   at the dry run (`COMPILE_FAILED`). Either change the prompt to the registry's
   contract, or widen the namespace (the registry's docstring forbids that
   without a real process boundary).
3. **Activated strategies are consumed by nothing.** No production code reads
   `get_active_strategies()` to generate signals, and startup builds
   `app_state.dynamic_strategy_registry` while the API routes use a separate
   module singleton. "Active" is a registry state, not trading.
4. **`LLM_CODE_EXECUTION_ENABLED=true` cannot work.** Its sandbox smoke test runs
   `python -I` without the repo on `sys.path`, so the generator's own example
   skeleton fails with `No module named 'strategies'` (and the 512 MiB limit
   would hang pandas). Fix, or retire the flag's "executed" path.
5. **Dry-run thresholds** (0% net, 25% DD, 500 daily bars) are a starting point
   chosen here, not an owner decision.
6. **Amber vs the daily-loss limit** (Tier 3.2): with the defaults (5% daily,
   10% total, amber at 6%) a one-day fall halts before amber can warn. Lower the
   amber fraction, or accept amber as a multi-day warning.
7. **`/api/ai-notifications` refuses everyone**: it requires role `viewer`, which
   `api.auth._ROLE_RANK` does not contain. Map it to the lowest role (each user
   still sees only their own inbox), or retire the routes.
8. **Proactive notices are per process** (Tier 3.2): persist them if unseen
   notices must survive a restart or be shared across workers.

### A26. Heavy work runs as fixed superadmin jobs; a free-form terminal is not built *(new, 2026-10-02)*

Training, the multi-symbol backtest and the measurement reports run from
`api/admin_jobs.py` (`/api/admin/jobs`) as **fixed** jobs: each is a constant
argv with enumerated option values (422 on anything else), run with
`sys.executable` in its own process group with a scrubbed environment
(`PATH`, `LANG`, `LC_ALL`, `TZ`, `HOME`, plus `PYTHONPATH` = repo root — no
`DATABASE_URL`, secrets or proxy URLs), killed as a group on timeout or cancel,
behind `require_superadmin_2fa`, with start/finish in the superadmin audit chain.
A free-form AI code terminal was considered and **not built**.

> **Superseded in part, 2026-11-12, by
> [ADR 0059](../decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md)
> (owner decision).** A *sandboxed superadmin terminal* in an isolated runner
> container — not on the app host, 2FA only, fully recorded, off by default,
> enabled per deployment by an explicit flag — is now allowed; design in
> [TERMINAL_DESIGN.md](../security/TERMINAL_DESIGN.md). **Nothing is built or
> switched on yet.** An *AI* terminal is still not allowed: the presence and
> agents may not drive it, and ADR 0022 (draft-only) stands. The fixed jobs
> below are unchanged. The text above is kept as the record of 2026-10-02.
>
> **Owner answers, 2026-11-12 ([ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md)):** the runner goes on a **separate
> VM**; none exists in the build environment, so the terminal is **design only
> until the owner provides one**. Recordings kept 1 year; any superadmin may trip
> the kill switch, only the owner account with a fresh 2FA may clear it.
> Self-approval = superadmin + fresh 2FA (every superadmin can then
> self-approve; one named account recommended, not confirmed). Authorized scans
> and red-team closure stay two-person. Also decided: the 3D department world
> lives in AI Core; Mixamo-derived models (Michelle, Xbot) are private-review only
> and are swapped for clearly licensed models before shipping; camera consent is
> stored and revocable, with a privacy and retention design before build.
> **Open defect, not changed:** hard-coded `consented: true` in
> `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx`.
>
> **Self-approval, reconfirmed 2026-12-06:** ONE named owner account only; other superadmins keep two-person
> approval. This is what [ADR 0062](../decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md)
> item 6 already decided (narrowing 0060 answer 1) and ADR 0065 section 2 pinned, so no new ADR was written (an ADR
> needs two real options). The "every superadmin can self-approve" caveat above is no longer a decision. The
> account is still unverified, so self-approval fails closed for everyone. Directive 82.

**Catalogue widened, 2026-11-24 (owner decision: too small for an institutional
platform): 17 jobs, ten of them new** and all read-only, measure or verify:
`statistical_evidence` (dry run, writes nothing), `component_skill_check`,
`experiment_lineage_check`, `ai_domain_check`, `ai_crosswalk_check`,
`correction_register_check`, `gate_evidence_check`, `aos_conformance_check`,
`spatial_capabilities_check`, `local_ci_verify`. Each is a constant argv with a
`--check` / `check` / `--verify` flag fixed in the table, no env passthrough
(`learning_resolve` is still the only one), and none can reach `--write`,
`--sync`, `--adopt` or `--generate`. A non-zero exit is a real finding, not a job
fault (`experiment_lineage_check` exited 1 on a real lineage SHA-256 mismatch in
`xgb-horizon5-v3-quarantined.json` until 2026-12-07, when the record was pinned, §A31.31: the job is truthful, keep it). `pytest tests/unit/test_admin_job_catalogue.py`. **Candidates
skipped, with reason:** feed check (`check_feeds.py` needs provider API keys the
scrub withholds, and calls out), dependency-audit report (`gate_dependency_audit_report.py`
takes a report file and exit code, so it is a CI step not a one-shot), `ml_benchmark`
(`--author` is required free text), supply-chain scan and data-quality/cached-series
check (no one-shot CLI), authorized-scan status (no script; the router is the
read surface), health-check sweep and backup verification (no fixed script; the
only candidates, `runtime_invariant_check.py --url` and `backfill_check.py`, take a
free-form URL or need `DATABASE_URL`), `local_ci` run (writes evidence, needs
venvs, hours long: only `--verify` is taken). `model_provenance_report` and
`drift_guard_report` were already in `reports`.

Open for the owner:

* **Egress proxy.** Proxy URLs can embed credentials, so they are not passed
  on; a deployment that needs a proxy for yfinance will see `retrain_model` and
  `full_backtest` fail with a network error. Allowlisting `HTTPS_PROXY` is a
  decision, not a default.
* **`reports` → `drift_guard`** exits 1 today: the stale-model gate (§A0)
  refuses inference. That is the gate working; the job reports it as `failed`.
* ~~Run state is in-process memory — a restart forgets runs and kills children.~~
  **2026-11-24:** each run is also recorded in a `DurableTaskStore` file
  (`HOPEFX_ADMIN_JOBS_STORE`). A run whose owning API process died (its owner
  `flock` is free) is marked FAILED and reported `interrupted` — never resumed or
  re-run; a fresh explicit start is required. Evidence:
  `tests/unit/test_admin_job_runs_survive_restart.py` (includes a real process
  SIGKILLed mid-run). Still open: the child runs in its own session and can
  outlive a dead API (its process group's existence is recorded, never killed);
  the output tail is not persisted; one-run-per-job is still per worker, not
  across workers; `deployments/runtime_verify.py` does not check the new path.

**Added 2026-10-02:** `monte_carlo` (`scripts/reconcile_backtest.py --mc-runs
200|1000`, ~55s at 200, rewrites the tracked `data/monte_carlo_results.json` and
`data/reconciled_backtest.json`), `doc_metrics` (`--check` default, `--sync`
rewrites tracked docs) and `reports` → `schema_migrations`
(`scripts/schema_migration_check.py`, static). **Not added, with reason:**
dependency scan (`pip-audit` not installed; `npm audit` is not a Python entry
point and needs registry egress), walk-forward sweep (`backtesting/walk_forward.py`
has no CLI), DB reconciliation (`scripts/backfill_check.py` needs `DATABASE_URL`,
which the scrubbed env withholds — forwarding it is an owner decision),
provenance rebuild (`--adopt` re-baselines the ratchet, which loosens a gate),
feed resync (no one-shot CLI in `data_layer/`).

**Added 2026-10-02 — `draft_improvement` (ADR 0022): DRAFT-ONLY, NO AUTO-MERGE.**
The platform's routed model can propose a patch to `drafts/<run_id>.md`
(gitignored); nothing applies, runs, commits, branches, opens a PR or merges it.
A human reads it, applies it in a real session, and it goes through tests, CI and
review like any change. Automating any of those steps is an owner decision that
needs a new ADR superseding 0022 — not a follow-up task.
*Amended 2026-11-25 — [ADR 0062](../decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md)
supersedes step 4 only:* the platform may open a branch and pull request from an
AI draft, after a 2FA superadmin's digest-bound approval, with protected paths
(`ai/vault/protected.py`) refused. **Merge stays human; nothing applies or runs a
draft.** `draft_improvement` itself is still draft-only. **Not built.**

### A27. The one discarded task handle the package register will not let this branch fix *(new, 2026-11-17 — **decided and done the same day**: grant the edge)*

**Subject.** `notifications/email_triggers.py:125` scheduled the send with
`asyncio.ensure_future(...)` and threw the task handle away. That line is `_send`, the one
dispatcher behind **every transactional email the product has**: trade fill, daily P&L
report, risk halt, payment confirmation, subscription cancelled, subscription renewal and
trial expiry. (This record first called it a welcome/verification email, which understated
it — the risk-halt alert and the payment confirmation go through the same dropped handle.)
Eighteen sibling
sites — the stop-loss close, the write-ahead order-intent journal, the circuit-breaker and
risk-manager alerts, the reconciler and brain loops, the rollback monitor, the lockdown
delegation, the self-healer's test runs — were repaired today through
`core/task_handles.spawn()`. This site was repaired, measured, and **reverted**, because
`package_register.toml` limits `notifications` to importing `api`, `database` and
`monitoring`, and `scripts/ci/gate_package_ownership.py` enforces that edge list.

**Why it matters.** An email that is scheduled and then garbage-collected before its first
step is not a delayed email, it is an email that was never sent, with no exception raised
and nothing logged: the user's "verify your address" or "withdrawal requested" notice is
missing and the only record that it was attempted is the code path that no longer exists.
That is the same failure mode as the other nineteen, and it is the one left in place.

**Current evidence.** `python scripts/ci/gate_background_task_handles.py --json` reports
`blocking: []`, `allowed: ["notifications/email_triggers.py:125"]`,
`stale_allowlist: []` over 279 task-scheduling calls in 3,474 files. The exemption lives in
`ALLOWED_DISCARDED` in that gate with this reason, is printed on every run, and FAILS the
gate if the site is fixed while the entry stays. The package rule is measured by
`python scripts/ci/gate_package_ownership.py` ("Package register and import edges match the
repository"), which goes red the moment `notifications` imports `core`.

**Decision, 2026-11-17.** **Grant the edge**, as recommended, and the same change deleted
the gate's exemption entry. What landed: `package_register.toml` now lists
`imports = ["api", "core", "database", "monitoring"]` for `notifications` with a comment
naming this decision; `_send` calls `spawn(...)` once instead of branching by hand, because
`spawn` already contained the no-loop `asyncio.run` fallback the function was duplicating
(and returns the coroutine's result there, so a failed SMTP send is still `False`); and the
exemption ledger in `scripts/ci/gate_background_task_handles.py` is empty — kept as a
mechanism, so the next site that cannot be fixed on a branch gets one line here and a
decision, not an edited rule.

**Original recommendation.** **Grant the edge**: add `core` to `notifications`' `imports` in
`package_register.toml`, then change one line in `email_triggers.py` to
`spawn(...)` and delete the exemption entry. The dependency is genuinely one-directional —
`core/task_handles.py` imports `asyncio`, `logging` and `typing` and nothing from this
repository — so no cycle is possible, and the alternative keeps a known-broken control alive
to preserve an edge list written before this helper existed. If the register is to stay as
narrow as it is, the second option is to move the scheduling up a layer, into the `api/`
caller that may import both packages, and let `notifications` expose a plain sync
`send_nowait`-style entry point.

**Trade-offs.** Granting the edge weakens a boundary that exists to keep `notifications`
independently importable (a worker or CLI that sends mail without loading `core`); the
change adds no import today because the module it would import is stdlib-only, but it sets a
precedent that `notifications → core` is acceptable, which is a bigger surface than this one
call. Moving the scheduling into `api/` preserves the boundary and costs more: every caller
of the trigger (auth flows, payments, admin) would have to own the task, and the ones that do
not would fall back to the same dropped handle — a fix that depends on future callers being
disciplined is the shape this register keeps recording as a dead control.

### A28. Owner decisions of 2026-12-04 *(new, 2026-12-04; recorded by the programme agent, decisions are the owner's)*

Recorded as given (session question dialog, relayed by the orchestrating agent). Each is binding on later phases.

1. **Gate M stays RED and untouched** until the edge-diagnosis phase reports; any change to it needs an ADR. **2026-12-06:** the merge of PR #420 goes ahead with Gates D and M failing; see §A31.1.
2. **Lower timeframes:** the owner wants a licensed multi-asset (FX + gold + crypto) minute/tick source; a separate research agent is shortlisting providers. M5/M15 stay out of `ml/mtf_features.py` (which refuses sub-H1).
3. **Weights:** the plan for the full Qwen3 set (4B, 8B, 32B, 30B-A3B; about 151 GB bf16) is approved, owner volume primary, a private HF repo as backup. **Each download still needs its own per-run approval (directive 63)**; nothing was downloaded.
4. **CI-GATES-NEVER-RAN** closes only when every non-Gate-M job is green, and then only with owner confirmation. Status 2026-12-04: still OPEN — run 47250410883 collected the suite (networkx fix) but both test jobs hit the 60-minute job timeout at 27% / 21%, and the 70% coverage gate was skipped. Sharded run 47288838320 (commit 0f9e0a09d): 15 of 16 test shards finished inside the timeout; test (3.12, 6) was cancelled at the 60-minute limit at 70% (3.11's shard 6 took 56 min), because `tests/unit/test_correction_register_gate.py` (~39 min on its own) had no measured duration and shared that shard. The `coverage` jobs nevertheless reported 82.26% (3.11) and 77.58% (3.12) and passed: the shard manifest was written at collection, so the verifier counted the cancelled shard as run. Fixed in the follow-up: the plugin marks a manifest `completed` only at session end and `--verify` refuses a shard without it, and `scripts/ci/test_durations.json` is re-measured from all 2,055 files of this run (LPT now isolates that file in its own shard, ~39 min planned; every other shard ~16 min). Every shard also failed. Two causes were the sharding's own: each shard inherited `.coveragerc`'s `fail_under = 70` and failed on its partial figure (shard 0: 2 passed, "18.73 is less than fail-under=70"), and Gate B refused the new `COVERAGE_FILE` variable; both fixed in the follow-up commit (`--cov-fail-under=0` per shard; `COVERAGE_FILE` classified as test-tool config). The rest is pre-existing suite rot that had never run hosted: 160 failing node ids across 49 files (e.g. frontend page-shell/size ratchets with no frontend build, psycopg/onnxruntime absent, the hedge route hitting the 10-orders/60s limiter across tests, `oauthlib` 4.0.0 below its floor, networkx 3.7 pinned for the 3.11 job, the drifted corpus pin, stale generated artifacts). Gate M is red as required. Re-run 47319785208 (commit 1d430b2fd): all 16 shards ran to the end inside the timeout (shard 0, which now holds `test_correction_register_gate.py` alone, took 33-36 min; the rest 9-25 min), no shard failed on coverage any more, and Gate B passed; the shards still fail on 173 pre-existing failing node ids across 59 files. Both `coverage` jobs were NOT STARTED (GitHub: "recent account payments have failed or your spending limit needs to be increased"), so the combined figure for this run is UNMEASURED, and the run for 66c59c3f6 was refused the same way. Still OPEN. Order contamination (2026-12-04, follow-up): 17 of those ids in shards 2, 5, 6 and 7 (both Pythons) passed in isolation. Reproduced locally on 3.12 with Postgres 16 and Redis and fixed in the test harness only, each with a polluter-then-victim test that failed first (`tests/unit/test_order_contamination_pairs.py`): a module-scoped app lifespan (`tests/integration/test_authority_ladder_routes.py`) left the AI gateway HTTP pool closed and `app_state.db_session_factory` bound to the database (gateway egress x3, brain runtime, every-AI-surface, calibration gaps, device ledger), now restored per module by `tests/conftest.py::_restore_app_lifespan_globals_per_module`; `test_register_custom_broker` left `CustomBroker` registered (hedge pin); `TestOHLCVStore` left current-time XAUUSD bars in Redis (slippage store). Two more were not order: `_no_yfinance` never hid an installed yfinance from `importlib.import_module`, so the macro tests downloaded live data on networked runners (helper fixed); `test_reset_password_success_200` failed because `itsdangerous` was absent on that runner (environment, c21361409). The five `test_component_experience.py` failures (guardrail registry holding `CONFIG_ENCRYPTION_KEY`) did NOT reproduce locally in shard order; the module-scope restore covers the registry too, but that case is unverified until a hosted run. After the fix the four local shards show none of these ids; hosted CI cannot confirm it while billing blocks jobs. Frontend CI job (owner decision 2026-12-04): `ci.yml` gained `frontend-build` (existing job names unchanged): Node 20 and `npm ci --legacy-peer-deps` as the Dockerfile's frontend-builder stage, `npm run typecheck && npm run build && npm test`, all six `scripts/frontend_*ratchet*.py --check`, `scripts/frontend_artifact.py --require-build-output`, and the build-dependent pytest files with `HOPEFX_REQUIRE_FRONTEND_BUILD=1`; `tests/unit/test_frontend_build_ci_job.py` holds that contract. Not run hosted (billing) and not built locally (disk: `npm ci` fits only the dry run, 835 packages resolved). Known red on arrival: `frontend_light_palette_ratchet.py --check` fails at this commit (five files grew fixed-palette classes, e.g. `RedTeam.tsx` 0 -> 25), and it was never in pre-commit, so nothing had run it.
5. **Hosted planner:** strictly local-only for now.
6. **Dependency security pass** (GitHub reports 167 vulnerabilities, 11 critical): first pass done 2026-12-04, record `docs/audit/DEPENDENCY_SECURITY_2026-12-04.md`. pip-audit: `requirements.lock` 7 entries over chromadb and ecdsa, none with a published fix (unchanged); `requirements-ci.lock.txt` 7 -> 2 (ecdsa only) by moving dnspython 2.9.2, the opentelemetry 1.45.2/0.66b2 family and soupsieve 4.0.1 to the production lock's versions (`5c8ab7d78`, `a4740847f`, `5b3daf743`; targeted 3.12 suite unchanged, 3.11 unmeasured), with floors in both manifests and the soupsieve marker fixed to `python_full_version`. Of Dependabot's 167, 118 are stale `uv.lock` rows already at the fixed version. Deferred: `uv.lock` (33 real entries; installed by nothing; regeneration not reproducible), npm (frontend react-router 7.18.2 -> 7.18.5 high in the shipped SPA, cross-spawn critical Windows-only, ws high) because `node_modules` does not fit the disk floor here, chromadb/ecdsa (no fix). Owner decisions: `.trivyignore.yaml` acceptances expire 2026-12-05; accept chromadb as embedded-only (`research/vector_store.py` uses it through importlib) or replace that store; accept ecdsa; delete or define `uv.lock`.
7. **Data source undecided; brokers are execution-only** (OANDA included: not data, feed or streaming). A licensed multi-asset minute/tick source is wanted; the shortlist is in the agent scratchpad `minute_data_shortlist.md`. Tiingo is the only candidate whose text affirmatively allows ML training, but its storage right ends on cancellation, so a lawyer must decide whether trained models count as stored data.
8. **Dukascopy, local training and evaluation: owner RISK ACCEPTANCE** (directive 65). A named risk-acceptance under directive 63.3, like the HF trading mirrors — **not a licence waiver**; Dukascopy's terms (personal, non-commercial, no databases) are unchanged. Files stay out of git, never go to a Hugging Face bucket or any external storage (63.7), no hosted or CI use, no redistribution; provenance and validation still recorded. Open lawyer question: does training a trading model count as non-commercial use. The 2026-11-30 git decision stands. No code or test changed for this.
9. **Gate C stays CLOSED** until one named, pre-registered candidate with success criteria written first exists; then the frozen split is given to it once (directive 66). The frozen split starting 2024-07-10 does not move.
10. **ML target: volatility first** (committed evidence: HAR beats persistence on all 8 symbols); direction continues only as a pre-registered experiment under the existing approved scope (`APPROVED_TRAINING_SCOPE`, commit 4460634a3) (directive 67). This reconciles directive 41 (a volatility product plus a labelled direction-research lane) with the 2026-11-29 approval that let the harness train direction on development rows: the direction lane is research, pre-registered, and registers nothing.

*Pending owner action (2026-12-04, not a decision):* the `document_registry` corpus pin drifted on 2026-11-26 by a reordering of two unchanged T1 entries; the review, risk check and the exact re-approval command are in [`docs/audit/CORPUS_PIN_REVIEW_2026-12-04.md`](../audit/CORPUS_PIN_REVIEW_2026-12-04.md). `test_corpus_pins_are_current` stays red until the owner re-approves; production quotes no first-party text until `CHAT_CORPUS_LICENCE_APPROVER` is set in the deployment.

### A29. The owner's storage volume: two locations, departments, 50-70 TB *(new, 2026-12-04; decisions are the owner's, recorded by the programme agent)*

Recorded as given. Built test-first as a layer over the knowledge vault (`ai/data_platform/volume.py`, `ai/data_platform/volume_setup.py`, `scripts/vault_volume_setup.py`, `scripts/vault_volume_verify.py`, `scripts/vault_capacity_plan.py`; `pytest --noconftest tests/unit/test_vault_volume_layer.py`). Nothing real is stored: no volume is attached to this container.

1. **Where:** the volume is on the owner's own computer, attached later through Remote Control. Setup runs there, dry run first (`--apply` writes).
2. **Size:** capacity target 50-70 TB; the plan refuses more than 70 TB of internal capacity and warns below 50 TB. Units are exact (decimal TB = 10^12 bytes, TiB = 2^40 distinct); reserves are a fraction and/or an absolute floor, refused when they leave no usable space.
3. **Two locations, A and B,** each a group of roots with free-space-aware placement and sha256 read-back on write. Backups go to the OPPOSITE LOCATION (A<->B). Hugging Face is an optional third location for exportable classes only; an HF primary is backed up inside, on A. Setup warns when A and B share a device.
4. **Departments inside the vault** map onto the six zones as namespaces (owner, default class, quota, allowed locations), recorded in each object's metadata, not a parallel store. A restricted department may not list an external location. **Naming conflict, reported:** `ai.departments` already means groups of agent ACTIONS for tool permissions (`ai.departments.all_actions()`); the vault type is therefore `VaultDepartment`, and the two share only the word.
5. **Content priority:** Qwen3 weights (4B/8B first, ~24 GB bf16; later 32B ~66 GB and 30B-A3B ~61 GB) as pinned third-party (reproducible, no backup required); the Dukascopy local archive (restricted: never in git, an HF bucket or outside the boundary; `test_dukascopy_never_reaches_hf_even_with_an_approval`); distillation/eval outputs, checkpoints and ingested vault documents (irreplaceable, backed up to the other location); backups and snapshots. Planned content is about 150-200 GB; irreplaceable data uses capacity twice. No price is estimated.

6. **Weights backup (owner, 2026-12-04, resolves the note below):** the pinned Qwen weights are ALSO backed up to the private HF repo. Opt-in setting, default unchanged: `build_placement(..., hf_backup_classes=("third_party_pinned",))` (`ai/data_platform/volume.py`) classifies those objects as irreplaceable and sends their backup ONLY to `hf` (`Placement.class_backup_partner`, `ai.data_platform.placement.criticality_requiring_backup`); a backup without a `BoundaryApproval` is refused, never redirected to B. `pytest --noconftest tests/unit/test_vault_hf_backup_for_pinned_weights.py`. **Capacity, read at source** (Hugging Face storage-limits doc, cached 2026-12-03, not re-fetched since): free private storage is 100 GB; PRO is 1 TB, then $18/TB/month. The planned set is about 151 GB bf16 (4B+8B 24 GB, 32B 66 GB, 30B-A3B 61 GB), which EXCEEDS the free 100 GB, so the full set cannot be backed up on the free tier: either PRO, or only the 4B/8B first (24 GB fits). Nothing was uploaded; each upload needs its own per-run approval (directive 63).

**Still the owner's:** the actual mount points, per-location sizes and reserve, the department list and quotas, and every download (each needs its own per-run approval under directive 63; none was made). Item 3 of A28 named "a private HF repo as backup" for the weights; by default pinned weights need no backup; the owner confirmed on 2026-12-04 that they ARE also backed up to HF (item 6, opt-in setting).

### A30. The open owner decisions at the 2026-12-04 usage-limit handover *(new, 2026-12-04; a list, not decisions: the owner picks)*

One list, so a successor does not collect them from §A28/§A29. Reasoning and recommendations are in
[`docs/ai/HANDOVER_2026-12-04.md`](HANDOVER_2026-12-04.md) section 6; items already recorded above are
referenced, not repeated.

1. ~~`.trivyignore.yaml` acceptances expire **2026-12-05** (chromadb x4, ecdsa, nltk, image-size): extend with a dated re-review, or let Trivy go red. Fix the chromadb line reference (`research/vector_store.py` is 252, not 242); the nltk entry looks stale (§A28.6).~~ **Decided and done 2026-12-04, `d0f41b4bf`:** chromadb x4 and ecdsa extended to 2027-02-02 with re-measured statements and a dated re-review note; nltk and image-size removed because Trivy 0.69.3 (fresh DB, no ignore file) reports neither; the pinned `requirements.lock` scan exits 1 without the file and 0 with it. Evidence: `docs/audit/DEPENDENCY_SECURITY_2026-12-04.md`, "Owner decisions executed", a.
2. ~~chromadb (no fix; has a runtime user): accept as embedded-only after verifying nothing exposes it, or replace the store (§A28.6).~~ **Done 2026-12-04, `d0f41b4bf`:** verified embedded-only (`MarketVectorStore._ensure_connected`, lines 252/254; no HttpClient, `chroma run`, chroma service or `CHROMA_SERVER_*` anywhere; `gate_chroma_embedded_only.py` PASS) and accepted to 2027-02-02 (same section, b).
3. ~~ecdsa (no fix): confirm hdwallet's use, then a dated acceptance (§A28.6).~~ **Done 2026-12-04, `d0f41b4bf`:** hdwallet 3.6.1 uses coincurve for secp256k1 and never signs; the platform only derives receive addresses; no signing path uses ecdsa. Accepted to 2027-02-02 (same section, c).
4. ~~`uv.lock`: delete after confirming no reader, or define its generator (§A28.6).~~ **Done 2026-12-04, `67860f4d0`:** no reader found; deleted, `/uv.lock` gitignored, guarded by `tests/unit/test_uv_lock_has_no_reader.py` (same section, d).
5. npm: ~~`frontend` react-router-dom to `^7.18.5` first (high, shipped SPA; needs disk room)~~ **frontend done 2026-12-04, `bdc476f18`** (typecheck, 5,391 vitest, build and security:patches pass; npm audit high 1 -> 0; same section, e); **still open:** `dashboard/` react-router and ws, `mobile-app/` cross-spawn and ws (§A28.6).
6. Fix GitHub billing (every hosted result is blocked; §A28.4).
7. Set `CHAT_CORPUS_LICENCE_APPROVER` in the deployment (production quotes no first-party corpus text until then).
8. Revoke the old broad Hugging Face token.
9. Attach the owner's computer (Remote Control) to run vault setup; give mount points, per-location sizes, reserves, departments and quotas (§A29).
10. The data-source purchase and the lawyer questions: Kibot "own internal use only"; Coinbase market-data terms s3(5) (ML training barred; the committed BTC/ETH exports); Dukascopy in git history; Tiingo and whether trained models count as stored data (§A28.7, §A28.8).
11. Per-run approval for the Qwen3-8B download (about 8.7 GiB free needed, on the owner's volume; directive 63).
12. **The "C1" reformat (owner, 2026-12-04: "keep it, fix the hook false positive first").** The false
    positive is fixed (`e51245442`, `scripts/check_secrets.sh`; config formats unchanged, tests both
    ways) and the stash is saved verbatim (`759bcc8bc`,
    `docs/audit/handover-2026-12/c1-format-and-lint.STASH.patch`). **Landing it is BLOCKED by gates, not
    by the credential hook:** regenerated as a format-only change with the hook's ruff 0.16.0 on the same
    77 files at `bdc476f18` (63 files change; AST identical on 3.11 and 3.12), pre-commit still fails
    `ruff --fix` (107 pre-existing findings it cannot fix in the touched files, and its autofix makes the
    change no longer format-only), the per-module coverage gate (no local test venv here; it failed on
    `ai/authority/ladder.py`, `ai/instances/scaler.py` and others when last measurable), and
    detect-secrets on two reflowed test files. Only 5 of the 77 files are ruff-clean. Not committed; the
    stash is kept. The owner decides between: land only per file as each file's ruff debt and coverage are
    paid down (the ruff ratchet's own route), or accept a reformat commit that also fixes the lint
    findings with tests. Details: `docs/ai/HANDOVER_2026-12-04.md`, "Owner decisions of 2026-12-04".

### A31. Owner decisions of 2026-12-06 *(new, 2026-12-06; recorded by an agent, decisions are the owner's)*

Recorded as given (session pop-ups). Directives 68 to 87 in `docs/ai/OWNER_DIRECTIVES.md` hold the wording. Everything
marked "decided, not built" is **open work**: no code, test or configuration was changed for it by this record. No gate,
kill switch, staleness or drift check, or the frozen split is weakened by any item.

**Merge**

1. **Gates D and M are EXPECTED, known-red failures at merge time.** Both require the ML model to beat its baseline.
   They clear only when a model with measured edge is registered, and they are **not weakened**. A red D or M at the
   merge of PR #420 is not a regression to chase (directive 68; extends §A28.1).
2. **CI evidence for PR #420 is local CI**, `python scripts/local_ci.py` on Python 3.12 and 3.11, with the hash-chained
   records under `docs/audit/evidence/local-ci/` (`--verify`). Hosted GitHub Actions is billing-blocked, so no hosted
   result exists and none is claimed. The merge itself is performed by the owner (directive 69).

**Decided, not built (open work items)**

3. **`huggingface_hub` upgrade AFTER the merge**: pinned, lockfile refreshed, full suite on 3.11 and 3.12 (directive 70).
4. **HF bucket-scoped write token** at the first approved backup run: fine-grained, HOPEFX backup bucket only, requested
   through the secure credential form (`request_credential`); each upload still needs its own per-run approval
   (directives 63.7, 71). Related: the old broad HF token still needs revoking (§A30.8).
5. **Route collisions:** React wins `/docs`, `/pricing`, `/status`; Swagger moves to `/api/docs`. The three collisions are
   pinned by `tests/unit/test_the_server_serves_the_app_it_claims.py` (CLAUDE.md, "Why did a green suite still ship a
   broken deployment"); resolving them means updating those pins in the same change (directive 81).
6. **Hedge route** (`POST /positions/{id}/hedge`): gate it like `POST /orders` (risk checks, ledger, `Idempotency-Key`),
   and label it a close on netting venues (OANDA). Settles owner decision (1) in CLAUDE.md "Hedge, engine and router
   outcomes require broker confirmation" (directive 79).
7. **`Idempotency-Key` REQUIRED on every order route, paper and live**, with the frontend sending it in the SAME change
   (otherwise every order from the UI fails). This is stricter than the recommended option and settles
   the "not covered" note in CLAUDE.md "An ambiguous broker outcome keeps the Idempotency-Key reserved" (directive 78).
8. **Ledger as balance authority** after reconciliation (§A20 step order); then switch the `/billing/balance` display and
   enable `WITHDRAWAL_DEBITS_LEDGER`. Withdrawals stay off the ledger until then (directive 80; `BALANCE-SOURCE-SPLIT`).
9. **Proved 2FA on all user-initiated LIVE order paths** (engine, SmartRouter, mobile, copy-trading, hedge); paper
   unaffected; automated engine paths stay under the live-trading gate (directive 75).
10. **30 s single-use WebSocket ticket** from an authenticated endpoint replaces `?token=` (JWT) on the market-data
    socket; retire `?token=` (directive 76).
11. **Kill switch clearing stays explicit** (operator action plus fresh 2FA); the authority-ladder `deactivate` must NOT
    clear it. Needs a pinning test and a CLAUDE.md note (directive 77).
12. **Third-party dataset licence rule:** any validated dataset may be used for research measurement; a model trained on it
    may be registered only if the licence permits commercial use. The 2026-12-06 research datasets carry NEEDS-REVIEW
    licences, so they are research only (directive 72).
13. **Gate C: the frozen window (from 2024-07-10) stays SEALED** until ONE final pre-registered candidate exists; it is
    then opened once (directives 66, 73).
14. **Macro and cross-asset research is IN PROGRESS** (directive 74): a dollar proxy from EUR/JPY/CHF, silver, BTC and
    rolling correlations, all lagged for timezone look-ahead; FRED DGS10, DFII10, T10YIE, DGS2, DTWEXBGS and CPIAUCNS
    (non-seasonally-adjusted, joined only from its release date). Pre-registered run; **no result exists yet and none is
    recorded here.**

**Approvals**

15. **ADR 0060 amendment: self-approval for ONE named owner account only; other superadmins keep two-person approval**
    (directive 82). ADR 0062 item 6 already made this decision and ADR 0065 section 2 recorded the account name as
    UNVERIFIED, so no new ADR was created. The account must still be confirmed against the real superadmin subject id and
    written to protected configuration before self-approval or kill-switch clearing work; until then both fail closed
    for everyone.

**Recorded from the owner's note (not re-measured here)**

16. Research of 2026-12-06 (`scripts/research/gold_model_2026_12_06/`): 23 pre-registered trials, none passes after correction
    (best DSR 0.0008). The H1 one-bar reversal is statistically real (AUC 0.528, lower bound 0.521) but loses after 2 bp
    costs (Sharpe -4.95 per year). Datasets used carry NEEDS-REVIEW licences: research only. This is consistent with
    Gates D and M staying red (item 1).

**Code quality (details in CLAUDE.md, "Code-analyzer findings driven to zero")**

17. `nan_leak` rule narrowed with tests; scan at 0 findings (directive 83). The held-back `ml/advanced_features.py`
    reformat must restore the `# lookahead-ok` marker on the shift line (the owner's note names :596 and :700) before it
    lands.
18. `ai/agent/credentials.py` revocation and audit fail closed; the signing key is no longer copied into `config_store`
    (directive 84).
19. Defects found by the verification and coverage agents, fixed test-first: `evidence.py` registry citations, B1 to B7
    (directive 85). **Still open:** the credential audit list is rewritten whole and unbounded on every event;
    `ml/drift_detector.py` (about line 526) empties the accepted-symbol set when the registry entry cannot be read, so
    the instrument check is skipped; the admin gate's slow tests (directive 86); the presence worktree
    `claude/fix-presence-page`, left for later (directive 87).

**Operator action:** delete any stored `agent_credentials:signing_keys` value in `config_store` and rotate
`AGENT_CREDENTIAL_SIGNING_KEY`, because earlier versions copied the key there.

**Research and data, later the same day (directives 88 to 93)**

20. **55 pre-registered trials, three studies, none gives a gold direction edge.** Baseline (23), features plus
    cross-asset plus macro (22, `scripts/research/gold_model_2026_12_06_features/RESULTS.md`), volatility (10,
    `scripts/research/gold_vol_2026_12_06/RESULTS.md`). TTM does not beat Log-HAR on gold. Gold direction-model work
    stops (directive 90). The frozen window from 2024-07-10 was not opened.
21. **Volatility sizing: decided, switch OFF.** It passes on 1-minute data (T08) and FAILS the daily-bar re-test
    with costs (T10: max drawdown 27.2% vs 26.5% unsized). It stays off until a licensed intraday feed exists
    (directive 89). The risk-manager code is a separate change: `risk/vol_targeting.py` and the
    `RISK_VOL_TARGETING_ENABLED` factor in `RiskManager.size_order` (default off), whose recipe is T10's as
    pre-registered (factor parity 2.8e-14 on T10's bars with `prev_close` supplied); still open there: no
    production daily-bar provider is wired.
22. **Open work:** the OANDA v20 feed client (waits on OANDA's written permission; the owner sends the request);
    the pre-registered multi-market trend-following study; the data platform wiring and the page design work
    (directive 92).
23. **Defects found by the feature audit, not fixed:** macro features are joined same-day and zero-filled
    (`ml/advanced_features.py` about line 375, `ml/macro_features.py` about line 291);
    `scripts/measure_component_skill.py` about line 246 passes string timestamps; the code analyzer does not catch a
    full-sample `rank(pct=True)`; no CI test truncates the series for every feature builder. The
    `ml/mtf_features.py` look-ahead IS fixed (directive 93).

**Found by the first hosted CI run and the Codex review, later the same day (CLAUDE.md, "Hosted CI ran for the first time on this branch" and "Codex findings")**

24. **The approval token cannot reach the live-order gate.** `api/trading.py::_check_authority_ladder` builds a fresh
    `AuthorityGate` per call, `OrderRequest` has no `approval_token`, and tokens from `/authority/approval` are consumed
    only by `/authority/execute`, so every non-paper order is refused. Wiring it is live-milestone work (owner decision
    2026-12-06). `tests/unit/test_live_orders_need_a_proved_second_factor.py` patches `AuthorityGate.check` and so did
    not see it. Item 9 (proved 2FA on every user-initiated live order path) is related and equally open.
25. **Two tick writers do not stamp provenance**, so live non-gold orders are refused (the guard fails closed on a tick
    that does not prove it is real): `data_feed/redis_tick_writer.py` and `cache/market_data_cache.py`. Evidence:
    `tests/unit/test_synthetic_provenance_survives_the_tick_cache.py`, gate row `synthetic_provenance_survives_tick_cache`.
    Also open there: a hedging venue's genuine opposite open is recorded as unresolved, no exposure latch is set for an
    unresolved fill, and the trace reaches the JSONL file only (gate row `unproven_opposite_fill_not_booked_as_open`).
26. **The app and celery image has no `pg_dump`**, so the daily `celery_app.database_backup` task cannot run in the
    container, and `docs/runbooks/database-restore.md` pins no client version. A client 17 or later writes
    `SET transaction_timeout`, which a 16 server rejects; CI now forces the server's own major.
27. **`dashboard/dist` does not reproduce from source** (not even at the old lockfile) and still carries react-router
    7.18.2 code. The lockfile and `package.json` were updated to 7.18.5 and ws 8.23.0, but the committed bundle was not
    rebuilt. Owner decision needed: rebuild and commit a new bundle, or stop committing it.
28. **The approved-export loader does no content check:** it serves any file named `XAUUSD_H1.csv.gz` in the approved
    directory, with no hash or content verification.
29. **Capability sweep counts differ between Python 3.11 and 3.12 on four rows** (PEP 701 f-string tokenizer);
    `scripts/capability_callers.py`. The rows are identical before and after the speed-up on one interpreter.
30. **Re-measure `CI-GATES-NEVER-RAN`** in `docs/audit/CORRECTION_REGISTER.md` now that a hosted runner has executed
    steps. Item 2 above ("Hosted GitHub Actions is billing-blocked, so no hosted result exists") is superseded: billing
    was unblocked on 2026-12-06 and the run on `17791342d` failed every `test` shard, `frontend`, `frontend-build`,
    `typecheck` and `dependency-scan`; no hosted rerun of the fixes exists yet, so no hosted pass is claimed.
31. ~~**OWNER DECISION — the lineage check fails on a pinned mutable file (2026-12-07).**
    `ml/experiments/xgb-horizon5-v3-quarantined.json` pins `ml/saved_models/registry.json` by sha256
    (`d14be4b2…`); three commits on 2026-11-18 rewrote the registry legitimately, so
    `scripts/experiment_lineage.py check` now refuses. Options: pin the registry as it was at the record's
    commit (an immutable git blob), re-record against today's registry with a note, or drop that artifact row.~~
    **Resolved 2026-12-07, owner decision: pin the registry at the record's commit; do not re-record and do not drop
    the row.** An artifact row may now carry `git_revision` (full 40-hex commit) and optionally `git_blob`; the
    recorded sha256 is then verified against the bytes AT that commit (`git cat-file`), a commit or path missing from
    the clone is a failure, and unpinned rows behave as before (`ml/experiment_lineage.py::_check_pinned_hash`). The
    registry row names `c94db07bac1d` (the run commit recorded in the record; blob `7c9bd433b302…`, sha256 matches
    `d14be4b2…`; the record's own commit `c5c4eb6ba` holds the same blob). **Found on the way:** the record's
    model row (the retired `advanced_oos.pkl` model file, sha256 `dc7454d8…`) also failed `check`, because `30d097c28`
    (2026-11-17, OD-07) deleted the file; the same blob at `c94db07ba` hashes to the recorded value, so that row is
    pinned the same way. This second pin extends the decision to a second row and is the owner's to confirm.
    Evidence: `tests/unit/test_experiment_lineage_pinned_revision.py` (21 of 25 cases failed on the unmodified
    code); `python scripts/experiment_lineage.py check` exits 0. Not verified on a hosted runner (billing, item 33);
    `ml-lineage.yml` already checks out with `fetch-depth: 0`.
32. **Nothing pins the PostgreSQL client used for real backups (2026-12-07).** `database/backup.py` runs
    whatever `pg_dump` is on PATH and the app image ships none. Hosted CI showed the consequence: an 18 client's
    dump does not restore into the 16 server. CI now takes the client from the server's image; production and
    `docs/runbooks/database-restore.md` do not. Extends item 26.
33. **Hosted CI is blocked on billing again (2026-12-07).** Every job on `855cb1bae` ended with "recent account
    payments have failed or your spending limit needs to be increased". Each of the 16 test shards ran three
    times on `d5be1543d` (three check runs per shard: `ci.yml` and `tests.yml` carry the same matrix, and one
    of them is triggered twice); whether that duplication is wanted is an owner decision, and it roughly
    triples the minutes a push costs.
34. **The PR quality gate lints with an unpinned ruff** (`ruff>=0.9.0`, 0.17.6 on the runner) over every changed
    production file, so it can fail on rules the pinned 0.16.0 hook does not have. Pin it to the hook's version
    or keep it stricter: owner decision.
35. ~~**`finance/__init__.py` is held back from the lint commit (2026-12-07).** Its lint-only edit (a blank line and an
    import-order change) was not taken because the coverage gate cannot measure the module inside its 180 s cap: the
    gate pairs it with ten test files that merely use `yfinance` (item 36). Owner decision: fix the pairing, raise the
    module's allowance, or accept the edit without a measurement.~~ **Resolved 2026-12-07** by the owner's decision
    to fix the pairing (item 36). With the fix the gate pairs 45 test files (was 55) and measured the module at
    100.0 % twice, in 104 s (load 4.2) and 141 s (load 9.6), against the 180 s cap; the lint-only edit was then
    applied and re-measured (see the 2026-12-07 section at the end of CLAUDE.md). `LARGE_MODULES` is unchanged.
36. ~~**`scripts/pre_commit_coverage.py::_imports_module` treats `yfinance.` as an import of `finance` (2026-12-07).**
    The dotted-name match is a substring, so ten unrelated test files are charged to `finance/__init__.py`. Anchoring
    it changes which tests the gate runs for every module; owner decision.
37. ~~**Defects in `news/geopolitical_risk.py` pinned by strict `xfail`, not fixed (2026-12-07).** All four are in
    `tests/unit/test_geopolitical_risk_sources_and_clients.py`: with every source down the outlook reads "bearish"
    (`test_no_data_is_not_a_bearish_signal`); a stale cache is re-stamped fresh on each poll
    (`test_serving_the_stale_cache_does_not_make_it_fresh`); layer weights are damped again on every
    `get_custom_layer_config()` call (`test_the_gold_optimised_factory_is_repeatable`); one `CustomDataLayerConfig`
    instance's config leaks into others (`test_one_instance_does_not_change_another`). A "bearish" reading with no
    data is a trading-signal input defect; fixing it is a behaviour change for the owner to schedule.~~
    **Fixed 2026-12-07.** All four xfail markers removed; the four tests fail on the pre-fix module and pass now.
    Nothing measured is now `gold_outlook: "unknown"`, no score, `data_available: false` and a reason, on both paths:
    `WorldMonitorAPIClient.calculate_gold_risk_score` (no layer answered) and the provider's
    `get_risk_assessment` / `get_gold_trading_signal` (no events, static baseline only, or a live cache past
    `stale_cache_max_age_s`) — the signal is then HOLD with strength and confidence 0. Measured before the fix: with
    every source down the provider answered **BUY / strongly_bullish / risk 100 / confidence ~1.0** from the
    hard-coded static baseline, which the pinned test did not cover; `TestNothingMeasuredIsNoSignal` now does.
    Serving the stale cache no longer re-stamps it, resets the recovery flag or re-adds it to history;
    `CustomDataLayerConfig` deep-copies its table. `test_no_data_at_all_scores_zero` and
    `test_global_risk_score_in_range` asserted a fabricated score for no data and were corrected. Not done: the
    static baseline is still served by `/api/news/geopolitical/events` for display, and
    `NewsSentimentEngine.get_geopolitical_risk_score` (read only by its `health()`) still scores whatever is cached,
    static baseline included.
38. **Defects in `research/pipeline/models_deep.py` pinned, not fixed (2026-12-07).** A checkpoint of a non-default
    network size cannot be reloaded (`save` omits the width/depth arguments; pinned by a passing test,
    `test_load_cannot_restore_a_network_built_with_non_default_sizes`, which must be rewritten when fixed), and
    `evaluate()` yields a NaN AUC for single-class input on the installed scikit-learn (described in a docstring,
    not pinned by any test).
39. **What the coverage-gate pairing fix (item 36) leaves open (2026-12-07).** Open work, nothing changed for it:
    * **`kill_switch.py` (Tier-1, floor 85) timed out**: 80 paired files (was 87), no figure at 180.2 s, load 6.5.
      Whether it timed out before the fix as well was not measured. Not added to `LARGE_MODULES` (owner's list).
    * **Measured nowhere else.** 69 modules lost paired files and 13 gained some; none was measured. A module that
      lost files may now read lower (lines the unrelated files reached transitively), and a small set also gets a
      smaller time cap: e.g. `ops/__init__.py` 48 to 7 files (180 to 70 s), `support/__init__.py` 45 to 17,
      `data/__init__.py` 348 to 133, `backtest/__init__.py` 20 to 9 (180 to 90 s), `market_data/__init__.py` 24 to 12,
      `ml/features/__init__.py` 12 to 5, `cli.py` 11 to 5. Gained: `data_layer/orchestrator.py` 26 to 37,
      `core/app_state.py` 64 to 70. Each is "set changed, not measured" until a commit touches it.
    * **Zero pairs still means skipped.** No module went to zero paired files, but `main()` still skips a module
      with none silently ("new module, not yet tested"); the fix did not change that.
    * **Still loose.** A local variable named like a root module (`app.include_router`, `data.x`) or
      `from x import <name>` still pairs; the rule is narrower, not exact.

### A32. Owner decisions of 2026-12-07 *(new, 2026-12-07; recorded by the orchestrating agent from session pop-ups; decisions are the owner's)*

Recorded as given. Directives 94 to 105 in `docs/ai/OWNER_DIRECTIVES.md` hold the wording. "Decided, not built" means
open work: this record changed no code, test or configuration for it. No gate, kill switch, staleness or drift check,
or the frozen split is weakened by any item.

1. **Merge order: #421, then #422, then #423.** The orchestrator resolves conflicts between merges; the owner performs
   each merge. *Decided; the owner's action.*
2. **Corpus pins for #423** (`page_catalogue`, `document_registry` in `ai/assistant/corpus_pins.toml`): the
   orchestrator prepared a review of the drift; the owner read it and approved the pins in session. The orchestrator
   applied them with `corpus_pins.py --reapprove` (the actor records the owner) in commit `f52f913f0`, PR #424. No other
   agent re-approves pins. *Decided and done (PR #424).*
3. **Community: foundation first**, in this order: database storage; moderation (report, mute, ban, slow mode);
   message length and flood limits; privacy fixes (a DM recipient must exist, no raw user ids on the online list,
   support-room access); then membership, search and mentions; the market context rail and an AI participant later.
   *Decided, not built.*
4. **Chat models:** the assistant uses every available model, the owner's own models and Ollama, routed by availability
   with failover. Hosted egress stays local-only per §A28.5. The `claude/chat-latency` branch builds it.
   *Decided, not built.*
5. **GitHub billing:** the owner fixes it. Until then CI evidence is local runs (`python scripts/local_ci.py`).
   *Decided; the owner's action.*
6. **Cloudflare "Workers Builds":** the owner disconnects the repository from that Cloudflare project.
   *Decided; the owner's action.*
7. **Branches `claude/hf-adoption-2` and `claude/dep-security`:** rebase and open one PR each after #421 to #423 merge.
   *Decided, not done.*
8. **Branch cleanup:** the owner deletes 38 listed branches (8 merged, 30 duplicates). Session deletes are refused, so
   no agent deletes them. *Decided; the owner's action.*
9. **Presence (ADR 0061): option (a), the rigged 3D character REPLACES the artwork.** Superadmin only; no fabricated
   thinking, speaking or acting; clearly licensed models before shipping (Mixamo-derived models for private review only,
   ADR 0060). *Decided, not built.* This confirms what ADR 0066 (accepted 2026-11-27) already recorded: ADR 0061's status
   on this branch is `superseded by 0066`, not "proposed", and the CLAUDE.md routing row already reads "Decided — ADR
   0066". So 0061 was **not** re-marked "accepted" (that would contradict the superseding record) and no outcome file
   was added; `python scripts/adr.py --check` was run on this commit.
10. **C1 reformat lands file by file**, as each file's lint and coverage debt is paid. No single big-bang commit.
    *Decided, standing rule.*
11. **npm vulnerabilities in `dashboard/` and `mobile-app/`: upgrade them.** *Decided, not built.*
12. **Market data:** wait for OANDA's written permission (directive 91); the owner sends the drafted request. No feed is
    purchased now. Intraday charts keep saying unavailable, with the reason. *Decided; waiting on OANDA.*
13. **Community staff powers** (directives 106 to 108): (a) explicit grant only — admin and superadmin are not
    moderators or support staff by role; every right is an explicit, audited grant; a superadmin grants but holds no
    power until granted; (b) only a superadmin can mute or ban an admin or superadmin account, audited; self-sanction
    stays refused; (c) a global ban removes public rooms and DMs but keeps the user's own support room.
    *Decided and built 2026-12-07* on `claude/community-foundation` (see "Community foundation" above, including the
    self-grant rule).
14. **Community self-grant with a fresh 2FA step-up** (directive 109): a superadmin may grant itself the moderator or
    support right only with a TOTP code verified at that moment; the grant and its audit entry carry `self_approved`
    and are listable. *Decided and built 2026-12-07* on `claude/community-foundation`. This resolves the one-superadmin
    bootstrap gap: a single superadmin can now moderate, and so sanction staff.

Later the same day the owner also decided four trading items (nuclear snapshot gate kept at trader login; mobile v2
order route accepted, paper only; the old `mobile/api.py` order route retired; paper margin and commission from OANDA's
published XAU/USD rates). They land on the Arena branch and are recorded there as §A33, not here.

## §B — Work, ranked

Numbers measured 2026-09-08. Re-run `scripts/backlog_report.py` for current ones.

### Active programme — capability adapters

Round 27 is tracked in `docs/HARDENING_BACKLOG.md` (CA-01 through CA-18).
CA-01 through CA-04 are complete. CA-05 through CA-08, CA-14, CA-15, and
CA-18 have focused implementations: the result envelope, redacted durable
audit, passive status, no-shell Gate N, execution classes, untrusted-data
boundary, and a network-free reference vertical slice. The hardening backlog
records their focused test evidence and marks full runtime CI pending; do not
treat these as a validated deployment. CA-09 through CA-13, CA-16, and CA-17
remain open, with upstream/license review and isolated-worker constraints.
The full repository matrix remains tracked on draft PR #355.
### B0. Where each number comes from

| Source | What it measures | Reading on 2026-10-30 |
|---|---|---|
| `ai/hub/capabilities.py` | Specification capabilities and their evidence | 233 rows · 233 live · 0 staged · 233/233 evidence resolves |
| `scripts/capability_callers.py` | Live rows with no production caller | 159 screened · **4 flagged · 4 inspected · 0 needing inspection** (2026-11-04; all four are symbol-matching false positives, recorded with a proof that expires) |
| `docs/REGISTRY.toml` | Documents, tiers, owners, contested subjects | 793 registered · **0 unowned** (T0–T2 rule; T3/T4 exempt) · 0 contested subjects |
| `docs/FRESHNESS_BASELINE.toml` | Stale references in living documents | **36 outstanding** |
| `GROUP4_CONSTITUTION.md` | Architectural invariants | 21 recorded · **11 not yet AVAILABLE** |
| `invariants/registry.py` | Do the constitution's cited predicates exist? | 12 named · **12 resolve** ✓ |
| `scripts/group4_preservation.py` | Has any title from either Group 4 source been dropped? | 304 titles · **0 missing** ✓ |
| `scripts/gate_evidence.py` | Which gates have been proven able to fail? | 48 gates · **48 proven · 0 unproven** ✓ | <!-- doc-metrics: historical, measured 2026-10-30 -->
| `scripts/gate_evidence.py` | Which gates have been proven able to fail? | 49 gates · **49 proven · 0 unproven** ✓ |

### B1. Critical — do these first

| # | Item | Where | Why it ranks here |
|---:|---|---|---|
| ~~1~~ | ~~**Tested backup and restore**~~ | Group 2 Ch 9 | **DONE — Phase R1.** Round trip proven against SQLite and live PostgreSQL. Point-in-time recovery and a decided RPO remain and inherit the rank — see §A1 |
| ~~1~~ | ~~**Rule 1 injection evidence**~~ | Group 2 Ch 0, 19, 20 | **DONE — Phases R2–R12.** Ratchet 13→10→8→7→6→5→4→3→2→1→0. All 23 gates now carry an injection test that was watched to fail. Proving them keeps finding defects — gate M passed with no dataset, gate E's dead-file detector had never actually detected a dead file — though not every gate is broken: gate C (docker-compose safety defaults) was already alive. Run `python scripts/gate_evidence.py` for the current list |

### B2. High

| # | Item | Where |
|---:|---|---|
| 2 | Acceleration answer-invariance — AI gateway now carries cache age, honors caller freshness and reports fallback reason; market-data caches, other routers and end-to-end answer invariance remain | Group 2 Ch 28, 32, 33 |
| 3 | Data egress and sovereignty boundary — gateway policy read now refuses hosted dispatch on DB outage/corrupt policy and rejects unapproved local endpoints; deployment network policy and the wider non-gateway data paths remain open | Group 2 Ch 13 — blocks Group 1 §23/§24 |
| 4 | Correlation key joining metrics, traces, logs and changes | Group 2 Ch 14 — blocks Group 1 §16 |
| ~~5~~ | ~~Change records carrying their expected effect~~ | **DONE 2026-09-09 — see §E24.** `deployment/change_records.py`, enforced at `commit-msg`. Group 1 §16, §21 and §32 are unblocked |
| 6 | Authority Tiers 0 and 3 (four of six exist) | Group 2 Ch 10 · INV-09 · Group 4 Ch 6 |
| 7 | Stated degradation order, trading path excluded from it | Group 2 Ch 34 |
| 8 | Progressive delivery and automated rollback | Group 2 Ch 5 |
| 9 | Package ownership register with enforced edges — Python AST edge gate exists; individual maintainer ownership and non-Python packages still open | Group 2 Ch 1 · INV-01 |
| 10 | Injection evidence as a traceability link | Group 3 Ch 13 |
| ~~11~~ | ~~ADR system, back-filling the eight known decisions~~ | **DONE 2026-09-09 — see §E22.** `docs/decisions/`, nine records, gated in pre-commit |
| 12 | Failure memory with the five questions | Group 3 Ch 8 — seven lessons currently live only in a transcript |
| ~~13~~ | ~~**Decision Governance** — Architecture Decision Registry and Decision Ledger carrying *expected outcome, actual outcome, lessons*~~ | **DONE 2026-09-09 — §E22 (registry) and §E23 (ledger).** `ai/ledger/`, wired to the money path's refusals. Group 2 Ch 6's change records remain separate and open |
| ~~14~~ | ~~**The second, unverified backup path**~~ | Group 2 Ch 9 |
| ~~15~~ | ~~**`risk/manager.py`'s 1.0 default for unmeasured data quality**~~ | Group 2 Ch 34 · INV-14 — **DONE 2026-09-09, see §E12** |
| ~~16~~ | ~~`trader_full.py` builds a RiskManager with no orchestrator, so it now refuses every size~~ **DONE 2026-09-09.** Wired in `RiskManager.setup()` — the real construction site, not the line §E12 named |
| ~~19~~ | ~~**441 malformed OHLC bars in `data/XAUUSD_40Y.csv`**~~ | **Owner chose clamp + restrict, DONE 2026-09-09 — see §E18.** Re-sourcing 2000–2019 from a vendor remains open and needs network access |
| 18 | `accuracy_7d` on `/ml/status` is training-time OOS accuracy, not a 7-day rolling figure. The superadmin label was corrected to "Training OOS Accuracy" on 2026-10-07. An additive `accuracy_measured` flag now distinguishes missing data from measured zero in the status banner and per-model table, including directory-scan fallback rows. Malformed, non-finite, and out-of-range accuracy values and majority baselines are unmeasured rather than presented as percentages or skill verdicts. | Renaming the published API field is still a contract change — see §E13 |
| ~~20~~ | ~~**The per-module coverage gate had never taken a measurement**~~ | **DONE 2026-09-09 — see §E20.** `--cov=<dotted.module>` double-loaded numpy for every module in the repository; the 361-entry record is an artefact of that, not a census of untested modules |
| ~~21~~ | ~~**No pre-commit hook is installed, so no ratcheted check runs automatically**~~ | **DONE 2026-09-09 — see §E20.** `scripts/bootstrap_dev.py::install_git_hooks()` runs `pre-commit install --install-hooks` and warns rather than failing when it cannot. Whether CI should also run the hooks remains an owner decision |
| 22 | Async kill-switch REST activation and Redis/K8s/file/env listeners await broker cancellation and report confirmation. Redis bus callback wiring was corrected; direct synchronous `on_bus_event` and sync broker adapter remain open. See audit TODO 7c. | `kill_switch.py`, `app.py` — ASGI, full pytest and pre-commit proof pending |
| ~~17~~ | ~~`RiskAssessment.data_quality` still reports a 1.0 fallback via `_get_data_quality()`~~ **DONE 2026-09-09 — and it was a second live gate, not just a report. See §E16** | Reporting only — the *gate* is fixed (§E12). Narrowing the reported record means widening the type to `float \| None` and updating its consumers |

**Item 14 was found while building Phase R1, deliberately left alone, and is now
DONE (2026-09-08).** `trigger_backup` no longer reimplements `pg_dump`/`shutil`
itself — it calls `database/backup.py::run_backup()` and then
`database/restore.py::verify_backup()` before reporting success, the same
verified path Phase R1 proved for the scheduled backup job. Folding it into the
restore change would have widened that change past what could be reviewed as
one thing, so it stayed its own commit with its own tests, as recorded here.

**Fixing it found a defect this entry did not name.** The `except Exception`
around the old dump logic set `status = "completed"` unconditionally — so a
missing `pg_dump` binary, a permission error, or a timeout all reported success,
with `size_mb: 0.0` and a `location` nothing had written. Same shape as gate M
and gate K in §E3/§E4: success reported for work that did not happen. Fixed by
making failure (including a backup that writes but does not verify) report
`status: "failed"`, `ok: false`, and a `safe_error()`-scrubbed reason rather than
the raw exception string — a first pass returned `str(exc)` directly and
`tests/unit/test_exception_info_exposure.py`'s ratchet caught it. Proven by
`tests/unit/test_superadmin.py::TestBackupTriggerEndpoint` (3 tests: failed run,
verified success, and a backup that writes but fails verification — each
red-green checked by reverting the fix and confirming the test fails first).

**Item 13 is not a fourth thing.** It is items 11 (ADR system) and 5 (change
records with expected effect) seen from a third source, and the complete Group 4
document names the field the other two omit: *actual* outcome compared against
expected. Build them as one artefact or you get half a ledger three times.

### B3. Medium

Group 2: incident declaration and postmortem (Ch 15) · capacity forecasting and
load-shed (Ch 7, 34 — Redis reports `maxmemory` unlimited on a bounded host) ·
latency budgets per stage (Ch 17) · nightly `slow`/`e2e` (Ch 5, 19 — decision A3)
· routing decisions recording their reason (Ch 30) · SBOM and dependency
provenance (Ch 12) · administrator console starting with refusals (Ch 26) · debt
measurement and budget (Ch 22) · execution-target abstraction and capability
probe (Ch 29).

Group 3: root/docs duplicate contracts (Ch 1, 3) · outcome memory linkage (Ch 8)
· backlog item records and duplicate detection (Ch 11) · idea relationship graph
(Ch 12) · decision ledger unification (Ch 7).

### B4. Low

API versioning and deprecation policy (Group 2 Ch 21) · retention and
classification policy (Ch 25) · ~~`data/` ÷ `data_layer/` boundary (Ch 1, 25 —
decision A2)~~ **decided 2026-09-09, ADR 0013** · semantic search with provenance
(Group 3 Ch 16) · tiering the six dated audits and archiving completed plans
(Group 3 Ch 1, 4).

§A2 above was struck through when the decision was made and this line was not,
so the same item read as decided in one section and outstanding two hundred
lines later. Group 2's ranked gap list carried it as open item 22 for the same
reason; both are now struck with ADR 0013 as the evidence.

---

## §C — Standing debt, not a project

These do not finish; they shrink. Each is held by a ratchet: the current number
is the baseline, new violations block, and the baseline may only fall.

| Debt | Baseline | Mechanism |
|---|---:|---|
| Documents with no owner | 197 | `scripts/docs_registry.py --check` |
| Stale references in living documents | 41 | `scripts/docs_freshness.py` |
| Live capabilities with no production caller | 37 flagged of 154 | `scripts/capability_callers.py` |
| Contested document subjects | 3 | named in `docs/REGISTRY.toml` |
| Modules with recorded coverage debt | 198 | `docs/COVERAGE_UNMEASURABLE.txt` · `scripts/pre_commit_coverage.py` |

**The 223 is not 223 untested modules.** Every entry was recorded because
measurement returned `None`, and until §E20 measurement returned `None` for
*everything* — so the list began as a census of one broken invocation. It is
kept rather than deleted because it is now the ratchet that lets the repaired
gate
bite without blocking every commit that touches any of those files: a recorded
module reports its real number without blocking, and blocks the moment it clears
the floor and stops needing the entry. The honest count of under-covered modules
will be whatever `--adopt` measures; nobody has spent the two hours yet.

It read **361** here for a long time, against a record that has been shrinking
since: 250 entries a dozen commits ago, 233 today. The coverage-floor programme
took 259 to 233. Nothing checked the figure, so it stayed at 361 while the thing
it described moved — which is the failure mode the whole §E22 ratchet exists to
stop, occurring in the document that describes the ratchet. `doc_metrics.py` now
verifies it: see `coverage_debt` in `_CLAIMS`.

**The caller sweep is a screen, not a verdict.** Symbol matching misses aliases
and dynamic lookup, so each of the 37 is one row to *inspect*, not one defect to
fix. The three `arch.layer_*` rows at `prod=0` were named here as the ones to
look at first. **They have now been inspected, and they are false positives** —
their locator is `layer_state`, the §4 roll-up helper, which *is* called, at
`ai/hub/capabilities.py:2667`, inside the module that defines it. The screen
reports `prod=0 any=1` because it looks for callers outside the defining file.
Nothing is dead there; the rows stay flagged and the count stays 37 because the
screen is behaving as documented.

**Inspecting them did find a real gap next door, and it is now closed.** The
`arch.layer_b.intelligence` row cites `ai.agent.loop` as its evidence, and that
module — the Think → Execute → Monitor → Improve loop — had no caller anywhere
outside `ai/agent/` and its own tests. The registry could not see it:
`verify()` asks whether the evidence *resolves*, not whether anything *runs*.
`ai/agent/sweep.py` and `init_ai_agent_sweep` are now that caller — a scheduled,
read-only health sweep, which is the caller the loop's own docstring was
written for. See §E9.

## §D — Staged, not live

Three capability rows are staged: `arch.layer_a.presence` (§4),
`vision.gesture` and `vision.pointing` (§18). Staged means the specification is
written and the evidence locator resolves, but the row is not claimed live.

## §E — Constitutional invariants not yet AVAILABLE

Eleven of twenty-one. INV-03 (*every subsystem has an owner or governance
authority*) is the only **NEW** one. The 75 formerly unowned T2 documents now
have the repository account recorded as owner; domain-specific maintainer mapping
remains open, so registry ownership does not yet prove subsystem ownership. The other ten are PARTIAL: they exist and
under-reach, with the shortfall named per row in `GROUP4_CONSTITUTION.md`.

---

## How this document stays honest

It is registered in `docs/REGISTRY.toml` at T2 and checked by
`scripts/docs_freshness.py` like every other living document: a path it names
that stops existing is a blocking finding, not a silent rot. The counts, though,
are a snapshot by nature — which is why the generated report exists and why this
document points at it rather than trying to be it.


---

## §E2 — What Phase R1 changed (2026-09-08)

| | |
|---|---|
| Built | `database/restore.py` · `docs/runbooks/database-restore.md` · `tests/integration/test_database_restore_postgres.py` |
| Fixed | The WAL backup defect · the misleading `.sql.gz` name · `pg_dump` memory buffering · rotation that would have stopped silently at the extension change |
| Proven | 23 tests. Every refusal by handing the code the exact broken artefact; the round trip against a live PostgreSQL 16.13 with matching checksums |
| A control that could not fail | **One of my own**, caught by injection: a "leaves no partial file" test that the atomic staging already guaranteed, so deleting the cleanup did not fail it. Replaced with the falsifiable property — an existing database is untouched when a restore fails |
| Operational consequence | **Sweep the backup directory.** Any SQLite artefact from before today may restore to nothing, and `--verify` is what tells you which |

## §E3 — Phase R3: turning the Rule 1 ratchet (2026-09-08)

Five gates were scoped by consequence. **Three proven, two deferred**, and
proving them found two more dead controls.

| Gate | Outcome |
|---|---|
| `check-secrets` | **Proven, and a bypass fixed.** The placeholder allowlist matched the whole line, so a real credential containing `xxx`, `none`, `null` or `tbd` was skipped. Verified against the real tree: 27 blocked lines before and after, so no new false positives |
| `gate_i_migration_chain` | **Proven.** All six failure classes caught. My first probe reported two live rules as dead — both injections were no-ops against the root migration. The test now asserts each injection changed the file before running the gate |
| `gate_m_ml_edge` | **Proven, and a fail-open fixed.** It exited 0 when the A/B dataset was missing, so a rename turned the ML edge guard off with CI green. The dataset is committed, so absence is a defect; `AB_ALLOW_SKIP=1` is the explicit local opt-out |
| `gate_d_model_accuracy` | **Deferred.** It validates 38 MB of model artefacts resolved from `__file__`, with no env indirection, so a per-test mirror would make the suite slow. Needs a manifest-level injection instead — a different design, not more of the same |
| `coverage-gate` | **Deferred.** Not started; scope was spent on the two defects found above |

Two probes of my own were wrong before they were right — a no-op `sed` against
the migration root, and a test credential containing the substring `EXAMPLE`
which the scanner allowlists. Both would have reported a live control as dead.
**Verifying that the injection applied is now part of the method**, not an
afterthought.

## §E4 — Phase R4, and what comes next (2026-09-08)

Ratchet 10 → 8. Two gates proven, one dead behaviour fixed, one blind spot
recorded rather than silently widened.

| Gate | Outcome |
|---|---|
| `gate_b_env_consistency` | **Proven.** An undocumented `${VAR}` reference fails; a literal value does not, which is its documented scope; deleting either input fails closed |
| `gate_k_requirements_consistency` | **Proven, and a fail-open fixed.** `[gate-k] SKIP` on a missing requirements file exited **0** — CI and production could install different code with nothing disagreeing. Same shape as gate M, one phase later |
| `coverage-gate` | **Not reached.** Scope went to the two defects above |
| `gate_j_circular_imports` | **Not reached** |

### Recorded, not fixed — the build toolchain is unguarded

`gate_k`'s `_SKIP_NAMES` excludes `pip`, `wheel` and `setuptools`, and every rule
iterates the parsed sets, so **the CVE-pinned build toolchain is checked by
nothing in that gate**. requirements.txt pins those three against four named
CVEs; the lock could drift below them and gate K would still pass.

Widening the exclusion is a scope decision with a real cost — build-toolchain
versions in a lock are often environment-specific, and false positives train
people to bypass gates. `test_gate_k_requirements_injections.py` pins the
exclusion at exactly those three so it cannot quietly grow, and this is the
record so it cannot be forgotten while the gate looks green.

**Decide it deliberately.** Either extend gate K to cover them, or state in
requirements.txt why they are out of scope.

---

## What is next

In order, and each is a command away from being verified rather than assumed:

1. ~~**Finish the ratchet.**~~ **DONE in R12** — all 23 gates carry injection
   evidence. What replaces it: the findings those phases produced are still
   open. The 12 dead-file candidates from §E6 and the 7 `data_layer` import
   violations recorded in §E9 are both real work, and the second is waiting
   on decision **A2**.
2. **Decision Governance** (§B2 item 13) — the single highest-leverage new build.
   Three documents name the same missing artefact from three angles; build them
   as one or you get half a ledger three times.
3. **The owner's decisions in §A**, chiefly **A1**: RPO is 24 hours because of a
   cron entry, not because anyone weighed it. That and RTO decide whether
   point-in-time recovery gets built.
4. **The 361 unmeasurable modules** (§E5). Not a phase — a standing ratchet.
   Worth attacking opportunistically: whenever you touch a module on that list,
   make its test import it and drop the line.

## §E5 — Phase R5 (2026-09-08)

Ratchet 8 → 7. One gate proven, and it was the most inverted defect found yet.

### The coverage gate passed the worst coverage

| Module state | Gate result before R5 |
|---|---|
| 25% covered | **FAIL**, exit 1 — correct |
| 0% covered (test never imports it) | **pass**, exit 0 |
| Test file will not import at all | **pass**, exit 0 |

When the module under test is never imported, coverage collects no data and
prints no `TOTAL` line, so the parser returned `None` — and `None` took the "warn
but do not block" branch. **The worse the coverage, the quieter the path through
the gate.** Rule 2 says an unmeasured value is absent, never zero; here it was
being treated as success.

An unmeasurable module now fails. `SKIP_COVERAGE_GATE=1` was already the
documented emergency bypass, so no second escape hatch was added.

### The fix immediately found a real hole

`database/backup.py` — the module that takes every database snapshot — resolved
to `tests/unit/test_database.py` via the `test_{parent}.py` fallback, and that
file never imports it. So it had **no effective coverage check at all**, and the
gate reported nothing wrong.

| Module | Before | After |
|---|---:|---:|
| `database/backup.py` | unmeasurable (silently) | **95%** |
| `database/restore.py` | 78% (below the 80% threshold) | **95%** |

Both are Phase R1 code. The PostgreSQL dump path is tested at the subprocess
boundary — argument list, streamed output, failure handling, and that the
password travels in the environment rather than argv where `ps` would show it —
while the real `pg_dump` stays covered by the integration suite against a live
server.

### And it surfaced debt worth naming: 361 modules

Repository-wide, **361 modules resolve to a test file that never imports them**.
Every one had been passing the coverage gate while contributing nothing to
coverage. That is not a number to fix in a phase, so it is recorded as a ratchet
in `docs/COVERAGE_UNMEASURABLE.txt`: the list may only shrink, and a **new**
unmeasurable module blocks the commit.

The seed is static — every module whose resolved test file never mentions it —
because measuring all 539 candidates takes about two hours. That is safe in the
direction it errs: an entry only matters when measurement returns `None`, and a
measurable module is judged on its number either way. Verified by execution — a
baselined module at 25% still fails. A list that were too *narrow* would block
legitimate work, so the seed is deliberately wide.
`python scripts/pre_commit_coverage.py --adopt` replaces it with the exact
measured set.

**This is now the largest single piece of recorded debt in the repository**, and
it is the honest reading of what the coverage gate was hiding. Paying it down is
one module at a time: make the test file import the module it is named for.

> **Correction, 2026-09-09 (§E20).** Two claims in this section are false, and
> both are the kind this document exists to prevent.
>
> "361 modules resolve to a test file that never imports them" was never
> measured. The gate could not measure *anything* — `--cov=<dotted.module>`
> made coverage re-import numpy's C extension in a process that had already
> imported it, so every module in the repository returned `None`. The 361 is a
> census of one broken invocation, not of 361 untested modules.
>
> "Verified by execution — a baselined module at 25% still fails" describes a
> comparison the gate had no means to make. It reads as evidence and is not.
> Written in the same phase that made unmeasurable modules fail, which is
> exactly when a claim of verification is least likely to be re-checked.
>
> `database/backup.py` at 95% and `database/restore.py` at 95% stand — those
> were measured with the full suite, not through this gate.
>
> §E20 repairs the invocation and re-reads the list as recorded coverage debt.

## §E6 — Phase R6 (2026-09-08)

Ratchet 7 → 6. One gate proven, and three real defects found inside it —
the dead-file detector had, as far as this phase could tell, never actually
detected a dead file in any of its five guarded packages.

### The guard that checked nothing

`GUARDED_PACKAGES` names `kill_switch`, but `kill_switch` is a single
top-level file (`kill_switch.py`), not a package directory.
`_collect_py_files` checked `root / "kill_switch"` only, which is never a
directory, and returned `[]` without ever looking at the file. A completely
unimported `kill_switch.py` passed Gate E clean, in the real repository,
before this fix.

### The prefix that made every sibling look live

`import execution.live` added both `"execution.live"` **and** the bare
prefix `"execution"` to the imported-names set, so
`"execution.orphan".startswith("execution" + ".")` was `True` purely
because a *different* file in the same package had been imported — never
because `orphan.py` itself had been. Confirmed directly against the real
repository (not the mirror): `"execution"`, `"risk"`, `"core"`, and
`"brokers"` were all in that set before this fix. In a codebase where each
guarded package is imported from *somewhere*, which is always, this meant
the gate could not have reported a real dead file in any of them, ever.
Fixed by splitting the collected names into `exact` (a specific dotted name
an import statement actually named) and `bare_packages` (a name imported
with **no** further qualification at all, e.g. a literal `import
execution`) — only the second grants "every submodule is reachable via
attribute access."

### Fixing that one immediately exposed a third

With the prefix bug gone, ~100 genuinely-live files across `core/` and
`brokers/` started reporting as dead. The cause: `EXCLUDED_PATTERNS` served
two different questions with one list. Keeping `app.py`, `celery_app.py`,
and `__init__.py` out of the *guarded-candidate* scan is correct — they are
run directly or are package boilerplate, not "a module someone imports."
But the same list also kept them out of the *import-source* scan, and real
production wiring lives in exactly those files:
`app.py: from core.health import register_health_routes`,
`brokers/__init__.py: from brokers.smart_router import SmartOrderRouter`.
Excluding them from the source scan made everything they alone import look
unreferenced. Split into `EXCLUDED_PATTERNS` (guarded-candidate scope,
unchanged) and a new `IMPORT_SCAN_EXCLUDED_PATTERNS` (source scope — drops
`__init__` and the entry-point filenames, keeps the non-Python and
test-only exclusions).

### What real execution against the repository still finds

After all three fixes, a real run reports **12** files across `brokers/`,
`core/`, `execution/`, and `risk/` with no detectable production caller —
down from 124 with only the prefix fix, and 32 with the prefix and
entry-point fixes together. At least one (`risk/risk_manager.py`) is a
documented backwards-compatibility shim exercised only by its own tests,
which may be a correct finding rather than a defect. The 12 are not
individually triaged here — proving the gate can fail is this phase's job;
which of its findings are real dead code and which need one more scan
refinement is real follow-up work, tracked separately, the same way R3–R5
left their own findings for the next phase rather than resolving everything
in one commit.

## §E7 — Phase R7 (2026-09-08)

Ratchet 6 → 5. One gate proven, and this one was already alive.

`gate_c_docker_compose.py` checks four structural safety defaults in
`docker-compose.yml`: `PAPER_TRADING` defaults to `true`, `IS_FORCE_TLS` and
`REDIS_FORCE_TLS` default to `false`, and `alertmanager` uses `build:` (so
its envsubst entrypoint runs) rather than `image:`. Injected against a real
mutated copy of the repository's actual compose file, not a synthetic one —
so an injection also proves the gate's string anchors still match the real
file's current layout, not a layout it used to have. All four defaults
correctly fail when flipped; a missing file is reported rather than
crashing; and a sanity probe — temporarily disabling the `PAPER_TRADING`
check itself and re-running the suite — confirmed the tests would have
caught that regression, before trusting the clean pass on the real gate.

The gate ships two code paths: `_check_yaml` (PyYAML present) and
`_check_regex`, a fallback for when it is not. A fallback nobody exercises
is exactly the shape this repository keeps finding dead, so both were
proven directly against the same four injected cases rather than trusting
that whichever one CI happens to run is the one under test.

No defect found this time. Not every gate is broken; this is the check
that says so with evidence rather than assumption.

## §E8 — Phase R8 (2026-09-08)

Ratchet 5 → 4. One gate proven, and like gate C it was already alive.

`gate_h_wordmap_schema.py` validates `WORDMAP.json.example`, the reference
file operators copy to `WORDMAP.json`. The consequence it guards is quiet:
if the example loses its structure, `NuclearWordmapScorer` silently falls
back to built-in keywords, so a misconfiguration looks like normal
operation. All eight documented rules were injected into a real mutated
copy of the file — invalid JSON, a missing `nuclear_risk` key, that key as
a list rather than an object, an uppercase category name, a non-object
category, an empty category, an empty keyword string, an over-length
keyword, a non-numeric weight, weights above 10 and below 0, too few
categories, and too few total keywords. All refused.

Two of those cases are worth separating, because they are the ones a
truncation defect would actually produce: the category floor and the
keyword floor fire independently, so a file that keeps all eight categories
but strips each to one keyword is still caught.

As with gate C, the clean first run was not taken at face value: disabling
the weight-range check in a scratch copy turned both range tests red, then
the real file was restored and the suite reran clean.

No defect found. Two gates in a row alive is worth stating plainly — the
ratchet's value is the evidence either way, not a defect count.

## §E9 — Phase R9 (2026-09-08)

Ratchet 4 → 3. One gate proven, two real gaps found in it, and seven
pre-existing violations that had been invisible because of them.

### The rule named three modules; the code required three segments

`gate_g_import_discipline.py` enforces that canonical packages reach
`data_layer` only through its public surface — `data_layer.orchestrator`,
`data_layer.tick_store`, `data_layer.feeds.*`. The check required
`len(parts) >= 3` before examining anything, so a two-segment path like
`from data_layer.sentiment import get_sentiment` was never looked at.
"Three names are public" and "paths with three segments are checked" are
not the same rule, and the second was what shipped.

Separately, `_is_data_layer_internal` examined only `ast.ImportFrom`, so
the plain `import data_layer.internal.thing` form was not checked at all.

Both were confirmed by execution at exit 0 against the real gate before
being fixed, alongside two controls that correctly exited 1 — so the probe
distinguished a dead rule from a rule the injection had simply missed.

### What that had been hiding

| File | Import |
|---|---|
| `api/signals.py:1228` | `data_layer.sentiment` |
| `api/trading.py:4574` | `data_layer.microstructure` |
| `ml/inference_engine.py:1097` | `data_layer.validation` |
| `ml/train_advanced.py:131` | `data_layer.validation` |
| `backtesting/data_handler.py:72` | `data_layer.validation` |
| `backtesting/engine_config.py:220` | `data_layer.validation` |
| `backtesting/engine_config.py:593` | `data_layer.validation` |

These are **recorded in `KNOWN_VIOLATIONS`, not fixed**, which is what that
list is for: the gate now warns on them, exits 0, and fails hard on
anything new. Fixing them is not mechanical — three modules are imported
from outside `data_layer` today, so resolving it means deciding what that
package's public surface actually is. That is **decision A2**, and a gate
change is not the place to make it.

The escape hatch is pinned in both directions, because a debt list that
could silence anything else would be an off-switch: a listed violation
warns and exits 0, an unlisted one alongside it still fails, and a listed
entry does not cover the same file on another line. That last property —
the keys carry line numbers — means editing a file above one of these
imports turns a known violation into a new one. Loud rather than silent,
so it is recorded in the gate's own comment rather than redesigned here.

## §E10 — Phase R10 (2026-09-08)

Ratchet 3 → 2. One gate proven, and the defect is the same one this
ratchet has now found three times.

`gate_f_doc_consistency.py` checks that the API shown in fenced `python`
blocks in ARCHITECTURE.md, AGENTS.md and CONTRIBUTING.md is the API the
code actually has. A missing document was skipped and the gate exited 0.
With all three absent it printed:

```text
[gate-f] SKIP  ARCHITECTURE.md (file not found)
[gate-f] SKIP  AGENTS.md (file not found)
[gate-f] SKIP  CONTRIBUTING.md (file not found)
[gate-f] PASS — checked 3 docs, no violations
```

Two failures in one message. Renaming a document turned the gate off with
CI green — the gate M and gate K shape a third time — and *"checked 3
docs"* was `len(DOCS_TO_SCAN)`, the length of a constant tuple, not a
count of anything opened. That is F176's shape as well: a number that
cannot report having measured nothing.

Fixed as gates M and K were, deliberately reusing their convention rather
than inventing a third one: a missing document fails closed,
`DOC_ALLOW_SKIP=1` is the explicit local opt-out alongside `AB_ALLOW_SKIP`
and `REQ_ALLOW_SKIP`, and the reported count now comes from what was
actually read.

Both rules were injected as well — an import of a module that does not
exist, a name missing from a real module, and a PascalCase class the
repository never defines all fail — along with the documented non-findings
that keep the gate usable: external and stdlib prefixes, the SKIP_NAMES
placeholders a doc example is expected to invent, and prose outside a
fenced block.

## §E11 — Phase R11 (2026-09-08)

Ratchet 2 → 1. One gate proven, and the defect is one already found in
this ratchet — in a different gate.

`gate_j_circular_imports.py` builds an intra-repo import graph and looks
for cycles across eleven trading packages. Its own header states the
consequence it exists to prevent: a circular import can "silently corrupt
module-level singletons (**e.g. the kill switch state**)".

It never looked at the kill switch. `_py_files` did `pkg_dir = root /
package; if not pkg_dir.exists(): return []`, and `kill_switch` is a
single top-level file — `kill_switch.py`, not `kill_switch/` — so it
resolved to nothing, while the PASS line went on listing `kill_switch`
among the packages checked. Confirmed by execution: a genuine
`core.uses_ks` ↔ `kill_switch` cycle produced *"Gate J PASSED — no
circular imports detected"*.

**This is §E6's defect in a second gate.** Same root cause, same shape,
found six phases apart, in code written by the same hand as the gate that
had it first. The lesson is not about either gate: any rule that resolves
a "package" as `root / name` shares it, and the repository has at least
one guarded name that is a module rather than a package. Both are now
fixed the same way.

The real graph goes from 401 to 402 modules with the fix and still passes,
so this closed a blind spot without changing the verdict on the tree as it
stands. The rest of the gate is alive: two-module, three-module and
cross-package cycles all fail, a diamond is correctly not a cycle, and the
deliberate exemption for deferred function-level imports is pinned against
the module-level form of the same pair, so it is a scoped exemption rather
than a hole.

## §E12 — Phase R12 — the ratchet reaches zero (2026-09-08)

Ratchet 1 → 0. **All 23 gates now carry injection evidence.**

`gate_d_model_accuracy.py` was deferred twice, and the reason recorded in
§E3 was: it "validates 38 MB of model artefacts resolved from `__file__`,
with no env indirection, so a per-test mirror would make the suite slow" —
it "needs a manifest-level injection instead, a different design".

**That premise was wrong, and this is the finding.** The gate does not
require the artefacts to be *large*; it requires them to be *consistent*.
What it checks is agreement — the `current.pkl` symlink resolves to the
registered file, its SHA-256 matches the registry, the meta agrees with
the registry, the Sharpe gate passed on a credible number of trades. A
28-byte file whose real SHA-256 is written into a synthetic registry
exercises every one of those, integrity hash included, against a real
symlink in a real subprocess.

The mirrors are about a kilobyte. Twenty-two injections run in four
seconds. No env indirection had to be added to the production script, and
nothing in the suite reads or writes the real `ml/saved_models/`.

Fifteen distinct refusals were confirmed, and the wrapper was proven to
propagate rather than report its own success: an inner exit 3 stays 3 and
never prints PASSED — the shape gates M, K and F each had in a different
form. The gate is alive; the blocker was an assumption about what it
needed, not the gate.

### What the twelve phases actually bought

| Gate | Outcome |
|---|---|
| `gate_e_dead_files` | **Three defects.** Had never detected a dead file in any guarded package |
| `gate_g_import_discipline` | **Two defects.** The rule named three modules; the code required three path segments |
| `gate_f_doc_consistency` | **One defect.** A missing document was a skip, and a skip was a pass |
| `gate_j_circular_imports` | **One defect.** Never had the kill switch in its graph |
| `gate_c_docker_compose` | Alive |
| `gate_h_wordmap_schema` | Alive |
| `gate_d_model_accuracy` | Alive — the deferral was the defect |

Seven real defects in four gates, and three gates confirmed sound. Two of
those defects were the *same* defect — a guarded name resolved as
`root / name` when it is a file, not a directory — found in gate E and
again in gate J, six phases apart.

**What this does not mean.** Every gate can now be shown to fail when it
should. Nothing here says the tree is clean: gate E's fix surfaced 12
dead-file candidates and gate G's surfaced 7 recorded import violations,
all still open. The ratchet's job was to make the controls trustworthy;
using them is the next job.

## §E9 — The agentic loop got its caller (2026-09-09)

Not a gate phase. `ai/agent/loop.py` implements spec §2's `agent/` — Think →
Execute → Monitor → Improve — and `ai/hub/capabilities.py` cites `ai.agent.loop`
as the evidence that `arch.layer_b.intelligence` is **live**. Measured, nothing
outside `ai/agent/` and its own tests imported it.

**The registry is not able to catch this, by construction.** `verify()` resolves
an evidence locator: it imports the module and checks the attribute exists. That
is a real check and it is the one F176 was about. But "the evidence resolves"
and "something calls it" are different claims, and only the first is measured.
`scripts/capability_callers.py` exists for the second, which is why it is kept
as a separate screen.

### What was built

`ai/agent/sweep.py` — a deterministic health sweep — and
`init_ai_agent_sweep`, registered in `core/startup_factories.py` beside
`ai_awareness` with the same `required=False`. It is the caller the loop's own
docstring named: *"A deterministic planner is what the tests drive and what a
scheduled health sweep wants."* A model-driven planner is the same interface and
can replace it; doing the deterministic one first means the wiring is proven
before a language model is near the tool bus.

### The filter that looked obvious and was wrong

The first design chose any permitted action whose handler needs no arguments.
Measured against the live registry, **every** READ_ONLY handler defaults all of
its parameters — so that rule admits `markets_execution.shadow_place_order`,
`platform_engineering.run_tests`, `research_intelligence.run_backtest` and
`walk_forward_validate`. On a 15-minute timer that is shadow orders in the audit
trail every interval, and a backtest and the test suite running on the box that
executes trades.

So the sweep names the health checks it wants and **intersects them with
`context.permitted`**, the allowlist the loop computed from the department's own
registry. The intersection is what makes a named set safe: it can only narrow
what the loop already allowed. A renamed check means the sweep calls one thing
fewer — the direction an error here has to fail in. `test_it_never_calls_order_
shaped_or_expensive_tools` pins it across every department.

### Three narrowings, none of them removed

The loop refuses anything outside `permitted_actions(department)` before the bus
is reached; the bus consults the permission registry and `enforce_agent_action`
after that; the sweep narrows once more. This change adds the third and touches
neither of the first two.

### Two test-methodology corrections, recorded

* The caller assertion first searched for the substring `run_loop` and **passed
  before anything was wired** — `hopefx_engine.py` and `nuclear/nuclear_agent.py`
  each define an unrelated `run_loop`/`_run_loop`. It now parses imports with
  `ast`. A text match tests how code is written, not what it imports.
* Registration is not execution, so the suite drives `init_ai_agent_sweep`
  itself and asserts a task is scheduled — and asserts that with no tool bus it
  schedules nothing rather than reporting a clean sweep it never ran.

## §E10 — The model quality gate got its caller (2026-09-09)

`ml/model_quality_gate.py` is well built — `require_pass()` raises rather than
returning a falsy result, `evaluate()` treats a missing score as a **failure**
rather than a zero, every refusal carries a reason code — and it was invoked by
nothing outside its own tests. A fail-closed gate nobody calls is worse than no
gate: it reads to a reviewer as though model quality is checked.

### It was aimed at the wrong place first

The obvious guess is `ml/model_registry.py::promote()`. Wrong, and the module
says so: it exists to be consulted *"before a candidate reaches paper or live
execution"*. That is the **inference** path. Registry promotion already has its
own gate (OOS accuracy, p-value, Sharpe, PnL reconciliation); this one asks
whether a *prediction* can be trusted right now.

### The three signals already existed, judged by hand

`predict()` was already making all three judgements inline, as strings in the
evidence blob, against a bare `0.3`:

    "calibration_state":  "isotonic" if self._calibrator is not None else "raw",
    "drift_state":        "detected" if drift else "clear_or_unavailable",
    "data_quality_state": "valid" if data_quality >= 0.3 else "degraded",

— and `data_quality` was computed under a comment reading *"for downstream
gating"*, then used only to set a Prometheus gauge. Nothing gated on it.

So the wiring replaces three hand-rolled judgements with the component built to
make them. **Every threshold is a value the file already used**
(`_DRIFT_Z_THRESHOLD`, and the `0.3`, now named `_MIN_DATA_QUALITY`). None is
invented — a gate configured with numbers nobody chose fails at a boundary
nobody agreed to.

Blocking is opt-in (`MODEL_QUALITY_BLOCK`, default false), the same shape as
`DRIFT_BLOCK`. Wiring a gate in must not silently change when this system
declines to trade. When it *is* enabled it raises `RuntimeError` specifically,
which `HOPEFXDecisionEngine._phase2_ml` treats as a hard ML filter rather than
falling back to non-ML confidence — a quality refusal must not degrade into
"trade on less information". An unevaluable gate raises too: not a passed gate.

### Two findings this surfaced, neither fixed here

1. **Every prediction today is uncalibrated.**
   `ml/saved_models/isotonic_calibrator.pkl` does not exist, so `_calibrate()`
   silently returns the raw probability. Nothing said so before; the gate now
   scores it 0.0 and records `calibration_state: "raw"`. `_MIN_CALIBRATION`
   defaults to 0.0, so this is tolerated and *visible* rather than enforced —
   raising it to 1.0 would refuse every prediction in the current deployment.
   Training records no Brier or ECE score, so there is no honest calibration
   *error* to read; the score is a presence signal and is documented as one.

2. ~~**`risk/manager.py::_get_data_quality` defaults to 1.0 when it cannot
   measure.**~~ **Fixed 2026-09-09 — see §E12.** `size_order()` now gates on
   `_measured_data_quality()`, which returns `None` when nothing measured the
   feed, and refuses. Evidence:
   `tests/unit/test_risk_data_quality_is_measured.py` (21 tests; 13 fail
   against the pre-fix tree). See the correction in §E12 — an earlier version
   of that section wrongly reported S5-02/S5-03 as still open.

## §E11 — advanced_ai.py: superseded, kept, pinned (2026-09-09)

Third module in a row with no production caller, and the first where "give it
a caller" was the **wrong** answer. The symptom is identical to §E9 and §E10;
the cause is not.

`ai/agent/loop.py` and `ml/model_quality_gate.py` were *built and never
called*. `ml/advanced_ai.py` (698 lines) is *superseded* — each of its three
subsystems has a more developed replacement that is already wired:

| in advanced_ai.py          | superseded by                         | wired into                            |
|----------------------------|---------------------------------------|---------------------------------------|
| `PPORLAgent`, `TradingEnv` | `ml/rl_agent.py`                      | `api/ml.py`, `ml/training_manager.py` |
| `OnlineRetrainer`          | `ml/online_learner.py`                | `api/online_learner.py`               |
| `VectorRAGNewsSentiment`   | `ai/departments/news_intelligence.py` | `ai/awareness/watchers.py`            |

`ml/rl_agent.py` additionally has `RLMetrics`, `RLAgentTrainer`,
`walk_forward_eval` and `get_rl_agent()`. Wiring `PPORLAgent` in beside it puts
a second, less developed PPO agent and a second online retrainer into a live
money-moving system, with no way to tell afterwards which one acted. So: not
wired, and — per the owner's standing instruction — **not deleted either**.

### What "marked" means here, so it does not rot

`tests/unit/test_advanced_ai_is_superseded.py` pins two things:

1. **Nothing in production imports it.** Verified by injecting a real
   `from ml.advanced_ai import PPORLAgent` into `ml/model_paths.py` and
   watching the test refuse, naming the offending file, then reverting. A pin
   nobody has seen refuse is not a pin.
2. **The supersession claim is checked, not asserted.** Each named replacement
   must exist AND itself be imported by production code. A pointer to a module
   that was later renamed is exactly how a note like this quietly becomes
   false — F176 applied to prose.

Writing that test found a bug in the test: the first import matcher recorded
only `node.module`, so `from ai.departments import news_intelligence` — the
normal way this repository reaches a department — read as importing
`ai.departments` and nothing else, and it reported `news_intelligence.py` as
having no caller. Same shape as the gate E prefix defect.

### One capability is genuinely unique and is not being discarded

`VectorRAGNewsSentiment` is embedding-based (FAISS + sentence-transformers).
The live path is the keyword wordmap scorer via
`api/news_feed.py::_get_nuclear_scorer`; semantic sentiment exists nowhere else
in the repository. Adopting it means putting model weights and resident memory
on the box that executes orders, so it is tracked as its own proposal to be
decided on its merits — not settled as a side effect of "this file needs a
caller".

## §E12 — The risk gate that could not fire (2026-09-09)

Fourth in the same family as §E9–§E11, and the first one in the **money path**.
`ai/agent/loop.py` and `ml/model_quality_gate.py` were controls that existed and
were never called. This is a control that existed, *was* called on every trade,
and could not reach its own failure branch.

### The defect

`RiskManager.size_order()` refuses to size when data quality is below
`RISK_MIN_DATA_QUALITY` (0.40). The value came from:

```python
def _get_data_quality(self, signal) -> float:
    if self._orch is not None:
        try:
            tick = self._orch.get_latest_tick()
            if tick is not None:
                return tick.confidence
        except Exception:
            ...
    return getattr(signal, "data_quality", 1.0)
```

`core.domain_models.Signal` has **no** `data_quality` field — verified by
introspecting `Signal.model_fields`, not by reading. So that `getattr` default
was not a rarely-taken fallback. It was the answer in every case except "the
orchestrator returned a fresh tick":

* no orchestrator wired onto the RiskManager
* `get_latest_tick()` raised
* `get_latest_tick()` returned `None` — Redis down, gold feed down, or the
  cached tick older than `DQE_STALE_THRESHOLD_S` (30 s) and discarded

Each of those scored **1.0 — perfect** and passed `< 0.40`. The gate could only
fire when the feed was *working* and honestly reporting low confidence. In the
condition it was written for — the feed being down or stale — it was
structurally unable to refuse.

Running the pre-fix tree against a dead feed shows it reaching sizing and being
stopped several gates later by an unrelated check (`tick_mid_unavailable`),
which is why the hole never surfaced as a bad trade in testing: a different
gate happened to catch it, for a different reason, in one arrangement of inputs.

### The same fabrication, one level up

`_MinimalSignal` — the adapter `calculate_position_size()` wraps its arguments
in — hardcoded `self.data_quality = 1.0` with no constructor parameter, so no
caller could set it. `HOPEFXDecisionEngine._phase3_risk` (the central 5-phase
pipeline) and `core/signal_engine.py`'s auto-trade path both size through it.
Every one of those trades asserted flawless market data that nothing had looked
at.

### What changed

`_measured_data_quality()` now distinguishes three cases the old code collapsed
into 1.0:

| case | result |
|---|---|
| orchestrator produced a tick | that confidence — the measurement |
| caller *supplied* a `data_quality` | honoured — an assertion somebody made |
| neither | `None` → `size_order()` refuses with `data_quality:unmeasured` |

The distinction that matters is between a value a caller **supplied** and a
`getattr` **default**: the first is a claim someone is accountable for, the
second is silence read as perfection. Rule 2, in the position-sizing path.

Alongside it:

* `_MinimalSignal.data_quality` defaults to `None` instead of `1.0`, and
  `calculate_position_size()` takes a `data_quality=` argument so callers that
  genuinely measure it (backtests, replays) can still say so.
* `_zero_sizing()` now carries its reason onto the result via
  `_halt_reason_override`, so `result.reason` names the gate that refused
  instead of the generic `"position_size_zero"`. It was logged and dropped
  before, so a caller — or an operator reading a lineage record rather than a
  log — could see *that* sizing refused but not *why*.

Deliberately **not** changed: `_get_data_quality()` keeps its `float` signature
and its 1.0 fallback, because `assess_risk()` feeds it into
`RiskAssessment.data_quality`, typed `float`. Narrowing the reported record is a
wider change than closing the sizing hole, and is tracked rather than smuggled
in alongside it.

### Why this is safe to enforce now

Both deployed paths build `RiskManager` **with** an orchestrator —
`hopefx_engine.py` explicitly, and `core/startup_factories.py::init_risk_manager`
for the FastAPI app the container actually runs (`Dockerfile` → `app.py`). So
the new refusal fires exactly when the orchestrator cannot produce a tick, which
is the condition the gate exists for.

`trader_full.py:677` builds a RiskManager with no orchestrator and will now
refuse every size. It is **not** a deployed entry point (`run.py` uses
`HopeFXEngine`), and the refusal is diagnosable rather than silent — it returns
`reason="data_quality:unmeasured"`. Wiring it to the orchestrator, or having it
assert its own quality, is tracked in §B.

### What this does NOT close — CORRECTED 2026-09-09

**The paragraph that stood here was wrong, and wrong in the direction that
matters: it reported an open hole in the money path that had already been
closed.** It read:

> `docs/HARDENING_BACKLOG.md` S5-02 and S5-03 (both open) describe the
> consequence: with Redis down, `orchestrator.get_latest_tick()` falls through
> to the in-memory consensus tick, which carries no age check […] "the feed is
> gone" is now caught; "the feed stopped and nobody noticed" is not.

S5-02 and S5-03 were fixed before this phase began. `GoldTick.is_valid()`
(`data_layer/types.py:143`) bounds age with `DQE_STALE_THRESHOLD_S` — explicitly
"so there is one staleness rule rather than one per read path" — and
`GoldFeedManager.get_latest_tick()` (`data_layer/feeds/gold/manager.py:424`)
checks it on the default consensus branch, warning instead of serving.
`tests/unit/test_tick_staleness_enforced.py` (8 tests) has been green
throughout.

Measured rather than read: a tick graded `GOOD` with confidence 0.99 reports
`is_valid() is False` at 31 s, and the consensus branch declines to serve it.

**The two fixes compose, which is the part the wrong paragraph obscured.** A
stalled feed now fails at the read (`is_valid()` → the manager returns nothing),
so the orchestrator returns `None`, so `_measured_data_quality()` returns `None`,
so `size_order()` refuses with `data_quality:unmeasured`. "The feed stopped and
nobody noticed" ends in a refusal, not a trade.

**How the error happened, because the mechanism matters more than the
correction.** The claim was taken from `docs/HARDENING_BACKLOG.md`, where those
entries still read as open, and was never checked against the code. That is the
exact failure this repository's own rule exists to prevent — *"if a document and
a script disagree, the script is right"* — committed while fixing a defect of
the same family, and it reached a commit message, a published page and a report
to the owner before anyone ran it. `HARDENING_BACKLOG.md` now carries a FIXED
banner on both entries and a warning that its paths predate the move under
`data_layer/`.

What genuinely remains open here is narrower: `_get_data_quality()` still
reports a 1.0 fallback into `RiskAssessment.data_quality` (§B item 17), and
`trader_full.py` still builds a RiskManager with no orchestrator (§B item 16).

### Evidence

`tests/unit/test_risk_data_quality_is_measured.py` — 21 tests. Against the
pre-fix `risk/manager.py`, 12 fail. The 16 existing tests that had to change
were all asserting the fail-open: they built a RiskManager with no orchestrator
and expected a sized position. They now pass `data_quality=1.0` explicitly, so
the assumption is stated in the test rather than supplied by a default.


## §E13 — The drift score that could not report a broken monitor (2026-09-09)

Fifth in the family, and the first one **found by running the application
rather than reading it**. §E9–§E12 came out of code review and registry
screens. This one came out of a booted server answering a real request.

`GET /api/superadmin/ml/status` on a live instance returned:

```json
{"status":"healthy","active_model":"advanced_oos_v1",
 "predictions_today":0,"accuracy_7d":57.34,"drift_score":0.0}
```

A drift score of **0.0 — no drift** from a monitor that had never seen a
prediction, on the same line as `predictions_today: 0`.

### The defect

`api/superadmin/ml_ai.py::_live_drift_score()` returned a hardcoded `0.0` in
four cases: no Redis client, no `ml:drift:status` key, a malformed payload, or
any exception — the last logged at `logger.debug`, which is off in production.
A fifth followed from `.get("drift_score", 0.0)`: a status document that
carried no score at all became a measured zero.

`0.0` is the **best** value on this scale, so "the monitor is down" and
"measured, healthy" were the same reading. `DriftBar` paints below 0.1 green,
so an unreachable monitor rendered as a green **0.000** beside every model.

The function's own docstring said it existed *"so the dashboard never shows a
hardcoded zero while real drift exists"* — while being the hardcoded zero. It
was written to fix a worse version (every row literally `0.0`), and fixed the
rows without fixing the fallback.

### The test asserted it, again

`tests/unit/test_ml_drift_wiring.py` pinned the defect as the requirement, the
third time in this audit that a green suite has described one:

```python
def test_live_drift_score_defaults_zero_when_unavailable(...):
    assert ml_ai._live_drift_score() == 0.0

def test_live_drift_score_never_raises(...):
    assert ml_ai._live_drift_score() == 0.0  # best-effort, swallows errors
```

"Never raises" was right and is kept. The value it fell back to was not.

### What changed

`_live_drift_score() -> float | None` returns `None` when it could not measure,
and logs at WARNING rather than DEBUG. Both endpoints carry a `drift_state`:

| state | meaning |
|---|---|
| `measured` | a real reading, including a genuine 0.0 |
| `unmeasured` | the monitor could not be read |
| `not_serving` | a staged or retired version, which nothing measures |

`/ml/models` rows for non-serving versions previously sent `0.0` under a
comment saying that was correct. Not serving is not zero drift, and the bar
painted it green either way.

The frontend moved with it: `drift_score` is `number | null`, `DriftBar`
renders "— not measured" / "— not serving" in grey with an explanatory title
instead of a bar, and the summary tile reads "not measured". Without that a
`null` would have crashed `.toFixed(3)`.

Two neighbours in the same handler, fixed in the same pass: `get_ml_status`
swallowed an InferenceEngine failure at DEBUG while reporting every figure at
its zero default, and `list_ml_models` did the same for a registry failure and
a directory-scan failure. All three now log at WARNING and say what the reader
is looking at instead.

### Not fixed here, recorded instead

`accuracy_7d` is the active model's **training-time out-of-sample** accuracy,
not a 7-day rolling live figure — nothing computes one. The UI label ("OOS
ACCURACY") is honest; the API field name is not. Documented in the endpoint
docstring and the frontend interface rather than renamed, because renaming a
published field is a contract change. Tracked in §B.

### Evidence

`tests/unit/test_ml_drift_wiring.py` — 12 tests, 10 of which fail against the
pre-fix handler (watched, via git stash). Confirmed end to end on a booted
server: `{"drift_score":null,"drift_state":"unmeasured"}`, and the superadmin
console renders "Drift Score — not measured".

2026-10-08 follow-up: the Redis reader also refuses NaN, infinity, negative
scores and booleans as unmeasured. A measured zero remains zero; invalid JSON
numbers cannot reach the status or model-list response as measured drift.


## §E14 — The model abstained and would not say why (2026-09-09)

Found the same way as §E13 — by running it. The owner asked to see the AI run,
so it was handed a 300-bar hourly XAUUSD window. It answered:

```json
{"direction":"neutral","probability":0.5,"confidence":0.0,
 "model_version":"fallback","fallback":true}
```

and nothing else. Nothing in the logs at INFO or WARNING either.

**The abstention was correct.** 300 hourly bars resample to roughly 12 daily,
below `_MIN_BARS`, and the model is trained on daily data — so it refused
rather than guessing. That is the behaviour anyone would want.

The defect is that the reason existed and went somewhere no caller can read.
Every abstention path did three things:

```python
_PROM.fallback_total.labels(symbol=sym_label, reason="insufficient_daily_bars").inc()
logger.debug(...)  # DEBUG is off in production
return base_result  # carries no reason
```

The cause lived in a Prometheus label. `HOPEFXDecisionEngine`,
`core/signal_engine.py` and the dashboards — every real consumer of
`predict()` — saw a flat neutral with no explanation. Diagnosing this at all
meant reading the value back out of the metrics registry by hand.

Ten paths behaved that way: `insufficient_bars`, `insufficient_daily_bars`,
`feature_build_failed`, `feature_validation_failed`, `stale_model`,
`feature_drift`, `model_fallback`, `reduced_feature_set`, `nan_features`,
`all_zero_features`. A neutral signal is the system declining to trade; an
operator who cannot tell a short data window from a drifting model from a stale
artifact cannot act on it.

### What changed

A single `_abstain(result, reason, detail)` helper inside `predict()` now
records the abstention once, in all three places at once — the returned
`reason`, the Prometheus counter, and a log line at INFO with the specifics.
One call site, so the metric and the payload cannot drift apart. `stale_model`
keeps its own branch shape because it may raise, and gained the reason and a
WARNING; the served-prediction path carries `reason: ""`.

The same run also confirms the §E12 fix from the other direction: the evidence
payload reports `data_quality: null` rather than a fabricated 1.0.

### Evidence

`tests/unit/test_inference_abstention_says_why.py` — 6 tests, 5 of which fail
against the pre-fix engine. Re-running the AI now prints:

```
INFO ml.inference_engine: InferenceEngine: abstaining for XAU_USD —
  insufficient_daily_bars (300 intraday bars resampled to too few daily)
reason  'insufficient_daily_bars'
```


## §E15 — Offline prediction, and 441 bars that never happened (2026-09-09)

The owner asked for the AI to be able to predict without a live feed. It turned
out it already could — and the work of proving that surfaced a data defect.

### The data was already there

`data/XAUUSD_40Y.csv` (6415 daily bars, 2000→2026) has been committed for a
long time. Handed 400 of its bars, the engine returns a genuine prediction:
`advanced_oos_v1`, `fallback: False`, 222 features built, `probability 0.4974`
— neutral because that sits between the thresholds, which is a real "no edge"
answer rather than an abstention.

What was missing was a way to *reach* it that carries provenance. Every
existing reader drops it: `api/trading.py` opens the file inline for charts,
`backtesting/cli_runner.py` has its own `load_ohlcv_csv`, and neither returns an
as-of date. A caller gets a DataFrame indistinguishable from a live one — and
this series ends 168 days before today.

`ml/cached_series.py` returns a `CachedSeries` instead: frame plus `source`,
`as_of`, `age_days`, `is_stale`, and a `describe()` that says "cached" out loud.
`as_of` is the last bar, never the read.

**Not wired as a fallback inside the engine, deliberately.** Cached history
reaching `size_order()` would put fabricated freshness back into the path §E12
just closed: the gate refuses when data quality is unmeasured, and a CSV has no
tick confidence to measure. Offline prediction is an explicit request —
`scripts/predict_offline.py` — and it prints how old the data was.

### What the sanity test found

The test began as `assert (high >= low).all()`. It failed, and the failure was
the data:

| violation | count |
|---|---:|
| high < low outright | 1 |
| high below the open/close body | 236 |
| low above the open/close body | 227 |
| **distinct malformed bars** | **441 of 6415 (6.9%)** |

All before 2020 — 416 in the 2000s, 25 in the 2010s — and none in the window
the model predicted on, so that result stands.

It matters anyway, because this is the **primary** file. `api/trading.py`
prefers it for charts under a comment reading *"the clean 40Y file … no
corrupted bars"*, `scripts/build_50y_data.py` calls it *"highest quality
2000+"*, and the 50Y training builds draw on it. Every rolling high, low, ATR
and true range over an affected window is computed from bars that never
happened. `XAUUSD_5Y.csv` and `XAUUSD_2Y.csv` are clean.

**Not repaired.** Dropping or rewriting those bars invents prices for a market
that has already closed. The loader counts them, `describe()` prints a ⚠ line,
and the choice — re-source, clamp with recorded provenance, restrict training
to 2020+, or accept and document — is the owner's, because each one changes
what the models are trained on. Tracked in §B.

### Evidence

`tests/unit/test_cached_series.py` — 18 tests, 17 of which fail without the
module; one marked `slow` drives a real prediction end to end and would fail on
an abstention. `scripts/predict_offline.py` prints the whole chain: provenance,
the staleness warning, the 48% macro feature imputation the engine reports for
itself, the decision, and `data_quality: None` — unmeasured, which offline is
the honest answer.


## §E16 — The same gate, one method over (2026-09-09)

§B item 17 was filed as a reporting problem: `RiskAssessment.data_quality`
defaulted to 1.0, so a risk record produced with the feed down claimed flawless
data. Fixing it found that `assess()` carries its **own** data-quality gate,
which §E12 missed:

```python
data_quality = self._get_data_quality(signal)   # 1.0 fallback
...
if data_quality < _MIN_DATA_QUALITY:            # cannot fire on an unmeasured feed
```

Identical to the defect §E12 closed in `size_order()`, in the method next to it.
§E12 fixed one call site and left the other, because the finding had been framed
around sizing.

**The trade was still refused** — `assess()` calls `size_order()`, which does
refuse — so this was not an open path to a bad trade. What it produced was a
rejection that lied about itself: `reason: "zero_size"` and
`data_quality: 1.0`, naming neither the cause nor the truth. An operator reading
that cannot tell a dead feed from an ordinary zero-size result, and those need
different responses.

### What changed

* `RiskAssessment.data_quality` is `float | None`, defaulting to `None`.
* `_rejected_assessment()` no longer defaults it to 1.0.
* `assess()` gates on `_measured_data_quality()` and rejects an unmeasured feed
  as `data_quality:unmeasured`, with its own branch — `None < 0.40` is a
  `TypeError`, so widening the type without widening the comparison would have
  traded a silent hole for a crash in the money path.

Blast radius checked first: nothing outside `risk/manager.py` reads the field.
`api/graphql_schema.py` builds a different assessment shape and never touches
it, so no external consumer depended on the old type.

### The lesson worth keeping

A defect found at one call site is a defect *shape*, not a location. §E12's
write-up named `getattr(signal, "data_quality", 1.0)` and traced it to
`size_order()`; the same expression was two methods away, reached by
`_get_data_quality()`, and nothing in that phase went looking. Grep the
expression, not the symptom.

### Evidence

`tests/unit/test_risk_assessment_reports_unmeasured.py` — 11 tests, 5 of which
fail against the pre-fix tree, including one asserting the gate does not raise
on `None`. 2300 pass across the risk/gatekeeper/sizing/invariant slice.


## §E17 — The Gatekeeper had no data source, and scored that perfect (2026-09-09)

§E16 ended on "grep the expression, not the symptom". Doing that found
`getattr(signal, "data_quality", 1.0)` a third time, in `risk/gatekeeper.py` —
and pulling the thread found three defects stacked, each hiding the next.

### 1. The fail-closed reader had a fail-open branch

`_get_data_quality_from_orch()` exists to be fail-closed and says so in its own
comment. It returns `0.0` when the tick read raises, and `0.0` when there is no
tick. Then:

```python
if getattr(self, "_orch", None) is None:
    return 1.0  # the one unmeasured state that does not block
```

An absent orchestrator is the *least* measured state there is, and it was the
only one scored perfect.

### 2. Nothing assigned the attribute the factory read

Measured on a booted instance:

```
gatekeeper = Gatekeeper
  gk._orch = None
  gk._get_data_quality_from_orch() -> 1.0
```

`core/startup_factories.py` built it with
`orchestrator=getattr(s, "data_orchestrator", None)`. **`data_orchestrator` is
assigned nowhere in the codebase** — the live orchestrator is stored by
`core/startup_helpers.py` as `data_layer_orchestrator`. One word apart, and
invisible because a missing orchestrator produced a perfect score rather than
an error.

`_run_checks_on_dict` — the event-bus path (`bus.subscribe(CH_SIGNAL)`) — calls
that reader directly, so gate step 5 compared `1.0 < 0.40` forever. Driven in a
test, the gate returned `set()`: no failures for a signal with no measurable
data quality.

### 3. Fixing the name was not enough — the orchestrator did not exist yet

With the name corrected, `gk._orch` was *still* None. The component registry
runs `init_decision_engine`, which builds the Gatekeeper, before
`startup_event` reaches `start_data_layer_orchestrator`. The Gatekeeper is
constructed while no orchestrator exists.

At that point the gate was fail-closed with nothing to measure — correct, and
still not a working gate, because it would block every signal.
`start_data_layer_orchestrator` now back-fills consumers built before it.

Measured after all three fixes:

```
app_state.data_layer_orchestrator = MarketDataOrchestrator
gatekeeper = Gatekeeper
  gk._orch = MarketDataOrchestrator      ← wired
  gk._get_data_quality_from_orch() -> 0.0 ← no gold feed in the sandbox: blocks
```

### A fourth test asserting the defect

```python
def test_data_quality_fallback_when_no_orch(self):
    gk = _make_gk()
    assert gk._get_data_quality_from_orch() == pytest.approx(1.0)
```

Three lines above `test_data_quality_fallback_on_exception`, commented
*"Fail-closed: exception from orchestrator returns 0.0 to block the trade"*.
The same file pinned fail-closed for an exception and fail-open for a missing
orchestrator, in adjacent tests, and the contradiction went unnoticed — because
a perfect score raises nothing. Four other tests built bare Gatekeepers and
expected a clean pass; they now supply a feed that reports healthy, so they test
the confidence and spread gates they claim to rather than riding on the
fail-open.

### Evidence

`tests/unit/test_gatekeeper_data_quality_fail_closed.py` — 9 tests, 3 failing
against the pre-fix tree, plus one `slow` test proving the late-bind (it fails
when the back-fill is reverted). 4272 pass across the
gatekeeper/risk/startup/decision/execution/connector/data-layer slice.


## §E18 — 441 bars repaired, and kept distinguishable from real ones (2026-09-09)

§E15 measured 441 impossible bars in `data/XAUUSD_40Y.csv` and deliberately did
not touch them, because rewriting a price is inventing one. Presented with the
options, the owner chose **clamp with recorded provenance, and default to the
clean 2020+ window** — both, because the second is what keeps the first honest.

### The repair

`scripts/clamp_ohlc.py` applies the smallest edit that makes a bar possible:

```
high := max(high, open, close)
low  := min(low,  open, close)
```

Open and close are never touched — those are prints; the extremes are the
fields contradicting them. Run against the real file:

```
source     data/XAUUSD_40Y.csv  (sha256 7ffc2bf58397…)
bars       6415
edited     441  (6.9%)
range      2001-02-13 → 2011-11-14
wrote      data/XAUUSD_40Y_clamped.csv
provenance data/XAUUSD_40Y_clamped.provenance.json
```

The source is byte-identical afterwards, checked by hash. The sidecar records
the source's sha256 and every edited bar with its before and after, so a later
reader can tell both what changed and whether the repair still matches its
input.

### Why the clean window matters more than the repair

A clamped high is the *lowest high consistent with the body*, not what the
market reached. It is a reconstruction, and this repository's recurring defect
is exactly a reconstructed or defaulted value reaching a consumer that cannot
tell it from a real one. So:

* `CLEAN_SINCE["XAUUSD"] = 2020-01-01` records where the data needs no repair —
  1567 bars, verified `no OHLC violations` by the same check that found the
  441;
* `load_cached_daily(..., since=...)` trims to it, and
  `scripts/predict_offline.py` now defaults to it, with `--full-history` to opt
  back in;
* a series loaded from a file with a provenance sidecar reports
  `repaired: True` and says so in `describe()`.

Three views, all correct at once:

```
REPAIRED  … XAUUSD_40Y_clamped.csv · ⚑ repaired: 441 bars reconstructed   (0 violations)
ORIGINAL  … XAUUSD_40Y.csv · ⚠ 441 malformed bars (6.9%)                  (untouched)
CLEAN     … 1567 bars · 2020-01-02 → 2026-03-25                           (no warning)
```

### Still open

Re-sourcing 2000–2019 from a data vendor, which would replace reconstructions
with observations. Not possible here — the egress proxy blocks yfinance and
every market source tried — so it needs a Codespace with network access.

### Evidence

`tests/unit/test_ohlc_clamp_and_clean_window.py` — 14 tests, 13 failing before
the implementation. They pin that clean bars are byte-identical after the
repair, that open and close are never altered, that the source is not modified,
that every edit is recorded with before and after, and that the window
advertised as clean really is. 1758 pass across the affected slice.


## §E19 — 23 dependency advisories, and the audit that never ran (2026-09-09)

Dependabot reported 29 open alerts. The GitHub App backing this session has no
Dependabot permission — `/repos/.../dependabot/alerts` returns
`403 Resource not accessible by integration` — so rather than read the list, the
dependency trees were scanned directly with `pip-audit` and `npm audit`.

### What is actually exposed

| surface | advisories | **reaches production** |
|---|---:|---:|
| `frontend/` npm | 21 (17 high, 4 moderate) | **0** |
| `dashboard/` npm | 2 (1 high, 1 moderate) | **0** |
| `requirements.txt` | 1 (`nltk`) | 1 |
| installed venv | 2 (`nltk`, `ecdsa`) | 2 |

`npm audit --omit=dev` returns **NONE** for both workspaces: every one of the 23
npm findings is build tooling — the `@babel/*` chain behind `vite-plugin-pwa`,
`browserslist`/`autoprefixer`, `js-yaml`, `vitest`. Nothing vulnerable is
shipped to a browser. That is a materially different picture from "19 high", and
worth stating plainly rather than reporting the raw count.

It is not nothing: a compromised build chain writes the bundle a browser
executes. `npm audit fix` cleared all 23 without a breaking change, and the
result was verified rather than assumed — `tsc --noEmit` clean, `vite build`
clean (77 assets), **2594 frontend tests pass**.

### The two Python advisories, traced

Neither is imported by first-party code; both are transitive, and neither has a
published fix.

* **`ecdsa` 0.19.2 · PYSEC-2026-1325** — a Minerva timing attack on P-256 that
  leaks the nonce from `SigningKey.sign_digest()`. Verification is unaffected.
  Pulled in by `hdwallet`, which `payments/crypto/bitcoin.py` uses for **BIP84
  address derivation** only; signing and broadcast are delegated to BitGo,
  Fireblocks or Bitcoin Core RPC. JWT auth is `HS256` everywhere — no ECDSA.
  No `sign_digest` call exists in this repository.
* **`nltk` 3.10.3 · PYSEC-2026-3740** — a file-sandbox bypass in
  `TransitionParser`. Pulled in by `textblob` for `news/sentiment.py`.
  `TransitionParser` is not referenced anywhere in the codebase.

### The finding underneath the findings

The Python dependency gate in `.github/workflows/security-scan.yml` is well
built: it blocks only on advisories that have a **published fix**, so an
unfixable one is information rather than a stuck pipeline. Both of the above
correctly pass it.

**No workflow ran `npm audit` at all.** bandit, safety, pip-audit, Trivy and
CodeQL are all wired; the npm dependency trees were watched by nothing, which is
how 23 advisories accumulated unnoticed. A new `npm-audit` job now runs over
`frontend` and `dashboard` under the same policy as the Python gate.

Proven by execution rather than asserted: the gate's exact logic exits 1 against
the pre-fix lockfile ("BLOCKED: 2 high/critical advisory(s) have a published
fix") and 0 against the fixed one.

### Not done

Reconciling against Dependabot's own list of 29, which needs the API permission
this session lacks. The gap between 23 and 29 is most likely Dependabot counting
per-manifest and including `requirements-dev.txt` / `requirements-optional.txt`
separately.


## §E20 — Twelve orphans, triaged rather than silenced (2026-09-09)

Gate E reported zero dead files for its whole life. §E3–§E12 fixed three stacked
defects in its own detection — single-file guarded packages skipped,
bare-package imports unresolved, and a substring match excluding every mirrored
test file — and it immediately failed CI with twelve unreferenced modules,
5,178 lines between them.

That failure is the gate working. Resolving it is the work that follows.

### The triage

Deleting is not an option, and wiring twelve modules blind would be worse than
leaving them: several are alternates for something already running. Each is
recorded in `KNOWN_UNWIRED` with the reason it stays.

| module | why it has no caller |
|---|---|
| `brokers/oanda_ws.py` | Tombstone — its own docstring says REMOVED; streaming moved to `data_feed.NuclearStreamer` |
| `core/tenancy.py` | **Superseded, verified** — see below |
| `risk/risk_manager.py` | 63-line backwards-compatibility shim re-exporting `risk.manager` |
| `execution/execution.py` | Alternative startup wiring, like `trader_full.py`; invoked by hand, not imported |
| `core/acceleration/gpu_engine.py` | Requires CUDA; already omitted from coverage for the same reason |
| `brokers/mt5_zmq_bridge.py` | MetaTrader 5 is Windows-only; the SDK will not install in CI or on the Linux VPS |
| `core/domain_models.py` | Pydantic schema; production duck-types these objects via `getattr` rather than importing the classes |
| `risk/analytics.py` | `risk/advanced_analytics.py` is the wired one |
| `risk/position_sizing.py` | `risk/manager.py` carries the sizing that runs |
| `core/circuit_breaker.py` | `utils/fault_guard.py` is the wired one |
| `risk/compliance/prop_engine.py` | Prop-firm config is read elsewhere |
| `brokers/prop_firms/all_brokers.py` | 1301 lines of prop-firm adapters, no current caller |

### The one that looked like a security hole

`core/tenancy.py` exists because — in its own words — *"the filters added
afterwards landed on some endpoints and not others: `GET /api/trading/positions`
filtered, `GET /api/trading/orders` did not, `/balance` did not,
`api/portfolio.py` did not, and the WebSocket account broadcaster pushed one
account's equity to every subscriber."*

A module written to close a multi-tenant data leak, imported by nothing, is
alarming. Checked rather than assumed: all three named endpoints filter today
via `_resolve_account(user.sub)` and `_user_broker_call(user.sub, ...)`. A
different mechanism — per-user broker accounts — closed the leak, which is why
`tenancy.py` never acquired a caller. **Not a live gap.**

### Keeping the list a debt and not a graveyard

An allowlist with no pressure on it becomes an off-switch — the lesson from
gate-g, whose line-keyed entries taught people to bump numbers. Three properties
are pinned by test:

1. every entry carries a substantial, non-placeholder reason;
2. no entry has since been wired (a module that gained a caller must leave);
3. every listed file still exists.

And the one that matters most: an orphan **not** in the registry still fails the
gate, proven by mirroring a tree with an unimported module and watching it exit 1.

### Evidence

`tests/unit/test_gate_e_known_unwired_is_a_debt_not_an_offswitch.py` — 6 tests.
`python scripts/ci/gate_e_dead_files.py` now exits 0, printing all twelve with
their reasons rather than hiding them.


## §F — What the complete Group 4 source changed (2026-09-08)

The owner supplied the full Volumes I–XX document. The earlier source was a table
of contents; this one carries a statement under every section. **It is not a
superset**: it names 118 sections where v1 named 186 chapters, so neither
replaces the other and both are now listed side by side in
`GROUP4_VOLUME_INDEX.md`.

| What changed | Detail |
|---|---|
| **Two Articles added** | XI — Reversibility · XII — Privacy. The source's System Constitution names twelve principles; this document carried ten. Both were already enforced in code (`core/idempotency.py`, `core/outbox.py`; `ai/privacy/consent.py`) and neither was written down, so the document changed, not the code |
| **One new High item** | Decision Governance (§B2 item 14) |
| **One new control** | `scripts/group4_preservation.py` — 304 titles across both sources, checked against what the repository actually lists. Proven able to fail by deleting a row from each source's table and watching it report the omission |
| **Four volumes renamed** | III, IV, VIII and XIX carry longer titles in v2; both names are recorded in the index |
| **One concrete addition to Part VIII** | NPU joins the execution-target set (`cpu`, `gpu`, `npu`, `remote`, `local-model`, `distributed`) |
| **A declaration contract** | Fourteen fields every subsystem must declare, plus ten mandatory engineering requirements. Group 4 Ch 8. **Specified and unenforced** — a candidate for the next gate, not a claim that one exists |
| **Nothing removed** | The preservation rule is now mechanical rather than intentional |

### The owner's six governing principles, and where two of them are thin

Recorded in full at Group 4 Chapter 12. Four have real enforcement. Two do not:

* **Measure intelligence rather than assuming it** — Article X, the weakest of the
  twelve. Enforced by habit (every phase reports measured numbers) and by
  Group 2 Rule 2, but by no gate.
* **Preserve institutional memory** — INV-13. `ai/memory/` exists; decision memory
  and failure memory are specified and unbuilt. This is §B2 items 12–14.

Claiming six-for-six would be exactly the assertion Article II forbids.

## §E20 — The coverage gate had never measured anything (2026-09-09)

Found the way §E13 and §E14 were: by running the thing rather than reading it.
The gate had a test suite, an injection suite, a ratchet file and a 361-module
debt record. What it did not have was a single successful measurement, in its
entire life.

```
pytest <test> --cov=risk.manager --cov-config=.coveragerc
    numpy/_core/multiarray.py:11: in <module>
        from . import _multiarray_umath, overrides
    ImportError: cannot load module more than once per process
```

Every module in scope imports numpy transitively through `tests/conftest.py`, so
the failure was total. The gate reported it as

> coverage could not be measured (test: …) — the test may not import the module,
> or may fail to collect

which blames the test file, and whose natural next move is `SKIP_COVERAGE_GATE=1`.
A gate that cannot run *and* misattributes why is worse than no gate: it teaches
the bypass.

### The cause, isolated by bisecting rather than reading

| invocation | result |
|---|---|
| `pytest <test>` | works |
| `pytest <test> --cov=risk.manager` | ImportError — dotted **module** |
| `pytest <test> --cov=risk` | works — **package** |
| `pytest <test> --cov=risk/manager.py` | no error, collects nothing (`.coveragerc` `source` wins) |

Nothing to do with numpy being broken; it imports fine under `coverage run`
alone. Resolving a dotted *module* name makes coverage import the module itself.
A package name resolves as a directory and imports nothing.

The gate now measures the top-level package and reads the module's own row out of
the report. `TOTAL` is deliberately **not** a fallback: under a package-wide
`--cov` it is the package's number, and reporting it as the module's would be a
fabricated measurement of precisely the kind this gate exists to catch.

### Three real numbers, where there had been none

```
DEBT risk/gatekeeper.py:      21% < 80%   (recorded)
DEBT api/superadmin/ml_ai.py: 48% < 80%   (recorded)
FAIL risk/manager.py:         43% < 80%   (not recorded — blocks)
```

One figure needs stating so nobody reads it as a collapse: `risk/manager.py`
measures 43% here and 89.65% in `.coveragerc`'s recorded figure. Both are right —
this gate runs one test file, that figure runs the whole suite. Quoting the
gate's number as the module's coverage understates it by 46 points, so the
module docstring now says so.

### Repairing it was the easy half

`docs/COVERAGE_UNMEASURABLE.txt` records 361 modules, and — see the correction
now attached to §E5 — every entry is an artefact of the broken invocation. Fixing
the invocation without touching the list would swing the gate from passing
everything to blocking every commit that touches any of 361 files, and a gate
that blocks work people must do gets switched off. That is the same outcome by a
different route.

So the record became a ratchet with pressure in both directions, the shape the
document registry and gate-evidence ledger already use:

| state | outcome |
|---|---|
| recorded, under the floor | **DEBT** — real number on stderr, does not block |
| recorded, at or above the floor | **BLOCKS** — delete the line |
| not recorded, under the floor | blocks |
| not recorded, unmeasurable | blocks |

The second row is the tooth. Without it this is an allowlist, and an allowlist
under no pressure is how a ratchet stops being one. `--adopt` now preserves the
file's header rather than rewriting it, so regenerating cannot quietly revert the
record's meaning to the pre-repair wording.

`risk/manager.py` is deliberately **not** added to the record. It blocked before
this change and blocks after, so nothing regressed — and putting the pre-trade
gate, VaR/CVaR and Kelly sizing on a debt list to make a commit go through is the
one move this entire exercise argues against.

### What the same run turned up

`pytest -m "not slow and not e2e"` finished **6 failed, 21539 passed**. All six
are closed, and none by editing a test until it went quiet.

**Four were one defect.** `ml/cached_series.py::_check_integrity` judged whether a
bar was possible with three comparisons, and every comparison against NaN is
False — so a bar with a missing high satisfied all three and was counted sound.
The report then said "no OHLC violations" about a series that cannot be used for
anything. The whole point of that module is that a caller cannot tell a good
series from a bad one by looking at a DataFrame, so an integrity report that
clears bad data is not a weak measurement but a fabricated one.

Caught by the repository's own analyzer (`security/code_analyzer.py`, category
`nan_leak`) — the four failing tests were its zero-findings gates, and all four
were right to fail. Fixed by masking every comparison with a finiteness check
first, the order every predicate in `invariants/` uses. NaN bars are counted
separately as `non_finite`, because a missing value contradicts nothing and
folding it into `high_below_low` would put a violation in the record that the
data does not contain. Measured against the real file: `XAUUSD_40Y.csv` has **0**
non-finite bars, so §E15's and §E18's 441/6415 figure is unchanged.

**One was a test encoding the defect §E12 removed.**
`test_full_trading_cycle` built a RiskManager with no orchestrator and expected a
$20,000 position — which passed only because unmeasured data quality scored a
perfect 1.0. It has a data layer now, and the refusal it used to contradict is
held beside it by `test_the_cycle_refuses_without_a_data_layer`, so the wiring
cannot be mistaken for working around a red light.

**One was surface, not substance.** Two injection tests asserted the gate's old
wording. Both requirements still hold and are asserted more directly: an operator
must still be able to tell "coverage is low" from "coverage is unknown", and that
distinction is now *stronger* — a module its test never imports reports 0.00%,
which is a measurement, and calling it unknown would be the same Rule 2 error
pointed the other way.

### And the gates themselves had never been installed

This was found by noticing that a commit produced no hook output. There was no
hook. Every ratcheted check CLAUDE.md leans on — document registry, doc
freshness, Group 4 preservation, volume index, gate evidence, doc metrics, and
this coverage gate — protected only a contributor who remembered
`pre-commit run --all-files` by hand. CLAUDE.md's own sentence, "the ratcheted
checks below run in `pre-commit`, so a regression blocks rather than
accumulating", was describing something that was not happening.

Configured, accurate, never invoked: the §E9–§E12 shape, applied to the
machinery whose job is catching that shape. Which is also why it went unnoticed
so long — the gate that would have flagged it was one of the ones not running.

`scripts/bootstrap_dev.py::install_git_hooks()` now runs
`pre-commit install --install-hooks`. It deliberately does **not** fail
bootstrap: a developer without `pre-commit` on PATH still needs a working `.env`
and seeded users, and a bootstrap that dies on an optional step is one people
stop running, which would leave the hooks uninstalled for a second reason. It
returns False and warns — including on a non-zero exit, because reporting
success for work that did not happen is the defect this repository has spent the
most time removing.

Proven by running it: no hook before, `.git/hooks/pre-commit` after, and every
commit from that point ran the full set.

**Still an owner decision:** whether CI should also run `pre-commit run
--all-files`. Installing locally closes the gap for anyone who bootstraps; it
does not close it for anyone who does not, and a CI job changes what blocks a
merge.

## §E21 — The camera that was there all along (2026-09-09)

§18's `vision.gesture` and `vision.pointing` were the last two rows of the AI Hub
plan with real work in them, and they had been staged across two phases on one
recorded reason:

> There is no camera in the environment this was built in. Installing a
> two-megabyte runtime and an eight-megabyte model into a platform that moves
> money, and never executing either once, is committing code on faith.

The reasoning was sound. The premise was not, and nobody re-checked it — a
decision recorded as settled is the hardest kind to re-examine, which is why it
survived two phases of work that touched the files either side of it.

**Chromium serves a video file as a webcam.** `--use-fake-device-for-media-stream`
with `--use-file-for-fake-video-capture` has existed for years. What was missing
was the idea, not the hardware.

### What it took to falsify

| Claim on record | Measured |
|---|---|
| the dependency is a supply-chain question | `npm view @mediapipe/tasks-vision` resolves; the model host returns 206 |
| there is no camera | Chromium 141 fakes one from a `.y4m` |
| a hand to point it at | MediaPipe publishes its own test photograph |

### What now exists

* `hub/handDetector.ts` — the producer `landmarks.ts` was deliberately missing.
  The runtime arrives through a dynamic `import()`, so an operator who never
  turns this on downloads none of it — verified against the built bundle, where
  no chunk contains the detector.
* `hub/handGestureSource.ts` — a run of frames becomes one gesture track. A hand
  has no pointer-up, so a gesture ends when the hand LEAVES, and "leaves" is a
  RUN of empty frames rather than one: a single dropped detection mid-swipe is
  ordinary, and cutting the track there makes two gestures too short to read.
* `scripts/fetch_hand_model.py` — deploy-time fetch, sha256-verified, into this
  origin. Not committed: 7.8 MB against a 500 KB cap, and its absence is a
  *state* (`unconfigured`) rather than a break.
* `npm run prove:hands` — two phases. The detector against a still photograph;
  then the whole chain off a fake camera.

### The evidence

```
PHASE 1  21 landmarks · a 5-point track · pointing at "order-ticket"
PHASE 2  76 frames · 4 tracks · swipe_left ×4 · 481–600px over 326–441ms
```

`swipe_left` from a hand travelling left to right is the assertion doing work:
the console mirrors the camera because an operator sees their own reflection,
and a version that followed the raw coordinate would move focus the opposite way
from the gesture.

### Three defects the proof found, none of which a reading would have

1. **`landmarkStatus` reported "your browser cannot run it" about a runtime it
   had never tried to load.** The branch read `runtimeAvailable !== true` with
   the comment "an unmeasured runtime is absent, never present" — half of Rule 2.
   Not claiming an unprobed runtime works is right; stating it as broken is the
   same error reversed. Since consent is checked *before* the runtime loads, the
   ordinary "hasn't said yes yet" case hit this, so every such operator was sent
   to look for a browser fault that did not exist. `unsupported` now means
   probed and failed.
2. **A closed detector claimed the same thing.** Switching camera gestures OFF
   reported `unsupported`. Caught by the proof printing `closedState`, and the
   proof's own assertion was too weak to catch it — it ruled out one wrong answer
   and let the others through.
3. **The synthetic gesture was wrong three times, and `recogniseGesture` was
   right each time.** A 1.6-second swipe (`SWIPE_MAX_MS` is 600), then a 30fps
   video the detector undersampled to two points, then five positions that jumped
   128px and lost MediaPipe's inter-frame tracking. Each time the temptation was
   to loosen a threshold; each time that would have changed what a swipe means
   for POINTER input, to accommodate a video file.

### Why the rows are still staged

Nothing an operator can reach turns this on. `visionSource.ts` — §18's source
selector — has no production consumer either, so there is no existing control to
extend, and adding one is a UI change to a trading console.

**Whether this console may watch its operator through a webcam is the owner's
decision.** Marking a capability live that nothing can reach is precisely the
dead-control shape this registry exists to catch, and is the same reason Phase I3
refused to call these rows live for pointer input.

So the position moved from *blocked on something unverifiable* to *one decision
from live, with the code proven by execution*.

### The owner decided, and it is built — 233/233

**Opt-in toggle, off by default.** Shipped as the "Hands" control in
`PresenceStage`, beside Talk / Stop / Aloud, with the status reason on its
tooltip so an operator whose gesture does nothing learns which of the four
absences it is.

`useHandGestures` opens nothing while it is off — not "opens and closes", not
"prompts and is refused". `hub_camera_toggle_is_off_by_default.test.tsx` asserts
that rendering the stage never calls `getUserMedia`, because "off by default" is
exactly the property that survives review and dies to a later one-line change.
Every camera track is stopped on disable and on unmount: the hardware light
going out is how the operator knows it stopped.

The pointer and the camera now go through **one** `applyGesture`. Two rules for
what a swipe is would eventually disagree, and an operator could not be told
which one their console was using.

    233 rows · 233 live · 0 staged · 0 planned · 233/233 evidence resolves

§4's `arch.layer_a.presence` moved by itself, which is the derivation working:
nothing typed it live, the layers beneath it closed and it followed.

### "The camera should be able to work in background as well"

Owner's request, mid-build, and it caught a defect that was already written.

The loop was `requestAnimationFrame` — the obvious choice for anything reading
video, and wrong here: **browsers stop firing rAF entirely in a hidden tab.**
Switch tabs and the camera stays open, the hardware light stays on, and not one
frame is read. A control that looks alive and does nothing, shipped into the
exact feature where the operator can see it is watching them.

`hub/backgroundTicker.ts` drives the loop from a dedicated Worker instead. A
hidden document's timers are throttled to roughly one a second — too slow for a
500ms swipe — and a Worker's are not. There is no `visibilitychange` handling
anywhere, deliberately: a loop that switches strategy on visibility has a second
path that only runs when nobody is looking at it. A Worker that cannot be built
(a CSP without `blob:`) falls back to `setInterval` and *reports* that it did,
because a throttled loop beats no loop and pretending they are equivalent does
not.

**What is proven and what is not**, kept apart:

* **Proven by execution** — the loop is Worker-driven (`tickerKind: "worker"` in
  the phase 2 transcript), and `startTicker` never touches rAF (unit-asserted
  with a spy).
* **Not proven here** — that frames keep arriving with the tab genuinely hidden.
  Headless Chromium reports every page `visible`; `bringToFront()` on another tab
  does not change it, and there is no CDP override — `Emulation.setPageVisibilityOverride`
  does not exist, and `Page.setWebLifecycleState` leaves `visibilityState` alone.
  Both were tried. The proof therefore asserts the mechanism and *reports* the
  hidden-frame count rather than requiring it: an assertion that can only pass
  vacuously is worse than none.

## §E22 — Decisions get numbers, and the ratchet that proves gates work was one command from broken (2026-09-09)

Group 3 Chapter 6 opens with "Nothing in the repository implements ADRs", and
names the cost precisely: **re-litigation**. A decision whose reasoning is not
recorded is re-argued whenever someone new meets it, and sometimes reversed by
someone who does not know what it was protecting.

This session produced two of exactly that, which is why it was built now:

* §E20 corrected §E5's "verified by execution" claim — written in the very phase
  that made the check fail, and never re-checked.
* §E21 reversed a two-phase-old conclusion whose premise ("there is no camera
  here") nobody had re-examined.

Both were recoverable only because the reasoning had been written down
*somewhere*. `docs/ai/AI_HUB_DECISIONS.md` is that somewhere, and Group 3 names
its three limits exactly: it cannot be pointed at from a code comment, it cannot
be superseded in part, and it grows without bound.

### Nine records, and one real supersede chain

`docs/decisions/`, numbered and immutable, plus `scripts/adr.py`
(`--list`, `--check`, `new "Title"`). The spec named eight decisions to
back-fill; there are nine, because **0007 → 0009 is a decision this repository
genuinely reversed**: "ship everything except the model, there is no camera
here" superseded by "fetch it at deploy time, Chromium serves a video file as a
webcam".

That chain is the argument for the whole chapter in one file pair. The old
record is not edited and not deleted — it keeps its reasoning, gains a status,
and points at what replaced it.

### What is enforced, and the defect behind each rule

| Rule | Why |
|---|---|
| Two options minimum | One option is justification written after the fact |
| Every section, none empty | An empty heading is what a template leaves behind, and it passes a naive check |
| Immutable once accepted | A record that can be rewritten records what we *currently believe* we decided |
| A supersede must resolve | `superseded by 0042` pointing at nothing tells a reader their answer exists somewhere |
| Gapless numbering | So `see 0007` is stable for ever, and a gap cannot hide a deleted record |

Immutability is checked against **git**, not a hash manifest: a manifest is a
second file to edit, and the history is already authoritative. The one permitted
edit is a status becoming `superseded by NNNN` — proven both ways by execution,
a content change exiting 1 and a status-only change exiting 0.

### Adding the gate broke two other gates, and both were right to break

**The gate ledger refused it immediately.** `adr-check` appeared as a 24th gate
with no row in `GATE_EVIDENCE.toml`: *"A new gate ships with evidence it can
fail, or it is treated as absent (Rule 1)."* Exactly the intended behaviour, on
the first new gate since the ratchet reached zero.

**Then `--generate` corrupted the ledger.** The documented way to add a row
interpolated human-written text straight into a TOML basic string:

    f'injected = "{prior.injected}"'

`gate_d_model_accuracy`'s row contains a quoted phrase, so regenerating produced
TOML that would not parse, and every subsequent `--check` died before reporting
anything. **The ratchet that proves every other gate can fail was one documented
command away from being silently disabled** — and a backslash would have been
worse than a quote, parsing as an escape sequence and quietly altering the
recorded evidence rather than failing loudly.

Fixed with a real escaper and a round-trip test that regenerates the *committed*
ledger and re-parses it, so the tool can no longer write something it cannot
read. Found only because adding a gate is the operation that exercises it.

**And the freshness checker started calling a naming rule a stale path.** Group 3
writes `docs/decisions/NNNN-short-title.md` as a pattern; the moment
`docs/decisions/` existed, the checker resolved it and blocked. A false positive
that arrives precisely when the specified thing gets built is the worst timing
for a gate people can silence, so paths containing a template token are now
recognised as patterns.

### Measured after

    adr.py --check        9 records, all well formed
    gate_evidence.py      48 gates · 48 proven able to fail · 0 unproven <!-- doc-metrics: historical, measured 2026-09-09 -->
    gate_evidence.py      49 gates · 49 proven able to fail · 0 unproven
    docs_registry.py      0 blocking (all nine registered T3, owned)
    docs_freshness.py     0 blocking · doc_metrics 0 drifted

The stated gate figure in §B0 moved 23 → 24 in the same commit, because a
document carrying a number that stopped being true is worse than no document.

### What remains of item 13

The **Registry** half is done. The **Decision Ledger** (Group 3 Ch 7) and
**outcome memory** (Ch 8) are not: an append-only record of decisions made by
*automated* actors, with refusals as first-class entries, and a stated
prediction so an observed outcome has something to be compared against.
That is the half that makes the platform experienced rather than merely
knowledgeable, and it is still open.

## §E23 — The ledger, and the caller that keeps it from being scenery (2026-09-09)

§E22 built the Architecture Decision *Registry* — design decisions by humans.
This is the other half of ranked item 13: Group 3 Chapter 7's ledger of
*operational* decisions by the system, and Chapter 8's outcome linkage.

### Why a fourth recorder, when three already exist

`ai/gateway/audit.py` records model calls, `ai/improve/proposal.py` records
AI-proposed changes, pull requests record approvals — and the spec's diagnosis
is that this is precisely why nobody can answer "what did the platform decide
today?". The risk of getting it wrong was making that four unanswerable
questions instead of three, so `ai/ledger/` **consumes** rather than restates:
authority tiers imported from `ai/policy/roles.py`, calibration delegated to
`ai/core/calibration.py`, credential screening from `ai/guardrails/output.py`.
Recorded as ADR 0010, including the failure mode — if a later change has the
ledger keeping its own tier list, this decision has been undone in substance
while the file still exists.

### The three properties that make it worth having

**Refusals are entries, not absences.** A ledger of actions *taken* cannot tell
a system that was never asked from one that refused, and on this platform the
refusals are the evidence that governance worked. A refusal must name the
control that produced it, because Chapter 7's own KPI is refusals recorded
versus refusals observed — and "something said no" cannot be checked against a
control's logs.

**A prediction is required.** Chapter 8 makes it load-bearing: without a stated
expectation an observed outcome has nothing to be compared against and learning
degrades into narrative. A decision cannot be recorded without one; a refusal
needs none, because nothing happened.

**Unmeasured stays unmeasured.** Confidence is `None` when nobody stated one,
never 0.5, and its calibration class is `None` with it. A governance record is
the worst possible place to reintroduce the defect §E12 through §E21 kept
finding.

### Two rules deliberately differ from the ADR gate

* **One option is allowed here.** An ADR with one option is justification
  written afterwards. An automated router legitimately has one candidate when
  the others are unavailable, and demanding a second would make the ledger
  describe a choice nobody had.
* **`held` must be stated.** Accuracy is never inferred from prose. Comparing a
  free-text prediction against a free-text observation would manufacture exactly
  the unmeasured figure this work has been removing; what the module guarantees
  is that the question was *asked*.

### The caller, because a ledger nobody writes to is scenery

Building this without one would have committed the F176 shape inside the module
meant to record it — Chapter 7's KPI is ledger coverage, and a schema with no
callers has zero coverage while every unit test passes.

`risk/manager.py::_zero_sizing` is the first caller and not an arbitrary one: it
is the single funnel every sizing refusal passes through, and those refusals —
`data_quality:unmeasured` above all — are this repository's clearest evidence
that a gate did its job. Until now the only record of one was a WARNING line.

**Recording never changes what the money path decides.** A ledger write that
raised would turn a refusal into a crash, strictly worse than the defect it
documents. So it is wrapped, and wrapped at ERROR rather than silently: F248's
alert failures went unnoticed for as long as they did because a handler swallowed
them. `test_a_broken_ledger_does_not_break_a_refusal` injects a raising ledger
and asserts the refusal still happens; the test that the refusal happens at all
is asserted *first*, so a wiring bug cannot hide behind it.

### And it gave calibration the caller it never had

`ai/core/calibration.py` has `record()` and `resolve()`. Nothing called
`resolve()`, so every stated confidence stayed unscored and `assess()` had
nothing to assess — a measurement apparatus with no inputs, which reads as
working. `outcomes.observe()` closes that loop.

### One defect in the tooling shipped an hour earlier

`adr.py new "Title"` — the invocation the README and the module docstring both
give — failed with *unrecognized arguments*: `new` was a single positional and
the title had nowhere to go. Found by running it. A tool whose documented
invocation does not work teaches people it is broken, and sends them back to
recording decisions in commit messages, which is the thing §E22 exists to stop.
Fixed, with tests that run the documented command.

### Measured

    pytest -k "risk or ledger or calibration"    1988 passed
    test_decision_ledger.py                      24
    test_ledger_outcomes.py                      20
    test_risk_refusals_reach_the_ledger.py       8   (5 fail on the pre-wiring tree)
    adr.py --check                               10 records, all well formed
    docs_registry / docs_freshness / doc_metrics 0 blocking · 0 drifted

### What is still open from item 13

Group 2 Chapter 6's **change records carrying an expected effect** — the same
prediction field one layer down, attached to a deployment rather than a
decision. Ranked item 5, still open, and now the only part of Decision
Governance that is not built.

## §E24 — Change records, and a hole in the gate that enforces gates (2026-09-09)

Ranked item 5, and the last open part of Decision Governance. §E22 recorded
design decisions by humans, §E23 operational decisions by the system; this is
the same prediction field one layer down, attached to a deployment.

Chapter 6's own sentence for why:

> A deployment log records that something happened, and a change record records
> what it was *for*. Only the second can be evaluated. **A history without
> predictions cannot teach anything.**

### Generated, not written — except the one field that matters

Every field comes from git and the tree. The exception is the expected effect,
which is the point: it is the only field a machine cannot derive and the only one
that makes the record evaluable. It arrives as an `Expected-Effect:` commit
trailer, because trailers are already how this repository carries structured
commit metadata (`Co-Authored-By`, `Claude-Session`) and a prediction kept
anywhere else drifts from the commit it describes.

Enforced at **`commit-msg`**, not `pre-commit`: the trailer being checked does not
exist yet at the earlier stage.

### The tier is derived from paths, and the module says so

Chapter 6 sources "packages touched" from Chapter 1's package register, which
**does not exist** — ranked item 10, still open. `TIER_SOURCE = "path-prefix"` is
printed on every report and the docstring states it plainly, because a path table
silently substituted for the register would make item 10 look delivered. That is
the shape §E20 had to correct in §E5. Recorded as ADR 0011, including what would
constitute reversing it.

**Unknown is not safe.** An unclassified path is `unknown`, never `presentation`,
and `unknown` requires a prediction exactly as `core` does. Rule 2 where it costs
most: the alternative is that the first unclassified package added to this
repository is the one that ships unpredicted.

### Two defects the first version had, both found by running it

**`lstrip("./")` strips a character SET, not a prefix.** `.gitignore` became
`gitignore`, and `.github/workflows/ci.yml` would have become
`github/workflows/ci.yml` — a path matching no prefix, landing in the wrong tier
silently. Caught by a parametrised root-path test.

**The root fell through to `unknown`,** so editing `CLAUDE.md` demanded a
deployment prediction. Friction with no safety in it, and friction is how a gate
earns a bypass. Calling the whole root `presentation` would have been the
opposite error: `app.py`, `run.py`, `hopefx_engine.py` and `trader_full.py` all
live there and all start the trading path. Root prose is presentation; anything
else at the root is `core`.

`.github/` and `.pre-commit-config.yaml` are classified `core` on evidence rather
than instinct: CI is the control plane for every gate here, and §E20 found the
pre-commit hooks had never been installed, so seven ratcheted checks protected
nobody.

### And the gate that enforces gates could not see it

`scripts/gate_evidence.py` discovered hooks by matching `scripts/*.py` entries.
This hook runs `python -m deployment.change_records`, so **it was invisible**: the
ledger reported 24 gates before and after it was added, and `--check` passed.

Any gate written as a module rather than a script was silently exempt from Rule 1
— a hole in the census that every other gate's evidence depends on. Discovery now
matches `python -m <dotted.module>` too, but only for modules this repository
owns, since a `python -m` of a third-party tool is not a gate we can carry
evidence for. Adding the match immediately produced the block it should have
produced an hour earlier, and `tests/unit/test_change_record_gate_injections.py`
is what it then demanded.

That is the third time this session that adding something exposed a hole in the
machinery meant to catch holes — the ledger's TOML writer in §E22, the coverage
gate's single-file measurement in §E23, and now the gate census.

### One more dead control, one hook type over

`bootstrap_dev.py` ran `pre-commit install`, which installs only the `pre-commit`
hook type. The change-record gate runs at `commit-msg`, so a fresh clone would
have had it as a dead control from the day it shipped — §E20's defect, repeated
one hook type over. Both types are installed now.

### Measured

    change_records                                42 tests
    change-record gate injections                 15 tests
    gate_evidence.py                              48 gates · 48 proven · 0 unproven <!-- doc-metrics: historical, measured 2026-09-09 -->
    gate_evidence.py                              49 gates · 49 proven · 0 unproven
    adr.py --check                                11 records, all well formed
    docs_registry / docs_freshness / doc_metrics  0 blocking · 0 drifted

Run against real history: the §E23 commit reports `core` (it touches `risk/`) and
is correctly refused for stating no expected effect; the §18 commit reports `ai`
and is not.

### What this unblocks

Group 1 §16 (operational correlation — "what deployed just before latency rose"
is unanswerable without it), §21 (technical-debt forecasting, which needs
modification frequency per package) and §32 (outcome memory).

**Decision Governance is now complete**: ADRs for human design decisions, the
ledger for automated operational ones, change records for deployments, and one
prediction field running through all three.

### The owner chose warn over block, and the KPI is measured rather than met

Asked directly, the owner chose **warn** (ADR 0012). Implemented literally,
Chapter 6's 100% target would have refused 4 of this session's last 12 commits —
a real change to how the only committer commits, and the kind of interruption
that ends in a bypass. §E20 is this repository's own example of a gate switched
off rather than satisfied.

The objection to warning is real and the record does not pretend otherwise: a
gate that only warns is one people learn to scroll past. Three things answer it,
each asserted in the injection suite:

* the warning names the exact trailer to add, so acting is cheaper than ignoring;
* `CHANGE_RECORD_ENFORCE=1` blocks with no code change, so the policy is
  configuration and can be turned on in CI, on one branch, or permanently;
* `--report` measures the KPI, because **a warning whose effect is never measured
  is precisely what the objection is about**.

`validate()` is unaffected by the policy. It reports the problem either way — the
decision is about the exit code, never about the truth.

The first measurement, over this session's own commits:

    changes 12 · needing a prediction 5 · with one 1 · coverage 20%

A real starting number rather than a target met by force. `coverage` is **None**
when nothing in a range needed a prediction — a perfect score from an empty
denominator is the oldest fabricated metric there is, and this module refuses to
report one, the same rule the risk gate applies to data quality and the ledger to
confidence.

`docs/GATE_EVIDENCE.toml` now carries the caveat that this is the one gate in the
ledger that does not block by default. Twenty-five gates counted as blocking when
one is advisory would be the same fabrication the ledger exists to prevent.

## §E25 — The platform audit, and what it found (2026-09-09)

A full audit, measured rather than reviewed: 708,885 lines of Python across
1,882 files and 124,027 of TypeScript across 444 are more than anyone reads in
a session, and this repository carries enough instrumentation that reading the
gauges is the better audit. The sequence and effort estimates it produced live
in **`docs/ai/PROGRAMME_PLAN.md`**, which is living rather than dated — Group 3
item 14 is *tier the six dated audits*, and a seventh would grow the debt.

### What the instruments said

    backend tests        21,732 pass · 0 fail · 30 skipped
    frontend tests        2,809 pass · 0 fail  (154 files)
    CI gates                 14 of 14 pass
    gate evidence            48 gates · 48 proven able to fail · 0 unproven <!-- doc-metrics: historical, measured 2026-09-09 -->
    gate evidence            49 gates · 49 proven able to fail · 0 unproven
    security analyzer         0 findings
    invariant predicates    339 across 34 modules
    spec capabilities       233 rows · 233 live · 0 staged
    decision records         12, all well formed
    stated figures           16 · 0 drifted
    npm advisories            0  (frontend and dashboard)
    python advisories         6  across 3 packages
    TODO/FIXME markers        4  in 708k lines

### Three advisories, assessed for reachability rather than listed

None has a fix version. A CVE in a package nothing calls is a different problem
from one in the money path, so each was traced to a caller.

**`ecdsa` 0.19.2 — Minerva timing attack (P1, reachable).** Leaks the P-256
nonce and from it the private key; key generation, signing and ECDH all
affected. Pulled in by `hdwallet`, which `payments/crypto/address_generator.py`,
`payments/crypto/bitcoin.py` and `api/billing.py` use for BIP44/BIP84
derivation. That is the money path. Narrow in practice — the attack needs timing
observed across many derivations — but with no upgrade to take it is a decision
rather than a patch: accept with a recorded reason, move derivation off the
request path, or replace `hdwallet`.

**`chromadb` 1.5.9 — four CVEs including pre-auth RCE (P2, NOT reachable).**
Every one targets the ChromaDB **HTTP server**: the `/api/v2/tenants/…`
endpoints, cross-tenant authorization, `SimpleRBACAuthorizationProvider`.
`research/vector_store.py` constructs `chromadb.PersistentClient(path=…)` — an
embedded client — and no compose, k8s or helm manifest starts a Chroma service.
It is genuinely used (`brain/llm_agent.py`, `ml/rl_agent.py`,
`ml/signal_scorer.py`), so removal is not free. The control that keeps this
assessment true rather than turning it into folklore is a gate asserting no
`HttpClient` and no server.

**`nltk` 3.10.3 — model-path sandbox bypass (P2).** Caller-controlled model
paths escape the enforced root. Reached through `textblob` in
`news/sentiment.py`, where the paths are TextBlob's own corpora rather than
caller-controlled, so the precondition does not hold.

### The caller screen's 38 rows are mostly the screen working

34 of the 38 show `prod=1` — one production reference, which is the definition
site. Only the four §4 roll-ups show `prod=0`, and those were already
established as false positives: `layer_state` is called inside the module that
defines it. The screen is behaving exactly as its own output says it does. What
it lacks is not a fix but a narrower question, and the package register supplies
one.

### The finding that shapes the plan

**Six of the eleven outstanding constitutional invariants close from one build.**
INV-01 (purpose), INV-02 (inputs and outputs), INV-03 (owner — the only NEW
one), INV-04 (KPIs), INV-07 (versioning and lifecycle) and INV-14 (retirement
dependencies) are all per-subsystem declarations, which is what Group 2 Chapter
1's **package ownership register** is. It also retires ADR 0011's compromise,
records `hacklove340` as the accountable owner for the 75 formerly unowned T2
documents; subject-specific maintainers remain a separate open assignment. This
turns the caller screen's "inspect this" into "ask this person", and is the input Group 2 item 18 (debt
budget) and item 22 (`data/` ÷ `data_layer/`) both need.

Nothing else outstanding has that shape, which is why it is Phase 1 and why the
plan is ordered by dependency rather than by size.

### The estimate

**≈ 25.5 sessions of build, plus 2.5 blocked on owner decisions — call it 28**,
where a session is one complete slice: failing test, implementation, evidence,
documentation, commit. Phases 3 to 5 touch the trading path and telemetry and
carry ±50%; the governance phases ±20%. The full breakdown, per phase and per
item, is in the programme plan.

---

## §E26 — The frontend page audit: three finished features, none of them connected (2026-09-09)

Measured across all 70 page components in `frontend/src/pages`, 87 routes and
every component, by running counters over the tree rather than reading it.

> **Re-measured 2026-09-13.** Routes still count 87 in `App.tsx`. The page
> count is now **72**, not 70: `2be0c54c` (customer ticket UI) and `19ee7988`
> (operator console) each added one on 2026-09-10, the day after this section
> was measured. Every "of 70" figure below is therefore as-of 2026-09-09 and
> is left as measured — the derived counts interlock, and re-basing two of
> them would misreport the rest. Count with
> `find frontend/src/pages -maxdepth 1 -name '*.tsx' | wc -l` and
> `grep -cE '<Route[[:space:]]' frontend/src/App.tsx` rather than trusting
> either number. Both are scoped: top-level pages, and `App.tsx` only. A
> recursive page count returns 114 and a repo-wide route count 147; those
> measure something else and are not comparable to the figures here.

### What is sound, and should not be touched

87 routes, each wrapped in an `ErrorBoundary`. Four guard tiers compose
correctly — `AuthGuard` → `SubscriptionGate` (36 routes plan-gated by feature
key) → `AdminGuard` → `SuperAdminGuard`. 59 sidebar entries, **zero** pointing
at a route that does not exist. 62 of 70 pages issue real API calls. Settings
and SuperAdmin are decomposed into 45 focused `*Section` components.

Two of these were reported wrong on the first pass and corrected before
publication: a regex for `useQuery(` missed `useQuery<Type>({` and claimed 45
pages fetched nothing, and a route scan reported `/admin` unguarded when
`adminOnly()` wraps it in `AuthGuard` + `AdminGuard`. Rule 2 applies to audits
of the UI exactly as it applies to the engine.

### One root cause, three dead features

| Signal | Count |
|---|---:|
| Hardcoded hex literals in `frontend/src` | **3,564** (189 files) — 8,021 across 202 at the audit |
| …in `pages/` + `components/` alone | 7,340 (210 distinct) |
| `var(--…)` uses in `pages/` + `components/` | **58** |
| Inline `style={{…}}` blocks in `pages/` | 4,000 |
| `className=` in `pages/` | 1,010 |
| `dark:` variants in `pages/` + `components/` | **1** |
| `[data-theme="light"]` rules in any stylesheet | **0** |

Inline styles cannot participate in a cascade — they cannot respond to a
`[data-theme]` attribute, a media query, or a variable they do not name. From
that one fact:

* **The light/dark toggle is a dead control.** `ThemeContext.tsx` reads
  `prefers-color-scheme`, persists the choice and stamps `data-theme`;
  `AppearanceSection.tsx` offers light / dark / system; `tailwind.config.ts`
  declares `darkMode: ['class', '[data-theme="dark"]']`. Every part is correct.
  No stylesheet responds. Choosing Light saves a preference and changes nothing.
* **White-label branding cannot reach the product.** `WhitelabelAdmin.tsx`
  collects and sends a tenant's `primary_color`; the surface is 8,021 literals.
* **Five greys are doing "muted text"** — `#64748b` (673), `#94a3b8` (517),
  `#475569` (412) and more, the Tailwind slate ramp transcribed by hand.

**Closed this session:** `scripts/frontend_colour_ratchet.py` +
`docs/FRONTEND_COLOUR_DEBT.json`, wired into pre-commit and registered in
`GATE_EVIDENCE.toml` (48 gates, 48 proven; the unproven baseline is 0). The count may now only fall. <!-- doc-metrics: historical, measured 2026-09-09 -->
`GATE_EVIDENCE.toml` (49 gates, 49 proven; the unproven baseline is 0). The count may now only fall.

**The codemod was the owner's call and the owner made it, 2026-09-14.**
`scripts/frontend_token_codemod.py` retired 2,628 literals across 169 files —
every one byte-identical to a token, so nothing moved a shade in dark while the
light theme and the AI surface became reachable for all of them. 7,992 ->
5,355. It refuses to touch a canvas or chart-option call site, because `var()`
is resolved by the cascade and a canvas is not the cascade. Colours merely
*similar* to a token are still untouched and still owner's call: `#1e293b`
(569), `#334155` (532), `#475569` (441), `#0f172a` (306), `#3b82f6` (266) are
each doing more than one job, and picking a role for them is a decision per
call site rather than a substitution.

### The tests verify manifests the deployer does not use (DEPLOY-CHART, KS-SELFHEAL)

Found 2026-09-13 while closing F178/F98, by asking what `spec.source.path` says
instead of which directory the tests read.

Twenty-three passing tests cover `k8s/` and `deployments/k8s/`:
`HOPEFX_INVARIANT_MODE`, `DRIFT_BLOCK`, `STALE_MODEL_BLOCK`, the kill-switch
ConfigMap, its RBAC, the ServiceAccount the RoleBinding names. All correct.
`k8s/argocd-app.yaml` syncs **`helm/hopefx`**, which is neither tree.

| Control | `k8s/` | `helm/hopefx` (deployed) |
|---|---|---|
| `HOPEFX_INVARIANT_MODE` | `enforce` | **unset** → `monitor` |
| `DRIFT_BLOCK` | `true` | **unset** → `false` |
| `STALE_MODEL_BLOCK` | `true` | **unset** → `true` |
| kill-switch ConfigMap | present | **absent** |
| kill-switch RBAC + ServiceAccount | present | **absent** |

Defaults proven by execution: `invariants.enforcement._DEFAULT_MODE` is
`'monitor'`; `ml.inference_engine._DRIFT_BLOCK` is `False`. So the cluster
ArgoCD builds ran its constitutional invariants in observe-only, traded on
drifted models, and had no object for the kill switch's Redis-outage fallback to
patch — and `prune: true` **deleted** one applied by hand from `k8s/`.

Second, separately: layer 5 engages by a pod *patching* that ConfigMap, and
`selfHeal: true` exists to *"revert any manual changes made directly to live
resources."* The control of last resort was switched back off by the deployment
controller, every time it was engaged.

**Closed this session.** `helm/hopefx/values.yaml` states all three keys;
`helm/hopefx/templates/kill-switch.yaml` ships the ConfigMap, ServiceAccount,
Role and RoleBinding at the same least privilege as `k8s/`; and
`k8s/argocd-app.yaml` exempts that ConfigMap's `/data` from self-heal. Seven
assertions fail on the pre-fix tree. The new suite reads `spec.source.path`
rather than naming a directory, so repointing ArgoCD moves the assertions with
it instead of silently emptying them.

### Emoji as icons — the same shape, capped the same way (F175)

The plan recorded this as done for `frontend/src`: *"no source file carries
emoji"*. Measured 2026-09-13: **1,389 across 145 files**, concentrated exactly
where icons live — `PlatformConfiguration.tsx` 136, `SystemReliabilitySection.tsx`
62, `Settings.tsx` 52.

Measured again 2026-09-14: **772 across 129 files**. The 629 that sat in an
`icon=` attribute or an `icon:` field — the positions where the glyph IS the
interface — are Lucide components now. What remains is prose, copy and test
fixtures, where an emoji is text rather than an icon and replacing it would
change what the product says. `python scripts/frontend_emoji_ratchet.py --check`
is the current figure; these two are snapshots.

`navConfig.ts` already carries the reasoning, written when the *sidebar* was
converted (F170): emoji cannot inherit `currentColor`, so they ignore theme,
hover and disabled state; they render differently on every OS; a screen reader
announces them literally. The sidebar was fixed and nothing carried the fix
outward — the same "correct fix connected only where the defect was found"
shape as the Sortino and staleness findings above.

**Closed this session:** `scripts/frontend_emoji_ratchet.py` +
`docs/FRONTEND_EMOJI_DEBT.json`, wired into pre-commit and registered in
`GATE_EVIDENCE.toml`. The count may only fall.

`CommandPalette.tsx`'s 60 went with it, and they were the symptom rather than
the defect. It hand-maintained fifty navigation entries directly beneath its own
`import { NAV_ITEMS }`, and the duplicate had drifted: `Dashboard` pointed at
`/home` (a redirect since F209), `2FA Setup` pointed at `/2fa` which is not a
route at all, `/system-status` and `/system-reliability` were pre-rename paths,
and eleven pages added to the sidebar since — AI Assistant, Strategy Builder,
Transparency, News & Sentiment, Support, Academy, Upgrade Plan, Observability,
ML-Ops, AI Core, Support Console — were never offered. It now derives from
`NAV_ITEMS`, applies the sidebar's own role filter, and renders that config's
Lucide components.

Converting the remaining 145 files is a codemod and **owner's call** — see §A.

### Pages that cannot report their own failure

* **59 of 62 data-wired pages carry no staleness signal.**
  `hooks/useDataFreshness.ts` was built for audit F1-01 and adopted by exactly
  the three pages that audit named: Watchlist, RiskCalculator, TradeJournal.
  This is the same shape as the Sortino defect closed the same day — a correct
  fix connected only where the defect was found.
* **43 genuinely silent `catch` blocks across 22 pages.** (A first count of 90
  across 32 was wrong: the detector did not recognise `setAddressError` and
  `setErr` as surfacing.) Worst: `CryptoCheckout.tsx` payment-status poll —
  **closed this session**, it now degrades visibly after three consecutive
  failures while continuing to poll. That makes four pages of sixty-two.
* **Nine wired pages have no error path**; three have no loading affordance.
  Including `AutoHealDashboard` — a page about the platform noticing its own
  faults, which does not notice its own.

### Accessibility

138 `aria-*` and 51 `role=` across 392 buttons; **43 of 70 pages carry
neither**. Only seven real toggles exist in the whole page tree — most of what
reads as a switch is a styled button, so a screen reader gets no on/off state.
`prefers-reduced-motion` is respected in 10 places and focus styling appears
224 times; both should be kept.

### Remaining, in order

| # | Move | Buys | Size |
|---|---|---|---|
| 1 | Map the 210 hex values onto the 12 tokens; add a `[data-theme="light"]` block | Light mode works; white-label reaches the product; pages stop drifting. One change, three features revived. **Owner's call — see §A.** | 2–3 sessions |
| 2 | Spread `useDataFreshness` to the other 58 pages | No page claims data is live while its loads fail | 2 sessions |
| 3 | Error and loading states for the nine and the three | Start with `AutoHealDashboard` | 1 session |
| 4 | Real `role="switch"` toggles, then ARIA on the 43 bare pages | Perceivable state for keyboard and screen-reader users | 1–2 sessions |

### The rule this audit produces

Every finding here is one defect wearing different clothes: something built
correctly and then not connected to the surface it was built for. The theme
system. The white-label colour. `useDataFreshness`, at three sites of
sixty-two. The Sortino fix, at two call sites of eight.

**A fix is not finished until you have counted the other places with the same
shape.** That is one grep, and it would have caught every item above at the
time it was introduced rather than today.

Report: https://claude.ai/code/artifact/dffb0262-46cc-48bb-acf8-e9ce45077d9d

---

## §E27 — Money that did not conserve, and a backtest that could see tomorrow (2026-09-10)

Two money defects and one backtest defect, each reproduced by execution before
it was touched and re-run after.

### The sub-account transfer created and destroyed money

`api/accounts.py` computed each side of a movement with its own `round(x, 2)`:

    new_src_bal = round(src_bal - req.amount, 2)
    new_dst_bal = round(dst_bal + req.amount, 2)

Two independent roundings of two independent floats, so the two results were
under no obligation to sum to what went in. Measured:

    src=10.125 dst=20.125 amt=5.00  ->  30.250 becomes 30.240   a cent destroyed
    src=33.335 dst=66.665 amt=1.00  -> 100.000 becomes 100.010   a cent created

`round` is also ROUND_HALF_EVEN, the wrong tie-break for money. Sub-cent
balances are reachable: `initial_balance` is a plain float with no cent
constraint. This violates "No Hidden Capital" in `invariants/constitution.py`.

Fixed: `Decimal(str(...))` at the boundary, the amount quantised **once** with
ROUND_HALF_UP, and that same Decimal applied to both sides with no second
rounding — so conservation holds by construction. A reconciliation check now
**refuses the write** if the totals ever disagree; it is unreachable today and
exists to catch a future edit that reintroduces a `round()`. The response
reports what moved, not what was asked for.

### Two marketplaces split revenue the same way, and disagreed with each other

Counting the other places with the same shape — the rule §E26 produced — found
`social/marketplace.py:92` and `monetization/marketplace.py:1029`. Both split a
purchase with two independent roundings, and on the same sale they disagreed:

    price=12.575  ->  social 12.570 (-0.005)   monetization 12.580 (+0.005)

Both now route through one quantise-then-subtract rule, with a test pinning
that they agree — a creator's payout must not depend on which code path sold
the strategy.

**A correction worth recording:** the first version of that test asserted
`fee + payout == price` and failed against a *correct* implementation. A
sub-cent price cannot be charged, so the split has nothing to conserve against;
what must hold is that it sums to the **charged** amount. The test was wrong,
not the fix, and the reasoning sits in the file rather than the assertion being
quietly relaxed. This differs from the transfer deliberately: there the
sub-cent values are stored balances, which are real and must not be restated.

### The backtester handed every strategy the complete future

`backtesting/engine_config.py` — the canonical engine — built its price
snapshot correctly, masked `df["timestamp"] <= timestamp`, and then called:

    strategy.generate_signals(timestamp=timestamp, prices=current_prices, data=all_data)

`all_data` is every symbol's **complete** frame, future bars included. Thirty
lines above, the engine constructed the control designed to catch exactly this:

    # Initialise the BacktestBarGuard to catch any strategy that tries to
    # peek at future bars during the simulation loop.
    _bar_guard = BacktestBarGuard(_all_ts)
    logger.debug("BacktestBarGuard active: %d timestamps", len(_all_ts))

`_bar_guard` was never referenced again — F176, a control that exists, reads
correctly, logs that it is active, and never runs. Its failure path logged at
DEBUG, so a run that could not even build the guard looked identical to one
that could.

Measured over 120 bars, with harness liveness asserted first (the first two
harnesses were themselves broken — one never awaited the coroutine, one let the
engine load its own empty data, and each reported zero peeks while exercising
nothing):

    engine actually ran       : True        strategy was called: 120 times
    read a FUTURE bar         : 119 of 120
    first peek                : at 2024-01-01 00:00 it read close=1997.94
                                from a bar that had not happened
    guard raised              : NO

After: **0 of 120**, with the strategy still called 120 times.

Fixed structurally rather than by trusting strategies: the engine now slices
each symbol to `timestamp` and passes that view, so there is no future to read.
The slice is a `searchsorted` plus an `.iloc` view, which also replaced an
O(bars x rows) boolean mask per symbol per bar. The guard is kept as the second
line, `lookahead_protection` records which defence was in force (`"not_run"`
until a run sets it — an unmeasured value is absent, never best-case), and the
build failure now logs at WARNING.

`backtesting/engine.py` had the same dead-construction shape with
`FeatureTimestampGuard`, though its `no_lookahead_context` around the strategy
call is a real live defence. The guard is now reachable as
`engine.feature_guard` rather than a local that nothing read. `enhanced_engine.py`
passes one tick at a time and `multi_symbol_backtest.py` has no strategy
callback, so neither had the hole — checked rather than assumed.

**Why this ranks above the rest of the backlog:** look-ahead is the one backtest
defect that makes every other number meaningless, because a strategy that can
see the next bar can be arbitrarily profitable. Every backtest run before this
commit was capable of it, whether or not any strategy took the opportunity.

---

## §E28 — Three controls that could not fail, and a regression I shipped (2026-09-10)

### The ChromaDB CVE acceptance was prose

`.trivyignore.yaml` suppresses four chromadb CVEs — CVE-2026-45829, 45830,
45831, 45833, two of them **pre-authentication code injection** — on one stated
ground: this platform runs the embedded `PersistentClient` only, so there is no
listener and no pre-auth request path. The acceptance says so itself:

    This acceptance stops holding the moment anyone runs chroma as a server or
    points the client at a remote host.

Nothing was checking that. The suppression was true when written and one line
in an unrelated pull request away from being false, with the CVEs staying
suppressed either way.

**Closed:** `scripts/ci/gate_chroma_embedded_only.py`, a CI job, and the 27th
row in `GATE_EVIDENCE.toml`. Six injected violations are each refused —
`HttpClient`, `AsyncHttpClient`, a chroma compose service, `uvicorn
chromadb.app`, `Settings(chroma_server_host=…)`, `CHROMA_SERVER_HOST` in an env
file — and three negative cases prove it does not cry wolf. Python is parsed
with the AST rather than grepped, because a comment describing the ban is not a
violation and the repository has already had a checker that read prose as
source (F255). It fails closed: scanning zero files exits 1.

### Calibration was measuring whether a file existed

`ml/inference_engine.py` fed `ModelQualityGate` this:

    calibration_score = 1.0 if self._calibrator is not None else 0.0

A loaded-but-badly-fitted isotonic calibrator scored a perfect 1.0 and cleared
any `MIN_CALIBRATION`; a well-calibrated raw model scored 0.0 and failed every
threshold above zero. The engine's own docstring said as much and named the
fix.

**Closed:** `ml/calibration_metrics.py` computes Brier and Expected Calibration
Error on held-out predictions and reports `calibration_score = 1 - ECE`, the
[0, 1] form the gate already takes. `ml/train_advanced.py` measures it on the
OOS set it already has — `proba` against `y_oos` — and writes
`saved_models/calibration_report.json`; the engine reads it back. Proven end to
end by execution:

    no report on disk    -> None    (unmeasured; the gate fails closed)
    calibrated model     -> 1.0000  (ECE=0.0000)
    says 98%, right half -> 0.5200  (ECE=0.4800)

Under the old code both models scored 1.0. Every unmeasurable path returns
`None`, never a flattering default: too few samples, nothing finite after
dropping NaNs, or single-class held-out data. A training run that cannot
measure deletes the report rather than writing a placeholder.

### Two operator endpoints reported success for work that did not happen

Found by raising coverage on the two superadmin modules (#13) — `ml_ai.py` 55%
and `system_health.py` 30%, i.e. most of two operator-facing surfaces had never
been executed by a test. Writing the tests found three live defects:

* **`POST /system-health/jobs/{id}/run` returned 200 for a job that does not
  exist**, with the note "Scheduler not available — job queued". Nothing queued
  anything, and the note blamed a scheduler that was running fine. Now 404 for
  an unknown job, 503 when the scheduler is genuinely unreachable, and the
  message says plainly that nothing was scheduled.
* **`DELETE /system/api-keys/{id}` returned `{"ok": true}` for a key it never
  touched** — and also when Redis was absent entirely, because the whole block
  sat behind `if rc:` and fell through to the same success. "I revoked that
  key" is a security claim that has to be true. Now 404 when no key matched,
  503 when the store is unreachable, and the count of keys actually revoked is
  returned.
* **`GET /ml/rl/status` leaked the absolute server path** —
  `/home/<user>/HOPEFX-AI-TRADING/ml/saved_models/rl` — naming the deployment
  account, install root and directory layout in an API response. Now
  repo-relative.

Coverage after: `ml_ai.py` 55% → 62%, `system_health.py` 30% → 70%. Both remain
recorded debt with better numbers rather than being declared done.

### A regression I shipped, found by the baseline run

Commit `a4eec54` (the F120 Sortino completion) changed
`risk.advanced_analytics.calculate_sortino_ratio` to return a finite 0.0
instead of `inf`, and updated the test asserting the old behaviour in
`tests/unit/test_advanced_risk_analytics.py`. A **second** file,
`tests/unit/test_risk_advanced_analytics_cov.py`, asserted the same thing and
was missed, so the branch shipped red and stayed red until a clean-worktree
baseline run surfaced it.

That is the same shape as the defect the commit was fixing — a change applied
at one of two sites — and it is recorded here rather than quietly corrected,
because the rule §E26 produced ("count the other places with the same shape")
evidently applies to tests as well as to code. Fixed, and a repository-wide
grep confirms no other test asserts the old `inf`.

**Method note.** The working tree showed six failures and the clean HEAD
baseline showed one, with the two sets disjoint and every one of the six
passing in isolation. Diffing failure *sets* rather than counts is what
separated one real regression from five order-dependent flakes; comparing the
counts alone would have suggested the changes broke five things.

---

## §E29 — Feed failover: what existed, and the half that did not (2026-09-10)

Asked for by the owner as "AI supplies the feed when the feed is down". The
answer has a hard no in it and a real feature next to it, and both are recorded
here because the no is the more important half.

### The refusal, stated once

**An LLM must never generate a market price.** A generated XAUUSD quote is
indistinguishable from a real one — right magnitude, right volatility, right
decimals — and it flows into position sizing, VaR, stop placement and an order.
Every defect this programme has removed is a value nothing measured presented as
though something had; a fabricated price is that defect with the largest
possible blast radius. No configuration flag, no "emergency only" mode.

Where AI genuinely helps at the feed layer: reasoning *over* real data —
instrument specs, symbol mapping, explaining why a feed degraded, news and
geopolitical context. Not manufacturing the number.

### What was already built (verified, not assumed)

* `data_layer/feeds/gold/manager.py` — six providers (GoldAPI, Metals.dev,
  Yahoo, Metals-API, MetalpriceAPI, CommodityPriceAPI) in priority order, a
  circuit breaker per feed, confidence-weighted cross-source consensus, Redis
  pub/sub, Prometheus.
* `MarketDataOrchestrator.get_latest_tick()` — refuses a cached tick with no
  `source` rather than labelling it with a fabricated origin; discards one that
  is stale **or** future-dated; returns `None` rather than a price it cannot
  stand behind; no longer answers a non-gold symbol with the gold price.
* Production constructs it: `MarketDataOrchestrator.start()`, line 476.

**A correction worth recording:** the first trace said `GoldFeedManager` was
constructed only by a validation script and was therefore dead. That was a
truncated grep — `head -10` cut the orchestrator's two matches. The chain is
wired. Same failure mode as the frontend audit's first pass, and caught the
same way: by checking the measurement before reporting it.

### What did not exist, and now does

When every source is down, work still arrives — a signal fires, an operator
clicks, a scheduled rebalance comes due — and the only answers were `None` and a
log line. An outage left no trace beyond an absence of trades, which looks
exactly like a quiet market.

`data_layer/outage.py`:

* **`FeedHealth`** — healthy / degraded / outage, the age of the last tick, how
  many providers answer. Two inputs, neither sufficient alone: a fresh tick with
  every provider dead is an **outage that has not surfaced yet**, and calling it
  healthy is how an operator learns about an outage from a customer. `age_s` is
  `None` when no tick has ever arrived, never `0.0` — a zero age reads as
  perfectly fresh, which is the worst possible reading of "we have never had a
  price".
* **`DeferredWorkQueue`** — bounded, so an outage cannot become an
  out-of-memory incident. Overflow drops the **oldest** (during a long outage
  the newest intents are formed against the most recent known price) and counts
  every drop.
* **`FeedOutageSupervisor`** — returns held work **only on the recovery edge**,
  never on every healthy observation, which would replay it forever.

**The rule that shapes all of it: a deferred trade action is never replayed
automatically.** The market moved. An intent formed against a pre-outage price
is not valid after it — acting on it is serving a stale tick one layer up, with
an order at the end. The module has no broker, no OMS and no execute path;
`drain()` returns data carrying each item's age and the price context believed
at deferral, and the caller re-decides. A test asserts the surface stays free of
`execute`/`submit`/`send`/`on_drain`, because that callback is the tempting
future edit that turns a forty-minute-old signal into a live order.

An item past `FEED_REPLAY_MAX_AGE_S` (default 300s) comes back **marked
expired, not dropped** — an expired intent is evidence a signal fired and
nothing happened.

Wired into `MarketDataOrchestrator._observe_feed_health()`, called on **both**
the success and the empty path of `get_latest_tick` — a supervisor that only
hears about successes cannot notice an outage. Exposed at
`GET /api/data-layer/feed-status` (JWT), which is the source of truth the 59 of
62 frontend pages carrying no staleness signal (§E26) should read.

Proven by execution on the real orchestrator method, not only in tests:

    before any observation : outage  | age_s: None
    after an empty read    : outage  | outage_since recorded
    deferred while down    : 2
    after recovery         : healthy | pending: 0, handed back for re-decision
    queue surface          : as_dict, defer, drain, dropped, pending
                             — no execute, no submit, no broker

### Still open at this layer

* Failover covers **gold only**. A non-gold symbol gets `None` rather than a
  chain — correct (better than a wrong price) but not covered.
* **Signal-engine outage deferral is wired on 2026-10-06.** When the
  scheduled signal cycle cannot obtain valid market data it records a
  `signal_tick` evaluation request through the data-layer public surface.
  The payload carries no direction, order id or approval state, so recovery
  cannot replay a stale trade; the normal next cycle re-decides on fresh data.
  Other schedulers still need explicit integrations if they create work while
  the feed is unavailable.
* **Frontend feed-status is now wired.** The Status page reads
  `/api/data-layer/feed-status` and shows the server supervisor's
  healthy/degraded/outage state, source count, valid-tick age, outage start and
  deferred/dropped work. This is displayed separately from browser WebSocket
  status because transport liveness and provider health are different facts.

---

## §E30 — The emergency halt reported success for a halt that did not happen (2026-09-10)

`POST /superadmin/nuclear/halt` is the control of last resort — the thing a
superadmin reaches for when the platform must stop trading now. It ended in an
unconditional:

    return {"ok": True, "kill_switch_active": True, "reason": reason}

**Four separate paths reached that line having halted nothing:**

| Path | What happened | Why it was invisible |
|---|---|---|
| No kill switch resolved | `if ks is not None:` skipped the entire activation block | Response still said `kill_switch_active: True` |
| Activation raised | `except` logged at ERROR, then fell through | The ERROR was correct; the response was not |
| Cross-pod propagation failed | `except Exception: pass` on the Redis write every other pod reads | **The local halt worked, so nothing looked wrong** — the rest of the fleet kept trading |
| No Redis client at all | `if rc:` skipped it | Silent |

The third is the dangerous one. An operator hits emergency stop during an
incident, this pod halts, Redis is down, every other pod keeps filling orders,
and the response is a green tick.

On top of that the halt banner was fired as a bare
`asyncio.create_task(...)` whose result nobody held. The event loop keeps only a
**weak** reference to a task, so CPython may collect it before it sends — and
the failure path logged at `logger.debug`, which is off in production. A halt
nobody was told about left no trace. That is `hopefx-dead-controls` sub-shape 4
verbatim, and the same family as F248.

### What it does now

Each leg reports its own outcome and the response carries them:

    everything works            HTTP 200  ok=True   legs={local: activated, propagation: written, broadcast: sent}
    redis down (fleet trading)  HTTP 200  ok=False  legs={local: activated, propagation: failed: ConnectionError, ...}
                                  ! The halt did NOT propagate to other pods. Halt them
                                    directly before assuming trading has stopped.
    switch wedged               HTTP 200  ok=False  legs={local: failed: RuntimeError, propagation: written, ...}
    no switch, redis ok         HTTP 200  ok=False  legs={local: no_switch, propagation: written, ...}
    NOTHING halted              HTTP 500  "EMERGENCY HALT FAILED — nothing was halted.
                                           Stop trading manually."

`ok` is true only when both the local switch and the cross-pod propagation
succeeded. `kill_switch_active` is true when *anything* was halted, so a partial
halt is neither a lie nor a false alarm. Total failure is a **500** — a 200
there would be the worst possible answer.

The broadcast is now awaited with a 2s timeout through
`_broadcast_or_report()`, which holds a strong reference in `_BACKGROUND_TASKS`,
returns a delivery status, and logs failures at ERROR naming what nobody was
told. `nuclear_resume` is held to the identical standard: a resume that clears
this pod but not Redis leaves the fleet halted while the operator believes
trading is back, and they find out from a fill that never arrives.

### Method note

Twelve tests, nine red before the fix (the three that passed were the
happy-path ones — the machinery worked, the *reporting* was the defect). Before
committing, the neighbouring suite `test_superadmin_nuclear_controls_resolution.py`
was run deliberately to check whether it encoded the old behaviour. It did not.

That check happened **first** this time. Three earlier commits in this
programme changed a behaviour and were caught later by a full run or a baseline
because a second test file asserted the old contract — the Sortino `inf` (two
files), the calibration presence signal (three tests), and the generated API
doc. Looking before changing costs one command; finding out afterwards costs a
red branch.

---

## §E31 — The AI was dead without an API key (2026-09-10)

Owner requirement: *"our local model should be our primary model, so our AI can
be active if an API token is not available — it should not be waiting for a key
before it activates. If a key is dictated it can switch."*

Measured first, with every provider credential unset:

    credentialed providers : []
    embedding    chain=['openai', 'google']                 answerable legs=0
    fast         chain=['anthropic', 'anthropic', 'google'] answerable legs=0
    reasoning    chain=['anthropic', 'openai', 'google']    answerable legs=0
    vision       chain=['google', 'anthropic']              answerable legs=0

**All four roles resolved to chains that could not answer.** `ai/local_model.py`
— which the owner had already required to start with the application — was
running on the box and was in no chain, because the policy read *"local
inference is optional and never a primary"*: it joined only when a superadmin
set `llm_local_enabled`, and then last.

### What changed in `ai/gateway/chain.py`

Local now joins four ways, in descending order of deliberateness:

| Route | Effect |
|---|---|
| `llm_local_only` | The exclusive privacy mode. **Unchanged** — a ceiling, not a preference |
| `llm_local_first` | Local leads; hosted legs remain behind it as fallback |
| `llm_local_enabled` | Appended last (the pre-existing behaviour) |
| *automatic* | Leads when **no leg in that role's chain** is credentialed |

Plus: a ready local runtime is now reachable as a last resort in every chain,
not only when `llm_local_enabled` was set. A deployment that never touched that
setting used to lose the AI entirely the moment its providers went down.

Automatic promotion is a **floor, not a preference**. A credentialed hosted
provider keeps the lead, so a deployment paying for a frontier model is never
quietly downgraded because ollama happens to be up — that is the owner's "if a
key is dictated it can switch". The check is per-role rather than global, which
is more precise than it first appears: with only an `ANTHROPIC_API_KEY`, the
`embedding` chain (`openai`, `google`) genuinely cannot answer, so local
correctly leads *that* chain while `reasoning` still leads with Anthropic.

### The trap this could easily have become

`providers.local_inference_enabled()` returns `is_credentialed("ollama")`, and
"credentialed" for ollama means `OLLAMA_BASE_URL` is a **non-empty string**.
Promoting on that evidence would have replaced a chain that cannot answer with
one that cannot answer *and claims it can* — strictly worse, because the caller
stops looking for the real problem. `ai/local_model.py::is_ready()` probes, and
`chain._local_is_ready()` calls it; a probe that raises is not-ready, and says
so. Two tests pin it, one of them by patching `local_inference_enabled` to True
while the probe says False and asserting local is **not** promoted.

An automatic promotion logs at WARNING naming the role and saying capability is
materially lower — a local answer must never quietly pass for a frontier one.

### Method note

The first version of the probe test read `inspect.getsource(_local_is_ready)`
and asserted the string `local_inference_enabled` was absent. It failed —
because that function's docstring *explains* why it does not use it. A checker
that reads prose is not reading code; this repository has had that defect
before (F255), and it is no better in a test than in an analyzer. Rewritten to
assert behaviour.

Before committing, every test touching `resolve_chain` / `LOCAL_PROVIDER` /
`llm_local` was run to check whether any encoded the old "never a primary"
policy. None did — 106 pass.

---

## §E32 — What the operator has actually looked at (2026-09-10)

Owner requirement: everything on the AI Core page should run in the background
and surface itself — *"pop it up or ask if operator want to check, or if it been
a while you have check it, or operator haven't request for it at all."*

Three of the four pieces already existed, and they are good:

| Piece | Where |
|---|---|
| Background observation | `ai/awareness/watchers.py` — departments notice on their own and raise proposals. Structurally unable to act: no tool-bus import, and `Observation` has no field that could express one |
| When the AI may interrupt | `ai/notify/policy.py` — quiet hours, sleep mode, dedup, rate limits, with a hard floor: a CRITICAL notification is never suppressed, enforced by `decide()` returning before any suppression path exists |
| Whether anyone is looking | `frontend/src/hub/attention.ts` — tab visibility, focus, idle time, no camera; "unknown is not away" |
| **What has been looked at** | **Did not exist.** A grep for `last_reviewed` / `unseen` / `acknowledged_at` across `ai/`, `api/` and `frontend/src` returned one hit, and it was a comment |

So *"it has been a while since you checked this"* was a sentence the platform
could not say.

### `ai/awareness/reviewed.py`

Eight declared surfaces — drift, calibration, risk limits, feed status, the AI
proposal queue, the audit trail, the decision ledger, open positions — each with
a label, a stated cadence, and a one-line reason it matters. **Declared, not
discovered:** a registry that guessed from routes would raise "you have not
looked at /api/health lately", and noise is how a notification channel dies.

### The honesty problem the design turns on

"You have never reviewed this" is a claim about a person, and it is only as good
as the memory behind it. A store that lost its contents on restart would report
every surface as never-reviewed, and the AI would greet an operator who reads
the drift report daily by telling them they have never opened it. Say that once
and they learn to ignore the mechanism entirely.

So the store declares whether it survives a restart, and the state carries it:

    durable store, no record   -> "never"    (a fact about the operator)
    volatile store, no record  -> "unknown"  (a fact about the store)

`due_for_review()` returns **nothing at all** from a volatile store, so the
first thing an operator sees after a deploy is not a list of things they are
wrongly told they have neglected. `get_tracker()` falls back to an explicitly
non-durable `InMemoryReviewStore` rather than to a volatile store that claims
durability.

That is Rule 2 — an unmeasured value is absent, never best-case — pointed at the
person using the platform rather than at a price.

### Cadence is declared, never assumed

A surface with no stated cadence cannot be overdue and is not fresh either; it
is `no_cadence`. `open_positions` is deliberately in that state: being "overdue"
on it would mean the operator had stopped trading. Inventing a default would
manufacture urgency about something nobody said was urgent — the same defect as
inventing a data-quality score.

### It reports; it does not act

Same rule as `Observation`. The module has no notifier, no route opener and no
scheduler — a tracker that could act would be a scheduler with an opinion about
your attention. It states a fact and `ai/notify/policy.py` decides whether that
fact is worth interrupting anyone for. A test asserts the surface stays free of
`execute`/`send`/`notify`/`open`/`act`/`trigger`/`run`.

Exposed as a read on the AI Core surface and a write on the notifications one:

    GET  /api/ai-core/review-status
    POST /api/ai-notifications/reviewed/{surface_id}

The split is deliberate and was enforced by a test rather than remembered. The
first version put both on `api/ai_core.py`, and
`tests/unit/test_ai_core_surface.py` refused it: *"the AI Core read surface
exposes ['POST']"*. That router is **read-only by construction** — a property
worth keeping, so the write moved to the router that already accepts
acknowledgements rather than the contract being relaxed to fit. The same test
also required the new GET to carry a capability row in `ai/policy/roles.py`.

An unregistered id is a 404, not a silent no-op: a typo that returns 200 makes
the surface it was meant for look permanently neglected.

### Review-reporting follow-up — 2026-10-06

The AI Hub now reports a review when the operator focuses a workspace surface
whose stable `key` exactly matches one of the declared reviewable-surface ids.
It does not infer from free-text panel meaning, and a tracking request failure
does not break the Hub. The write remains on
`POST /api/ai-notifications/reviewed/{surface_id}`; the AI Core read router
remains read-only.

This closes the previous "nothing calls mark_reviewed()" wiring gap for Hub
surfaces that carry a declared review key. Other product pages still need an
explicit stable mapping before they may report a review; they must not guess
from route names or labels.

---

## §E33 — A support desk with a floor, and the test that could not prove it (2026-09-10)

The owner asked for a support surface where the AI engages, issues reach a
human, the operator can watch in real time and take over, and *"different AI in
different aspects of any question"*.

**Half of that already existed and nothing used it.** `ai/departments/` holds
eleven specialists — research, markets_execution, risk_compliance, data_ops,
news_intelligence, system_ops, platform_engineering, memory_ops,
notification_ops, vision_ops, voice_interface — each delegating to code that
already exists and returning `available: False` rather than a number it did not
get. What was missing was the customer-facing flow around them: nothing routed a
question to a specialist, and nothing decided when a person had to be involved.

### What was built

`support/triage.py`. One decision and only that decision: **who** should handle
a question, and **whether a human must**. It cannot answer and it cannot act —
no broker, no OMS, no mailer, no refund path — and a test asserts the surface
stays free of `send`/`reply`/`execute`/`place_order`/`close_position`/`refund`,
because a triage module that could also reply is one edit away from replying to
something it should have escalated.

The safety property is a **floor**, not a threshold:

> Some categories always reach a human, whatever the AI's confidence.

Financial advice. Anything touching an account, a balance or a withdrawal. A
complaint or legal notice. A suspected security incident. Not "escalate when
unsure" — *always*, because "unsure" cannot catch the case that matters: an AI
that is wrong **and** certain. Two of those are not obviously support
questions and are worth naming: *"should I buy gold?"* is regulated advice this
platform is not licensed to give, and *"someone logged into my account"* needs a
person within minutes — an AI that answers it helpfully has delayed the response.

Enforced the way `ai/notify/policy.py` enforces its CRITICAL floor: structurally.
The escalation decision returns before any auto-answer path is reachable,
`TriageResult` carries no field that could turn it off, and an escalated result
carries `suggested_reply=None` so no UI can send a draft for a ticket meant for
a person. Routing is declared in `DEPARTMENT_ROUTES` and a test asserts every
target exists in `ai.departments.DEPARTMENTS` — a route to a department nobody
built is a dead end discovered at 3am by a customer. A question matching nothing
goes to a human with `department=None`, not to a plausible default: guessing
"probably research" is Rule 2 at the support desk.

### The finding: twenty tests that could not fail

The first version of the floor suite asserted `needs_human is True` and nothing
more. Running the counterfactual — turning the floor into a threshold, `if hit
is not None and confidence < MIN_CONFIDENCE` — left **36 of 37 tests green**.

They passed for the wrong reason. With the floor disabled, "withdraw my balance"
matches no *category* either, falls through to the unroutable branch, and
escalates from there. The suite was measuring "these phrases do not route
anywhere", not "the floor caught them".

That is the F176 shape — a measurement that cannot fail — and it is no better in
a test file than it was in `invariant_coverage.py`. Two changes fixed it:

* each case now names the **category** the floor must attribute it to, so an
  escalation arriving from any other branch fails; and
* a `MIXED` set holds questions that *also* match a routable category — *"should
  I close my position, my drawdown is nearly at the limit"*, *"my order was
  rejected and I want a refund"*, *"the price feed was frozen so I am reporting
  you to the regulator"*. Without the floor those reach a department and get
  answered by an AI.

Same counterfactual against the strengthened suite: **36 failed, 16 passed**.

### A second finding, from a test reaching for a constant

`support/__init__.py` re-exported the `triage` *function* under the same name as
the `triage` *module*, so `import support.triage as mod` returned the function —
`import a.b as c` resolves `b` as an attribute of `a` before falling back to
`sys.modules`. The test hit `AttributeError: 'function' object has no attribute
'DEPARTMENT_ROUTES'`, which reads like a typo rather than like a package that
overwrote its own name. The package no longer re-exports the callable; a test
asserts `support.triage` is a module.

`support/` is at **100% statement and branch coverage**, 57 tests.

### Still open — the desk is one decision, not a desk

Named rather than implied:

* **No ticket model.** Nothing persists a conversation, its state, or its
  history. Triage returns a decision and forgets it.
* **No operator queue.** Nothing collects escalated tickets for a person to
  work, and nothing assigns or claims them.
* **No real-time handoff.** The owner asked to watch in real time and take over;
  there is no channel, no presence, and no takeover.
* **No UI.** Per CLAUDE.md, an operator surface of this size needs a
  `flow-prototype` approval pass before production implementation — that is the
  owner's call to make, not one to take unilaterally.
* **Nothing calls `triage()` yet.** It is reachable and tested; no endpoint or
  agent invokes it. The same gap as `mark_reviewed()` in §E32 and
  `supervisor.defer()` in §E29 — a built control with no caller is exactly the
  defect class this programme keeps removing, and it is recorded here so it is
  not mistaken for finished work.

---

## §E34 — The ticket the AI cannot close (2026-09-10)

§E33 built the decision and named what was missing: no ticket model, no operator
queue, no handoff. This is the store, and it exists mostly to make two refusals
possible.

**An escalated ticket cannot be resolved by the AI.** The floor in triage is
worth nothing if the thing it escalated to can be marked resolved a moment later
by the same AI it escalated away from. `resolve(actor=Actor.AI)` on a ticket
whose `needs_human` is set returns `Outcome(allowed=False, reason=...)` — the
shape `invariants/enforcement.py` uses, where the caller reads whether it was
allowed. A transition that logs and proceeds is the F176 shape.

**Two operators cannot claim the same ticket.** The second claim is refused and
*names the holder*: "someone else has it" is not something the second operator
can act on at 3am. Re-claiming your own ticket is not an error, because a
refreshed page must not read as a conflict.

Around those: `needs_human` is sticky (a customer who mentions a withdrawal and
then changes the subject has not made the ticket safe to auto-close), the queue
is oldest-first (newest-first starves whoever has waited longest), a customer
reply reopens a resolved ticket rather than requiring a new one, and only the
holder may release.

`first_response_at` is nullable with **no default**, in the model and in the
migration. NULL means nothing has responded. A column stamped at creation would
report a desk answering every ticket instantly — Rule 2, at the support desk.

### The finding: every conversation escalated on its second turn

`test_reopening_a_resolved_ticket_is_allowed` failed with `awaiting_operator`
where it expected `open`. The follow-up path was re-running the whole of
`triage` on *"that did not work"*: that matches no category, hits the
unroutable-goes-to-a-human branch, and escalates.

So *every* conversation would have escalated on its second turn, and the
operator queue would have filled with people saying "thanks" — a queue nobody
can work is a queue nobody reads, and the real escalations sink in it.

The distinction the code was missing: **routing is decided once per thread; the
floor applies to every message.** The unroutable rule exists to stop *routing a
guess*, and on a follow-up there is nothing to route. `support.triage.check_floor`
is now the floor alone, `triage()` calls it, and `add_message` calls only it. Nine
tests pin both halves — five conversational replies that must not escalate, four
that must.

That defect was not visible by reading. It surfaced because a test written for
an unrelated property (reopening) ran the path.

`support/` is at **100% statement and branch coverage on `tickets.py`**, 99.3%
across the package, 98 tests. `alembic upgrade head` was run against a real
SQLite file and the resulting columns and indexes inspected, rather than
inferred from the migration source.

### Still open

* **No real-time handoff.** The owner asked to watch the queue live and take
  over; there is no channel, no presence and no push. `operator_queue()` is a
  poll.
* **No API surface.** Nothing HTTP-facing reaches `TicketStore` yet, so no
  customer can open a ticket and no operator can see one.
* **The AI does not answer yet.** `triage` names a department; nothing asks that
  department for an answer and writes it back as a message.
* **No UI**, and per CLAUDE.md an operator surface of this size needs a
  `flow-prototype` approval pass before production implementation — the owner's
  call, not one to take unilaterally.

---

## §E35 — The support AI answers from facts, or says it cannot (2026-09-10)

§E33 decided who should answer; §E34 recorded the conversation and refused what
the AI must not do to it. Neither produced a reply. `support/answering.py` does,
and almost all of its design is what it refuses.

**It never answers an escalated ticket, and never calls the model for one.** The
check runs before anything is spent. A drafted reply on an escalated ticket is a
suggestion wearing a refusal's clothes — it ends up in front of an operator who
is about to paste it.

**No reachable model means no answer.** Not a canned fallback, not "we are
looking into it". A deployment with no gateway leg, a budget refusal, a timeout
and a dead vendor all produce `available=False` and a ticket for a person. A
desk that invents a reply while the AI is down is worse than one that admits it,
because the customer cannot tell the difference — the same argument that stops
`ai/gateway/chain.py` promoting a local runtime it has not probed. An empty
completion is treated the same way: a blank reply is a failure that looks like a
success.

**A fact the department could not measure is stated as `not measured`, never
dropped.** Dropping it hands the model a gap to fill. `ai/departments/` already
returns `available: False` rather than a number it did not get; this carries the
same rule into the prompt.

"Different AI in different aspects" is `DEPARTMENT_BRIEFS`: eight briefs, one per
routed department, each with its own scope and its own limits — Markets &
Execution never states the status of an order not in the facts; Data Ops never
quotes a price, because a price in a support reply is stale the moment it is
written; Risk & Compliance explains a limit rather than how to get around it;
Account & Platform never asks for a password, a one-time code or an API key. A
test asserts no two briefs are identical, because one prompt with a name
substituted into it is not a team of specialists.

### The finding: sixteen tests, and the main rule unproven

Deleting the escalation branch entirely left **all sixteen tests green**.

An escalated `TriageResult` carries `department=None`, so execution fell through
into the *unroutable* branch and returned a refusal that satisfied every
assertion — for a completely different reason. The suite could not tell which
control had fired. That is the third time in this programme a counterfactual has
caught a test proving the wrong thing (§E33's floor, and the `_local_is_ready`
source-reading test before it), and the second time in two days that the
fallthrough was doing the work.

Triage returning a department alongside an escalation is a plausible change — an
operator wants to know whose queue it belongs in — and it would have converted
that accident into a model call on a ticket the floor had already escalated. The
suite now pins the escalation branch with a decision the fallthrough cannot
rescue, and asserts the refusal carries triage's *own* reason rather than merely
a non-empty string. Same counterfactual now fails two tests.

### A guard that today's code cannot open, kept and proven

Coverage showed the "routable but unowned" branch never executing: `triage` sets
`needs_human` whenever it has no department, so it is unreachable through the
real function. That is the guard-that-can-never-open shape from
`hopefx-dead-controls` — but deleting it is the wrong fix. It is the last thing
between a future triage change and `_build_prompt(department=None)`, which
composes the fallback brief and lets a generalist answer a question nobody owns.
It stays, and a test now puts the system in the state that opens it.

`support/answering.py` is at **100% statement and branch coverage**, 22 tests;
`support/` is at 134 tests overall.

### Still open

* **No API surface.** Nothing HTTP-facing reaches any of this. A customer cannot
  open a ticket and an operator cannot see one.
* **No real-time handoff**, still. `operator_queue()` is a poll.
* **No UI**, and it needs a `flow-prototype` approval pass first.

---

## §E36 — The support desk reaches HTTP, and an id is not authorisation (2026-09-10)

§E33–E35 built a desk nothing could reach: no customer could open a ticket, no
operator could see one. `api/support.py` is that surface, and the properties
worth having are about who may read what.

The finding it is written against is **S6-02's shape**. `api/advanced_orders.py`
declared a router with no dependencies and three routes with no ownership check,
so `GET /{order_id}` enumerated every user's stop levels. A support thread is
the same class of data — it holds what a customer said about their account,
their money and their losses.

* **Ownership is checked on every customer read and write.** The ticket id is 32
  random hex characters, which makes guessing hard and authorises nothing. A
  hard-to-guess identifier is not a permission model.
* **A ticket that exists but belongs to someone else answers 404, not 403.** A
  403 confirms the id is real, which is a free oracle for an enumerator.
* **Two routers, two roles.** `/api/support/tickets/*` gates at `starter` (a
  starter-tier customer with a billing problem is exactly who needs a ticket);
  `/api/support/queue/*` gates at `admin`. Router-level dependencies, so a route
  added later inherits the gate rather than needing to remember it (S6-01).
* **Bodies are bounded** at 8,000 characters. Unbounded text is a storage
  problem and a prompt-cost problem at once, and the second one is billed.

Auth is asserted by **calling every route anonymously**, not by reading the
router's structure. The first version checked `router.dependencies` and could
not: Starlette records each inclusion as an opaque `_IncludedRouter` with no
such attribute — the trap `core/router_registry.py` documents at length. The
sweep enumerates routes via `iter_api_routes`, asserts the list is non-empty so
it cannot pass vacuously, and calls each one.

### Two new store methods, and why `escalate` exists

`TicketStore.tickets_for()` filters **in the query**: a read that fetches every
ticket and discards other people's is one forgotten filter away from returning
them. Newest-first, the opposite of the operator queue, and deliberately — a
customer looks for what they raised last, an operator for who has waited longest.

`TicketStore.escalate()` is how `answering`'s refusal becomes somebody's queue
item. The floor is not the only way a ticket needs a human: an AI that could not
answer leaves a ticket nobody is working, and **a ticket nobody is working looks
identical to one that was answered**. It is sticky like the floor, never
overwrites the floor's own reason, and never takes a ticket off an operator
already on it.

### The test that was testing the wrong path

`test_a_reply_lands_and_reports_the_new_state` failed asserting
`needs_human is False`. The cause was the honest path working: the test
environment has no reachable gateway, so `answer_question` refused, the router
escalated, and the ticket correctly reached a person. Two tests written without
an available AI were quietly testing the escalation path while claiming to test
the AI one. An `ai_available` fixture now makes that explicit.

Two guards today's code cannot open are kept and **proven able to fire** rather
than deleted: the 409 on a customer reply (without it a future store refusal
would be discarded and the endpoint would report success for a message it did
not save — the "success reported for work that did not happen" shape) and
`answering`'s unowned-department branch from §E35.

The router is registered in `core/router_registry.py`, and the ten mounted
routes were listed by running the app rather than read off the source.

`api/support.py` is at **98.3% coverage** (the two misses are the dependency
pass-throughs), 30 tests; the support suites are 197 tests including the
auth-coverage gates.

### Still open

* **No real-time handoff.** `GET /api/support/queue` is a poll. The owner asked
  to watch it live; a WebSocket on `api/ws_live.py` is the next step.
* **No UI**, and per CLAUDE.md an operator console needs a `flow-prototype`
  approval pass before production implementation — the owner's call.
* **`answer_question` is called with no facts.** The department briefs are
  written to answer from a FACTS block, and nothing yet gathers one from the
  department's own read-only actions. Every reply today is answered from the
  brief alone, which is why the briefs are the strict half of the design.

---

## §E37 — The coverage gate blamed the test for a config exclusion (2026-09-10)

Found by trying to commit §E36. Registering the support router meant touching
`core/router_registry.py`, and the per-module coverage gate blocked:

    core/router_registry.py: coverage could not be measured
    (test: tests/unit/test_core_router_registry.py) —
    the test may not import the module, or may fail to collect

That diagnosis was wrong in a way that costs a reader real time. The test
imports the module on line 19 and nine tests exercised `register_routers`
directly. The actual cause was `.coveragerc`, which listed
`core/router_registry.py` under `[run] omit` — so coverage was *configured* not
to measure it, reported `no-data-collected`, and the gate turned that into an
accusation about the test.

Verified pre-existing: the same failure reproduces on the clean tree with the
change stashed. Every commit touching that file was already blocked, and the
message pointed at the wrong file to fix.

### Three things were wrong, and all three are fixed

**The exclusion's stated reason was false.** `.coveragerc` justified it as
"require full app context; covered by integration/e2e tests, not unit tests" —
written while `tests/unit/test_core_router_registry.py` already existed and
passed. The entry is gone, and the config now records what happened instead of
the claim that was not true.

**25% of the module had never been exercised.** Measured with the exclusion
lifted: 74.7%. The gap was the sixty-odd
`try: import … except Exception: logger.warning(…)` fallbacks around the
optional routers — the branches that decide what happens when part of the API
cannot load. That matters for S6-01's reason: a router that disappears quietly
is indistinguishable from one that was never meant to exist. The app comes up,
the endpoint 404s, and nothing says why. Three tests now make thirty-one
packages unimportable and assert the app still serves, that the failures are
logged, and that the log names the router **and** the reason. 87%.

Building that harness surfaced its own trap: the failing importer matched
`from .security import router` inside `api/superadmin/__init__.py`, because a
relative import arrives at `__import__` as `name="security", level=1`. It broke
an unrelated package and the `ImportError` escaped `register_routers` entirely,
so the test failed for a reason unconnected to the branch under test. It now
matches `level == 0` only. The harness also snapshots and restores
`sys.modules`, because evicting packages to defeat the import cache otherwise
hands every later test in the session a second copy of each one.

**The gate now names a config exclusion.** `_coveragerc_omits()` reads the omit
list, and an excluded module reports `EXCLUDED by .coveragerc [run] omit` with
the fix — remove the line and add the tests it then needs — instead of blaming
the test. It still **blocks**: an exclusion is not permission, or the omit list
becomes the way to switch the gate off. A missing config is not an exclusion,
so it fails toward measuring. Eleven tests, including that a `[report]` pattern
is not an omit of a file.

This is the same rule as F176: a report must distinguish what it measured from
what it was told. The gate was told nothing and reported a conclusion about the
test.

---

## §A6 — DECIDED 2026-09-10: record `api/ws_live.py`, land the WebSocket fix

**Owner chose option 1**, then authorised option 2. **CLOSED 2026-09-10.**
Recorded in `docs/COVERAGE_UNMEASURABLE.txt` with its measured 34% -> 35% and
the four conditions ADR 0017 now requires; the patch was applied, the
parked-work directory it lived in is gone, and the live operator queue was
unblocked (§E39). Option 2 — raising the module past the floor and deleting the
entry — was then done: `api/ws_live.py` is at **81%** and the entry is gone.
See §E45. The debt this section exists to justify no longer exists.

The original decision text follows, kept because the reasoning is the reason the
entry is defensible.

---

### The situation

The support desk needs a live operator queue — the owner asked to watch it in
real time and take over. That means broadcasting on a channel **only operators
may join**, and `LiveConnectionManager.subscribe()` currently adds whatever
channel name it is handed with no check of who is asking.
`_PRIVATE_CHANNELS` does not help: it keeps private data out of the
"empty subscription means every channel" firehose (S8-02) and says nothing
about a client that *does* subscribe. Any authenticated account could have
subscribed to `support_queue` and read other customers' subject lines and
escalation reasons.

The fix is written and passing — `docs/pending/ws-privileged-channels.patch`,
11 new tests, and the 629 existing WebSocket tests still green. It adds a
per-channel role requirement, records the token's `role` claim on the
connection, refuses rather than silently dropping, and drops the role on
disconnect so a reused connection id cannot inherit an operator's.

### Why it cannot be committed

`api/ws_live.py` measures **34%** against the per-module coverage gate's 80%
floor and is **not** recorded in `docs/COVERAGE_UNMEASURABLE.txt`. The gate
blocks every commit that touches the file. Measured on the clean tree with the
change stashed — pre-existing, and the patch raises it to 35%.

The module is 2,425 lines, and the check has to live where `subscribe` lives.
There is no placement that avoids the file.

### The options

1. **Record `api/ws_live.py` in the debt list.** Its header says the list may
   only shrink, and `tests/unit/test_coverage_gate_ratchet.py` enforces the
   pressure. Adding an entry is expanding an allowlist. It is arguably the
   right call anyway: the module was already in debt, and the static seed
   ("every module whose resolved test file never mentions it") missed it only
   because `tests/unit/test_api.py` mentions it. The entry would be honest and
   keeps its own pressure — it blocks the moment the module clears the floor.
   **Cost: one line, and a precedent.**
2. **Raise `api/ws_live.py` to 80%.** ~500 more statements covered in a
   2,425-line module. **Cost: a project, and out of proportion to a 40-line
   security fix.**
3. **Leave it.** The `subscribe` hole stays open (it is only exploitable for
   channels that exist, so no support channel is added), and the support desk
   stays a poll. **Cost: no live queue, and the hole is still there for the
   next private channel someone adds.**

My recommendation is **1**, with the entry carrying the measured 34% and this
section as its reason — and option 2 filed as the work that removes it.

Note the gate found the same class of problem twice today: §E37's
`core/router_registry.py` was excluded by `.coveragerc` under a justification
that was false, and this one is excluded by an omission in the ratchet's seed.
Neither was a module anybody had decided not to test.

---

## §E38 — A test that edited the code it was testing (2026-09-10)

A regression I shipped in §E37, caught by re-running the neighbouring suites
rather than by review.

`test_a_baselined_module_does_not_block` pointed the gate at its own baseline by
reading the copied script and string-replacing this exact line:

    BASELINE_PATH = Path(__file__).resolve().parent.parent / "docs" / "COVERAGE_UNMEASURABLE.txt"

§E37 split that line to introduce `REPO_ROOT`. The replacement stopped matching
— silently, because `str.replace` on a missing needle is a no-op — so the copied
gate read the **real** repository's baseline, `mymod/thing.py` was not in it, and
a test about the ratchet failed for a reason that had nothing to do with the
ratchet.

Confirmed by worktree rather than by reading: green at `57848f5`, red at
`b932dd2`. The failure set, not a count.

`COVERAGE_BASELINE_PATH` is now a real seam, and the test uses it. Source
surgery on an implementation line is a trap for whoever touches that line next,
and it fails in the worst way — quietly, pointing at the wrong subsystem.

The new variable is an escape hatch and is documented as one: anyone who can set
it can point the gate at a file listing every module. It adds no capability,
because the same person can already set `SKIP_COVERAGE_GATE=1`, which is
documented and louder.

---

## §E39 — The operator queue is live (2026-09-10)

§A6 decided; this is what the decision unblocked.

`api/ws_live.py`'s privileged-channel patch is applied (see §A6 and ADR 0017 for
why it could be), and `api/support.py` now pushes every queue change on
`support_queue` — a channel that is **privileged and private**: a customer
cannot subscribe to it, and it is never delivered through the implicit
"empty subscription = all channels" firehose. Both properties are asserted.

Six events: `escalated`, `claimed`, `released`, `resolved`, `customer_replied`,
`operator_replied`. `GET /api/support/queue` remains, so a console that misses a
frame resynchronises rather than drifting.

### Three rules, each with the failure it prevents

**A broadcast is never the operation.** The ticket transition is the work; the
push is a notification about it. If the socket is down the claim still happened,
the reply is still saved, and the customer is still answered — and the failure
logs at **ERROR**, because a console that has silently stopped updating looks
exactly like a quiet queue. That is F248: three alert call sites raised
`TypeError` into a DEBUG handler, so a tripped circuit breaker notified nobody
for as long as the code existed.

**Nothing is announced for a transition that did not happen.** `_transition`
runs the store call first, lets `_apply` raise on a refusal, and only then
re-reads and announces. A losing claim publishes nothing.

**No message bodies travel.** The payload carries what a row needs — id,
subject, status, department, category, holder, timestamps. An operator opens the
thread to read it. A broadcast carrying every customer message puts the whole
conversation into every connected console's memory and into any log that records
frames.

The mutating routes became `async def` with the blocking store and model calls
on `run_in_threadpool`, so the broadcast can be awaited after the commit without
an inference holding the event loop.

### The finding: the ordering rule was unproven

Four counterfactuals were run. Three failed as they should. The fourth — moving
`_announce` **above** the store call — left all fifteen tests green.

The event *names* were still right; only the payload was the pre-transition
state, and a refused claim's broadcast was covered by nothing. So a claim that
lost a race would have put a row on every console showing an operator who does
not hold the ticket, while the operator who does hold it watched their row get
taken. That is §E30's "success reported for work that did not happen", one layer
up.

Four tests now pin it: a losing claim and a refused reply announce nothing, and
the payload is asserted to be the state *after* the transition. Same
counterfactual now fails all four.

That is the fourth time in this programme a counterfactual has caught a suite
proving something other than what it claimed — §E33's floor, §E35's escalation
branch, and the `_local_is_ready` source-reading test before them. **The pattern
is always the same: the test asserted an outcome that a second, unrelated code
path also produces.**

`api/support.py` is at 97% with the support suites, 19 real-time tests, 1,093
tests across the affected areas.

### Still open

* **No UI.** Per CLAUDE.md an operator console needs a `flow-prototype` approval
  pass before production implementation — the owner's call.
* **`answer_question` is still called with no facts.** The department briefs are
  written to answer from a FACTS block and nothing gathers one from the
  departments' read-only actions.
* **`api/ws_live.py` at 35%** — recorded debt, not permission. §A6 option 2.

---

## §A9 — DECIDE: `UNIQUE(client_order_id)` is documented as the duplicate-fill guard and never fires

**Measured 2026-09-13.** Three sources described this constraint as the control
on the engine→broker hop: the column comments at `database/models.py` on both
`Trade` and `Order`, and the idempotency block in `api/trading.py`. It is not a
control today.

| Claim | Measured |
|---|---|
| "set before broker submission" | No production writer sets it. `brokers/__init__.py::_persist_trade_record` and `brokers/paper_trading.py` both insert a **closed** trade, after the fact, leaving it `NULL`. |
| "UNIQUE prevents duplicate fills on network retry" | A `UNIQUE` column that is always `NULL` admits unlimited rows. Executed against the real model on SQLite: **500 inserts, 500 NULLs, 0 refusals.** |
| A lookup consumes it | `TradeRepository.get_by_client_order_id` has exactly one caller in the repository, and it is a test. |
| The `orders` table version | Worse — nothing in production imports the ORM `Order` model at all. |

This is the `hopefx-dead-controls` "guard that can never open" shape: the
constraint is well formed, the migration applied it, and nothing on the money
path can reach it.

**What does run**, and now has tests for the first time:
`execution/trade_executor.py:430-432` mints `hopefx-<16 hex>` (64 bits) and
writes a write-ahead intent record *before* calling the broker (S7-02), pinned
by `tests/unit/test_trade_executor_comprehensive.py::TestOrderIntentJournal`.
Reordering those two lines turns that test red — verified by injection.

The comments have been corrected in place; the constraint has been left alone,
per the skill's rule that a declaration of intent is legitimate and only the
claim is false. **The decision is yours:**

1. **Make it live** — have the trade writers persist `trade_executor`'s
   `client_order_id`, and have the writer catch `IntegrityError` as the
   duplicate signal. This is the design the comments described. It is a change
   on the money path and needs its own red-green cycle.
2. **Drop the constraint** in a migration and let the intent journal be the
   single documented guard. Cheaper, and removes a trap for the next reader.
3. **Leave it latent**, as it now stands, with the comments telling the truth.

One thing not to do without deciding first: start populating the column from
`execution/oms.py`. Its `client_order_id` is `str(uuid.uuid4())[:8]` — **32
bits**, and the constraint is global across all users and all history, so a
birthday collision reaches ~1% at about 9,000 rows. Under option 1 that would
mean a genuine order being refused as somebody else's replay. `trade_executor`'s
64-bit id is the one to use.

---

## §A8 — RESOLVED 2026-09-14: the manifest now describes exactly what ships

> **2026-11-09 amendment (owner decision).** The manifest briefly listed `advanced_oos.dc7454d8b0ca.pkl`, a content-addressed archive that `ml/train_advanced.py` writes on a retrain and `.gitignore` excludes. It is absent on every fresh clone, so `test_the_manifest_describes_exactly_what_ships` failed there. The owner chose to drop the entry (precedent: `lstm_signal.pt`). Its bytes stay covered by the `advanced_oos.pkl` and `current.pkl` entries, which carry the same sha256. Measured afterwards: `python scripts/correction_register.py --id A8` reads FIXED with 10 of 10 artifacts matching, and `--check` reports the headline agrees (PARTIAL 1, FIXED 103). A retrain on a machine that archives a new hash-named copy must have it recorded before production will load it; that is the fail-closed behaviour working, not a gap.

**Resolution, measured rather than declared.**
`python scripts/correction_register.py --id A8` reads FIXED:
*all 11 listed artifacts match their recorded sha256*.

| Was | Now |
|---|---|
| 2 mismatches (`feature_scaler.pkl`, `stacking_ensemble.pkl`) — refused at load in production | Both re-recorded 2026-09-13 after git history settled which side was wrong; `_verify_checksum` under `APP_ENV=production` went False → True for both, verified by execution |
| 1 listed but absent (`lstm_signal.pt`) | Entry removed 2026-09-14. It is a training target of `scripts/train_lstm_signal.py`, not a shipped artefact, and the only other use of the name is a training-job label in `api/ml.py` |
| 12 entries, 11 files | 11 entries, 11 files — and all 11 verify under `APP_ENV=production`, checked by running `_verify_checksum` on each |

Why the stale entry was worth removing rather than leaving inert: in production
an **unlisted** file is refused outright (*MODEL NOT IN INTEGRITY BASELINE*),
while a **listed** one loads if its bytes match the recorded hash. A record for a
file that was never committed is therefore strictly more permissive than no
record — a pre-approved hash for something nobody has ever shipped.

**What this did NOT resolve**, and what the ratchet still holds at its baseline:
7 artefacts on disk are in no manifest, and 12 of 14 ML modules reach no
integrity check at all — `ml/inference_engine.py` among them.
`python scripts/model_provenance_report.py --check` blocks either from growing.
Option 2 below — wiring the manifest into pre-commit or CI — is still the
durable fix and is still the owner's call.

The analysis below is kept as the record of what was found and why, including
the correction it had to make to itself. It describes the tree as of
2026-09-13; the table above is what is true now.

---

**Measured 2026-09-13.** `python scripts/model_provenance_report.py`:

    LISTED BUT ABSENT: 1 · MISMATCH: 2 · NOT LISTED: 7 · ok: 8
    2 of 14 modules reach an integrity check

`ml/saved_models/model_checksums.json` lists 12 artifacts. Two fail their
recorded sha256 (`feature_scaler.pkl`, `stacking_ensemble.pkl`), one is listed
and absent (`lstm_signal.pt`), and seven artifacts on disk are not listed at
all, including everything under `ml/rl_models/`.

**It was never right.** The manifest has exactly one commit in its history --
`334e50f3`, 2026-08-13 -- and recomputing every entry against the tree *at that
commit* gives 7 match, 3 mismatch, 2 absent. It did not go stale; it was
committed wrong and nothing has read it since.

**Correction, 2026-09-13 — this entry first said "nothing reads it". That was
wrong, and it understated the severity.** No *workflow* and no *pre-commit hook*
reads the manifest, which is what was checked and is still true. But
`ml/__init__.py::_verify_checksum` reads it on **every model load**, and it is
fail-closed in production: `_bootstrap_allowed()` returns False for the packaged
directory unless `APP_ENV` is a development environment, so a mismatch returns
False and `_try_load` returns `None`. Measured directly against the tree:

    MISMATCH  feature_scaler.pkl       -> refused at load in production
    MISMATCH  stacking_ensemble.pkl    -> refused at load in production
    ABSENT    lstm_signal.pt

So this is not a dormant manifest awaiting a decision. **In production, two
committed artifacts do not load today.** `python scripts/correction_register.py
--id A8` re-measures it.

There is a second defect underneath, and it is the one worth fixing first.
`_try_load` returns `None` for *both* "file absent" and "integrity refused" --
the caller cannot tell a tampered artifact from an uninstalled one. Downstream,
`ml/advanced_predictor.py:1004` guards `if self._meta_scaler is not None`, so a
refused scaler does not stop a prediction; it produces one from **unscaled**
meta-input. A refusal that degrades silently into a worse answer is the
`hopefx-dead-controls` shape: the control fires correctly and nothing acts on it.

What CI does run is `python -m ml.verify_model` (`ci.yml:398`), which
sha256-checks the single **active** model from `registry.json` -- a different
file. Run locally it exits 0 and prints `OK -- active=xgb_horizon5_v3`, while
two shipped artifacts fail their recorded hash. That gate is real; its scope is
one model.

Separately, the report's reach line reads `SELF-BASELINES, then allows` for all
five model directories, and 12 of 14 ML modules load with **NO INTEGRITY
CHECK** -- `ml/inference_engine.py` among them, which `CLAUDE.md` names as a key
entry point. `ml/advanced_predictor.py` and `ml/continuous_learning.py` are the
two that reach one.

### Root cause — found 2026-09-13, and it removes the tampering question

The two mismatches are a **test side effect that was committed**, not a
substitution. The chain is short and each link is checked:

1. `retrain_model.py --smoke --advanced` shells out to `ml/train_advanced.py`,
   whose `MODEL_DIR` is hardcoded to `ml/saved_models/` — so the smoke test
   rewrites tracked artifacts in place. `tests/unit/test_ml_training_pipeline.py`
   knows this and carries a `_preserve_saved_models` fixture to put them back.
2. That fixture's `_SMOKE_OVERWRITES` list is hand-maintained and names **six**
   artifacts. `train_advanced.py` writes **eight**. `calibration_report.json`
   and `feature_importances.json` are not restored. Reproduced: `pytest
   tests/unit/test_ml_training_pipeline.py` leaves
   `ml/saved_models/feature_importances.json` dirty.
3. `model_checksums.json` has **one** commit in its history (`334e50f3`).
   `feature_scaler.pkl` and `stacking_ensemble.pkl` have **three each** — two of
   them after the manifest was frozen.
4. One of those two is `05efdbab`, *"fix(mobile): register must not issue tokens
   when it cannot create the user"*. Its diff carries `feature_scaler.pkl`,
   `stacking_ensemble.pkl` (49,605 → 48,693 bytes), 710 changed lines of
   `feature_stats.json` and a newly created `feature_importances.json` — none of
   which has anything to do with mobile authentication.

So the recorded hashes were correct for the bytes at `334e50f3`, and the bytes
moved underneath them twice, carried by commits about something else. The
artifacts are exactly two of the six the smoke retrain overwrites.

That settles option 3 below — the mismatches have a known, innocent provenance —
and it means the durable fix is not the manifest at all. It is **ML-LEAK** in
`docs/audit/CORRECTION_REGISTER.md`: complete the restore list, then gate a
commit that changes an artifact under `ml/saved_models/` without regenerating
the manifest. Regenerating without fixing the leak buys one clean run.

**The decision is what the manifest is for**, and it is still the owner's,
because every option changes what a safety artifact means:

1. **Regenerate it from the tree.** Cheapest, and normally forbidden --
   `scripts/model_provenance_report.py` says so itself: "a mismatched checksum
   is never recomputed: the recorded hash is the claim and the file is the
   evidence." The argument for it here is narrow but real: a manifest that never
   matched holds no evidence to destroy. It only becomes a control once it is
   also read by something.
2. **Wire it into pre-commit or CI.** The durable fix, and it blocks on the
   first commit unless the current state is adopted as a baseline that may only
   shrink -- the shape `FRESHNESS_BASELINE.toml` and
   `COVERAGE_UNMEASURABLE.txt` already use here.
3. **Investigate the two mismatches as possible substitution before doing
   either.** They are on the money path; `feature_scaler.pkl` conditions every
   inference. Nothing observed suggests tampering, and nothing rules it out,
   because there is no correct hash on record to compare against.

Engineering should not pick between these silently. `CLAUDE.md`'s claim that the
artifacts are "checksum-verified in CI" is corrected in the same commit as this
entry; the correction is not the fix.

**What engineering can do without a decision**, and should: make `_try_load`
distinguish refusal from absence, so that whichever option is chosen, a refused
artifact stops being indistinguishable from one that was never installed. That
is a fail-closed change on a safety path, not a policy choice.

## §A7 — APPROVED 2026-09-10: the operator console is built

**All four verdicts approved by the owner in conversation** — queue triage,
claim→answer→resolve, the live channel, and the visual direction. Recorded here
rather than in the prototype's own store: the store held no document, so the
approval is the owner's direct statement, which is authority. Saying the store
carried it would be a claim the evidence does not support.

Built as `frontend/src/pages/SupportConsole.tsx` at `/support-console`,
admin-gated, sidebar entry under Admin. See §E40 for what the build found.

**The prototype is superseded.** It never entered the repository — it lived in a
scratchpad and as a published artifact — so there was nothing in production to
tear down, and a grep confirms no review controls, mock adapters or seed data
reached the page. The artifact stays as the approval record and must not be
linked as though it were the product.

The original decision text follows, because the reasoning is what was approved.

---

**Was: awaiting approval.** CLAUDE.md routes any major UI/UX change through
`flow-prototype` before production implementation, and that skill is explicit:
*"If no approver is reachable, halt before production UI. Questions forbidden is
not approval. No post-hoc approval."* So the console exists as a throwaway
review surface and nothing more.

**Review it here:** https://claude.ai/code/artifact/1527f1a7-d04c-4d42-ad3e-74fa76e61d4f

Read-only, deterministic mock seed, no broker, no database, no message ever
sent. Eleven states are reachable from the rail; each one annotates its
container choice, state change, motion and recovery path. Verdicts and notes are
stored in the artifact's own store, so what you mark comes back to me.

### What is being asked

Four verdicts — queue triage, claim→answer→resolve, the live channel, and the
visual direction.

### The design decisions worth disagreeing with

* **The console reuses HOPEFX's own tokens** (`frontend/src/index.css`) rather
  than a new palette: `#080c14` ground, `#00d4ff` accent, 224px rail, 56px
  topbar. The recommendation engine proposed glassmorphism in gold and purple;
  the product's existing language outranks it.
* **Queue state deliberately does not use the market palette.** Green and red
  mean price direction on this platform. A red row must not read as "down", so
  waiting is amber, held-by-you is cyan, held-by-someone-else is slate, and red
  is reserved for the escalation floor's own severity.
* **The signature element is the escalation ribbon** — every row carries *why*
  the floor sent it, in the floor's own words, because an operator taking over
  mid-thread needs the reason and not just the fact.
* **Rejected:** a KPI-card hero (nobody triages by average handle time) and a
  chat-bubble layout (it hides the audit trail that makes this desk defensible).
* **A claim is inline, not a modal.** It is small and reversible; a modal would
  be theatre. A *conflict* is an inline banner rather than a toast, because a
  toast that disappears takes the holder's name with it.

### What the prototype does not prove

A browser prototype proves interaction intent. It does not prove native
behaviour, backend correctness, or production performance. The live channel is
simulated — the real one is `support_queue`, landed in §E39.

### After approval

The prototype is deleted, not absorbed: review controls, mock adapters and
abandoned pathways do not reach production. The decision and its reasoning are
recorded here.

---

## §E40 — The operator console, and an identity I guessed (2026-09-10)

§A7 approved; this is the production build. `frontend/src/pages/SupportConsole.tsx`
at `/support-console`, admin-gated through the same `adminOnly()` wrapper as
`/ai-core`, with a sidebar entry in the Admin group.

Three pieces: `supportApi` in `hooks/useApi.ts` (both surfaces, kept separate
because the server gates them separately and a client that blurs them invites a
button the server refuses), `hooks/useSupportQueue.ts` for the live channel, and
the page.

### The live source is a measurement, not a decoration

`useSupportQueue` owns its **own** socket rather than joining the app-wide one.
The app-wide connection subscribes for every signed-in user, and asking it to
add a channel only admins may join would make the server refuse on every
ordinary session — noise that trains people to ignore the refusal that matters.

It reports one of three sources and never guesses: `live` (a frame arrived
within 25s), `poll` (the socket is quiet or closed — React Query's interval is
what is feeding the page), `refused` (the server said this role may not join).
The subscribe reply is read for what it **granted**, not what was asked for,
because §E39 made the server return refusals rather than dropping them.

A socket that is open but silent is not feeding the page. Without the staleness
timer the pill would read "live" for as long as the connection object survived —
which is the whole failure this feature exists to prevent.

### The finding: I derived the operator's identity by guessing

The first version worked out "who am I" from the queue: *the first ticket
someone holds must be mine*. A test caught it on the first run. A ticket held by
`ops-ren` rendered as **"you"** — so the console showed another operator's work
as this operator's, offered Release on it, and hid the holder's name in exactly
the place it was needed.

That is Rule 2 at its most expensive: an unmeasured value presented as the best
case. It now comes from the authenticated session, `useStore(st => st.user?.id)`.

Worth noting the shape, because it is the same one four counterfactuals have
found in this programme: **the wrong value was indistinguishable from the right
one in the common case.** With one held ticket, guessing works. It only breaks
when a second operator exists — which is the entire point of a queue.

### Five counterfactuals, all failing correctly

| Break | Result |
|---|---|
| Live pill hardcoded to `live` | 2 failed |
| Claim offered on a ticket another operator holds | 1 failed |
| A failed queue request renders as an empty queue | 1 failed |
| Escalation reason dropped from the row | 2 failed |
| Composer enabled regardless of who holds it | 1 failed |

Every rule the owner approved is load-bearing rather than decorative.

### The colour ratchet blocked my own commit, and was right to

§E27's ratchet refused the first version of the page: **25 hardcoded hex
literals in a file with no baseline entry.** 8,046 against a baseline of 8,021.

The fix is not an exemption. The queue semantics genuinely did not exist as
tokens — waiting, held-by-you, held-by-someone-else, resolved, and the
escalation red — so they were **added to `frontend/src/index.css`**, which is
the one file the ratchet exempts because it is where tokens are defined. The
page now carries **zero** colour literals and the count is back to exactly
8,021 across 202 files.

That makes this the rare page whose light theme and white-label branding
actually work, which is the whole reason the ratchet exists. A gate that blocks
the person who wrote it, on their own commit, and produces a better result than
the version it refused, is a gate doing its job.

`npx tsc --noEmit` clean, `npm run build` emits
`static/assets/SupportConsole-*.js`, 151 tests green across the console, nav
contract, route guards, page and API-contract suites. (A workbox globbing
warning appeared in one build and did not reproduce in three subsequent runs,
including on the clean tree — intermittent, and not introduced here.)

### Still open

* **`answer_question` is still called with no facts.** The department briefs are
  written to answer from a FACTS block and nothing gathers one from the
  departments' read-only actions. Unchanged by this work, and the last
  substantial gap in the desk.
* **No customer-facing ticket UI.** `supportApi` carries the customer half and
  the endpoints exist; no page uses them yet, so customers still have no way in.
* **`api/ws_live.py` at 35%** — recorded debt under ADR 0017, §A6 option 2.

---

## §E41 — The customer ticket UI, and a classifier oracle on the wire (2026-09-10)

`frontend/src/pages/Support.tsx` at `/support`, behind plain `AuthGuard` with no
plan gate — the backend admits `starter`, which is the lowest role, and putting
support behind a paid tier is how a billing complaint becomes unreachable.

### The finding: the customer surface was shipping the triage internals

`my_ticket` and `my_tickets` returned `TicketView.as_dict()` — the **operator's**
projection — to the customer who raised the ticket. Three fields do not belong
there, and one of them is a security problem rather than a taste problem:

* **`matched_on`** is the exact phrase that tripped the floor: `"withdraw"`,
  `"is … going up"`. Handing it back is a **classifier oracle**. Probe a few
  phrasings, learn which words reach a person and which reach the AI, then
  phrase around the floor. The floor is this platform's regulatory guard — it is
  what stops the AI answering "should I buy gold?" — so that is not a curiosity.
* **`escalation_reason`** is wording written for an operator. *"This platform is
  not licensed to give financial advice"* reads as a lecture to the person who
  asked, and explains the classifier's reasoning to someone with no need for it.
* **`assigned_operator_id`** names the staff member handling them.

`TicketView.as_customer_dict()` is the projection, and the endpoints use it. Six
tests failed on the pre-fix tree. One asserts against the **whole response body**
rather than a key list, because a field removed from the projection but echoed
in a message body or a status string is the same leak with a different name.

Removing the reasoning must not remove the fact: a test holds that the customer
still learns `needs_human` and the ticket's state.

A UI that declined to render those fields would not have fixed this. The data
was on the wire.

### What the page does differently from the operator console

* **A customer can tell who answered.** Every reply is attributed and an AI
  reply says so. Letting a machine's answer pass as a person's is an honesty
  problem before it is a regulatory one.
* **An escalated ticket says a person is coming** — in as many words, and it
  says the assistant was taken off the conversation *on purpose*. The
  alternative is a customer watching a thread that never moves.
* **There is no live channel here.** `support_queue` is operator-only; giving
  customers one would be a channel carrying other people's tickets. The page
  polls at 15s and says nothing about being "live", because it is not.

### Two tests that were passing for the wrong reason

The counterfactual sweep found the empty-ticket guard **unproven**: deleting it
left all eleven tests green.

    await waitFor(() => expect(open).not.toHaveBeenCalled());

`waitFor` resolves on its **first tick** — before React Query has invoked the
mutation at all — so this measured "not yet", not "not at all". A negative
assertion with no barrier in front of it proves nothing. Both suites now put a
positive observation first: wait for the refusal message (customer page), or
send a real body and watch that call land (console), so the silence that follows
is a measured absence.

Strengthening the console's version exposed a second one. It asserted the
empty-reply guard while the composer was **disabled** — the seeded ticket said
`assigned_operator_id: 'me'` but nothing had signed anyone in, so `mine` was
false and the button was inert. The test had never reached the guard. It now
seeds the store, which is the identity source §E40 established.

That is the sixth time in this programme a counterfactual has caught a suite
proving something other than what it claimed.

### Verification

Ratchet at exactly 8,021 across 202 files — the new page carries **zero** colour
literals. `tsc --noEmit` clean; build emits `Support-*.js` and
`SupportConsole-*.js`. **164 frontend tests** across both support pages, nav
contract, route guards, page and API-contract suites; **205 backend tests**
across the five support suites and the app-surface gate.

### Still open

* **`answer_question` is still called with no facts** — the last substantial gap
  in the desk, and unchanged by this work.
* **`api/ws_live.py` at 35%** — recorded debt under ADR 0017, §A6 option 2.

---

## §E42 — The facts reach the answer, and READ_ONLY is not "safe to send" (2026-09-10)

The last substantial gap in the desk. `support.answering` composed a FACTS block
and told the model to state no figure that was not in it — and **nothing filled
that block**. Every reply came from the department brief alone, so the strictest
half of the design was carrying the whole thing.

`support/facts.py` fills it from the routed department's own read-only actions.
`answer_question(facts=None)` now gathers; `facts={}` still means a caller
deliberately decided there are none. Conflating those two would make a
deliberate empty block indistinguishable from an unmeasured one, which is the
distinction the module exists to keep.

### The finding: the obvious implementation was a disclosure path

"Call every implemented READ_ONLY action that needs no arguments" is the natural
rule. Measured against the real registry, it calls:

    platform_engineering.scan_secrets      -> secret-scanner findings
    platform_engineering.walk_code         -> source
    platform_engineering.run_tests         -> the test suite, per support ticket
    research_intelligence.run_backtest     -> a backtest, per support ticket
    markets_execution.shadow_place_order   -> a simulated order

The first two are the serious ones: their output would be pasted into a prompt
sent to a **third-party model**.

> **The risk tier describes what an action does to the platform. It says nothing
> about what its output is, and the output is what travels.**

So `SUPPORT_FACTS` is a per-department **allowlist**, and the dangerous
exclusions are asserted by name, so putting one back is a deliberate act rather
than a diff nobody reads. Arguments are never invented either — only `operator`,
and only because `support_desk` is this caller's real identity, the same one
`answering` spends its model budget under.

### Two things running it found that reading it did not

**`default=str` makes everything serialisable.** The first `_renderable` used
`json.dumps(value, default=str)`, so a bare `object()` became
`"<object object at 0x7f…>"` — the unrenderable check passed and a memory
address was on its way to a hosted model as a measurement. A timestamp and a
`Decimal` are facts worth coercing; an arbitrary object is not, and `_coerce`
now refuses it.

**A permanently-unmeasurable fact was allowlisted.** Running the gatherer
against the real registry showed `news_intelligence.score_geopolitical_risk`
answering `nothing to score: 'text' was empty` — for every ticket, forever,
because the text to score is an argument this desk will not invent. A fact that
can never be measured is noise in a billed prompt and a control that can never
fire. Removed, with a test holding it out by name.

### What a real ticket now carries

Measured, not described — every allowlisted handler invoked against the live
registry:

| Department | Fact | Result |
|---|---|---|
| markets_execution | query_broker_status | `available: false, reason: broker_unavailable` |
| risk_compliance | check_drawdown | `available: true, passed: true` |
| data_ops | feed_health / stale_sources | `available: false` — no quality engine in this process |
| system_ops | service_health / recent_failures | `available: true`, 260 B / 1,967 B |
| research_intelligence | score_regime | `available: false, no_regime_for_symbol` |
| platform_engineering, notification_ops, news_intelligence | — | declare nothing, deliberately |

The departments' own `available: false` honesty flows straight into the prompt,
so the model is told *"broker_unavailable"* rather than left to guess a broker
state. That is the whole point: `ai/departments/` refuses to invent a number,
and the fact block refuses to hide that it refused.

### Rules held by test

* A handler that raises, times out, or returns something unrenderable
  contributes `None` → rendered as `not measured`, and logged at **ERROR**: a
  gatherer that quietly returns nothing looks exactly like a system with nothing
  to report (F248).
* A spent budget records absence rather than **omitting the key** — a key that
  vanishes lets the model assume the department had nothing to say.
* One dead action does not blank the block.
* A broken gatherer never takes the answer down; the facts improve an answer and
  are not a precondition for one.
* An escalated question gathers nothing — no measurement, no spend, no model
  call. The floor returns first.

Five counterfactuals, all failing correctly: allowlist widened to the dangerous
actions (4 failed), a failed handler contributing a plausible value (2), an
unserialisable value passed through (3), explicit facts overwritten by gathering
(2), and a broken gatherer taking the answer down (1).

`support/facts.py` at **100% statement and branch coverage**;
`support/answering.py` at 100%. **292 tests** across the support and department
suites.

### The desk is complete

Triage decides, tickets record and refuse, answering drafts from measured facts
or says it cannot, the API serves both audiences with separate projections, the
queue is live, and both consoles are built. What remains is operational rather
than structural:

* **`api/ws_live.py` at 35%** — recorded debt under ADR 0017, §A6 option 2.
* **No end-to-end test** drives a customer question through triage → facts →
  gateway → ticket → operator queue in one run. Each seam is tested; the chain
  is not.

---

## §E43 — The desk proven as a system, and nine tests that passed against a dead chain (2026-09-10)

`tests/integration/test_support_desk_end_to_end.py` — 18 tests driving a
customer question through the whole chain: triage → facts → gateway → ticket →
broadcast → operator queue → claim → reply → resolve → back to the customer.

Every seam already had a suite. Nothing ran the chain, so a break **between** two
green modules had nowhere to show up.

Real throughout: `support.triage`, `support.facts` and the department handlers it
calls, `support.tickets` on a real SQLite file, `api/support.py`'s routers, and
FastAPI's own dispatch. Two seams stood in for: the **gateway** (the one network
boundary, so the suite needs no model and no credential) and the **broadcast**,
which is *wrapped* rather than replaced so the real coroutine still runs and the
frames are captured.

Marked `integration`, not `e2e`. CI runs `-m "not slow and not e2e"`, so an
`e2e` mark would have made this a test that never runs — the defect class it
exists to catch, applied to itself.

### The finding: nine tests passed against a chain that wrote nothing

`hopefx-dead-controls` records F255 — a code-analyzer test wrote its sample into
`tmp_path`, the analyzer skipped any path containing `/test`, and every "this
must still be flagged" case passed against a scanner that never executed.

> **A harness that never ran agrees with every assertion.**

That was tested here rather than trusted. Breaking `open_ticket` so the store
commits nothing left **9 of 18 tests green** — including
`test_it_does_not_reach_the_operator_queue` and
`test_and_nothing_was_broadcast_for_it`, which assert *absences* and therefore
pass perfectly against a desk that does nothing at all.

`TestTheHarnessIsLive` is what catches it: five tests proving the routes are
mounted, a row reaches the real database, the gateway seam is reached, the fact
gatherer is reached, and a frame is broadcast — **before** any journey asserts
what did or did not happen. Under the silent-write break,
`test_a_ticket_reaches_the_real_database` fails and the harness declares itself
dead instead of quietly agreeing.

### Six inter-module breaks, each caught

| Break | Failures |
|---|---|
| The API stops asking the AI to answer | 6 |
| An unanswerable ticket is no longer escalated (silent ticket) | 2 |
| Facts are gathered but never passed to the prompt | 1 |
| An escalation is stored but never announced on the live channel | 3 |
| The customer projection reverts to the operator one | 1 |
| The operator queue stops filtering on `needs_human` | 1 |

None of these is visible to a unit suite: each module keeps its own tests green
while the chain between them is severed.

Under break 1 the two liveness tests fail *first* —
`test_the_gateway_seam_is_actually_reached` and
`test_the_fact_gatherer_is_actually_reached` — so the diagnosis points at the
severed call rather than at the six downstream assertions that also went red.

### What the chain proves that no unit test could

* A **real department handler**'s answer travels into a **real prompt**:
  `markets_execution.query_broker_status` reports `available: false` and the
  model is told `broker_unavailable` rather than left to guess a broker state.
* The floor **returns before either seam** — `gateway.call_count == 0` and
  `gather.call_count == 0` on an escalated question. No measurement, no spend,
  no model call.
* The frame sequence over one full handoff is exactly
  `escalated → claimed → operator_replied → resolved`.
* The customer reads the resolved thread with the operator's reply in it, and
  the raw response body contains neither `matched_on` nor `escalation_reason`.
* A customer reply after resolution reopens the ticket and puts it back in the
  queue.

289 tests green across the end-to-end, support and department suites.

### The desk is done

Triage decides, tickets record and refuse, answering drafts from measured facts
or says it cannot, the API serves both audiences with separate projections, the
queue is live, both consoles are built, and the chain is proven as a system.

The only outstanding item was **`api/ws_live.py` at 35%** — recorded debt under
ADR 0017, §A6 option 2. Closed in §E45; the module is at 81% and the entry is
deleted.

---

## §E44 — ws_live 32% → 48%, a wrong-side stop, and a ceiling that is not 80% (2026-09-10)

§A6 option 2, attempted. `tests/unit/test_ws_live_behaviour.py` — 53 tests
against the live socket's origin check, auth handshake, ATR stop-loss maths,
private-channel routing, broadcaster restart, and the three other endpoints'
auth. The module went from **32.11%** to **48%**.

**The debt entry stays.** 80% is not reachable by testing alone, and that is
measured rather than estimated. See below.

### The defect: a stop on the wrong side of the price

`_compute_atr_sl_tp` — 53 statements of money maths that had **never executed
once** — decided long or short with:

    is_long = direction in ("long", "buy")

Anything else was treated as a short. `"LONG"` or `"BUY"` therefore returned
`sl = 2030.0` against a `mid` of `2000.0`: a stop **above** a long entry, which
does not protect the position, it closes it.

Today's only caller lower-cases and maps to exactly `"long"`/`"short"` before
calling, so the hazard was not reachable — but the function is module-level with
a permissive signature, and the next caller need not be so careful. It now
normalises case and whitespace, which cannot change behaviour for the two
strings that reach it today. Three parametrised tests pin it.

Also verified for the first time: the percentage fallback really is 1% of mid,
the multipliers really are re-read from `SL_ATR_MULT`/`TP_ATR_MULT` at call
time as documented, the CSV tier really does produce a different level from the
fallback, and a malformed CSV falls through instead of taking the signal
broadcaster down.

### Why 80% is not reachable by testing

Three harnesses for the broadcaster loops had to be **killed**:

1. a patched `asyncio.sleep` raising `CancelledError` after N calls — but
   `ws_live.asyncio` *is* the global asyncio module, so the patch replaced sleep
   for the whole process, pytest-asyncio included;
2. the same patch yielding instead of raising — every broadcaster became a spin
   loop that outran the canceller;
3. real sleeps, `wait_for`, and a cancel — still hung, because something inside
   the loops blocks in a way cancellation does not interrupt.

The same shape holds for the three endpoints' **post-auth** paths: an
authenticated admin on `/ws/audit-events` enters a polling loop that
`wait_for` cannot interrupt either. Their auth and refusal paths are fully
covered; their loops are not.

Measured against the AST:

| Region | Statements | Testable in-process |
|---|---:|---|
| 7 broadcaster `while True` loops | ~269 | no |
| 3 endpoint post-auth loops | ~217 | no |
| module total (coverage-counted) | 1,104 | — |

Ceiling with both excluded: **~56%**. Even excluding only the broadcasters, and
assuming every other line were covered: **75.6%**. Neither reaches 80%.

A test that faked the event bus, Redis and the price feed to walk those loops
would prove the fakes work. That is the coverage theatre this repository already
has a name for, and it is worth less than the honest number.

### What would reach 80%, and why it was not done

Extract each loop body into a callable unit so the `while True` shell is three
lines and the body is testable:

    async def _tick_once() -> None: ...        # testable
    async def _eventbus_tick_broadcaster():
        while True:
            await _tick_once()
            await asyncio.sleep(_INTERVAL)

Mechanical, and behaviour-preserving in principle. It is also a structural
change to seven loops in the live WebSocket surface of a money-moving system,
verifiable here only by unit test — there is no real feed in this environment.
That is a **different decision** from the one taken in §A6, so it is filed
rather than assumed.

**Deleting the entry at 48% would be actively harmful**: the gate's rule is that
an unrecorded module below the floor *blocks*, so removing the line puts
`api/ws_live.py` back to blocking every commit that touches it — the state §A6
was created to escape. The line goes when the number clears 80%, and the gate
enforces that itself: a recorded module at or above the floor blocks with one
instruction, *delete this line*.

### §A6 option 2 — restated for the owner

* **Do the extraction.** ~7 loops, mechanical, unlocks ~269 statements and, with
  the endpoint loops, 80%. Cost: a structural change to the live socket,
  unverifiable here against a real feed.
* **Leave it at 48%** with the entry recorded and this section as its reason.
  Cost: the module keeps recorded debt, and the loops stay unexercised.

I did not choose between these. The first is a live-surface refactor and the
owner said "raise past 80%", not "restructure the broadcasters".


---

## §E45 — ws_live 48% → 81%, and the entry is deleted (2026-09-10)

§E44 concluded that 80% was **not reachable by testing alone** and put the
ceiling at ~56%, because seven broadcaster loops and three endpoint post-auth
loops block uninterruptibly in-process. That measurement was right about the
code as it stood. The conclusion drawn from it was wrong: the obstacle was the
**shape** of the module, not the difficulty of the tests. The owner authorised
the extraction §E44 had filed, and it is done.

`api/ws_live.py` measures **81%**. Its line in `docs/COVERAGE_UNMEASURABLE.txt`
is deleted, which the gate itself demanded — a recorded module that reaches the
floor **blocks**, with one instruction. It did, and that is the ratchet working
in the direction nobody ever tests.

### The shape of the change

Ten `while True:` bodies became callable units; each shell is now three lines.
Nothing about what the loops do changed — the bodies are the same statements in
the same order.

`break` cannot cross a function boundary, so every extracted body returns a
**sentinel**: the next state, or `None` meaning *the socket should close*. The
shells act on it. That contract is asserted structurally, not by convention:
`TestTheShellsStillDrainTheirBodies` parses `api/ws_live.py` and fails if any
loop calls a body without honouring the `None`.

| Body | What it decides |
|---|---|
| `_heartbeat_once`, `_account_update_once` | keepalive and account push |
| `_price_live_only_once`, `_yfinance_price_once` | what price reaches a dashboard |
| `_chartbot_once`, `_signal_message_once` | signal fan-out |
| `_eventbus_tick_once` | reconnect backoff (the attempt counter round-trips through the return) |
| `_pubsub_pump_once` | whether a notification or an audit record is delivered |
| `_heartbeat_only_once` | the Redis-less fallback |
| `_nuclear_stream_once` | whether an operator is told trading has halted |

The two pub/sub pumps were byte-identical apart from the message type, so they
are now one body with a **required** `message_type` — a caller that forgets it
fails rather than silently labelling an audit record as a notification.

### The extraction was the risk, and it bit

An AST-guided extractor did the mechanical work, and three of its bugs mattered:

1. `continue` rewritten to `return` by **indentation** — which loop a `continue`
   belongs to is an AST question, not a whitespace one. Ruff caught it.
2. Pre-loop statements dropped, leaving `_POLL_INTERVAL` undefined. Ruff caught it.
3. The near-miss: `walk(stmt, False)` where `stmt` *was* the `For` node
   converted the heartbeat's **inner** `continue` into a `return`, so the first
   dead connection would have aborted the whole sweep instead of skipping it.
   Nothing caught that but reading the output. It is pinned by a test now.

`_eventbus_tick_once` also fell through returning `None`, which would have
indexed the backoff table with `None` on reconnect; and the first fix put
`return attempt` **before** the `await asyncio.sleep(delay)`, which would have
made the reconnect spin. The repo's own unreachable-code gate caught the second.

### The defect the extraction caused, and the test that now catches it

Hoisting `_get_nuclear_state()` out of `ws_nuclear` put a `def` between
`@router.websocket("/ws/nuclear")` and the function it was written for. Python
does not complain. The decorator registered the **helper** — a synchronous,
zero-argument function — and `ws_nuclear` was never registered at all. The
module still imported, still linted, still type-checked, and the kill-switch
dashboard feed pointed at something that cannot accept a socket.

Shipped in commit `9c16c20`. Found by running the route table, not by reading
it. The hoist had also left a duplicate, unreachable copy of the body after the
`return`; that is gone too.

`tests/unit/test_ws_routes_are_wired.py` now asserts the wiring itself: every
`WebSocketRoute` in the module resolves to an async endpoint that takes an
argument, `/ws/nuclear` resolves to `ws_nuclear`, and no `_`-prefixed helper is
registered as an endpoint. This is the F176 shape — a control that exists and
never runs — and the route table is the wiring, so the wiring is what gets
asserted.

An earlier version of the shell test **re-implemented the shell inside the
test** and drove that. It would have passed against a shell that had lost its
call entirely, which is the one thing it existed to catch. It reads the module
now.

### What the extraction made testable, and what that found

The endpoints terminate now, so `ws_notifications`, `ws_audit_events` and
`ws_nuclear` can be driven **connect → auth → stream → teardown** against a fake
socket. Eighteen tests do. Among them: every non-admin role — including
`"administrator"` and `"ADMIN"` — is refused the audit stream, which is the
whole platform's superadmin action log (S6-02 shape, and it had never executed).

Two findings, both recorded rather than changed:

* **A Redis outage reaches these endpoints two ways and they behave
  differently.** A factory that *raises* degrades to a keepalive-only loop and
  the socket stays up; a factory that *returns None* closes it with 1011. Only
  the first is a fallback. Which one a client gets is a product decision, so
  both are pinned by test and neither is altered here.
* **The yfinance price path** derives bid, ask and `change_pct` itself and had
  never executed. It is correct: the spread straddles the mid, a first tick
  reports `0.0` rather than inventing a move (Rule 2), a non-positive price is
  refused rather than quoted, and one bad symbol does not stop the other eight.
  All of that is now asserted rather than assumed.

### Counterfactuals

Every guard added here was broken on purpose and watched to fail:

| Break | Goes red |
|---|---|
| a shell drops its body call | `test_each_body_is_called_from_a_loop_that_acts_on_the_sentinel` |
| `ws_audit_events` labels its stream `notification` | `test_the_endpoint_passes_its_own_message_type` |
| `_nuclear_stream_once` forgets `last_severity` | the crossing and resume tests |
| the `/ws/nuclear` decorator slips onto a helper | four tests in `test_ws_routes_are_wired.py` |

The message-type case is the one worth keeping: it passed the **first** time.
Every direct test of the shared pump stayed green, because the body does exactly
what it is told — only the call site proves which label an admin actually gets.
A parameter is not a control until something asserts its caller.

### One fixture bug, for the record

The first nuclear tests failed because the fake socket raised
`WebSocketDisconnect` whenever it had no queued input. A real client with
nothing to say produces a `TimeoutError`; the stream continues. The fake made
every pass look like a closing socket, turning assertions about the stream into
assertions about the teardown. Suspect the measurement — it held again.


---

## §E46 — Three safety failures that told nobody (2026-09-10)

The same defect three times, in the auth surface, each found by executing the
path rather than reading it. None of them is a bug in the control; each is a
control that stops working and reports it at DEBUG, which is off in production
(F248). The one moment the system is unprotected is the one moment nobody is
told.

`auth/service.py` went **67% → 81%** on the way, so it clears the floor and
needs no debt entry.

### 1. The change-password throttle

`/api/auth/change-password` takes `current_password`, which makes it a
credential-guessing surface: a stolen access token is a session, the password
is the account. The throttle is what stands between those two states, and it
was wrapped in `except Exception` that logged at DEBUG and carried on.

Failing open there is **correct** — a limiter fault must not lock a user out of
changing their own password, which is what they do when they think someone else
has access. What was wrong is that the log named the *fault*
("rate limit unavailable") and not the *consequence*. It now says the request
was served unthrottled, at ERROR, with the user and the address.

The throttle itself had never been executed by any test. The existing suite for
this route asserts source text — that the module does not name a column, that
it imports the right helper — which is how a route can be well covered and
never run.

### 2. Token revocation reads as "not revoked" during a Redis outage

`_TokenBlacklist.is_revoked()` falls back to a per-process set when the Redis
read fails. That set is authoritative only for a process that has never reached
Redis; once Redis has been serving, the JTIs live there and the set is empty —
so the call returns False and **a revoked token is accepted as valid**
(STRIDE-S). `revoke()` fails the same way in reverse: the write lands in one
process, so "sign out everywhere" leaves the token live on every other worker.

Both logged `"Suppressed exception: %s"` at DEBUG.

Both now log at ERROR naming the consequence. **The posture has since changed, and
this section was left describing the old one.** `revoke` and `is_revoked` no longer
report a state they cannot know: they raise `TokenRevocationUnavailable`, and both
`api/auth.py` and `auth/router.py` map it to **503 "Authentication service
temporarily unavailable"** — the request is refused rather than the token accepted.
`is_revoked` still consults process-local memory first, so a worker that really did
revoke a JTI keeps that answer.

That reverses the trade recorded above — sign a user out during a Redis blip rather
than accept a token whose revocation state is unknown — and it is the right way
round for this platform: the old behaviour failed **open** on a security check.

Two artifacts were still asserting the old behaviour when this was checked on
2026-10-13: this section, and
`tests/unit/test_token_revocation_survives_redis.py`, where **5 of 6 tests were
red at HEAD** — the only test of this control said the opposite of what the control
does. The tests now assert the fail-closed contract, and fail (7 of 9) when the
implementation is reverted to fail-open in a disposable copy.

### 3. TOTP secrets stored in plaintext

`encrypt_totp_secret()` returns the **plaintext** when `CONFIG_ENCRYPTION_KEY`
is unset, and `setup_2fa()` wrote it to the column under the comment
`# encrypted at rest`. The fallback carried its own comment —
`# fallback: store plain (warn in logs)` — and no warning was written anywhere.
A control described in a comment and implemented nowhere.

`config/startup_validator.py` requires the key for production, so this is a
misconfiguration path rather than a certain hole. It is still the second factor
for every user, and a database leak in that state is a complete 2FA bypass.
Now logged at ERROR; the false comment is corrected; whether enrolment should
*refuse* without a key is filed for the owner.

### What the coverage bought

The 2FA enrolment path and the account-lockout path had never executed —
between them most of the 33-point gap. Driven now against a real in-memory
SQLite with the real ORM models, not a stubbed `query()`, because the defects
worth catching there live in the interaction with the database: a secret stored
in the clear, a second factor live before it is confirmed, a lockout that counts
the wrong rows. A fake session answers for all three.

### Two harness bugs of my own, both the F255 shape

Worth recording because both would have left green tests proving nothing:

* A test asserting the throttle short-circuits before the password compare
  **passed with the throttle removed** — the DB was unreachable, so
  `verify_password` ran on no path at all. Fixed by giving the test a working
  DB seam and asserting liveness (the compare is reachable) before asserting
  the count.
* A fixture that set `auth.service._redis_sync = None` to "force the DB
  fallback" did nothing: the login path does `import redis as _redis_sync`
  **inside** the function, so that name is a local, not a module attribute. The
  tests were running against the real Redis in this environment, one test's
  lockout key outlived it, and a later test found the account already locked —
  under a randomised order, which made it look like a product bug. The seam
  that exists is `redis.from_url`.

Every guard added here was broken on purpose and watched to fail: silencing
each of the three logs, enabling 2FA at enrolment, and letting `disable_2fa`
keep the secret.


### 4. And a gate of ours that had been red since ff765d2

`scripts/ci/gate_g_import_discipline.py` enforces `data_layer`'s public surface
— exactly `orchestrator`, `tick_store`, `feeds.*`, as CLAUDE.md documents.
`api/data_layer.py` reached past it with `from data_layer.outage import
get_supervisor` when the feed-outage supervisor was added in ff765d2. The gate
has reported that as a **NEW violation** ever since, and
`tests/unit/test_gate_g_import_discipline_injections.py` has been red with it.
Nobody acted on it, this session included, until a full-suite run surfaced it.

The fix is not to widen the surface — that retires a rule to avoid following
it. Feed health is now exposed **on** the surface as
`data_layer.orchestrator.get_feed_outage_status()`, which is where the
relationship already lived: the orchestrator is what feeds the supervisor its
observations on every read. `api/data_layer.py` calls that.

Found on the way, and pinned rather than fixed: `data_layer/__init__.py:42`
binds the singleton `orchestrator` over the submodule name, so
`from data_layer import orchestrator` yields a `MarketDataOrchestrator`
**instance**, and — because `import a.b as c` resolves `b` as an attribute of
`a` before consulting `sys.modules` — so does `import data_layer.orchestrator
as m`. Only `from data_layer.orchestrator import <name>` reaches the module.
This is the same shadowing that cost time in `support/__init__.py` earlier in
this programme. Unbinding it is an API change for 86 production importers, so
it is documented by test instead.

### A contaminated measurement, for the record

The first full-suite run of this change reported six failures, five of them in
`test_password_change_and_enumeration.py`. All five passed in isolation. The
run had been launched **before** the edits and was still going while the
counterfactual passes were deliberately breaking and restoring the very files
those tests read. The suite was measuring me, not the code.

Diff failure sets, never counts — and never run a suite across your own edits.


---

## §E47 — What is left, measured; and one dead control armed (2026-09-10)

`python scripts/backlog_report.py` on a clean tree. The numbers below are that
run, not a recollection.

| Section | Measured |
|---|---|
| Specification capabilities | 233 rows · **233 live** · 0 staged · 0 planned · 0 discrepancies |
| Live capabilities with no production caller | 157 screened · **38 flagged** → **37** after this change |
| Documentation debt | 551 registered · 75 with no owner (T0–T2 rule) · 0 duplicate subjects · freshness check passes |
| Group 2 platform gaps | 19 outstanding (3 struck through) |
| Group 3 knowledge gaps | 6 outstanding (8 struck through) |
| Group 4 invariants | 21 recorded · **11 not yet AVAILABLE** |
| Safety gates | 48 gates · 48 proven able to fail · **0 unproven** | <!-- doc-metrics: historical, measured 2026-09-10 -->
| Safety gates | 49 gates · 49 proven able to fail · **0 unproven** |
| Coverage debt | 365 modules recorded |
| Owner decisions | §A1 (RPO/RTO), §A4, §A5, plus three opened this session |

Nothing is *planned but unbuilt* in the specification — every row is live. The
work left is in the second line: capabilities that are live and that nothing
calls.

### The one fixed here: `sec.secrets` was never armed

`ai/guardrails/output.py` scans model output two ways — regex shapes for
credentials with a distinctive form, and exact matches against **this
deployment's real values**. The module states plainly why the second exists:

> Patterns cannot cover a secret with no distinctive shape — this platform's
> own JWT signing key, a broker password, the system prompt. Registering the
> live values is what makes leakage of those detectable at all, and it is the
> only mechanism here that can catch system-prompt echo.

and `register_known_secret` states when it runs:

> Called at startup with values already in the process (the JWT signing
> secret, broker passwords).

**Nothing called it.** The only callers were tests. `_KNOWN` was empty in every
running process, so the exact-match arm scanned against nothing, the
system-prompt echo check did not exist, and `StreamScanner`'s holdback never
widened past its fixed floor. F176 exactly: a control that exists, is
documented accurately, and is never invoked.

`register_deployment_secrets()` now reads 21 named environment variables and
registers the values present; `init_env` calls it once the secrets are resolved
into the process. It returns a **count**, never the values or the names of what
matched — a registrar that returned its findings would copy the secret into the
caller's log line, which is the failure `_refuse` exists to avoid. Failure to
arm logs at ERROR and never blocks startup.

The counterfactual is kept in the suite as a test: without registration, output
containing the signing secret passes the scanner. That is what production did.

Screen after the change: **38 → 37**, with `sec.secrets` gone from the list.

### The 37 that remain, classified

Not a verdict — the screen matches symbols and misses aliases — but every row
below was inspected, not assumed.

**4 are false positives.** `arch.layer_a…d` are *derived roll-ups*:
`layer_state()` computes them from the rows beneath and is called at
`ai/hub/capabilities.py:2667`. They have no caller *of the id* by design. The
screen should know its own roll-up ids; until it does it reports four permanent
false positives, and a screen that always cries wolf four times teaches readers
to skim it.

**24 are the AI Hub frontend, and this is one finding, not 24.** Every one is a
module under `frontend/src/hub/` — `layout.ts`, `panelSchema.ts`, `modes.ts`,
`attention.ts`, `visionSource.ts`, `frameTriage.ts`, `a11yContrast.ts`,
`a11yLiveRegion.ts`, `a11yBreakpoints.ts`, `voicePrefs.ts`, `pronunciation.ts`,
`projection.ts`, `cognitiveStream.ts`, `SurfaceView.tsx`, `layoutStrategy.ts`.
They exist, they are tested, and **no component imports them**. Verified by
example rather than by count: `COLLAPSE_ABOVE` is used inside `place()`, which
is exported and imported nowhere — `hub/layout.ts`'s only non-test importer,
`PresencePanel.tsx`, takes `readLayout` and `suggestLayout` and nothing else.
`CognitiveStream` is imported only by `hub_panels_and_stream.test.ts`.

So the Hub's frontend was built as a library and never mounted. Wiring it is a
**build**, not a fix, and it is major UI work — which under `flow-by-flow` needs
a `flow-prototype` approval surface before any production UI lands. It is not
started here for that reason, and demoting the 24 registry rows to make the
screen quiet would be manufacturing a clean number, which is the defect this
programme exists to remove.

**9 are backend rows.** They were inspected, and the result corrects what the
sentence here first said — that each had "the same shape `sec.secrets` had".
**Eight of the nine are false positives.** The screen matches a symbol; production
reaches these another way:

| Row | Why the screen missed it |
|---|---|
| `perf.bounded_concurrency` | `DEFAULT_MAX_CONCURRENT` is a **default argument** of `JobRunner.__init__`; nobody names it. `get_runner()` runs from `api/safe_agent_platform.py` (3 sites) and `api/ai_core.py`. |
| `improve.patch_generator` | reached by **factory**: `core/startup_factories.py:770` calls `patcher.build_patcher()`, not `GatewayPatcher`. |
| `improve.honest_cycle_report` | same import: `from ai.improve import cycle, patcher` at line 763. |
| `parallel.long_running` | `ai.jobs.store` is imported by `ai/jobs/runner.py`, which production imports. Reached through a chain. |
| `debate.no_forced_consensus` | `ai.debate.session` is imported by `ai/agent/orchestrator.py`, `ai/debate/trade.py` and the package `__init__`. |
| `memory.working`, `memory.session` | `api/ai_memory.py` does `from ai.memory import tiers`. |
| `memory.user_controls` | `api/ai_memory.py` does `from ai.memory import governance`, at seven call sites. |

The `from pkg import module` form defeated my own first sweep twice before I
noticed — the grep looked for `from pkg.module import`. Worth writing down: it
is the same class of miss the screen makes.

**One is real.** `parallel.event_triggered` — `ai/bus/triggers.py` is reached by
nothing: not by symbol, not by module, not by `ai/bus/__init__.py`, which
re-exports `agent_bus`, `graph` and `lifecycle` and not `triggers`. Wiring
event-triggered parallel work into production is a feature decision, not a bug
fix, so it is filed rather than invented.

So the honest total: of 38 flagged, **1 was a dead control and is fixed**
(`sec.secrets`), 4 are roll-ups by design, 8 are backend false positives, 1 is a
real backend gap, and 24 are the unmounted Hub frontend.

**The screen itself was the thing worth fixing.** Thirteen of its 38 rows were
false — a third — and a report that cries wolf a third of the time teaches
readers to skim it, which is how `sec.secrets` survived in it. **Done below.**

### A regression this change shipped, caught by the clean run

Lifting `core/startup_factories.py` from the omit list turned
`test_coverage_gate_ratchet.py::TestReadingTheOmitList::test_it_finds_a_real_entry`
red: it proved `_coveragerc_omits()` works by naming a module that was in the
list, and the list no longer had it. A legitimate pin, broken by a legitimate
change.

It now names `core/acceleration/gpu_engine.py` — an exclusion whose reason is a
property of the machine (no CUDA in CI) rather than a claim about the test
suite, so lifting *that* would be a real decision rather than a correction. A
second test derives entries from the file itself and asserts the helper matches
every concrete one, so the next honest lift does not break the helper's own
test. And `test_startup_factories_is_no_longer_omitted` pins the lift, mirroring
`test_router_registry_is_no_longer_omitted` from §E37.

The first draft of the derived test picked `*/setup.py` — the first entry, and a
glob. Handing a pattern back to a matcher asserts it matches itself, which is
true of a matcher that does nothing. It filters to concrete paths now.


### And an exclusion that hid a module from the ratchet entirely

Arming the guardrail meant touching `core/startup_factories.py`, and the
coverage gate refused it:

> EXCLUDED by .coveragerc [run] omit, so it cannot be measured. Remove its line
> from the omit list (and add the tests it then needs) rather than looking for
> a missing import.

The justification in `.coveragerc` was *"Startup factories require full app
context; covered by integration/e2e tests, not unit tests."* False, and false in
exactly the way `core/router_registry.py`'s was in §E37 — a defect the file's
own comment already documents, three lines above the entry:
`tests/unit/test_startup_factories.py` and
`tests/unit/test_core_startup_factories.py` exercise it directly, **59 tests**
between them.

The exclusion is worse than recorded debt. A recorded module reports a number
and applies pressure; an excluded one reports nothing, can show neither debt nor
progress, and blocks any commit that touches it with a diagnosis that points at
a missing import which is not missing.

The omit is lifted. Measured with it lifted: **49%**, on a clean worktree at
`1a4a0a0` with the change absent, and **49%** after — so ADR 0017's conditions
1 and 2 are proven rather than claimed, and it is recorded in
`docs/COVERAGE_UNMEASURABLE.txt` with its evidence. It leaves the list when it
clears 80%, and the gate blocks until the line is deleted.

Two exclusions have now been found false under the same wording. The rest of
that omit list is worth the same look, and it has not had one.


---

## §E48 — The caller screen stops crying wolf, and catches itself lying (2026-09-10)

§E47 measured the screen's own error rate: 13 of 38 rows false, a third. Two
changes, both against that measured triage rather than a guess.

### Roll-ups are excluded, because they are false by construction

`arch.layer_a..d` are derived roll-ups — `layer_state()` computes each from the
rows beneath it — so they have no caller *of the id* by design. The screen now
reads `ROLLUP_IDS` (already exported by `ai/hub/capabilities.py`) and skips
them. Four permanent wolves, gone: 157 rows screened became 153.

### Module reachability is a SECOND signal, not a replacement

A symbol is not the only way to reach code. Production reaches the flagged
backend rows through a default argument, a factory, an import chain, and
`from pkg import module` — the form that defeated two hand-written sweeps. Each
row now carries `module_reached`, and the report splits:

* **UNREACHED** — nothing names the symbol *and* nothing imports its module.
  The strongest evidence this screen can give. **10 rows.**
* **SYMBOL-ONLY** — the module is imported, the symbol never named. Often a
  default, a factory or a chain, and then the row is false. Sometimes the
  module is imported for a *different* export and the symbol really is dead,
  which is exactly `hub/layout.ts`: imported for `readLayout`, while
  `COLLAPSE_ABOVE` sits behind an exported `place()` nobody calls. **23 rows.**

**Deliberately not folded into `uncalled`.** Dropping symbol-only rows would
have hit the ~25 figure §E47 predicted, and would have made the screen a report
that cannot fail — the shape this programme exists to remove. Both signals are
printed; the reader gets a triage *order*, not a shorter list. The prediction of
~25 is corrected to **33** for that reason, and the correction is the point.

### The screen was counting its own prose

Documenting the triage put `DEFAULT_MAX_CONCURRENT`, `GatewayPatcher` and
`COLLAPSE_ABOVE` into this module's docstrings. The sweep searches the
repository, so it found itself, counted itself as a production caller, and
**three rows silently left the flagged list.**

`security/code_analyzer.py` scanned docstrings as source (F255);
`scripts/verify_skill_claims.py` called four correct files broken because each
carried a comment quoting the defect it fixed. This is the same trap from the
other side, and worse: a false positive here wastes an inspection, a false
negative hides a dead control, which is the only thing the screen is for.

The module now excludes its own file, exactly as it already excluded
`ai/hub/capabilities.py`. Two tests pin it — one asserts the sweep does not
match its own source, one asserts the consequence, that a symbol named only in
the screen's prose stays flagged. Corroborated by the control symbol itself
dropping from 4 production files to 3: `CONTROL_SYMBOL = "PresenceAnywhere"`
was being counted too.

### Where the numbers land

| | |
|---|---|
| Rows screened | 157 → **153** (roll-ups excluded) |
| Flagged | 38 → **33** (37 after `sec.secrets` was armed, −4 roll-ups) |
| Unreached | **10** — `parallel.event_triggered` plus 9 unmounted Hub modules |
| Symbol-only | **23** — the 7 backend false positives and 16 Hub rows whose module is imported for another export |

Every remaining row is one to inspect. None is a wolf the reader has to learn
to ignore.

---

**2026-09-28 follow-up:** `core/startup_factories.py` now publishes a failed
health sweep to `ai.bus.health_failure` through `TriggerRegistry`. The trigger
enqueues a bounded, system-scoped operational notice; the sweep drains it
outside the bus callback. It attaches if the agent bus starts late and closes
its subscription on cancellation. `tests/unit/test_health_sweep_trigger.py`
exercises delivery, isolation, capacity refusal and late startup. The earlier
"reached by nothing" observation above is historical. This narrow notice does
not implement general event-triggered task execution, so
`parallel.event_triggered` remains staged. The static caller screen now sees
the narrow `TriggerRegistry` caller and clears its flag; it cannot infer
whether broad event-triggered work has a production execution path.
The Phase B state gate permits precisely the health-notice caller while the
row stays staged; a further production reference fails its fixed caller count
and requires a fresh scope review.
**2026-10-06 superseding runtime evidence:** the narrow-notice limitation above
no longer describes the current branch. `ai.jobs.triggered.TriggeredTaskDispatcher`
subscribes and enqueues reviewed task names,
`core.startup_factories.init_ai_triggered_tasks` starts the dispatcher/drain
loop, and `ai.agent.runtime` is reached by the scheduled orchestrated health
sweep. `parallel.event_triggered` is therefore live in
`ai/hub/capabilities.py`; the 2026-09-28 paragraph is retained only as the
historical state before that wiring landed.


## §E49 — The omit list was an accumulation, not a policy (2026-09-10)

Two exclusions had been found false under the same wording, each by accident —
`core/router_registry.py` (§E37) and `core/startup_factories.py` (§E47). A
third look, this time at every entry rather than the one a commit happened to
touch, found the pattern rather than the instances.

**18 of 23 concrete entries had unit tests importing them.**

| Module | Unit tests importing it | Stated reason |
|---|---:|---|
| `execution/engine.py` | 11 | measured-number comment (an earlier, partial fix) |
| `brokers/oanda.py` | 7 | "live-only — require real credentials" |
| `execution/fix_adapter.py` | 6 | measured-number comment |
| `execution/fix_router.py` | 5 | measured-number comment |
| `core/middleware.py` | 5 | "FastAPI-wired, covered by API integration tests" |
| `core/decision/HOPEFXDecisionEngine.py` | 4 | "requires full app wiring; covered by integration tests" |
| `brokers/oanda_stream.py`, `execution/hopefx_engine.py`, `core/page_routes.py` | 3 each | as above |
| `brokers/oanda_ws.py`, `execution/execution.py`, `core/risk/advanced_engine.py` | 2 each | as above |
| `brokers/interactive_brokers.py`, `ml/advanced_ai.py`, `execution/legacy.py`, `execution/_prom_metrics.py`, `core/health.py`, `core/acceleration/__init__.py` | 1 each | as above |

That set is the order path, the central decision pipeline, a risk engine, and
the broker for the next live-trading milestone. **The code that moves the money,
with a coverage figure nobody could see.**

The list was not a policy anyone maintained. It was an accumulation, each entry
inheriting a justification written for a different file. ADR 0018 records the
rule that replaces it: **a module unit tests import may not be excluded.**

### What survives, and why it can be trusted

Four entries remain, each with a reason that is a property of the machine or of
the module's dependencies rather than a claim about the test suite:

    core/acceleration/gpu_engine.py   CUDA hardware, absent in CI
    ml/rl_agent.py                    heavy optional deps, no unit importer
    core/background_tasks.py          no unit importer
    core/email_webhook.py             no unit importer

`tests/unit/test_coveragerc_exclusions_are_honest.py` re-checks all four on
**every run**, so the reason cannot expire unnoticed. An allowlist nobody
re-checks becomes a permission list. Both directions are counterfactually
proven: re-adding `execution/fix_adapter.py` turns the gate red, and making a
unit test import `gpu_engine` turns its allowlist entry red.

### Two entries the first pass got wrong, and how

* `core/acceleration/__init__.py` was excluded as "hardware-dependent". It is
  not: `tests/unit/test_core_acceleration.py` imports it without a GPU, because
  the package init guards on `HAS_TORCH`. The exclusion was inherited from the
  file beside it.
* `core/metrics.py` reached my own DELIBERATE list on the first pass, because
  no test contains `import core.metrics`. One contains
  `patch("core.metrics.SHARPE_N_TRADES")` — and patching by string imports the
  module. An import statement is not the only way a test reaches code, and the
  gate checks that form now.

### The superseded improvement, and why it was not enough

An earlier pass had already replaced the false justification on `execution/*`
with the modules' **measured** coverage, written into a `.coveragerc` comment,
and left the instruction "do not re-add a justification that names a test suite
without checking that the suite exists". That was right, and this builds on it.

Its limit is mechanical: a number in a comment has no pressure behind it. Five
of the six figures in that comment were already stale. The debt list does what
the comment cannot — the gate reads it, reports the current figure on every
commit that touches the module, and blocks with one instruction the moment one
reaches 80%.

### The numbers the lift made visible

Measured by `scripts/pre_commit_coverage.py` itself, so each figure is what the
gate will report rather than a number from a different kind of run.

| Module | Coverage |
|---|---:|
| `brokers/oanda_ws.py` | **100%** |
| `execution/engine.py` | 77% |
| `execution/_prom_metrics.py` | 75% |
| `brokers/oanda.py` | 73% |
| `brokers/interactive_brokers.py` | 69% |
| `core/middleware.py` | 67% |
| `execution/legacy.py`, `core/decision/HOPEFXDecisionEngine.py` | 66% |
| `brokers/oanda_stream.py` | 64% |
| `execution/hopefx_engine.py` | 63% |
| `core/page_routes.py` | 58% |
| `execution/fix_router.py` | 57% |
| `execution/fix_adapter.py` | 35% |
| `core/metrics.py` | 33% |
| `core/risk/advanced_engine.py` | 27% |
| `execution/execution.py` | 18% |
| `core/health.py` | **0%** |

Three things in that table were not visible from anywhere before.

**Fourteen of them were already recorded as debt.** They sat in
`COVERAGE_UNMEASURABLE.txt` *and* in `.coveragerc`'s omit at the same time, so
the entry could never be acted on: the gate cannot report a figure for a module
it may not measure, and the line described nothing. Belt and braces, where the
belt made the braces unreachable.

**One had earned its way off and nobody could tell.** `brokers/oanda_ws.py`
measures **100%** — excluded, recorded as debt, and fully covered. The gate
demanded its line be deleted the instant it could see it. An exclusion hides a
success exactly as well as it hides a failure, and this is the case that shows
it, because there was nothing to fix and no way to find out.

**`core/health.py` measures 0%.** A health endpoint with no test executing it,
excluded as "covered by API integration tests".

Only **two** needed a new line: `execution/engine.py` at 77% — three points off
the floor and the cheapest win in the file — and
`core/decision/HOPEFXDecisionEngine.py` at 66%, the central 5-phase pipeline
CLAUDE.md names as a key entry point.

### And a CI gate that has been measuring a curated subset

`.github/workflows/ci.yml` runs:

    coverage report --rcfile=.coveragerc --include="execution/*" --fail-under=80

The omit applies at collection, so the coverage data had no rows for
`execution/execution.py`, `hopefx_engine.py`, `fix_adapter.py`, `fix_router.py`,
`legacy.py`, `_prom_metrics.py` or `engine.py` — most of the package.
**"execution/ ≥ 80%" was a true statement about whatever was left.**

This is the same defect an earlier pass already fixed for `risk/`, and the test
that pins it (`test_the_risk_core_is_measured`) exists because of that fix. For
`risk/` it worked out — those files measure 82–89%. For `execution/` it does
not: the package's real figures are the table above.

**Not decided here.** Changing the floor on a money-path gate is the owner's
call, and the options — ratchet it to today's measured number, hold at 80 and
accept red CI, or scope it to a named list — trade differently. Filed. What is
not optional is that the number changed, and it is visible rather than quiet.

---

## §E50 — §A35 confirmed, and the audit chain does not cover who did what (2026-09-10)

The filed claim was that a superadmin action taken during an audit-storage
outage leaves a chain that still verifies clean. Confirmed by execution, and it
is four defects rather than one — plus a fifth found on the way that is more
serious than the item this started from.

### 1. `verify_integrity()` verifies its own memory

It walks `self.records`, the in-memory list. A record whose write failed is
still in that list, so the chain verifies clean over records the file does not
contain — and the file is the only artefact anyone outside the process can
inspect. A check that reads its own memory cannot disagree with itself (F176).

`verify_persisted_integrity()` reads the log file. It returns True, False, or
**None when there is nothing to verify** — an empty or absent log is not a
verified one, and reporting it as True is how an outage becomes a clean bill of
health (Rule 2).

### 2. The async write's exception was discarded

`_persist_record` scheduled `_async_write` with
`add_done_callback(lambda _: None)` — a callback that throws the result away,
exceptions included. Under FastAPI there IS a running loop, so **this is the
path production takes.**

Not *silent*, precisely, and the first draft of this section said it was:
asyncio emits "Task exception was never retrieved" when the task is
garbage-collected. That is not a substitute — it arrives at an unpredictable
time, from the `asyncio` logger, naming no record, no actor and no action. The
callback now retrieves the result and reports the loss **with the record's
identity**, which is what an operator needs to reconcile the gap.

### 3. `mkdir` sat outside the try that guarded the write

An unwritable log location raised `FileNotFoundError` straight into `append()`,
so the audit write could **crash the superadmin action it was recording** —
while an ordinary write failure two lines later was swallowed. One fault, two
opposite behaviours, neither designed. Both now report through one path and
neither raises into the caller.

### 4. The sync and async paths reported differently

Unified on `_report_lost_record`, so the message shape does not depend on
whether an event loop happened to be running.

### 5. The chain does not cover `actor`, `action`, `level` or `category`

Found because a test that tampered with `actor` in the persisted log **still
verified clean**. `_calculate_hash` hashes exactly four things:

    {"seq", "prev_hash", "timestamp", "data_hash"}

The payload is protected. **The attribution is not.** Rewriting who performed an
action, or what the action was, leaves a log both verifiers pass.

This is the SEC/CFTC trade-reporting chain, and "who did what" is the entire
point of the artefact. It is the most serious finding in this sequence, and it
is **pinned as observed, not fixed**: widening the hash input invalidates every
record already written, so it needs a versioned record format and a decision
about existing logs — a change to a compliance artefact, not a bug fix. Filed,
with a recommendation.

`tests/unit/test_audit_persistence_failures_are_visible.py` parametrises all
four fields, tampers with each, and asserts verification still returns True.
When the fix lands, that test flips to asserting detection.

### One harness bug of my own, the third of this shape

The async test passed before the fix. It matched asyncio's GC warning, whose
traceback repr contains the path `compliance/auditor.py` — so a naive
`"audit" in message` check found it and proved nothing. The assertion now
requires a record from the `compliance.auditor` logger itself, and that the
message names the lost record. Same family as the `_redis_sync` fixture (§E46)
and the global-count assertion (§E47): a search that can match something other
than what you meant is not a measurement.

---

## §E51 — The production-readiness script said "ready" without checking, and "not ready" without cause (2026-09-10)

Reached from §E49's `execution/` measurement: `execution/execution.py` measures
17.75% and has **no production importer**, so it looked like a quarantine
candidate. Tracing who touches it led to
`scripts/e2e_production_validation.py`, whose 22 checks stand behind the
sentence *"All critical checks passed. System is production-ready."* and none
of which was tested.

### Two checks named an import they never performed

**"Execution: ExecutionEngine imports cleanly, no forbidden imports"** read
`execution/execution.py` as TEXT and imported nothing. `ExecutionEngine` is in
`execution/engine.py` — a different file the check never opened. So it screened
a module with no production importer while the class in its own title went
unchecked, and "imports cleanly" was tested by nothing. It also checked exactly
one forbidden pattern where the neighbouring checks test seven and nine.

**"API: data_layer router importable, no forbidden imports"** did the
forbidden-import half properly and never imported the router.

Both now do what their names promise: import first, then screen the file that
defines what they imported. Neither is loosened — both still fail on a
forbidden import, and now also on an import error, which is what they always
claimed to catch.

### And it was failing on a rule two other gates contradict

Run by hand, the script reported a CRITICAL violation and printed "Fix before
deploying":

    core/startup_factories.py: from data_layer.feeds.

`data_layer.feeds.*` is **public**. CLAUDE.md line 114 says so, ADR 0013 says
so, and `scripts/ci/gate_g_import_discipline.py` — the gate that actually runs
in pre-commit — holds `"feeds"` in `DATA_LAYER_PUBLIC`. Three sources against
one script, and the script is the one not wired into CI, so the disagreement
was invisible until someone ran it.

The import it flagged is legitimate and predates this work (`4ad538e`). The
script's list was stricter than the documented boundary. It is aligned now, and
a test fails if the two lists diverge again — because two gates enforcing one
boundary must not disagree about where it is, and *a detector that cries wolf
trains its readers to ignore it*, which is a warning this repository already
wrote down in `compliance/auditor.py` about this exact failure mode.

**After: 21 checks recorded, 0 failures.**

### The script is not run in CI

`grep` over `.github/` and `Makefile` finds nothing. All 22 checks are
advisory, which is how a check could name the wrong file, and a rule could
contradict pre-commit, for as long as either has existed. Wiring it in is a
decision about build time and about what should block a deploy — filed, not
taken.

### Three of my own filtering mistakes, in one investigation

Worth recording together, because they are one habit:

* I nearly reported `validate_environment` as having no production caller —
  `head -6` had cut `app.py` out of the results (§E50 context).
* An AST sweep flagged three checks as asserting nothing. All three are
  genuine: `__import__(m)` raises, and `raise AssertionError` is not an
  `assert` node. My detector counted the wrong things, and only reading the
  bodies caught it.
* Hunting the failing check, I filtered the run output with `grep -vE "INFO"` —
  and `record()` logs failures at INFO, so I removed exactly the line I was
  looking for.

Each was a search that could match something other than what I meant. The same
shape as the harness bugs in §E46, §E47 and §E50, on the reading side rather
than the writing side.

---

## §E52 — The AI OS specification, mapped against what this repository actually enforces (2026-09-10)

The owner supplied `MASTER_AI_OPERATING_SYSTEM_CCAM_DERIVED_ARCHITECTURE_SPECIFICATION_v1.0`
with a directive that begins *"Do not treat this document as permission to
replace, bypass, weaken, disable, or ignore anything that already exists"* and
*"First inspect and understand the existing system."*

So the first deliverable is not code. It is an answer to the question the
directive implies: **of the 26 invariants the specification names in its §30,
which does this platform already enforce?**

### The answer

    26 AOS invariants · 4 covered · 14 partial · 8 absent

*As first mapped on 2026-09-10 this read `2 covered ... 11 absent`. The figure
above is the current one, because this is a living document and the check in
`scripts/doc_metrics.py` measures it against the register on every commit.
AOS-EVID-028 moved from absent to covered on 2026-09-11 — see §E54. AOS-EVAL-089
moved from absent to covered on 2026-10-06 when capability readiness became a
measured vector instead of one state label.*

`docs/ai/specs/AOS_INVARIANT_REGISTER.toml` carries the map, one row per
invariant, each naming the predicates or mechanism that enforce it and — where
they do not — stating the gap. Four are covered now: `AOS-GOV-070` (No
Self-Elevation), `AOS-API-001` (executable/API/documentation reconciliation),
`AOS-EVID-028` (evidence-backed epistemic monotonicity), and `AOS-EVAL-089`
(capability-specific readiness vectors).

**This is a map, not a plan.** Several of the eight absent rows are meaningful
only once the AI OS has planes this repository does not have. Which of them to
build is the owner's call, and nothing here presumes it.

### Why it is a TOML file with a checker, and not a document

A prose conformance map is a claim that was true once. Rename a predicate and
every row naming it keeps reading as coverage; the map cannot tell you it has
gone stale. That is F255 — a checker that reads prose is not reading code.

`scripts/aos_conformance.py` resolves every claim instead of reading it: each
name in `predicates` must exist in `invariants.registry.discover_predicates()`,
each path in `mechanism` must exist on disk, `COVERED` must carry one of those
two, `ABSENT` may carry neither, and `PARTIAL`/`ABSENT` must say what is
missing. It runs in `pre-commit`, triggered by the register, by the script, and
by **any change under `invariants/`** — because a rename there is precisely
what turns a row into fiction.

Its positive control refuses (exit 2, not a finding) when the registry
discovers no predicates at all. Without it, an `invariants` package that failed
to import would make every row resolve identically and the run would still
print a total.

### One row was already fiction, and the checker is why it is not now

`AOS-API-001` was written as `COVERED` naming `verify_platform_identity`. That
predicate is real — and it asserts the platform gained no *undeclared
capabilities*, which is a different claim entirely from API/documentation
reconciliation. It would have resolved green forever while describing something
the repository does not do. The row now names the generator and the test that
actually enforce it, and the register grew a `mechanism` field so a control
enforced by a script rather than a predicate can be stated honestly instead of
borrowing a predicate that fits the schema.

### `verify_dual_control` is two different predicates

Mapping the register surfaced a name collision. `invariants/assurance.py`
defines `verify_dual_control(action_sensitive, distinct_approvers)` under **No
Loss Of Human Control**; `invariants/governance.py` defines
`verify_dual_control(approvals, required)` under **No Unauthorized Capital
Movement**. Different signatures, different constitutional rules, same name.

Python keeps them apart by module. A register naming predicates as bare strings
cannot, and the first version of the checker flattened the inventory into a set
— which is also why it reported 338 predicates where CLAUDE.md and the
invariants skill both say 339. Both numbers were right: 339 definitions, 338
distinct names.

The inventory is now kept as `name -> [modules]`. A bare name defined in more
than one module resolves, but is reported as a note asking the row to qualify
it; a qualified name (`governance.verify_dual_control`) is checked against that
module. Neither predicate has a production caller today — only tests — so
nothing is mis-wired. It is a trap for the next person who greps.

### Documentation that can no longer drift

`scripts/doc_metrics.py` now measures the four AOS figures, so a document
stating them is checked against the register on every commit. Each pattern
requires the separator the report line uses (`3 covered · 14 partial`), because
"covered", "partial" and "absent" are ordinary English — the same narrowing
`gates_total` needed after it read "8 gates left" as a total.

Adding the gate took the evidence ledger 27 → 28, which made six lines of this
document stale in the same commit. Those are corrected. Three tests in
`test_doc_metrics.py` were also filtering drift by metric across the whole
repository rather than by their own fixture, so real drift anywhere made them
red under a name that said the opposite; they are scoped now.

---

## §E53 — CI has enforced nothing for two days, and the coverage gate has 683 unreported findings (2026-09-11)

Both found while trying to land an ordinary documentation commit. Neither was
caused by it. Both are the same shape as every other finding in this programme:
a control that exists, is configured correctly, and does not run.

### CI is not running. It has not run for at least 30 consecutive pushes.

Runs 4357–4386, spanning 2026-09-09 09:18 to 2026-09-10 02:07, every one
`failure`, with durations of **3 to 72 seconds**.

In run `34428186962` all seven jobs — `pre-commit`, `test (3.11)`,
`test (3.12)`, `typecheck`, `frontend`, `build-cpp-shim`, `dependency-scan` —
were created at `02:07:20` and completed at `02:07:22`. Two seconds, all of
them, simultaneously. Their logs return **HTTP 404**.

A job that fails on a test produces logs. A job with no logs that ends two
seconds after creation never started. Seven of them ending together is not seven
failures; it is one refusal upstream of all of them — the signature of GitHub
Actions being disabled for the repository or an account spending limit being
reached.

**This is owner-actionable and nothing in the repository can fix it.** It needs
the repository's Actions settings and the account's billing checked.

The consequence is the part that matters. `.github/workflows/ci.yml` runs
`pre-commit/action@v3.0.1`, which defaults to `--all-files` — so CI is where the
*whole* gate set was supposed to run, as opposed to the staged subset a local
commit sees. For at least two days:

* the pre-commit gate set has enforced nothing in CI;
* the 3.11/3.12 test matrix has run nothing;
* typecheck, the frontend build and the dependency scan have run nothing.

Every "CI enforces this" sentence in these documents has been false for that
period. The gates themselves are fine — `pre-commit run` locally still passes
each one, and that is what has actually been holding the line.

### The per-module coverage gate has 683 findings it has never reported

Running `pre-commit run --all-files` locally — which took about 90 minutes,
because it invokes pytest once per module, roughly 400 times, two at a time —
produced:

| Finding | Count |
|---|---:|
| Modules in `docs/COVERAGE_UNMEASURABLE.txt` that now measure ≥ 80% and must leave the record | 156 |
| Modules where coverage could not be measured (the paired test does not import the module, or fails to collect) | 297 |
| Modules genuinely below the 80% floor | 230 |
| **Distinct modules involved** | **292** |

The gate is not broken. Its **scope** was never what the documentation implies.
The hook carries `pass_filenames: true`, so on a commit it measures only the
modules in that commit. The full sweep was CI's job, and CI is dead. So these
683 findings have been accumulating with nothing able to report them.

156 of them are *good news that the ratchet cannot record*: modules that
improved past the floor while their exclusion lines sit in
`COVERAGE_UNMEASURABLE.txt` claiming otherwise. An exclusion that no longer
describes anything is exactly how a ratchet quietly stops being one — the gate
says so in its own message, and no one has been able to hear it.

### Why this commit was not blocked by either

The change that surfaced them is markdown plus one test file: **zero production
Python**. Run as a real commit runs it, `pre-commit run` on the staged set
reports the coverage gate as `(no files to check)` and every other hook as
`Passed`. The 292 failing modules are ones this work never touched.

That attribution is by construction rather than by a clean-worktree baseline —
the counterfactual would cost another 90 minutes, and it is recorded here as not
run rather than implied.

---

## §E54 — Spatial intelligence starts with what it may not claim (2026-09-11)

The owner specified a Spatial Intelligence & World Creation system: a universal
3D builder, a construction brain, an interactive world model, a simulation
laboratory, a construction time machine, a video director, a multi-agent design
studio, a what-if laboratory, automatic design alternatives, reality-to-3D,
3D-to-reality documentation, spatial memory, a persistent digital twin, an
AR/VR layer and spatial voice interaction — integrated as a native AI OS
capability rather than a separate 3D feature.

And named one feature **absolutely essential**: *the AI should know what it does
not know.*

That one is built. The other fifteen are specified in
`docs/ai/specs/SPATIAL_INTELLIGENCE.md` with their status measured from the tree.

### Why that one first, and not the builder

A 3D system produces persuasive artifacts. A generated house looks built; a
generated car looks engineered; a solver returns a number to four decimals. Each
is a value nothing verified, presented as though something had — the defect
class this programme has spent itself removing, now with the widest blast radius
it has had, because the output is *beautiful* and beauty reads as correctness.

Build the renderer first and every later safety rule is retrofitted onto a
system whose outputs already look authoritative. Build the ladder first and
every capability that lands has to say what rung it earned.

### The ladder, and the four rules that are enforced

`NOT_ASSESSED → VISUALIZED → PROCEDURALLY_GENERATED → ESTIMATED → SIMULATED →
VALIDATED → EXTERNALLY_VERIFIED → HUMAN_APPROVED`

1. **A claim rises only on evidence supporting that rung.** A finite-element run
   is evidence for `SIMULATED`; it is not evidence anyone approved anything.
2. **A claim may always fall, with no evidence.** Learning something is worse
   must never need a permit, or the system sits on stale assurance.
3. **A composite is the MINIMUM of its parts.** Not the mean, not the best. This
   single rule is what stops "the render finished" becoming "the house is safe
   to build".
4. **Readiness is never inferred from assurance.** `EXTERNALLY_VERIFIED` is not
   approval; approval is a named person on every required aspect.

Plus the floor: an aspect nobody assessed is `NOT_ASSESSED` **and appears in the
report**. Never omitted — a missing row reads as a row with nothing wrong, so a
report that drops the unexamined gets shorter as the work gets sloppier. Rule 2
of this codebase, applied where the unmeasured thing is whether a building
stands up.

So the system cannot say "this house is safe to build". It says:

    3D design                        PROCEDURALLY_GENERATED
    Structural simulation            SIMULATED
    Building-code compliance         NOT_ASSESSED
    Professional engineering review  NOT_ASSESSED     required
    Overall                          NOT_ASSESSED     (rule 3)
    Construction readiness           NOT READY        blocking: 2 aspects

### It is enforced, not merely available

`ai/spatial/assurance.py` holds the rules at the construction site.
`invariants/spatial.py` holds five predicates at the boundary where a spatial
result crosses into a decision — because a module holding correct rules that no
decision path consults is F176, and it would be an expensive instance.

Predicate count **339 → 344**. Both constitutional rules used are pre-existing
(*No Unverified AI Decision*, *No Silent Failure*); inventing a new one is a
governance decision, not a code change.

### This closes an AOS gap that was open

**AOS-EVID-028, Epistemic Monotonicity Requires Evidence** — recorded ABSENT
when the register was built on 2026-09-10 — is now COVERED by
`spatial.verify_epistemic_monotonicity`. AOS-STATE-019 gained two predicates.

    At that point the register read covered=3, partial=14, absent=9.

The spatial work needed that invariant first and hardest, which is why it is the
one that got built. The register updated itself the moment the predicates
landed, and `doc_metrics` then blocked on two lines of this document still
stating the old figure — the ratchet doing exactly its job.

### Three capabilities are already partly real, and set the standard

They were found by inspection before any design, and their discipline is why
this extends them rather than starting beside them:

* `frontend/src/hub/spatial.ts` — *"Position is measured or it is not claimed."*
  No `DOMRect`, no position; it says "the risk table" rather than inventing a
  corner.
* `frontend/src/hub/sceneGraph.ts` — refusals rather than silent nothings; an
  unknown id throws, and a containment cycle is refused at the edge.
* `frontend/src/hub/surface3d.ts` — *"A hole is never interpolated."*
  `warrants3D` refuses more often than it accepts, and WebGL stays honestly
  unavailable rather than claimed.

### Evidence

32 tests, all red before the modules existed. Every rule proven able to fail by
mutating the implementation rather than a fixture: seven mutations of the ladder
(allow an unevidenced rise, ignore what evidence supports, make falling require
evidence, composite takes the best part, empty composite turns optimistic,
readiness settles for `SIMULATED`, unassessed aspects dropped from the report) —
each killed exactly the tests that describe it, and the restored baseline is
green. A further test asserts the registry actually discovers all five
predicates, because the naming convention *is* the registration mechanism.

### Not claimed

No solver, renderer, reconstruction pipeline or video encoder exists. Fifteen of
sixteen capabilities are `planned`, and the specification says so in a table
measured from the tree rather than aspired to.

---

## §E55 — The 3D builder begins with a graph, not a renderer (2026-09-11)

Capability #1, the Universal 3D Builder, started — and specifically its
*representation*, approved as the first slice ahead of geometry-first and
generator-first.

The reason is that every question the surrounding capabilities actually ask is a
graph question, and none of them needs triangles to be answered:

    "What is this connected to?"     connections_of
    "What happens if I remove it?"   removal_impact
    "In what order is it built?"     assembly_order
    "What does it take to build?"    bill_of_materials

The Construction Brain (#2), the Interactive World Model (#3), the Time Machine
(#5), the What-If Laboratory (#8) and the documentation generator (#11) all sit
on those four. Geometry attaches to a component later; a component cannot attach
to geometry retroactively without redoing the model, which is what decides the
order.

`ai/spatial/world.py`. Four capability rows moved from `planned` to `partial`,
and the specification says which half of each is real.

### A load path is a claim

`removal_impact` returns `PROCEDURALLY_GENERATED` and never more. The graph knows
a beam supports a floor because **somebody declared the connection** — an
assertion about a drawing, not a measurement of a building.

Enforced twice deliberately: the result carries its rung, and
`verify_structural_claim_requires_solver` refuses a republished claim at
`SIMULATED` or above with no solver run. A rule enforced only at its source is a
rule enforced by whoever remembers it, and *"the model says the floor stays up"*
becoming *"the floor stays up"* is the step that turns a drawing into a
demolition decision. Predicates **344 → 345**.

### Refusals taken from code that already works here

* **A support cycle is refused when the edge is added** — `ai/bus/graph.py`'s
  rule. A cycle found at traversal means a structure has already been ordered,
  costed or drawn on the assumption it was sound.
* **Only `SUPPORTS` is held acyclic.** Pipes and wiring legitimately loop; a ring
  main is not a structural impossibility, and refusing it would teach people to
  model plumbing as something else.
* **An unknown id raises** — `frontend/src/hub/sceneGraph.ts`'s rule. An empty
  list for a typo reads identically to one for a component that genuinely carries
  nothing. One is a misspelling, the other is a cantilever.
* **A component with a second support is not reported unsupported.** A warning
  that fires on every removal is one people switch off, and the second beam is
  the whole reason the floor is still up.

### Two tests were passing for the wrong reason, and the counterfactual found it

Nine mutations were run against the implementation. Seven killed the tests that
describe them. **Two survived**, and both were tests green for a reason other
than the one they named:

* *"a connection to an unknown component is refused"* used `SUPPORTS`. With the
  endpoint guard deleted the call still raised `UnknownComponent` — from the
  cycle check reaching `supports('ghost')`. Same exception, different rule, test
  none the wiser. It now uses `FEEDS`, which never reaches the cycle check, so
  only the endpoint guard can refuse it, and it additionally asserts no dangling
  edge was left behind.
* *"a non-structural cycle is allowed"* used a pure `FEEDS` loop. The detector
  only walks `SUPPORTS` edges, so that loop is invisible to it whether or not the
  check is kind-scoped — the test could not distinguish the two. A second test
  now uses a **mixed** loop (a riser supports a pump that feeds back into it),
  which is the case that actually discriminates.

Re-run after the fixes, both mutations die. This is the third time in this
programme that a green test has turned out to be measuring something other than
its name, and the second time the counterfactual is what caught it — reading the
tests would not have.

### Evidence

41 tests for the world model and its invariant, all red before the modules
existed. **100% statement and branch coverage** across `ai/spatial/assurance.py`,
`ai/spatial/world.py` and `invariants/spatial.py` — 61 tests over the three.
Nine mutations, each killing exactly the tests that describe it, baseline
restored green. The diamond test exists because the cycle detector's visited-set
branch was the one line coverage could not reach: without it the detector
re-walks a subtree per path, which is exponential on a real structure.

### Not claimed

No geometry, no renderer, no solver, no generation from text, sketch, image,
voice or CAD. The builder can describe a structure and answer questions about it;
it cannot draw one, and the specification's status table says so.

---

## §E56 — The Time Machine, and the rule it protects that was untested (2026-09-11)

Capability #5, the Construction Time Machine, on top of `assembly_order()`.
`ai/spatial/timeline.py`: step through a build, inspect any stage, branch from
any point. Capability #8's branching comes with it, because *"what if this
building were twice as tall"* is a branch taken at a stage and compared against
the trunk, and the branch has to know what it diverged from.

Five rules:

1. **A Construction snapshots its world.** `World` is mutable — `add` and
   `connect` are public and are how anything gets built. A live reference would
   let history rewrite itself: edit the world, and the build recorded an hour ago
   silently becomes a different build, with no diff and no event.
2. **A stage is `PROCEDURALLY_GENERATED`.** A sequence derived from declared
   dependencies, not an observation of anybody building anything.
3. **`at()` out of range raises.** Clamping answers "step 999" with a picture of
   a finished building.
4. **A connection is live only when both ends exist.** Otherwise stage 1 shows a
   beam bolted to a floor that has not been built. Real in the design from the
   moment it is declared; real in the build only once both ends are standing.
5. **A branch never mutates its trunk**, and records where it diverged.

### Rule 1 was the headline rule and the tests did not cover it

Seven mutations. Six killed their tests. The survivor was **replacing the
snapshot with a live reference** — the single thing the module exists to
prevent — and all fourteen tests stayed green.

The test asserted on `stages()`, which is computed once in `__init__` and frozen
either way, so it is identical whether the world is copied or referenced. Adding
a component afterwards did not discriminate either: `at()` filters connections to
what is standing, and a newly added component never is.

What discriminates is a connection between two components that are **already
installed**. It passes the standing filter, so with a live reference it appears
in a state recorded before it was drawn. Two tests now cover it — that one, and a
direct `Construction(w).world is not w`. Re-run, the mutation dies.

That is the fourth green test in this programme found to be measuring something
other than its name, and the third caught by mutation rather than by reading.
The pattern is consistent enough to state plainly: **a test written from the
same understanding that produced the code inherits its blind spots.** Only
breaking the code finds them.

### A smaller one, worth recording

`test_a_branch_rebuilt_after_an_edit_reflects_it` was written asking for step 5
of a three-step build. `StageOutOfRange` refused it — rule 3 catching an
off-by-three in the test that was written to exercise rule 5. A guard that fires
on its author the same hour it is written is a good sign about the guard.

### Evidence

16 Time Machine tests, all red before the module existed. Seven mutations, each
now killing exactly the tests that describe it. **100% statement and branch
coverage across the whole `ai/spatial` package and `invariants/spatial.py`** —
79 tests over four modules, 252 statements, 76 branches, none missed.

`World` gained one public accessor, `component(id)`, added test-first and holding
the same rule as every other lookup there: an unknown id raises rather than
returning `None`.

### Not claimed

No playback UI, no speed control, no solver behind the branches. The Time Machine
can produce the sequence and the state at any point in it; nothing animates it,
and the What-If Laboratory can branch but cannot yet tell you what the branch
would cost or whether it would stand.

---

## §E57 — The simulation frame ships before the physics, and the comparison refuses to rank (2026-09-11)

The owner asked for the previous entry's "not claimed" list to be closed: no
playback UI, no speed control, no solver, and a What-If Laboratory that could
branch but could not say what a branch would cost or whether it would stand.

Three of the four are now addressed. The UI is not, and deliberately: a major
UI/UX surface needs `flow-prototype`'s approval gate before production
implementation, and that gate is not something to skip because the backend is
ready.

### The Simulation Laboratory is a frame with nothing in it, on purpose

`ai/spatial/simulation.py` can name nine domains and refuse all nine. That is
the useful half, and it shipped first for a specific reason.

A laboratory that always returns a number is the most dangerous component in
this system. `removal_impact` is safe because it is labelled
`PROCEDURALLY_GENERATED` and its graph is visible. **A simulation result looks
like physics.** Answer a structural question with a thermal solver, or with a
plausible default because nothing was registered, and the answer is
indistinguishable from one a finite-element run produced.

| Situation | Result |
|---|---|
| No solver for the domain | `NOT_ASSESSED`, naming the domain |
| Solver declines this model | `NOT_ASSESSED` — never fall back to another domain |
| Solver raises | `NOT_ASSESSED`, carrying the failure, still naming the solver |
| Solver fails deciding applicability | `NOT_ASSESSED` — a solver that cannot decide has not decided |
| Solver claims `VALIDATED` or above | clamped to `SIMULATED` |
| Solver claims `ESTIMATED` | kept — the clamp is a ceiling, not a floor |
| Two solvers for one domain | refused at registration |

**No solver is registered.** When a real one is adapted in, every rule above is
already standing between it and a build decision, rather than being retrofitted
around a component that has been returning numbers for a month.

### The comparison refuses to rank, and the refusal is the deliverable

`ai/spatial/compare.py` gives component and bill-of-materials deltas at
`PROCEDURALLY_GENERATED` — facts about two graphs, cheap and always available.

`better_on()` is the other half, and it mostly says no. It refuses unless **both**
sides carry a finding at `SIMULATED` or better. The case that matters is one side
simulated and the other silent: a table showing `0.62` against a blank cell reads
as though the blank lost. **A side with no finding has not scored badly; it has
not been measured.**

So the return is `(None, reason)`, and the reason is the value: *"the branch was
not assessed for structural"* is actionable; *"no significant difference"* is a
lie that closes the question. A tie — both measured, both equal — is reported as
a tie, because that is a real answer.

Non-finite values refuse rather than compare: `NaN < x` is `False` in both
directions, so an unguarded ranking hands the win to whichever side is checked
second.

### Playback is a state machine, not an animation

`ai/spatial/playback.py`: pause, resume, seek, speed. No timers, no threads, no
event loop — `advance(dt)` is a pure function of state and elapsed seconds, so
every rule is testable without a clock and a UI can drive it from
`requestAnimationFrame` without the logic ending up inside a component.

One apparent contradiction, stated so it does not read as an inconsistency:
`Construction.at()` **raises** out of range while playback **clamps**. They are
different questions. "Step 999" of a four-step build is nonsense and deserves a
refusal; running past the end is what happens every time a video finishes. The
clamp sets `finished` and stops `playing`, because a player silently sitting on
the last frame is indistinguishable from one that has stalled.

Speed is positive and finite. Zero is pause, and pause has its own flag —
conflating them lets `playing` and `speed == 0` disagree about what the player is
doing. Fractional progress accumulates rather than truncating per call, or a
caller ticking at 60fps would never move at all.

### Evidence

51 new tests, all red before their modules existed. **18 mutations across the
three modules, every one killed** — including the ones that matter most: a
no-solver domain returning an estimate, a fall-back to another domain's solver,
an unclamped self-certification, ranking with a finding on only one side, ranking
`ESTIMATED` against `SIMULATED`, comparing `NaN`, and a playback that reaches the
end silently. None survived.

**100% statement and branch coverage across all seven spatial modules** —
`ai/spatial/{assurance,compare,playback,simulation,timeline,world}.py` and
`invariants/spatial.py`. 413 statements, 106 branches, none missed, 130 tests.

Coverage found one real gap while it was at it: the handler for a solver that
raises *while deciding applicability* was written and never tested — an untested
handler on a safety path, which is the `hopefx-dead-controls` shape. It has a
test now. The two remaining partial branches were `Protocol` method stubs, whose
bodies are structural declarations that never execute; they are marked
`# pragma: no cover` with the reason, rather than given a test that would only
exercise `...`.

### Still not claimed

No solver of any kind. No geometry, no renderer, no reconstruction, no video. No
UI — the playback state machine has no front end, and building one crosses into
`flow-prototype`'s approval gate. The What-If Laboratory can branch, diff and
refuse to rank; it cannot tell you whether a building stands, because nothing in
this repository can compute that.

---

## §E58 — The spatial status table stops being prose (2026-09-11)

`SPATIAL_INTELLIGENCE.md` carried sixteen capabilities and a status for each.
That table is the answer to *"what can this system actually do"*, which makes it
the most load-bearing prose in the specification and the worst thing to leave as
prose: rename a module and the row keeps saying `partial` while pointing at a
file that is gone.

Same problem `AOS_INVARIANT_REGISTER.toml` had, solved the same way.
`docs/ai/specs/SPATIAL_CAPABILITIES.toml` holds the statuses,
`scripts/spatial_capabilities.py` **resolves** every claim — a module that
imports, an attribute that exists (dotted, so `World.assembly_order` names the
method rather than vaguely pointing at a class), a path on disk — and it runs in
`pre-commit`, triggered by the register, the script, **and any change under
`ai/spatial/` or `invariants/spatial.py`**.

    16 spatial capabilities · 1 built · 9 partial · 6 planned
    29 evidence locators, all resolving

### Why it is not in `ai/hub/capabilities.py`

That was the first instinct, and it was wrong. The hub registry's `section` field
is traceability to the **AI Hub specification's** §4–§27 — its own docstring says
"the specification section that asks for it. Traceability both ways." The spatial
capabilities come from a different specification, so giving them AI Hub section
numbers would corrupt the one property that registry exists to hold. A second
register, checked the same way, keeps both honest.

Note also that `ai/hub/capabilities.py` already has `spatial.*` rows —
`scene_model`, `panel_registry`, `viewport_awareness` — and they are the
**frontend** spatial layer, screen geometry rather than 3D. Two different
subjects sharing a word, which is worth knowing before someone greps.

### `planned` may name nothing

Taken from the hub registry, which learned it the hard way: *"a pointer to
nothing reads as progress"*. A planned row citing a module that exists for other
reasons is how a roadmap starts describing work nobody did. Six rows carry no
evidence and are required to carry none.

### Two mutations survived, and both were real missing tests

Nine rules, neutralised one at a time. Seven killed their tests. **Two survived**:
`partial` with no evidence, and `planned` with no gap. Both were genuine gaps —
only their `built` and `partial` counterparts had been written, so half of each
pair was enforced by nothing. Both have tests now and both mutations die.

That is the fifth time in this programme a mutation has found a green suite
measuring less than it appeared to, and the fourth found by mutation rather than
reading.

### And the new metric cried wolf immediately

Ratcheting the three spatial figures into `doc_metrics.py` produced an instant
false positive: `(\d+)\s+planned\s*·` matched the **AI Hub registry's** own report
line — `233 rows · 233 live · 0 staged · 0 planned` — and called a true sentence
drift.

Exactly the trap `gates_total` fell into with "8 gates left", and the same fix:
narrow the pattern rather than the writing. The spatial patterns now anchor to
their neighbour (`capabilities · N built`, `partial · N planned`) instead of a
trailing separator, and a regression test feeds the registry's real line in and
asserts it is *not* read as a spatial figure.

A check that cries wolf gets switched off, which would have cost more than the
drift it was built to catch.

### Then the two ratchets collided with each other

Writing *this entry* produced a second false positive immediately. The AOS
pattern `(\d+)\s+partial\s*·` matched the spatial register's own line —
`16 spatial capabilities · 1 built · 9 partial · 6 planned` — and reported
`aos_partial=9, measured 13`.

Two ratchets built weeks apart, colliding on one English word. The AOS patterns
are now neighbour-anchored too (`invariants · N covered`, `covered · N partial`,
`partial · N absent`), and the spatial line is pinned as a case that must *not*
be read as an AOS figure.

A third defect fell out of fixing it: the parametrised test that proves a stale
figure is caught bumped the **first** number in its sample line. With
neighbour-anchored patterns the captured number is the second, so the "stale"
sample was still correct and the test failed while the code was right. The helper
now uses the claim's own regex to find the number it captures. A test that
constructs its own fixture by assumption inherits the assumption.

### Evidence

21 tests for the checker, all red before it existed. Nine mutations, each now
killing exactly the tests that describe it. Gate ledger **28 → 29 at that commit, each
proven able to fail, 0 unproven** — the new gate shipped with its injection
evidence, and that increment made six lines of this document stale in the same
commit, which `doc_metrics` blocked on.

`docs_registry` also blocked, on a registry row I added for the TOML. Investigated
rather than patched: `DOC_GLOBS` is `docs/**/*.md`, `docs/**/*.txt` and `*.md`, so
a `.toml` entry can only ever read as dangling — and neither
`AOS_INVARIANT_REGISTER.toml` nor `GATE_EVIDENCE.toml` is registered either. The
row was the anomaly, not the file. Removed.

## §E59 — The decision ledger, and the two decisions it caught on its first pass (2026-09-13)

`GROUP4_CONSTITUTION.md` Chapter 9 asks for an Architecture Decision Registry
**and** a Decision Ledger, across seven fields. `scripts/adr.py` enforced five.
Nothing asked for **actual outcome** or **lessons**, and 0 of 19 records carried
either — so, in the chapter's own words, every decision was a minute and none was
memory.

This is the human half. §E23's `ai/ledger/` is the *operational* ledger — what
the platform decided at runtime, Group 3 Chapters 7 and 8. They are different
artefacts answering different questions, and both are now built.

### The governance choice, and why it went the way it did

An accepted ADR is immutable but for its status line (Group 3 Ch 3 — *"editing a
record destroys the only evidence of what was known when"*). So the outcome could
not be an edit to the record. Two options, recorded as **ADR 0020**:

* a **second artefact** keyed by decision number, or
* an **explicitly permitted amendment section** inside the record.

The second artefact won, and the deciding argument was not tidiness. Teaching
`immutability_problems` to ignore an `## Outcome` heading puts an exception into
the registry's one absolute rule, and it makes the git-based check stop being
able to say *"this accepted record changed, therefore something is wrong"* — it
would have to reason about which part changed, which is exactly the kind of check
that silently stops working. Two artefacts because they have two different truth
conditions.

`docs/decisions/outcomes/NNNN.md`, deliberately mutable, validated by the same
gate. `records()` globs non-recursively, so an outcome is never parsed as a
decision record — asserted in the tests rather than left to the glob's shape.

### The three rules that stop it being a box to tick

Each is a defect this repository has already shipped:

1. **`pending` is not `observed`.** A decision four days old has no observable
   outcome. Demanding one manufactures a placeholder, and nineteen placeholders
   would satisfy every structural rule while recording nothing — F176's shape.
   The probe counts `observed`, and `PARTIAL` is what a ledger of placeholders
   scores.
2. **A pending review comes due.** `Review by: YYYY-MM-DD` is mandatory while
   pending and a past date fails `--check`. An obligation that never falls due is
   a measurement that cannot fail.
3. **A `proposed` record is owed nothing.**

### What the back-fill found

Nineteen entries written in one pass, and two of them are the reason this was
worth the afternoon. Both decisions were **recorded, accepted, cited, and never
applied**, and neither was visible from the registry, because a registry records
intent:

* **ADR 0014 — "run the `slow` and `e2e` tiers nightly."** No workflow in
  `.github/workflows/` runs `pytest -m "slow or e2e"` on any schedule.
  `tests.yml:125` and `ci.yml:421` both pass `-m "not slow and not e2e"` and
  neither has a `schedule:` trigger; the only nightly cron is `load-test.yml`;
  `ci.yml:621`'s job named `e2e` is Playwright against the frontend, a different
  thing sharing a word. **210 tests are deselected everywhere and selected
  nowhere.** The record predicted the failure mode as *"a nightly that fails and
  is ignored"*; the real one is a step earlier and worse, because there is no red
  build to ignore.
* **ADR 0016 — "takes the registry's contested-subject count from 3 to 0."**
  `docs/REGISTRY.toml:33` still read `subject = "architecture"` for
  `ARCHITECTURE.md`, and `docs_registry.py --check` still reported three
  contested subjects, baselined as `note`. The reasoning was sound and nobody
  disputed it; the edit simply never happened, and nothing connected the record
  to the script that would have said so. **Applied the same day** — the
  re-subjecting, both `superseded_by` marks, and an empty
  `known_duplicate_subjects`, because a baseline that outlives its debt hides
  the next one. `--check` reports 0 contested, and
  `test_docs_registry.py::TestTheLiveRegistryIsHonest` asserts it against the
  live registry rather than the baseline. Clearing the baseline broke the test
  that asserted every baselined collision is still reported — with an empty
  baseline its central assertion is vacuous — so it now injects a synthetic
  collision to prove the detector is live before reading silence as success
  (F255).

0016 was closed the same day; 0014 is left open deliberately, since the branch's
CI does not execute at all today (F95) and adding a workflow nobody runs would
close the record while leaving the 210 tests exactly as unrun. Both follow-ups
live in the outcome files that found them. The decision owns its own unfinished
business.

### The generalisable lesson

**Write `## Expected` as something a reader can go and test.** "3 to 0" and "runs
nightly" were checkable in seconds and both were false. The entries whose
expectation was prose — the honest, careful, unfalsifiable kind — found nothing.
That is the difference between a ledger and a scrapbook, and it is a cheap rule
to apply at the moment a decision is written rather than months later.

A second, smaller one: ADR 0010 wrote down **what its own reversal would look
like** — a second tier list, a second calibration — so verifying it had not been
abandoned was a grep rather than a judgement call. Copying that habit would make
every outcome entry cheaper to write.

### Evidence

```bash
python scripts/adr.py --check      # 20 records; 19 outcomes — 16 observed, 3 pending
python scripts/adr.py --list       # every decision, with how it turned out
python scripts/correction_register.py --id ADR-LEDGER
pytest tests/unit/test_adr_outcome_ledger.py -q
```

18 tests. **16 are red on the pre-fix tree**; the 2 green in both directions are
the immutability guards, which must not change — the ledger must not be bought by
making records mutable. Positive controls run against the probe itself: removing
one outcome file takes it to `OPEN`, and flipping nine entries to `pending` takes
it to `PARTIAL`, so a green reading is a measurement rather than an agreement.

**The correction register reaches OPEN 0** with this: 78 findings · OPEN 0 ·
PARTIAL 11 · OWNER 5 · UNVERIFIED 0 · FIXED 62. Eleven PARTIAL and five OWNER
remain, and the two follow-ups above are new work that this entry created rather
than closed.

## 2026-09-25 — AI safety gates and remaining evidence

The software admission path now requires an active registry pointer and artifact
digest, current training data, and complete cost-adjusted realized trade records
whose count, Sharpe, and standard error can be remeasured. The independent
multi-symbol research backtest trains separate models; its report preserves all
returns but does not attest to the active serving model. Claimed metrics or a
report's `model_sha256` field alone cannot prove that the model generated the
trades or that market data was authentic.

The field that carries that digest is declared once as of 2026-10-13 — the sidecar on disk records
`artifact_sha256` and every reader now reads both that name and the trainer's `model_sha256`; see the dated
entry at the end of this file.

The shipped model lacks real artifact-associated trade evidence. CI's explicit
paper-only quarantine is a negative proof that live authorization stays refused,
not proof of a working trading edge. A current licensed XAUUSD data source,
genuine model-bound forward results, and operational validation remain required
before a production promotion or live OANDA run. Paid external-model calls
also require a shared atomic budget counter in production; missing Redis
refuses those calls.

## 2026-09-28 — Gateway egress policy under configuration failure

`ai/gateway/chain.py` previously called the superadmin config loader, which
returned `llm_local_only=False` defaults when Redis and the database could not
answer. A deployment with a saved local-only restriction could then send a
prompt to a hosted fallback. The gateway now reads the durable database policy
with an availability result. A missing row, unavailable database, corrupt or
legacy record permits local inference only. Hosted inference requires a durable
record with an explicit boolean egress policy. This applies to
completion, streaming and embeddings, and a failed config save returns 503.

Local-only mode accepts loopback Ollama by default. A cluster deployment must
explicitly list its internal Ollama hostname in `OLLAMA_LOCAL_ONLY_HOSTS` (a
comma-separated deployment setting); an arbitrary `OLLAMA_BASE_URL` is refused.
The Ollama transport ignores process proxy settings, including for streams and
embeddings. Regression tests inject DB failures and a capturing HTTP proxy.
**This is a partial closure of
the Group 2 boundary**, not a sovereignty attestation: deployment network
egress rules and non-gateway data paths still need separate proof.

## 2026-09-29 — AI answer freshness and visible fallback

The gateway's response cache now returns a measured monotonic age with every
hit. A model request can set `max_cache_age_s`; an entry older than that limit
takes the live model path even if its TTL has not expired. Cache statistics
record `absent`, `expired`, `age_exceeded` and missing-value miss reasons.
Buffered and streamed model responses carry the first attempted model and the
reason for a fallback. The `/api/brain/complete` response exposes those fields
alongside cache age when available. A cache hit retains the fallback explanation
and reports the age measured on that lookup, not the original generation's
latency. Tests advance a controlled clock and inject a provider timeout.

This closes the AI gateway portion of the Group 2 acceleration gap only. The
market-data caches, other routing surfaces, predictive preloading and a
system-wide answer-invariance proof still need their own work.

## §E60 — One deployment guide per target, and the five defects behind "the env file doesn't generate correctly" (2026-10-01)

Owner report: "I want deployment that works on Mac, Windows and a VPS, and the
env file doesn't generate correctly." Every claim below was measured by
executing the generator or script and loading its output with the program that
consumes it; what could not be executed is named.

**Defects found and fixed, each with a test that failed first**

| Defect | Where | Test |
|---|---|---|
| A repo path with a space wrote `DATABASE_URL` unquoted; `start.sh` exited 127 at `source .env`. An apostrophe exited 2 | `scripts/bootstrap_dev.py` | `test_generated_env_loads_identically_everywhere.py` |
| A `.env` written on Windows was CRLF; bash kept `\r` on every value | `bootstrap_dev.py`, `bootstrap_env.py` | same |
| `start.ps1` kept quotes python-dotenv strips, and the process env beats `load_dotenv(override=False)` | `start.ps1` (run in PowerShell 7.4.6) | same |
| `gen_env.sh`'s advisory compose check aborted the script under `pipefail`, before the passwords were printed | `deployments/gen_env.sh` | `test_vps_env_generators_agree.py` |
| `gen_env.sh` / `vps_bootstrap.sh` generated no `DB_ENCRYPTION_KEY` (the other two generators do) | both | same |
| `bootstrap_prod.py` — DEPLOYMENT.md's seed step — exited 1 on a `gen_env.sh` deployment | `.env.production.example` | same |
| `vps_bootstrap.sh` never enabled nginx's `standalone-proxy` profile, so certbot had nothing on port 80 | `deployments/vps_bootstrap.sh` | `test_vps_bootstrap_starts_the_proxy_it_needs.py` |
| README's quickstart step ran `quickstart.py`, which exits 1; twenty instructions in seventeen files said to copy `.env.example` to `.env`, which startup validation rejects in both modes | docs | `test_setup_docs_name_a_working_env_generator.py` |

**Ruled out by execution:** python-dotenv round-trips all 200 generated dev
files; a `-`/`--`-leading Redis password starts `redis:7-alpine` with auth
enforced; Compose reads CRLF and spaced values correctly; the Windows SQLite URL
form opens; `hdwallet`'s Windows marker and `requirements.lock` are intact
(11 tests).

**VPS path, executed:** `docker-compose.yml` post

## 2026-10-06 — Repair program #12: paper outcome evidence

Continuation from `43978f1c4a789bd6c0aee18736e82cb11b6db7c7`, preserving its
model-P&L input boundary and the current FIX-router accounting repair.
Opening fills no longer become Sharpe observations through missing-P&L defaults
or entry-price slippage. The paper-run recorder retains execution history and
phase fill counts; unmeasured phase P&L stays absent. The clock rejects invalid
return inputs before mutation. Measured negative, zero and positive outcomes
remain valid. Live authorization, model promotion and phase thresholds remain
unchanged.

Test-first and broader execution evidence is recorded in
`docs/audit/2026-10-06-paper-outcome-measurement-integrity.md` and the runtime
guard ledger. The selected suite executed 156 tests successfully. This is a
source repair, not a completed trading attestation: exact closed-trade
provenance, entry-notional normalization, net costs, replay/distributed state,
other close callers, the performance-monitor outcome path, real Redis and
deployed runtime/full CI remain open. Earlier forward samples are not certified
by the new validation. No real-money trading was enabled.


## 2026-10-06 — Full Markdown screening and monitor lifecycle

All 443 Markdown paths in the complete tree at `47a3608d` were retrieved and
screened. The pinned path/SHA inventory and reconciled remaining AI/trading
queue are recorded in
`docs/audit/2026-10-06-markdown-backlog-reconciliation.md` and its linked evidence.
Historical staged counts and old checkbox plans do not reopen the current
233-live capability rows or already completed repairs.

Four failing-first cases exposed phantom running state and duplicate evaluation
loops in `ModelPerformanceMonitor`. Loop ownership now survives a stop request
until cleanup; cancellation clears running state and permits a clean restart.
The focused lifecycle/recovery suites executed 50 tests successfully. Gated
promotion and reload behaviour remains intact. Production outcome ingestion,
distributed learning/circuit evidence, paper close provenance, model research,
device and latency measurements, and complete runner execution remain open.

Current CI/Security/Tests jobs on `47a3608d` have no steps and no assigned runner;
CodeQL's individual jobs are likewise failed and unexecuted. Workflow labels
do not constitute executed proof. #12 remains open.


## 2026-10-06 — Position accounting measurements

Continuation from `ffb3574f`: PositionManager now refuses non-finite/boolean
quantities and prices, invalid protection/mark updates, corrupt close inputs
and overflowing computed P&L before account/history mutation. A zero or infinite
entry notional no longer manufactures a zero-return Sharpe observation.
Normal P&L calculations and valid closed outcomes remain unchanged.

Failing-first and executed regression evidence is recorded in
`docs/audit/2026-10-06-position-accounting-measurements.md` and the gate ledger.
This closes the numeric admission subset of paper-account evidence, not the
whole lifecycle/backlog row: broker provenance, net costs and multipliers,
replay/distributed state, the separate engine close path, performance-monitor
ingestion, deployed UI and full CI proof remain open. No real-money execution
was enabled.


## 2026-10-06 — Execution unwind and router acknowledgement integrity

Continuation from cb5b06fc3256309ed7bbea431dd22f1bc62485d8; preserves the completed AI/trading repairs and does not enable real-money execution.

**Fixed:** execution/hopefx_engine.py no longer removes a position or records completed-trade P&L from a rejected/unknown/pending/algo-submitted acknowledgement, missing execution identity/measurements, partial/overfilled quantity, boolean/nonfinite values, or overflowing accounting. Full closure requires an explicit filled result, venue order identity, positive finite executed price and the full stored position quantity. There is no entry-price fallback and no invented zero return. In-process per-symbol ownership spans the close submission; cancellation/uncertainty leaves a reconciliation flag and submitted order ID on the retained position rather than permitting blind resubmission. Standby receives the reconciliation state. A definitive rejection permits retry without P&L mutation.

**Related production repair:** execution/smart_router.py can fall back only after an explicit rejection. Partial/pending/unknown/malformed acknowledgements and submission exceptions cannot send the same order to another venue. Filled replies lacking execution identity or measured price/quantity return unknown and cannot increment fill counters. Existing authorization enforcement remains unchanged. Legacy fixtures now provide venue identity; submission exceptions are correctly expected to be unknown.

**Executed evidence:** initial unwind regressions: 10 failed / 1 passed; initial router regressions: 12 failed / 1 passed. After repairs, Python 3.12 focused command below executed **129 passed in 4.67s**. Changed-file Ruff passed. Test doubles are broker/external-observer boundaries; real engine/router callers and their exposure/accounting/counter mutations execute. This is local source/runtime evidence, not deployed broker or frontend proof.

```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_engine_unwind_evidence.py tests/unit/test_execution_router_outcome_integrity.py tests/unit/test_execution_full.py tests/unit/test_execution_full_ext.py tests/unit/test_execution_coverage12.py -q -o addopts=''
```

**Remaining:** flagged partial/uncertain unwind exposure still requires authoritative venue reconciliation, not a guessed residual or automatic repeated close. This flag/ownership does not establish a distributed idempotency protocol across independent active engines. Contract-multiplier/cost/net-P&L reconciliation and the production model-attributed closed-outcome feed remain separate outstanding work. A requested quantity echoed by an adapter is not independently proven native execution; adapter evidence remains necessary. AI latency, distributed learning/restart proof, directional edge, device/browser validation, full-run CI and the combined backlog retain their previous evidence classification. No full-program completion or CI pass is claimed; earlier runner-id-zero/no-step workflow failures remain external execution blockage.


### Follow-up verification of b4a9d315 — 2026-10-06

Expanded execution/authorization regression execution completed locally: **576 passed in 17.62s**, Python 3.12, using the same PYTHONPATH and pytest -q -o addopts='' as above with these 14 files: test_engine_unwind_evidence.py, test_execution_router_outcome_integrity.py, test_execution_full.py, test_execution_full_ext.py, test_execution_coverage12.py, test_router_authorization_gate.py, test_router_policy_denial_is_terminal.py, test_order_fill_eligibility.py, test_order_enums_and_broker_registry.py, test_execution_wiring.py, test_execution_slippage_estimates.py, test_coverage_boost_router_trade.py, test_kill_switch_broker_cancel_resolution.py and test_smart_router_comprehensive.py (all under tests/unit/). Changed-file Ruff passed.

Broader checking exposed legacy broker fixtures without venue IDs/canonical executed quantity and expectations treating submission exceptions as retryable rejection. Fixtures now supply measured evidence; runtime/connection exceptions assert unknown and no second submission. The explicit-rejection fallback test now actually ranks the rejected venue first and proves both calls occurred. Authorization mode behavior/enforcement is unchanged.

Current-commit workflow evidence is stored in docs/audit/CI_EXECUTION_b4a9d315.json. CI 37489190409, Security 37489190381, Tests 37489178775 and Docker 37489190524 failed with runner_id=0 and no steps executed; CodeQL 37489190574 reports workflow-level success but both jobs failed with runner_id=0 and empty steps. Therefore none is evidence of executed code checks. The separate queued Tests/Docker runs were not counted as executed. The cause remains an external execution/account condition; local pass does not imply whole-repository or deployed E2E completion.


## 2026-10-06 — Model performance outcome measurement integrity

Continuation from ef99fac909a6e1e6cfc481540bfda77b21857938 on claude/add-new-skills-lys862, preserving every earlier repair. No real-money activation or promotion/risk gate changes.

**Fixed:** ModelPerformanceMonitor.record_trade rejects missing, boolean, nonnumeric, numeric-string and nonfinite P&L before creating a version window or incrementing its sample count. Explicit invalid model identities cannot silently become current-model observations; the documented legacy model_version=None default remains compatible. Zero and finite losses remain real measurements. Rolling mean now uses the standard library's exact accumulation (statistics.mean), avoiding overflow of sum(window) and the underflow/rounding defects of dividing observations before summation. Tests cover maximum finite losses at three and 21 observations, repeated negative subnormal outcomes, invalid sample counts and actual recovery evaluation. Recovery continues to call authoritative registry promotion and requires serving reload before reporting success.

**Evidence:** initial measurement regressions executed 17 failed / 1 passed. Independent adversarial review found two failures in the first scaled-mean implementation; both were reproduced with failing tests, fixed with exact accumulation and re-reviewed with no unresolved finding. Three legacy recovery/cancellation tests were separately executed against the immutable ef99 performance-monitor source in an isolated subprocess and failed before this repair. They expected registry failure to count as successful rollback, omitted the required serving-reload fixture, or expected cancellation to report running. Fixtures/assertions now prove the existing safety contract, without weakening production behavior.

Final local Python 3.12 command executed **130 passed in 4.37s**:

```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_performance_outcome_measurements.py tests/unit/test_performance_monitor.py tests/unit/test_performance_monitor_ext.py tests/unit/test_performance_monitor_lifecycle.py tests/unit/test_performance_recovery_contract.py tests/unit/test_execution_model_pnl_evidence.py tests/unit/test_paper_outcome_evidence.py -q -o addopts=''
```

Changed-file Ruff and py_compile also executed successfully. Independent review exercised the measurement/recovery boundary with real monitor state; the external promotion boundary was isolated. This is scoped local runtime evidence, not whole-platform, Redis, broker, frontend or deployed proof.

**Production reachability remains OPEN:** the pinned branch has no production caller of ModelPerformanceMonitor.record_trade. The source documentation claiming the trade executor called it after every fill has been corrected. Opening fills cannot be substituted for closed outcomes. A safe production feed still requires entry-model provenance, reconciled net realized P&L/costs, canonical close identity and partial-close handling, durable replay/deduplication and cross-worker/restart proof. PaperTradingBroker already produces fee-adjusted close records but does not preserve entry model identity; ExecutionEngine's broker report currently omits a reconciled closed outcome. These facts do not authorize guessing attribution from the model active at close. Remaining distributed learning, memory, self-improvement, AI latency, strategy/ML edge, device and full CI evidence keep their prior outstanding classifications.


## 2026-10-06 — Production paper model outcome feed

Continuation from 72a763bc3a894b396edb618e5e6c27127590072c on claude/add-new-skills-lys862. This supersedes the paper-producer gap in the preceding entry; the live producer remains open. No real-money enablement or registry/promotion/risk gate changes.

**Fixed:** real signal and execution callers forward entry model identity to explicitly supporting paper broker methods. Optional signature inspection failure preserves execution. Unusable/refused basic and advanced inference, including a nonfinite final blend, returns no model identity. The paper broker persists entry attribution and fee-adjusted realized amounts across partial closes, emits one aggregate outcome only when exposure fully closes, and abstains on mixed/unattributed entries. Closing-model identity cannot replace entry attribution. Existing account and realized trade accounting remain authoritative.

The monitor rebuilds a separate account-scoped paper view from measured settlements, without touching live rollback windows. It validates identity, paper mode, closed state, finite net P&L and timezone-aware settlement time. Duplicate close identity counts once; conflicting duplicates abstain. Redis history is sorted before retaining the latest 1,000 outcomes and each model uses its existing 100-trade window. evidence_count means retained evidence, not lifetime count. Account views are capped at 128; capacity exhaustion stays unmeasured. Failed shared commits restore the previous view; committed snapshots/restart rebuild evidence without cumulative increments.

**Test-first evidence:** producer and signal/executor wiring cases failed before repairs. Independent review found unordered history, fallback attribution and signature inspection defects; each was reproduced and fixed, with no remaining blocking finding in re-review. A subsequent final-blend NaN case failed then passed after adding the final score guard; independent re-review of that last incremental change was unavailable due to the review agent's usage limit. Four legacy OHLCV tests separately failed against immutable 72a763bc source; remote file hashes matched before editing. Fixtures now supply complete bars and 120 explicit daily bars, preserve historical values, and require refusal of mismatched history. Production OHLCV/timeframe gates remain intact.

Final local Python 3.12 execution: **223 passed in 6.07s**.

```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_paper_model_outcome_feed.py tests/unit/test_paper_trading_lifecycle.py tests/unit/test_paper_trading_broker.py tests/unit/test_performance_outcome_measurements.py tests/unit/test_execution_model_pnl_evidence.py tests/unit/test_signal_engine_functions.py tests/unit/test_core_signal_engine.py -q -o addopts='' --tb=short
```

Changed-file Ruff and py_compile passed. Tests exercise actual broker entry/close, partial/restart, isolation, transaction rollback, unordered replay and production signal/executor calls. External model scoring and Redis persistence use deterministic boundary doubles; no real Redis integration result is claimed.

**Still OPEN:** live model-attributed reconciled close production; real Redis multi-worker/restart proof; deployed frontend/account-isolation proof; full CI execution; distributed learning, memory/self-improvement, AI latency, strategy/ML edge and device evidence. The paper monitor view is not yet a user-facing endpoint. This is scoped continuation evidence, not completion of the combined repair program.

## 2026-10-07 — Paper SQL close publication follows account commit

Continuation from 14ddfb98738580c8f73cbc8881e9696f2ec63915 on claude/add-new-skills-lys862. The close/recent-trades/performance flow had another concrete persistence defect: _persist_trade committed its SQL row inside an uncommitted shared-account operation. A failed Redis snapshot restored the position but left a SQL close behind. That database row could describe a settlement absent from the authoritative account history.

**Repair:** shared operations defer SQL publication until save_account_snapshot succeeds. The existing SQL writer receives the settled record, preserving its trade ID, owner, measured prices/quantity/P&L, commissions and settlement timestamp. Direct memory-only broker operations retain immediate SQL publication. This does not enable real-money trading or alter risk/model gates.

**Failing-first proof:** two tests used the real Trade SQLAlchemy model and a temporary SQLite database. Before repair, both successful and failed snapshot cases observed one SQL close BEFORE shared commit (2 failed). The same tests now assert no precommit SQL row; a failed snapshot has no SQL outcome and retains its position, while success publishes one matching measured close. Redis is represented by a deterministic snapshot boundary, not a running Redis service.

**Executed:** 192 passed in 6.48s, with Python 3.12:
```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_paper_model_outcome_feed.py tests/unit/test_paper_trading_lifecycle.py tests/unit/test_paper_trading_broker.py tests/unit/test_paper_trading_slippage_models.py -q -o addopts='' --tb=short
```
Focused Ruff, py_compile and Black also passed. This is local SQL/runtime evidence; no deployed browser or real Redis claim is made.

**Remaining:** SQL remains the existing best-effort projection. A crash or SQL failure AFTER account commit can still leave that projection incomplete; durable projection replay/outbox and reconciliation remain open. This repair prevents precommit phantom closes, not an atomic transaction across Redis and SQL. All broader live outcome, distributed runtime, AI latency, device, model-edge and full CI evidence gaps remain open.

Independent review found no blocking defect and independently executed the 18-test feed suite (18 passed in 2.78s). Its minor stale docstring finding was corrected.

## 2026-10-07 — Replay committed paper history into SQL

Continuation from e9fa78e7676df97a5151319f8c86e694aa5afaf5 on claude/add-new-skills-lys862. The prior fix prevented phantom SQL closes before account commit; this follow-up repairs missing SQL closes after an outage or process restart.

**Production path:** connect restores durable paper history and replays a page; successful invoke_consistent operations prioritize newly committed closes and replay a page of older history. SQL rows use the original unique trade_id. An existing identical row is accepted without a second insert; conflicting contents are refused, never overwritten. Transient SQL failure stops the batch and leaves its cursor for retry. Invalid/conflicting records are refused without starving later valid records. Replay never reconstructs entry-model identity or changes account P&L.

Historical SQL work is bounded to 100 attempts per invocation, in stable trade-ID order with a process-local cursor. Newly committed closes are attempted first in addition to that page. Restart safely begins again at the first page. Progress through larger history requires subsequent account operations/connections; this is not an autonomous background replay worker. Redis restore and sorting still scale with history size, so this is a SQL-attempt bound, not a total latency or memory guarantee.

Restored evidence must have paper/closed state, matching owner, a nonempty bounded trade ID, valid bounded text fields, finite nonboolean numeric measurements, positive measured prices/quantities, nonnegative fees and aware timestamps. SQL timestamps are normalized to UTC for timezone-naive columns. Legacy records lacking required evidence are refused rather than guessed. Corrupt timestamp/identity records are excluded from projection but latch a refusal of snapshot rewrites; operator reconciliation is required so a partial restore cannot silently delete history. Existing conflicting SQL rows remain available for investigation.

**Executed evidence:** outage recovery through a later real account operation and through a restarted broker both failed before implementation (2 failed). Review-led invalid evidence, conflict starvation and unbounded historical work reproductions produced 9 failed/1 passed; malformed timestamp starvation produced 2 failures; protection against destructive snapshot rewrite failed once; SQL schema-poison and timezone cases produced 4 failures. All were repaired and re-executed.

Final local Python 3.12 execution: **211 passed in 5.23s**:
```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_paper_model_outcome_feed.py tests/unit/test_paper_trading_lifecycle.py tests/unit/test_paper_trading_broker.py tests/unit/test_paper_trading_slippage_models.py -q -o addopts='' --tb=short
```
Ruff, py_compile and test-file Black passed. Tests exercise real SQLite persistence and broker connect/account-operation callers with a deterministic Redis snapshot boundary. No real Redis, PostgreSQL concurrent-writer, browser or deployed claim is made.

**Remaining:** real distributed/runtime proof, large-history loading/sorting cost, operator resolution of corrupt or conflicting history, and autonomous replay when an account is idle. Redis durability/retention remains a prerequisite; memory-only accounts cannot recover lost history after process exit. Live model-attributed outcome production, broader AI runtime/latency, ML edge, device validation and complete CI evidence remain open. No real-money activation or weakened safety/model gates.

Independent final review found no blocking defect and separately executed all 37 feed tests: 37 passed in 3.28s.

## 2026-10-07 — Paper account restore refuses incomplete durable state

Continuation from 8f3809c5d81824a523907ba224ef0c6ecebb3534 on claude/add-new-skills-lys862. No live-trading activation or risk/model gate relaxation.

**Repaired:** a Redis balance, order, position, history or equity read that failed could previously be interpreted as absent/partial data and then replaced by the next paper-account snapshot. The broker now latches failed balance/state/history/equity restoration and refuses that snapshot transaction. An invalid stored position likewise cannot be skipped and then silently removed by the replacement. Finite typed values, positive entry/quantity, nonnegative fees and a known position side are required for restored exposure; NaN, infinity, boolean, numeric-string and unknown-side values cannot become account positions. Invalid history already had a separate refusal latch, which remains.

The canonical sync RedisStateStore distinguishes an absent balance key from malformed/nonfinite values and read errors. Indexed order/position keys must resolve to valid JSON objects; missing or unreadable indexed records refuse restoration rather than becoming empty lists. Malformed equity points refuse the entire read instead of disappearing. The async balance/order/position readers use the same refusal contract. After a successful shared-account snapshot, bounded SQL projection now runs outside the Redis account lock; a slow SQL replay cannot consume its 20-second lease or make the committed order appear failed if projection raises unexpectedly.

**Failing-first evidence:** four partial-restore cases failed before the broker latch. One skipped invalid-position case and seven nonfinite/unknown-side cases failed before validation. Ten adapter corruption/partial-history cases failed first; three simulated Redis read outages failed first; the async parity case failed first. The SQL replay lock-boundary test failed before moving projection. The final seven-file focused suite executed **293 passed in 7.22s** with Python 3.12:

```sh
PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps python -m pytest tests/unit/test_paper_balance_survives_restart.py tests/unit/test_execution_redis_state.py tests/unit/test_paper_model_outcome_feed.py tests/unit/test_paper_trading_lifecycle.py tests/unit/test_paper_trading_broker.py tests/unit/test_paper_trading_slippage_models.py tests/unit/test_adopt_legacy_positions.py -q -o addopts='' --tb=short
```

Changed-file Black, Ruff and py_compile passed. Independent adversarial review found no remaining blocking overwrite or lock-boundary defect. Tests use deterministic Redis doubles; real Redis service, PostgreSQL concurrency, deployment and browser flows remain unverified. Concurrent SQL projection can still retry the same idempotent trade; process-local replay cursor and full-history sorting remain performance/coordination limits. Corrupt durable state requires operator reconciliation; the broker refuses a destructive rewrite rather than auto-deleting it. No full-program completion claim.

AI capability registry verification in this scratch environment showed 226/233 with bare Python due to missing FastAPI; rerunning with the installed test dependency paths executed 233/233 resolved and 0 discrepancies. This is an environment distinction, not a new capability repair. GitHub Actions at 8f3809c5 had failed CI/Tests/Security jobs with steps=null and logs_url=null; CodeQL workflow-level success likewise had failed individual jobs with no steps. Those runs provide no executed CI proof.

## 2026-10-07 — Paper startup refuses an incomplete account restore

Continuation from abee5c05 on `claude/add-new-skills-lys862`. A corrupted/unavailable Redis read correctly blocked the next snapshot write, but `PaperTradingBroker.connect()` still reported success and set `connected=True`. The per-user account registry and startup factory ignored its result; the async context manager also yielded a disconnected broker. An incomplete restore could therefore appear as an isolated, usable account on read surfaces. Restoration also published partial model outcomes before checking its failure flags.

**Repair:** initial account restore takes the same Redis account lock as account operations. A failed lock/read/history/equity validation returns `False` with `connected=False`; only a complete restore publishes model outcomes. Registry refuses to cache the broker and returns unavailable, startup refuses to announce connection, and the async context manager raises. Brokerless, single-worker memory-only paper connect remains available. SQL replay stays outside the Redis lease.

**Failing-first evidence:** the failed Redis read returned a successful connection; four caller/publication tests also failed before repair. Focused local Python 3.12 tests then executed **37 passed** (`test_paper_connect_restore.py`, `test_paper_balance_survives_restart.py`, and `test_history_and_orders_restore_with_brackets_and_fees`). Ruff and `py_compile` passed. A broader `test_account_isolation.py` run stopped at `test_the_registry_is_what_separates_them`: its offline order hit `StalePriceError` at the hardcoded XAUUSD fallback; this is a source failure distinct from the restored account startup assertions and remains to be reconciled. No real Redis, concurrent-worker, deployed browser or CI runner execution is claimed.

**Still OPEN:** real Redis lease/fencing and multi-worker proof; deployed API/chart proof; live reconciled model outcome production; complete CI and device evidence; ML directional edge. The 20-second Redis lease has no proven fencing on expiry, so distributed concurrency cannot yet be called fully verified.

## 2026-10-07 — Paper snapshot lease expiry refuses a stale writer

Continuation from f116a3e on `claude/add-new-skills-lys862`. `RedisStateStore.account_lock()` has a 20-second lease, but its snapshot pipeline did not verify ownership. A slow worker could continue after expiry and overwrite a newer worker's account. The lock release error is logged after the fact and cannot protect the committed snapshot.

**Repair:** a paper snapshot now requires the lock token captured by the account operation. The Redis pipeline WATCHes the lock key, checks that its token still matches, reads indices on the watched connection, then queues the full replacement in MULTI/EXEC. Loss or expiration before EXEC refuses the stale transaction. The deployment uses Redis 7; older Redis versions before 6.0.9 do not abort WATCH on key expiry and are not supported for this guarantee. Existing SQL projection still runs after the Redis account operation.

**Failing-first evidence:** the expired-lease and no-lease cases both committed before repair (2 failed, 1 passed). After repair, a local deterministic Redis boundary suite plus adjacent state/restore tests executed **56 passed in 2.68s**. Ruff and Python compilation passed; test-file Black passed. No real Redis or networked multi-worker run was available. The fake pipeline verifies the refusal and balance write; it does not establish complete order/position/history transaction behavior against Redis.

**Still OPEN, blocker for multi-worker coherence:** independent review found production calls that close bracketed positions outside the account lock and fenced snapshot: `AccountRegistry._on_price_tick`, `PaperTradingBroker._get_positions_sync` (a read can close), and `update_market_price`. These direct writes can race a full snapshot. A lost Redis EXEC reply also leaves an unknown commit outcome; retried orders need an idempotency/reconciliation contract. Route all production paper mutations through one fenced operation, prove real Redis concurrency and failover, and only then claim distributed paper-account consistency. Deployed browser/chart, live net-close model evidence, complete CI, device behavior and ML edge remain unverified.

## 2026-10-07 — Direct paper account operations use shared snapshots

Continuation from 88a530f on `claude/add-new-skills-lys862`. The prior `invoke_consistent` transaction was exercised by tests but not by ordinary production broker methods. Direct `place_order`, `update_market_price`, bracket closes, position reads and account reads could mutate/write partial Redis keys or show a stale local book while another worker held the authoritative snapshot. Feed callbacks processed only locally cached positions and missed exposure opened by another worker. `close_all_positions` likewise enumerated stale local positions; equity history reads could show a worker's initial point.

**Repair:** direct paper order/close/cancel/bracket/modify/read operations enter `invoke_consistent` when Redis is configured; nested calls stay in the same transaction. When `API_WORKERS>1` and Redis is unavailable they now refuse instead of mutating a worker-local book. Feed callbacks restore exposure before applying a mark and bracket check. A durable position-index probe skips full snapshot work on accounts without exposure. `close_all_positions` enumerates after restore; equity chart reads restore under the account lock without rewriting. Startup still refuses an incomplete restore. A corrupt history can leave the broker disconnected while its valid records still replay into SQL for reconciliation.

**Failing-first evidence:** direct entries from two workers, direct price and read bracket closes failed (3); independent review found the Redis-unavailable bypass and stale close-all/chart paths, then three more tests failed; the unexposed-tick cost guard failed first. An additional startup regression showed `connect()` still claimed success for API_WORKERS>1 without Redis; it now refuses before advertising readiness. The focused broker/store/restore/lease suite executed **66 passed in 2.84s** and selected SQL replay/rollback cases **6 passed in 1.84s**. Ruff, Python compilation and new test-file Black passed. The full model-outcome file could not complete in this sandbox: it stalled after seven cases, and a standalone `asyncio.to_thread(lambda: 42)` also stalled here. No pass is claimed for that larger run.

**Still OPEN:** real Redis multi-worker tick/close/expiry and PostgreSQL concurrency proof; an unknown outcome after Redis EXEC reply loss and order retry idempotency; feed fan-out still probes each cached account's position index on every tick and needs measured load. Audit any remaining direct account mutation callers. Deployed API/chart, live reconciled model outcomes, full CI runner execution, devices and ML edge remain unverified. These source tests use deterministic store boundaries and do not establish production distributed consistency.


## Shared-engine paper fill truth (2026-10-07, verification pending)

Based on 2ae7ea6f3060e4cd4556bd07c9027088a24bbfbd on claude/add-new-skills-lys862.

Executed reproduction: the original _execute_decision paper branch persisted a requested fill without calling its executor. The original 13-test baseline failed with 28 failing subcases; all 16 current boundary tests pass against the repair. Production TradeLogger and PositionTracker are exercised with a deterministic executor double, not real broker integration. Copied-engine injections disabling nuclear kill-switch and zero-skill guards produced two and one failing tests respectively.

Repair: paper requires the canonical PaperTradingBroker bound identically to its executor, including nuclear entry. Unknown modes and unavailable bindings refuse. Only identifiable FILLED/PARTIAL reports with finite positive measurements are recorded. Partial exposure uses measured quantity and price; cached quotes are not cleared per decision; opening paper fills do not receive label=1 outcome feedback. Live rejection and exception paths do not retry directly.

Verification handoff: the owner explicitly instructed commit to this branch and deferred remaining verification on 2026-10-07. Full pre-commit could not start in the partial source workspace because it is not a Git checkout; no hook pass is claimed. New test-file Ruff and Python compilation passed. Engine Ruff remains failing (baseline 48 diagnostics, repair 47). Full pytest/coverage, canonical broker/Redis/account lifecycle integration, OMS lifecycle correctness, actual quote propagation and production proof remain OPEN. No live-trading enablement or readiness claim. Next: measure OMS lifecycle and market quote propagation before deployed paper lifecycle verification.


## Shared-engine OMS execution observations (2026-10-07, broader verification pending)

Continuation from 7e3a884 on claude/add-new-skills-lys862. A confirmed shared-engine fill was followed by create_order/submit_order in OMS, leaving a fresh ID and zero filled quantity; with an OMS broker wired this could submit a second order. Nuclear fills omitted OMS entirely. Three real-OMS engine regression tests failed before repair.

Repair: both canonical callers record already executed cumulative fills through OMS.record_execution_fill; no order is submitted, no callback or bracket handler is invoked. Broker identity, requested quantity, measured cumulative fill quantity/average and observed FILLED/PARTIAL status are retained. Identical observations do not alter history. Conflicting identities, decreasing quantities and terminal status regressions refuse before mutation. Terminal underfills do not invent active remainders; underfill/overfill or inconsistent partial measurements carry reconciliation markers. Ordinary OMS fill/cancel/expiry paths refuse to invent new outcomes for these observed orders.

Protection ownership: observed execution records do not run OCO/bracket callbacks; native/canonical execution owns protection. This source repair does not prove SL/TP integration or actual broker cancellation/expiry. The OMS remains process-local and its broker/order IDs must be scoped to the instance. Partial remainder status, recovery and later venue observations require canonical reconciliation.

Executed evidence: 32 scoped tests passed. Original engine/OMS run selected four confirmed tests: three failed. Four reviewer-driven status/synthetic-fill assertions failed before correction. A copied-tree bypass of the observed-order local fill refusal caused one test failure. New/changed test-file Ruff and Python compilation passed. Production lint retains existing diagnostics (OMS 5 before/after; shared engine 47 before, 46 after). Transcript: evidence/flows/shared-paper-oms/command-transcript.json. Two independent source reviews found no remaining scoped blocker; the second independently ran 13 OMS tests successfully.

OPEN: full repository pre-commit, full pytest/coverage, broker/account/Redis recovery, quote propagation, protective-order and deployed lifecycle proof. The owner's explicit commit/verification handoff from 2026-10-07 remains in force; no full hook or integration pass is claimed. Next: trace actual tick delivery to canonical execution and account marks before UI lifecycle verification.


### 2026-10-07 continuation — paper quote recovery (scoped source repair)

Accepted quote mid, optional bid/ask and original source timestamp now travel with the lease-checked synchronous account snapshot. Restoring a worker preserves quote age and replay ordering. Legacy snapshots have no accepted quote evidence; scalar marks remain scalar. Invalid metadata or unreadable snapshot state clears warm quote availability and refuses account operations. Failed snapshot writes restore durable quote state and the previous process-local pending closure queue.

Executed proof: 12 quote-recovery tests plus 23 tick-bridge and 32 execution/OMS tests pass locally (67 total). Eleven tests against the exact parent source produced ten failures; a later parser-failure case failed before its repair. New tests pass Ruff and changed Python files compile. Production Ruff retains 26 parent diagnostics with no added diagnostic. Two independent source reviews found no scoped blocker; the spec reviewer independently executed all 12 recovery tests. Command outputs: `evidence/flows/paper-quote-recovery/command-transcript.json`.

OPEN: real Redis server lease/atomicity, deployed multiworker/restart proof, full pytest/coverage (pytest absent locally), full repository pre-commit, and durable closure consumer ownership/delivery. Test doubles cover external storage I/O while broker and RedisStateStore serialization execute unchanged. Pending closures are not persisted: a shared acknowledgement protocol needs a defined tracker/consumer owner first. The owner's explicit partial-workspace commit and later-verification handoff remains in force; no full hook pass is claimed. Live strategy signals stay off. Next: define durable closure delivery and replay acknowledgement ownership before implementing it.


### 2026-10-07 continuation — measured paper closure acknowledgement

The paper tick bridge now acknowledges a bracket closure and notifies the risk manager only after the exact PositionTracker close operation returns a position. If the tracker reports no close after candidate selection, the broker trade ID remains pending for reconciliation, and no completed-close notice is emitted. The normal tracker is keyed by opening order ID; this scoped repair does not make its separate candidate read and awaited close an atomic identity check.

Executed evidence: a missing-close injection failed before repair (pending closure was incorrectly discarded). All 68 available local unit tests pass after repair, including 24 bridge cases independently run by the spec reviewer. New test Ruff passes; Python compilation passes; production engine Ruff retains its 46 parent findings with no new diagnostic. Two independent reviews found no scoped blocker. Transcript: `evidence/flows/paper-closure-ack/command-transcript.json`.

OPEN: define one tracker/consumer owner and atomic identity-checked close before durable cross-worker closure delivery; full repository pre-commit, real Redis/deployed lifecycle and complete pytest remain unverified in this partial workspace. Live strategy signals remain off.


### 2026-10-07 continuation — paper tracker identity at closure

After a broker bracket closes, the engine captures the matched tracker object's identity and its symbol, side, quantity, and entry price. `PositionTracker.close_position` rechecks those values under its own lock before mutating the tracker. A same-ID replacement or changed exposure refuses, leaving the broker closure pending and withholding the risk-close notice. Other tracker callers retain the existing close API through the optional expected evidence.

Executed evidence: two injected races on the exact parent sources failed first (26 bridge tests, two failures): same-ID replacement and changed quantity. The draft passes 70 available local unit tests. New test Ruff and compilation pass. Production Ruff retains 46 baseline diagnostics with none added. Transcript: `evidence/flows/paper-tracker-identity/command-transcript.json`.

OPEN: the PositionTracker itself remains process-local. Cross-worker closure delivery/acknowledgement and real Redis/deployed runtime still need an ownership contract and verification. Full repository pre-commit and complete pytest are unverified in this partial workspace; the owner's later-verification handoff remains in force. Live strategy signals remain off.


### 2026-10-07 continuation — cross-worker paper closure projection

A worker with a locally tracked opening order now checks committed broker trade history after each accepted paper tick. When another worker closed that exact order and committed it, the local worker applies the same side, quantity, entry-price, and object-identity checks before removing its tracker position. Local pending closure IDs are deduplicated against committed history. Unmatched historical trades do not close local exposure or trigger a risk-close notice.

Executed evidence: a two-worker shared-snapshot injection produced one failure before repair (27 bridge tests): the broker outcome existed, while the other worker's matching tracker exposure stayed open. After repair, 71 available local unit tests pass; new test Ruff and Python compilation pass, and production engine Ruff remains at 46 parent diagnostics with none added. Transcript: `evidence/flows/paper-cross-worker-closure/command-transcript.json`.

OPEN: the shared adapter is an external-I/O double. A real Redis restart and deployed multiworker lifecycle remain unverified. Local tracker convergence does not establish a global exactly-once acknowledgement or risk notification owner, nor does it hydrate broker positions into a fresh engine on startup. Full repo pre-commit and pytest remain unverified in this partial workspace. Live strategy signals remain off.

### 2026-10-07 continuation — pinned formatter hygiene

The pinned Ruff 0.16.0 formatter's remaining three test-file findings were
resolved in `test_docs_freshness.py`, `test_execution_engine.py`, and
`test_symlink_integrity.py`. The before/after Python ASTs are identical; each
file has one final newline. Changed-file Ruff lint, format check, and Python
compilation pass. Full repository pre-commit and pytest remain unverified in
this partial workspace.

### 2026-10-18 queue — reusable agent research and ModelOpt (specification only)

Source: `docs/ai/research/MODELOPT_MACROCYCLES_SPEC_2026-10-18.md`. Status of every item below is **OPEN**. The specification is not evidence that any of it is installed, executable, tested, or deployed.

| # | Milestone | Done when | Status |
|---|---|---|---|
| Q1 | Inspect the current branch, `AGENTS.md`, skill discovery, gateway, job queue and artefact registry; produce an evidence inventory (documented / installed / executable / tested / deployed) | Inventory committed under `docs/ai/research/` | OPEN |
| Q2 | Research claim schema (`schemas/ai/claim_record.json`) and the verified macrocycle knowledge package, with pending items kept pending | Schema plus claim records committed; regression prompts preserve phase, 12–22 Ugi scope, library counts and pending palladium details | OPEN |
| Q3 | Capability registry (`config/ai/capabilities.yaml`), discovery, and child-task inheritance of pinned versions; server-side enforcement of budgets and tools | Parent and child resolve the same pinned version; unauthorised execution denied server-side; `blocked` status for missing dependencies | OPEN |
| Q4 | ModelOpt adapter behind an optional dependency boundary, compatibility-only mode (no weights loaded) | Compatibility report produced without loading weights; tests pass | APPROVED 2026-10-18 by owner; CPU-only hardware, so no GPU conversion yet |
| Q5 | One real conversion on declared compatible hardware; matched baseline/candidate evaluation; canary; rollback; AI Hub status display | Recorded run with `optimization artifact record` fields; numerical thresholds set before the comparison | OPEN, blocked: needs a declared GPU host (owner has CPU only) |
| Q6 | Repository references as local skills (see skills item below) | Each reference has URL, revision, licence, role, adapter, tests and readiness status | OPEN |
| D5-2FA | Enforce `require_superadmin_2fa` on the existing Super Admin routes (`api/superadmin/*`, about 170 routes via `_require_superadmin`). AI Hub endpoints are excluded by owner choice (2026-10-18) | Enforced in `api/superadmin/_shared.py`; refresh carries `two_factor_verified` (migration `e2f3a4b5c6d7`); tests prove a role-only token is refused with 403 and a verified one passes (`tests/unit/test_superadmin.py`, `tests/unit/test_superadmin_ai_operations_routes.py`) | DONE 2026-10-18 (pending full-suite gate) |

**Skills item (Q6): owner-approved and installed on 2026-10-18.** The upstream ModelOpt `.agents` skill collection was reviewed and adapted as recorded below; no tool permissions were added.

**Repository references tracked separately:** REA, OpenTerminal, NautilusTrader, manimgx, APEX-UI, TokenSpeed, and NVIDIA Model-Optimizer. None is certified by this item.

**Safety boundary:** live trading remains off. Trading permissions and risk gates are not changed by any item in this queue.

### 2026-10-18 evidence — AIChart spacing tokens and AI-operations route tests

- **AIChart size ratchet (approved decision 4): closed.** The 24 counted numeric spacing utilities were replaced with design tokens of the same pixel value (`--sp-1`, `--sp-2`, `--sp-3`, `--sp-4`, and the existing `--pad-chip-y` for 2px). The ratchet now reads AIChart at zero, and the tree total fell 1275 → 1253. The baseline was banked only after `--check` showed no file rising. The token-reaching count rose 31 → 52, which is the direction the ratchet wants.
- **`api/superadmin/ai_operations.py` coverage debt: closed.** The existing `tests/unit/test_ai_operations.py` tests `core.ai_operations`, a different module, so this router had 0% coverage. `tests/unit/test_superadmin_ai_operations_routes.py` (24 tests) exercises the real router: role refusal, live-order denial with and without approval flags, the paper-trading boundary, unknown tools, and the recovery endpoints. The gate measures 100%; the debt line was removed.
- **Doc figure:** the coverage-debt count is now 212 (was 213), updated after the debt line removal. Doc metrics: 0 drifted.
- **Also recorded:** the new specification in `docs/ai/research/MODELOPT_MACROCYCLES_SPEC_2026-10-18.md` and its owner entry in `docs/REGISTRY.toml`.

**Status correction, 2026-10-20:** the earlier “scope not yet decided” and “Q6 needs owner approval” wording is superseded. D5-2FA is implemented for the existing Super Admin route family, while the AI Hub GET endpoints remain deliberately excluded by owner decision. Q6 was owner-approved and installed as shown below. A full repository pre-commit gate remains a separate verification item.

### 2026-10-18 evidence — Q6 skills install, reference register, auth connect path

- **Q6 (owner-approved): NVIDIA Model-Optimizer skills installed.** The full upstream tree at `d7cbff3486a3ffb1a357e32d9810da0bfc649709` (100 files, 16 skill folders) is vendored unmodified under `.claude/skills/_vendor/modelopt-d7cbff34/`. Sixteen HOPEFX adapters `modelopt-<name>/SKILL.md` each pass `manage-local-skills/scripts/validate-skill.mjs`. Scripts are not executable and not run; the upstream `.mcp.json` and sub-agent definitions are **not** installed. Provenance and deviations are recorded in `.claude/skills/README.md`.
- **Reference register:** `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md` records repository, licence, and pin for each reference. BOPS was supplied by the owner and deep-inspected read-only at `62c7f98d8873707cf792ee518e06868d4f622cde`; it is a patterns-only reference because of FSL-1.1-ALv2. REA remains metadata-only pending deeper inspection. OpenBB redirects to `openbq-org/OpenBB`, and its licence is NOASSERTION.
- **`auth/service.py` coverage 79% → 83%.** The real connect path of `_TokenBlacklist` was untested because the revocation tests stub it out. `tests/unit/test_token_blacklist_connect.py` (7 tests, injected fake `redis`) covers the healthy ping, environment handling, the fail-closed failed ping, back-off, reopening, and a missing library.
- **Owner-approved decisions recorded earlier** remain in `docs/ai/AI_HUB_DECISIONS.md`.


### 2026-10-20 — AI Hub spatial UI delivery and next-agent queue

**Source of truth:** `docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md`, decision D6, and the Arena branch `arena/eeb9ce1b-hopefx-ai-trading` based on `9975187`. This is a frontend-only redesign of the existing `/ai` page. It adds no backend capability row or API and is not a deployment.

**Evidence recorded for this change:** latest-base frontend typecheck passed; all 230 frontend test files passed; production build/PWA generation passed (99 precache entries, 4,861.04 KiB); changed-file ESLint and `git diff --check` passed. The targeted backend test invocation could not run in the current Sandbox because no pytest executable is installed. Do not count that as a backend test pass.

**Next work, in order:**

1. Run an authenticated staging smoke test for Super Admin access to `/ai` and the two sanitized Hub GETs; verify Admin/trader denials and that `/ai-core` retains its distinct Admin/Super Admin policy.
2. In the repository's standard Python environment/CI, execute the focused Hub boundary and 2FA refresh/session tests, then the normal full backend/pre-commit gates. The local attempt was blocked by missing pytest.
3. If the user still requires physical exploration of every castle/building, plan a dedicated authored 3D city/interior asset and scene phase. The current scene uses a static concept WebP plus procedural orbital/arch geometry and a stylized chamber; it is not a full navigable 3D city.
4. Validate the horizontal mobile waypoint rail and the 4.86 MiB PWA precache on real narrow/mobile and constrained/offline conditions; optimize only if measurements show a problem.
5. Do not release/deploy until the existing evidence- and digest-gated release process is satisfied.

**Security scope reminder:** the existing `api/superadmin/*` family now enforces TOTP, with `two_factor_verified` persisted across refresh. Under D5, the Hub endpoints `GET /api/ai-core/capabilities/app` and `GET /api/ai-core/telemetry` remain Super Admin role-gated but intentionally not TOTP-gated. This UI commit does not alter that boundary; changing it requires a fresh owner decision. The separate `SuperAdminGuard` route-disclosure question remains an independent audit item.


### 2026-10-20 — repository-wide dependency alert (separate from the AI Hub change)

GitHub's response to the Arena push reported **37 vulnerability alerts on the repository's default branch (4 critical, 17 high, 16 moderate)**. The notice is about the default branch and does not state that the AI Hub feature branch introduced these findings. No dependency remediation was included in this UI change. Triage the alerts separately at [GitHub Dependabot](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/security/dependabot).
## 2026-10-13 — One declaration for the sidecar's artifact digest (Gate D's checks can be satisfied again)

`scripts/ci/gate_d_model_accuracy.py` was the only red gate left in a sweep of all nineteen
`scripts/ci/gate_*.py` that was not already explained, and its own report said
`advanced_oos_meta.json model_sha256 is missing or disagrees with active artifact`. Nothing was missing and
nothing disagreed. The shipped `ml/saved_models/advanced_oos_meta.json` records the digest under
`artifact_sha256`, the value equals the recomputed digest of `advanced_oos.pkl` and the registry's `sha256` for
`xgb_horizon5_v3` — but four readers asked for it by name and had picked two different names: the verifier's two
checks and the trade-ledger check asked for `model_sha256` (the name `ml/train_advanced.py` writes), the
freshness path asked for `artifact_sha256` and **skipped the check when neither name was present**, and the
allocator asked for `model_sha256` and so logged *"Production pod not seeded: active model artifact mismatch"* on
every start-up for a digest that matched.

`ml/artifact_provenance.py` now holds the field set and the read: canonical `model_sha256` (what the writer
produces), alias `artifact_sha256` (what the shipped sidecar and the freshness path use), both read, and two
known fields that disagree yield no digest rather than a winner. A sidecar with no digest keeps the freshness
path working — the binding there is the registry entry, which is checked against the recomputed digest first —
but the absence is reported instead of skipped, and a self-contradicting sidecar refuses instead of being
downgraded to an absence.

Measured, same tree and same files: `python -m ml.verify_model` bare went from two `model_sha256` refusals to
one refusal that names the true remaining reason (`trade evidence unavailable … No such file or directory` —
this repository ships no live ledger), and the CI form
`ENVIRONMENT=testing ML_CI_MODE=true python -m ml.verify_model --ci-quarantine` prints
`PAPER QUARANTINE (no live evidence)` and exits 0, as it did before. The allocator's spurious warning is gone.

The gate's *bare* red state is by design and stays: this repository ships no `trade_evidence.json`, so a strict
run refuses for the absence of a live ledger. What changed is that it no longer refuses for the digest.

`tests/unit/test_the_sidecar_digest_is_read_by_name_not_by_habit.py` (34 tests) covers the four readers and the
declaration on real files; five injected defects in a disposable copy each failed exactly the tests that name
them. `tests/unit/test_gate_d_model_accuracy_injections.py` also mirrors `ml/artifact_provenance.py` now — a
mirror of a module that imports something is not a mirror without it — and its one assertion about the real tree
was updated: it had recorded `model_sha256` as the expected bare failure, which was the defect's own error
message.



## 2026-10-15 verified security/data checkpoint

**Owning group: Group 2** (build security, measurement and DB resource ownership).
The adjacent display-only chat-context fix is Group 0 and referenced here, not respecified.

- F-144: known npm chains remediated in frontend and dashboard; registry reports zero, with
  mandatory source/exploit/corpus controls for the explicitly private local braces patch.
- F-45: public counts use the actual DB pool owner loop and uncapped closed/finite/winner SQL
  aggregates; outage is null and a confirmed empty store is zero. Live cold/warm reads agree.
- F-146: missing/error audit evidence is refused, not called clean. **43 discovered gates / 43
  proven / 0 unproven**. Six upstream-unfixed Python advisory pairs remain explicit work.
- F-147: three approved Python security pins refreshed without unrelated numerical downgrades
  or loss of OS markers. The complete constrained metadata resolution and mechanical delta
  controls are recorded; this is not evidence that a new model was trained or promoted.
- F-148: staged secret blobs remain inspected when the worktree copy is absent; values are
  redacted and source-module coverage stays with the verified entropy hook.
- Group 0 reference, F-145: chat sends the current Hub context, still display-only rather than
  an authorization channel. Full frontend 271 files / 4,410 tests passed.

Evidence and scope limits: `audit-2026-10/FINDINGS.md` F-45 / F-144…148 and the linked JSON files.
The live and generated audit list agree at **92 records / 83 fixed / 9 not closed**. This does
not replace the wider build/owner backlog above or retire any DEV/GEO/EXT/120-proposal row.


### 2026-11-04 — drift/quality coupling and the inference contract close

Two of the eight remainders in the table above are closed on this date. The table is
left as it was written; this section is the current state.

**`inference-contract` — closed.** The dossier's one-line remainder ("the
`PredictionResult` does not carry its fields") understated it. `predict()` returned
a bare dict, and the field that looked like identity, `evidence["model_checksum"]`,
was `sha256(model_version)` — a digest of a string, identical for every artefact
that ever carried that version name. `ml/prediction_contract.py` now defines a
frozen, validated `PredictionContract` carrying decision id, symbol, event time,
model version, **artefact SHA-256**, provider chain, calibrator, feature-schema
digest, probability, confidence, direction, refusal reason and the two quality
lists. The engine attaches the record and its digest to every prediction, served or
refused; `from_result` re-verifies both, so a record cannot be borrowed by another
prediction. `core/signal_engine.py` serves a probability only from a valid,
`servable` contract and never falls back to strategy confidence. ADR 0027, outcome
0027, gate row `prediction_carries_a_verified_contract`, 21 new cases.

**Drift and model quality work together — closed (ADR 0019).** `DRIFT_BLOCK` and
`MODEL_QUALITY_BLOCK` default on in every environment, and the z threshold is 3.0
in code as it already was in the deployed chart. Flipping the quality block exposed
that `ModelQualityGate` reported "unavailable OR below threshold" as one code, so
absence and failure were the same fact. They are now separate: `passed` (all three
measured and in bounds), `blocking_reasons` (measured failures only) and
`unmeasured` (reported, carried into evidence as `model_quality_unmeasured`). The
signal engine asks the blocking question, which is why the contract change and this
one had to land together — the old `passed is True` test had become unsatisfiable
and was silently refusing every prediction.

**Verification for this pass.** Full `tests/unit` sweep, after every change in this
section: **31,084 passed, 118 skipped, 1 xfailed, 0 failed, 1 deselected** by name
(the owner-gated skill-ledger case, which fails identically before this work). That
is 31,009 at the previous baseline plus the 75 cases added here. Superseded by the
sweep recorded at the end of this document (**31,154 passed, 1 failed — that same
owner-gated case**). Frontend: 262 test files, 3,561 tests, `vite build` clean.
`adr --check`: 29 records, 29 outcomes (19 observed, 10 pending), 0 problems.
`gate_evidence --check`: 48 gates, 48 proven, 0 unproven, and every runtime-guard <!-- doc-metrics: historical, measured 2026-11-04 -->
`gate_evidence --check`: 49 gates, 49 proven, 0 unproven, and every runtime-guard
row's evidence resolves. `scripts/gate_mutation_probe.py`: 16 mutations, every cited
test file red under its own. `correction_register --check`: **OPEN 0**, PARTIAL 3,
OWNER 4, FIXED 97. `docs_registry`, `docs_freshness`, `doc_metrics`,
`api_documentation_generator`: 0 blocking.

**`ai-audit` — closed.** The remainder was "nothing yet alarms on a sink that is
installed and failing". `sink_health()` already reported `unhealthy`, which is a
fact a reader learns only by asking — the same shape as the audit trail that was a
500-row ring buffer while the documentation promised a regulatory record. A failed
or unacknowledged write now fires once per episode through registered hooks and a
CRITICAL log, clears on the next acknowledged write, never fails the audited call,
and is reported as `durability.audit_alarm.alerting` on `/api/ai-core/summary` so a
monitor has a field to watch. Row `audit_sink_failure_alarms`, 8 cases plus an API
case.

**`BALANCE-SOURCE-SPLIT` — code half closed, status `PARTIAL` on purpose.** The
wallet ledger is authoritative for the display, an unseeded ledger is labelled
`needs_reconciliation` instead of shown as a zero, and
`payments/wallet_reconciliation.py` seeds opening balances idempotently and
attributed. What remains is running that against production figures and then
flipping `WITHDRAWAL_DEBITS_LEDGER` — the broker balances it needs are only readable
by an operator, so the finding stays open with that exact remainder rather than
being marked fixed by the refactor. ADR 0028, outcome 0028.

**`DENSITY-CANNOT-REACH` — spacing half closed, status `PARTIAL` (superseded later
the same day: see "the type scale closes density" below).** Every numeric
spacing key the application uses is bound to `var(--dsp-*)` in
`tailwind.config.ts`, byte-identical at the default tier, which retired 1,045 of
1,154 unreachable sizes with no call-site edits. 109 inline `fontSize` literals
remain; they sit between type-scale steps, so each needs either a new step equal to
the literal or a role decision that moves a pixel at the default tier. The ratchet
baseline now holds that count. ADR 0029, outcome 0029. The correction register has
no `OPEN` entry left.

### 2026-11-04 — the type scale closes density

`DENSITY-CANNOT-REACH` is `FIXED`, measured: **0 inline `fontSize` literals and 0
numeric spacing utilities against 53 token-reading utilities**, and the register's
probe returns `FIXED` from that measurement rather than from a note in a file.

The 109 literals the spacing pass left were not convertible under the anchor,
because each sat *between* type-scale steps. The owner chose to add the exact steps
rather than round: `--fs-nano` 10, `--fs-tiny` 11, `--fs-small` 12, `--fs-caption`
12.5, `--fs-body-lg` 14 and `--fs-title-lg` 25, equal to the literal they replace at
`promax` so the default tier does not move, and scaling at `ultra`/`comfortable` the
way `--fs-body` already did.

`frontend/scripts/fontsize_to_tokens.cjs` did the rewrite with the TypeScript parser,
because text cannot tell a React style object from a `recharts` option object:
73 literals and 27 icon wrappers in one pass, 9 by hand (6 function-returned badge
styles the parser puts outside any style context, 2 icon wrappers, 1 title).
Two defects were caught while writing its refusals, before it ran: an untyped object
literal is not provably a style (that lane is now *ambiguous* — reported and
blocking, converted by nobody), and `as CSSProperties` / a `CSSProperties` return
type are style contexts that the first walk missed. The icon lane converts
`<div style={{fontSize: N}}><Icon size="1em"/></div>` to `<Icon size={N}/>` for
N ≥ 28: same pixels, no inheritance, and the wrapper that existed only to carry the
size is gone.

Reaching zero exposed a second defect, the one `frontend_emoji_ratchet.py` hit at
F175: `load_baseline` returned `{}` both for "absent" and for "records zero", so the
first clean tree was refused with "run --adopt", which had already been run. `None`
now means absent, `{}` means recorded zero, and a truncated write (no `files` map)
fails closed.

ADR 0030, outcome 0030, gate row `type_scale_reaches_every_literal` with its
mutation, `tests/unit/test_fontsize_codemod_only_touches_styles.py` (16 cases against
throwaway trees via `--root`) and two new ratchet cases. `docs/FRONTEND_SIZE_DEBT.json`
now records `"files": {}`; the ratchet has no slack, so the next inline pixel blocks
immediately.

### 2026-11-04 — the presence may read, and must ask to write

BOPS rows 4, 6 and 14, all three on the owner's decision "reads run free; every
write, send or payment asks" (ADR 0031).

**Row 14 — `Present`.** The rule is one expression:
`ToolPermissionRegistry._requires_approval` returns true for any tier above
`READ_ONLY`, so a `paper_trading` tool — a paper order, a de-risk proposal, a
code-change proposal — now refuses with `human_approval_required` and runs only
with a registry-issued reference bound to the exact parameters. Before this, the
approval came from a per-tool flag, and the audit found registrations that did not
set it. One route test changed its expectation rather than its behaviour: it
asserted a paper tool is allowed without an approval, and now asserts the refusal
*and* that the reason is the approval rather than
`live_tool_requires_live_mode` — folding those together would tell an operator to
switch on live trading to place a paper order.

**Row 4 — `Partial`, Telegram wired.** `notifications/telegram_bot.py` got both
halves backwards. Its allowlist failed open —
`if self.allowed_ids and update.effective_chat.id not in self.allowed_ids` skips
the check exactly when the list is empty, and it is empty unless
`TELEGRAM_CHAT_ID` is set, so an unconfigured bot answered any chat that found it.
And `/pause` `/resume` `/stop` wrote with no tier: `/stop` closes every open
position from a chat message. `ai/chat/policy.py` now classifies each command once
against the server's own tiers; `authorise()` refuses an empty owner map,
`start()` refuses to run without an allowlist, an allowlisted chat with no
configured operator is refused, `resume`/`stop` file a review task and reply
"Asked, and nothing has run", and `pause` runs because it only reduces exposure —
written down, because an unwritten exception is the next reviewer's surprise. 22
cases. Slack and Discord are still the owner's decision: the policy is shared, the
adapters are not built, and no app credentials exist in this repository.

**Row 6 — `Partial`, the thread is built.** `AgentBus` keeps a bounded (200),
per-operator ring written by `publish()` and by `deliver_remote()` — a hand-off
received from another worker is part of the same conversation. A rejected
(expired) publish is not recorded: it delivered nothing, and showing it would
invent a handoff. `GET /api/ai-core/agent-thread` takes the operator from the token
and says `scope: "in-process"` rather than implying the other workers. The UI half
is `AgentThreadView`, mounted on the AI Core Overview tab: sender → recipient, the
recommended action, the evidence references, and `delivered`/`failed` as
measurements, so a hand-off nobody received says so. 14 backend cases, 5 frontend
cases. With `API_WORKERS > 1` the view is one worker's traffic, and the response
says so.

**`BALANCE-SOURCE-SPLIT` — the operator step now has a tool.** The remainder was
"run reconciliation against production figures, then flip
`WITHDRAWAL_DEBITS_LEDGER`", and the figures live inside the running process
because the broker is a per-account object. `scripts/wallet_reconciliation.py
--export-figures PATH` reads each account's broker balance out of the account
registry and writes the `--from-json` file the write mode consumes, plus a report
of every account it could not read and why. It writes no ledger row, resolves no
new account (an export that connects brokers is not an export), and leaves an
unreadable figure out of the file rather than writing 0.00 — 13 cases, including
that a genuine zero *is* a figure and a timeout is not. The finding stays open
until the owner runs it and flips the flag: that is an operator step, not a code
step, and calling it fixed from here would be the collapse this register keeps
finding elsewhere.

### 2026-11-04 — the four `OWNER` rows now have decisions and runbooks

The owner was asked, and answered all four. Each row stays `OWNER` — none of them
can be closed by a commit, and pretending otherwise is the collapse this register
keeps finding — but each now has a written path instead of a paragraph.

**`F95` (CI) — self-hosted runner.** `.github/workflows/gates-self-hosted.yml` runs
the same checks the local sweep runs, listed step by step so a failure names its
gate, on a runner labelled `hopefx`. `docs/runbooks/ci-self-hosted-runner.md`
provisions the machine (4 vCPU / 8 GB, measured against a suite that takes ~45
minutes on 2 vCPU), registers the label, and verifies the first run **by the
hostname in its summary** — because `runner_id: 0` with an empty runner name is
what proved nothing ran before. Until a runner registers the job queues, and the
runbook says that is a label mismatch to fix, not a defect in this repository.

**`MODEL-166-DAYS-OLD` — retrain and register.**
`docs/runbooks/model-retrain-and-register.md` runs the trainer, requires the
manifest's `trained_at` before registering (an artefact whose age cannot be
measured is unmeasured, not fresh), checks the artefact against its manifest
digest, and ends at the probe closing the entry by itself. It says explicitly what
not to do: register a fresh model that is worse, to satisfy a freshness gate.

**`SEC-ROTATE` — rotate both, superadmin first.**
`docs/runbooks/credential-rotation.md` orders it (higher authority first; revoke
before issuing a replacement), requires the old value to be refused afterwards,
and names the record that closes the entry. The superadmin credential's location is
still unconfirmed, and the runbook treats finding it as part of the job rather than
a reason to wait — including the case that it is committed, which is a second
problem rather than the same one.

**`AI-SCOPE` — all four settled, one of them in code the same day.** The fifth
question this entry always carried — what the presence may do — was answered
earlier: reads run free, every write, send or payment asks (ADR 0031). The owner
answered the remaining four on 2026-11-04 (ADR 0037):

- **Departments (spec §12 items 2 and 3): draw only what runs.** No six Business
  Operations names are locked; the Figma rebuild waits. `Department.state` is now
  derived from the handlers — 18 departments, 79 declared actions, 49 implemented,
  9 running — so a label cannot put a department on a dashboard, and
  `GET /api/ai-core/departments` serves that set as `drawable` beside the full
  list. `design` reads "draft-only" and is `partial`, which is the pair of facts
  the drawing needed and the label alone could not carry.
- **Local model (item 4): infer until the box is measured.** No tier is pinned;
  `best_tier` reads RAM/VRAM at runtime and `LOCAL_MODEL_TIER` stays unset.
- **Customisable settings: out of v1**, except the per-action autonomy dial — the
  one of the five that the tool bus enforces.
- **Build order (item 1): gateway → guardrails → evals → cache → MCP tool bus.**
  All five are built (plan Tasks 7–12), so the order governs how they are
  extended: a new model route meets the gateway first, the guardrails wrap it
  before the evals score it, the evals decide what may be cached, and the tool bus
  — the one that can act — gains capability last.

The probes that report this do so by re-deriving department state from the
handlers rather than reading the property, and by requiring all four answers in
the record — a record that answered three of four reads like one that answered
all four.

**Verification for this pass** (2026-11-04, every change in the three sections
above). Full `tests/unit` sweep: **31,154 passed, 118 skipped, 1 xfailed, 1 failed**
in 47 minutes. The one failure is `test_component_skill_weighting.py::
test_the_committed_ledger_agrees_with_the_rule_and_the_code`, the owner-gated
skill-ledger case that fails identically at every commit in this repository because
it needs a ledger only the owner's data can write — it is the only deselected case
in the gate workflow, by name. That is 31,084 at the previous baseline plus the 70
cases added here (16 codemod, 2 ratchet, 14 agent-thread, 22 chat policy, 13 broker
export, 2 tool-permission, 1 route).

Frontend: **263 test files, 3,566 tests**, `tsc --noEmit` clean, `vite build` clean.
`adr --check`: **32 records, 32 outcomes** (22 observed, 10 pending), 0 problems.
`gate_evidence --check`: 44 discovered gates, 48 proven, 0 unproven, and every <!-- doc-metrics: historical, measured 2026-11-04 -->
`gate_evidence --check`: 45 discovered gates, 49 proven, 0 unproven, and every
runtime-guard row (24 of them) resolves its evidence. `gate_mutation_probe.py`:
**21 mutations**, every cited test file red under its own defect. `correction_register
--check`: **105 findings · OPEN 0 · PARTIAL 1 · OWNER 4 · UNVERIFIED 0 · FIXED 100**,
and the document agrees with the probes. `docs_registry` (704 documents),
`docs_freshness`, `doc_metrics` (43 stated figures, 0 drifted) and
`api_documentation_generator` (1,215 endpoints): 0 blocking.

Six defects in this pass's own work were found by those gates and fixed before this
sweep: `notifications` importing `ai` (the package register allows `api`), the
density probe reporting `FIXED` without a liveness check once the tree reached zero,
an audit test that proved the approval rule instead of the audit rule, a workflow
installing the unhashed requirements file, and a stale generated endpoint document.

**Still open after this pass:** the balance run (an operator must supply the broker
figures — now with a tool that captures them), the four `OWNER` rows above (all
four now have a runbook and a decision, and close on an operator action),
`runner-network` (the external runner has no source, image or auth contract in this
repository to review), and the remaining BOPS parity rows (2, 3, 5, 7, 8, 9, 10, 11,
12, 15).

**The figure shows its state.** ADR 0052 completes the handoff's named
reactions on the whole figure: listening stills the breath and attunes the
arms, thinking sends a visible crest climbing the spine toward the mind,
and a barge-in — measured by the engine straight off the documented
listening-beats-speaking precedence, never a synthetic event — flares the
whole body once and settles (public `interruptGlow`, tau 0.4 s). Risk, the
one channel with no region, now rides the shoulders as the guard yoke.
What remains of the handoff is exactly what it reserves for the owner: the
reviewed gold rig, device canaries, and the transformation system.

**The picture knows who is looking.** ADR 0053 ports the owner's own
camera-free attention module from the hub line: the idle breath obeys the
measured amplitude (away stills the body; unknown keeps breathing rather
than appearing dead), and the artwork leans — bounded to 12x9 picture
pixels, eased — toward the panel whose evidence last changed. A labelled
`?presenceDemo=1` harness lets a backend-less sandbox show the anatomy
respond, badged on its face as demo evidence, never reaching authority.

**The first agent-integration gate is walked.** ADR 0054 adds governed
read-only tasks to the AI Core: one fixed sweep through three allowlisted
tools, every step through both gates, progress streamed as server-sent
events, cooperative cancel at step boundaries, and a result panel beside the
presence overlay that restores from the server instead of re-running. The
live walk — login, refusal, sweep, snapshot/progress/terminal, mid-flight
cancel, restore — is recorded in the outcome, along with the early-client
stream bug the walk caught and the regression test that now holds it.

**The sweep answers, and it survives the restart.** ADR 0055 deepens the
governed-task layer: a second read-only sweep (model-serving pointer +
service health) answers the operator's actual question when no model
answered; finished tasks persist in the platform database under a bounded
key, so restore now survives a backend restart — proven live — while a
task in flight when the process ends stays honestly gone; and a finished
task is announced as one measured sentence (answered/refused/failed
counts) in the panel's own scope-scoped status region.

**The bottom edge is claimed.** ADR 0056 takes the screenshots-as-work-
orders rule into the viewport's most contested strip: the ask dock, the
support launcher, the ⌘K hint, and the Platform tasks pill all wanted the
bottom edge, and only the presence panel ever read the lane registry built
for exactly this. The strip that cannot dodge now claims
(`ASK_DOCK_LANE`); launcher, hint, and pill yield the smallest distance
that clears it — the operator's saved launcher placement is never
overwritten — and the pill claims its own lifted corner so the hint stacks
above it instead of through it. The first cut of the hint's rule climbed a
full-height sidebar rail and left the screen; the two-thirds rule (bottom
edge only, rails are chrome) replaced it, and both behaviours are held by
tests. Proven live in Chromium at 1440x781 in both dock states and read
back in magnified screenshots: zero overlaps, full placeholder text, the
whole Screen button, and a corner stack — dock, pill, hint — that any
future floater joins by claiming, not by re-fighting.

**Lanes have shapes, and touch passes through.** ADR 0057 closes the gap
0056's own proof opened: the Platform tasks panel open grew its claim into
a tall bottom-anchored box that the two-thirds cut mistook for a rail, and
the ⌘K chip rendered on the task list. Lanes are now classified by
measured shape — rails (≥90% of the viewport) are chrome nobody yields to,
short lanes lift floaters the smallest distance that clears them, and a
tall lane in the climb path is stepped aside from (the hint hides at its
rest and returns on release; the climb check sits inside the loop, so a
lifted tall claim ends it too). The same session's phone pass found the
artwork's overlay column swallowing every summon tap at 390x844 — hull,
explainer, and the transparent column itself, caught by elements-from-
point after two child-level fixes — so below 768px the display-only column
passes the pointer through; and with taps flowing, the unclaimed mobile
nav surfaced and now claims its box, releasing on every resize so a fold
or rotation re-decides the stack. Proven live at both viewports and held
by the suite (3684/3684, 273 files). One tradeoff recorded, not hidden:
on a phone the transient conversation hull can sit partially behind the
lifted floaters — its newest line duplicates the explainer band below,
which stays fully visible, and nothing interactive is covered.

**Occluded, the expander moves into the strip that survives.** The last
consumer move of the dock's contract landed the same day as ADR 0057:
measured at 1440x800 with the support chat open, the collapsed presence
panel's only expander sat underneath the chat — dismissible but not
expandable. Now, when every corner is taken, the expander renders in the
header above the coverer's edge and the covered button is not rendered;
the dock still computes against the full collapsed box, so the panel
cannot oscillate clear/occluded by shrinking out of the overlap. Proven
live (elements-from-point at the expander's centre, real click expands)
and held by the suite (3689/3689, 273 files).

**Merged main (a90e448e0) into the lane-doctrine branch — the merge is reconciled, main's own red is recorded, not repaired here.** The
textual merge (11 conflicts) was only the surface: the backend referees
caught two silent auto-merge stitches (core/health.py's refusal named a
bare `JSONResponse` where the imports define `_JSONResponse`; the
diagnostics merge silently dropped our `redis_url_with_password` wrap in
`_check_redis` — proven regression against a pre-merge worktree), and the
frontend referees (tsc + full vitest) caught three defects main shipped
on its own tree (a duplicate `microphoneStatus` key in `useVoice`; the
chat-send test arguing `send()`'s parameters in the reverse order of
main's own signature; and the per-sample equity contract test shipped
without its implementation — `toChartPoints` still collapsed a day of
samples onto one date key, the exact defect the test exists to stop).
Two genuine cross-tree doctrine collisions were settled: main's new
positions blotter put filter comboboxes on /trading, so the symbol
picker is now found by its accessible name ("Chart symbol") instead of
"first combobox"; and our CommandCenter's ad-hoc `--radius-24/14` var
fallbacks violated main's new undeclared-token rule (now `--r-lg`, and
`--r-xl: 24px` declared in the radii scale). The merged lock
materializes main's uncommitted `file:vendor/braces` override and
`postcss-selector-parser` 7.1.6 — without them the security and
CSS-token suites fail at import. **Owner-gated, inherited unchanged
from main (79 failures / 23 files, byte-identical set on a pristine
a90e448e0 worktree):** design_tokens 14, trade_positions_are_operable
13, replay_transport_and_practice_orders 11, alpha_tokens 5,
landing_stats_name_their_units 5, operative_surface_contract 4,
status_palette_tokens 4, page_surface_dresses_every_route 3, and the
long tail of one-to-two-failure files (var_references_resolve's last two
violations — BotOperations `--fs-h3`, SubAccounts `--surface-raised` —
are main's, as are every theme/ink/palette failure). Repairing those is
main-side doctrine work; this branch introduced zero of the 79. The
backend referee suites run 159/159 on the merged tree; tsc 0; eslint
clean; correction register agrees (105 findings, OPEN 0).

**Update — phase 1 of the inherited-red repair is on this branch (3921125c7):**
the token layer now satisfies main's own doctrine — 79 inherited failures are
57. Cleared: design_tokens (14), alpha_tokens (5), var_references (1),
page_titles' ramp check (1), status_palette's caps-table (1). Remaining 57
split into (a) ~14 component colour-doctrine sites (theme sweeps, chip veils,
ConfirmDialog inks, MetricCard/PageHeader/Leaderboard class pairs) and
(b) ~43 that read as main's TDD specs for features main never received:
replay "Engine transport" + practice-order ticket (11), the reviewed
batch-close flow on the positions blotter (13), the operative-surface job
runner form (4), the Landing "Closed trades" stat block (5), and singles.
(b) is a build, not a repair — flagged for the owner before parallel
implementations diverge.

**Update — phase 2: the inherited red is closed on this branch (d97b9f446 + 7c9959622).**
The 57 went to **0**: the full frontend suite measures 4835/4835, tsc 0,
eslint clean, and the correction register agrees (105 findings, OPEN 0 ·
PARTIAL 1 · OWNER 2 · FIXED 102). The colour cluster landed as sweeps —
no_chip's seven conditional chips inked from the theme's own on-inks,
onfill's nine literal white inks re-pointed at the on-ink each fill names,
theme_blind_ink's chart grounds and badge inks reading tokens at draw time,
status_palette's LandingPage veils re-pinned (fills to `--surface` ≤13%,
borders to the transparent-pin convention Badge.tsx already used), and
MetricCard's value on the literal `text-strong` class. Three doctrine
surfaces that were spec-but-not-build are built: F-100's AI ground (one
`--ai-ground` token, the AI scope reads `--bg` from it, the scroller paints
it), F-187's command strip (mounted at last — six figures, each a door) with
the stat row re-grouped 2 money + 3 statistics under a 720px container
query, and the F-173-adjacent picker split (Trading instrument vs Chart
symbol) the two role contracts jointly demand. Backend surgical repairs rode
along because their gates were red on the merged tree: the alembic heads
unbranched (one merge revision), `_sync_migration_database_url` restored to
api/health.py verbatim, the journal route's dead store now answers its own
503, the e2e env block no longer clobbers DATABASE_URL at collection, and
F187's register probe counts both drill-through mechanisms.

**Still owner-side (recorded, not claimed):** the repository's heavy CI
(Slow tests, Load Test, Release, Security Scan, Workers build) fails on
`main` itself at 31f93af86 — the branch inherits that state and introduced
none of it. `tests/unit` carries ~102 failures at HEAD a05d4c264 measured
identical on a pristine checkout (doc-mtime ratchets, crash-recovery,
ai-operations surface, db-store keys); none were introduced or masked by
this branch, and they pre-date the PR's base. F61/F107, F95, device canaries,
transformations and the gold-rig review remain recorded-not-claimed.

## 2026-11-07 — the CI surface this branch can own is repaired; what remains is owner-side or GitHub-side

Three commits carried the gate-repair work past the merge with main
(`18aa34663` lockfile regen + `31f93af86` scale-concurrency, reconciled in
`dcfbfebad`; resolution map in that commit message):

**The pre-commit job was structurally broken and now measures.** It never
installed project dependencies, so the system-language hooks (coverage-gate,
correction-register, doc-metrics, gate-evidence) ran against a bare
interpreter — the coverage gate alone printed "No module named pytest" 1,958
times and measured nothing. ci.yml now installs requirements-ci.lock.txt
first. With a working interpreter the hooks demanded what the tree owed:
the ruff v0.16.0 format/--fix sweep (373 files), the colour ratchet adoption
(626 literals across 98 files; 12 zero-count files left the record), a
detect-secrets baseline regeneration (5,772 hash-voided entries; each of the
~25 findings behind them inspected by hand — capability-map keys, migration
revision hex, a fake test key; no secret), and 46 stale_path freshness
findings baselined (all in dated audit records and one unexecuted plan,
identical set on main). The `docs/GATE_EVIDENCE.toml` ledger was unparseable
on main — a merged `[[gate]]` had fused two rows into one table with
duplicate `runs`/`evidence`/`injected` keys — so gate-evidence checked
nothing and doc-metrics refused to measure; the ledger is split again (43
rows), the router row carries its own id, and every figure doc_metrics pins
is re-measured. `frontend/vendor/` is excluded from the whitespace hooks:
the EOF-fixer had appended newlines to the vendored braces sources and broke
the sha attestation 781 tests pin (restored byte-identical from main).

**Dependency gates**: oauthlib floored to >=4.0.1 (CVE-2026-49272, the
device-code grant minting bearer tokens for a bogus device_code; main's
regenerated lock already pinned 4.0.1, so the lock side of the merge was a
no-op and requirements.txt keeps the rationale). pip-audit dependency-scan,
safety-fallback, Gate K and npm-audit on both workspaces pass locally.
~100 repo-wide ruff findings the ruff hook had never seen green were fixed
(NaN checks through `math.isfinite`, `contextlib.suppress`, `zip` strictness,
dead locals, unused loop variables); the dated audit-2026-10 codemods keep
their measurement thresholds as-run behind reasoned file-level noqa headers,
structural findings fixed in place. `database/user_models.py` declared
`two_factor_verified` twice (the second silently won); one declaration kept,
`server_default "0"` matching migration b0c9d8e7f6a5. A merge had also
dropped `fake.fail = True` from the revocation test's fail-closed case, so
the test failed DID-NOT-RAISE on every tree — restored, 9/9.

**Verified at head dcfbfebad**: ruff repo-wide clean; mypy strict slices
S0–S4 pass; tsc 0, eslint clean, frontend 4835/4835; correction register
105 findings · OPEN 0 · PARTIAL 1 · OWNER 2 · UNVERIFIED 0 · FIXED 102;
doc_metrics 0 drifted; gate-evidence 44/48 proven; docs_registry and <!-- doc-metrics: historical, measured 2026-11-07 -->
doc_metrics 0 drifted; gate-evidence 45/49 proven; docs_registry and
docs_freshness 0 blocking; broken-imports, package-ownership and Gate K
pass; the kill-switch/event-bus/broadcasters/health behaviour batch 169
passed and the merge-touched backend suites 287+470 passed. The feed-stop
source-grep test now proves its claim behaviourally (a stubbed orchestrator
must await the started feed's stop), because the strict-typing pass had
turned its pinned literal into a local binding.

**Still not this branch's to fix**: Gate M stays red by the recorded
owner-gated decision (ADR 0041; the accuracy floor after the 2026-11-05
history refresh). The Docker Compose smoke job fails on main across three
unrelated commits and reproduces nowhere available (no docker in the
sandbox; job logs unreachable). And from 2026-11-07 ~12:14Z every
GitHub-hosted job on this head failed in 2–4 seconds with zero steps
executed — attempts included — while CodeQL (separate infrastructure)
succeeded: a runner-fleet outage, not tree content. Rerun the failed runs
when the fleet recovers before reading anything into their colour.

**Update — Gate M re-scoped by owner decision (ADR 0058, 2026-11-07).** The
red recorded above is closed the way §0041 demanded it be closed: by the
owner, explicitly, choosing among the options the record set out. The gate's
verdict is now carried by accuracy lift ≥ `AB_MIN_LIFT` **or** by the ML
winning both post-cost economics measures (Sharpe and mean return per trade
on the same OOS bars); a single flattering metric carries nothing, the coin
floor is absolute, a report without economics fields fails closed, and CI
pins the measurement window (`AB_END_DATE=2026-10-30`) with the re-freeze
policy recorded in the ADR. On the committed data the gate exits 0 — lift
−0.012, Sharpe 3.026 vs 2.857, mean return 0.00553 vs 0.00523 — `carried by
economics`, with the accuracy loss still printed beside the win. The
decision table is pinned by `TestTheRescopedVerdict`, the live positive
control is un-xfailed, and the accuracy record itself is unchanged: the gate
measures the same three facts and merely stopped calling one of them the
whole verdict. The ML remains unpromoted; freshness and the model pointer
remain owner-side.

## 2026-11-17 — two gates added; the readings that moved, and the history that did not

The instrument figures in the dated pass records above still read 44, and they are left
alone: each states what `gate_evidence --check` printed on its own date, and rewriting a
measurement to match today is how a document stops being evidence. Those lines now carry
`<!-- doc-metrics: historical, measured YYYY-MM-DD -->` so the figure checker can tell a
record from a claim — and the exemption is only honoured because this section states what
is true now. A document may date its past, not mute its present.

**Measured on this tree, 2026-11-17:**

| Instrument | Reading |
|---|---|
| `scripts/gate_evidence.py --check` | 49 gates · 49 proven able to fail · 0 unproven |
| `scripts/doc_metrics.py --check` | 13 living documents · 0 drifted |
| `scripts/ci/gate_background_task_handles.py` | 3,474 files · 279 task-scheduling calls · 0 blocking, 1 allowed and reported |
| `scripts/ci/gate_frontend_initial_payload.py --require-build` | 8 eager files · 1,060 kB raw / 314 kB gzipped (budget 1,600 kB) |
| `scripts/frontend_initial_payload.py` (same build, old config) | 11 eager files · 3,187 kB raw / 808 kB gzipped |
| `npm run build` (tsc --noEmit + vite) | clean, 248 chunks |
| `npm test` (vitest run) | 328 files · 4,965 tests · 0 failures |
| `ruff check` at the pinned 0.17.0, CI's directory list | unchanged by this work; `RUF006` removed from the ignore list with zero violations repo-wide |

Two gates joined the ledger today, both added because something was measured broken rather
than because a document wanted another row. `gate_frontend_initial_payload` exists because
route-named `manualChunks` groups were fetching 3,187 kB before first paint on every page —
2,127 kB raw of it removed by deleting the groups, at an unchanged total build size, which
is the reason no existing measure saw anything. `gate_background_task_handles` exists
because 19 of the repository's `asyncio.create_task` calls threw the task handle away,
among them the stop-loss close, the write-ahead order-intent journal and the circuit-breaker
alert; `core/task_handles.spawn()` holds the reference and logs the failure at ERROR, and
the gate now refuses a new one.

The one site that had to be left broken when this was written is not broken any more. It
was blocked by an architectural edge, not by difficulty — `package_register.toml` did not
let `notifications` import `core` — so it went into the new gate's exemption ledger as
`ALLOWED` and §A27 asked the owner to choose. The answer was **grant the edge**, and the
same change emptied that ledger: `_send` now schedules through `spawn`, the register lists
`core` among `notifications`' imports with §A27 named in the comment, and
`gate_package_ownership.py` passes on the widened edge list. What remains of the mechanism
is deliberate: `ALLOWED_DISCARDED` is an empty dict with its staleness rule and its tests
still wired, because the alternative to an exemption path is editing the rule.

## 2026-11-18 — the traceability matrix became a gate; five P0 routes got their tests; the ledger's guards met a real PostgreSQL

Three things the owner picked from the matrix's gap lists, and one measurement correction that
came out of doing them.

**The matrix is now gate 47, with its red proven.** `scripts/ci/gate_requirements_traceability.py`
wraps `scripts/requirements_traceability.py --check`, and `scripts/gate_evidence.py --check`
reports 49 gates · 49 proven able to fail · 0 unproven. It joined the ledger only after
`tests/unit/test_gate_requirements_traceability.py` (9 tests) drove it red three ways on a
miniature tree: an uncited P0 route → exit 1 naming `POST /orders`; a matrix measured on a
smaller tree → exit 1 STALE; an unparseable `database/models.py` → exit 2 UNMEASURED, never 0.
The gate wrapper needed a fix that only those runs found: `check()` raises `TraceabilityBroken`
before it ever looks at the artifact, so an unreadable source escaped as a traceback with exit 1
— a coverage failure — instead of the repository's "we could not tell" code.

**Five P0 routes with no citing test are now exercised through the running app** in
`tests/integration/test_p0_routes_that_had_no_citing_test.py` (18 tests):
`DELETE /positions/{position_id}`, `PATCH /positions/{position_id}`, `GET /trade-breakdown`,
`POST /push-token`, and the `api/server.py` duplicate of the close route. The assertions were
written after recording what the routes actually answer, not from the docstrings. Two findings
came out of that:

* `PATCH /positions/{position_id}` runs `_check_kill_switch()` **before** it resolves the broker,
  and that ordering is now pinned: with the checks swapped in a scratch copy of `api/trading.py`,
  two of the four modify-route tests went red (`'broker not initialised.'` where
  `kill switch check unavailable` was required) and the file was restored bit-identical. A halt
  that is consulted second would answer 503 for the wrong reason on every position mutation.
* `DELETE /api/v1/positions/{position_id}` is **not mounted in production**: `api/server.py`
  builds it inside `create_api_app`, which `python app.py` never calls (the same conclusion
  `tests/unit/test_authorized_scan_is_mounted_in_production.py` reached for another route). The
  test asserts its absence from the live route table with a regex rather than the path literal,
  on purpose — a literal there would have let the matrix read a dead route as covered.

**The correction: a mention is not a citation.** The first matrix graded a route COVERED when any
test file contained its path *or its last segment*. Dropping the last-segment alias moved 400
routes off COVERED (a test file that said "ledger transactions" was credited with `GET
/transactions`); separating code from docstrings and comments, and skipped tests from running
ones, moved 42 more. `scripts/requirements_traceability.py` now reads each test file's AST and
grades against three haystacks — runnable code, code inside unconditionally-skipped tests, and
prose — plus a fourth tier for a route named only by its handler function, which is real code
tested at the wrong boundary and is reported as `WEAK` with `cited_via: handler`. The figures
today: 1,486 requirements, 62 P0 with nothing citing them, 20 P0 weak, 422 covered only by
tests that stub every boundary. The regression ratchet caught this redefinition as it happened —
it refused the tree with 42 rows going `COVERED->WEAK` until the artifact was regenerated, which
is the behaviour wanted from a checker whose input is a document people trust.

**PostgreSQL, tried rather than assumed.** The sandbox had no server (`which postgres initdb
psql` found nothing), so `pgserver` was installed from PyPI: it bundles a portable 16.2 that
starts in ~1 s. `tests/integration/test_ledger_guards_on_real_postgres.py` (4 tests) creates the
ledger tables from the production metadata and inserts, so the guards are proven by the database
refusing rows, not only by `CREATE TABLE` text: `duplicate key value violates unique constraint
"uq_ledger_txn_idempotency"` for a repeated `(account_id, idempotency_key)`, and
`violates check constraint "ck_ledger_txn_status"` for a status outside the documented set — with
`pending`, `posted` and `reversed` accepted in the same file, because a guard that refuses
everything passes the refusal test too. Neither `pgserver` nor `psycopg` is in
`requirements.txt`, so the file skips with a reason naming both on CI. That skip is the honest
status, and it is what the blueprint means when it says a mock test cannot prove a real
integration: the difference between the two is now a `pip install`, recorded rather than argued.

## Reference-to-capability reconciliation — 2026-11-17

**Status: WORKING BASELINE — runtime verification outstanding.** The additive reconciliation is recorded in `docs/ai/REFERENCE_CAPABILITY_RECONCILIATION_2026-11-17.md`. It preserves the generated 91-reference register and the separate 233-capability, 60-domain and 320-capability inventories.

The inspected integration branch records:
- 91 upstream-reference rows: 84 reference-only, 6 partial, 1 blocked. This measures upstream declarations/source mentions/endpoints, not native equivalents or runtime.
- 233 AI Hub capability rows: historical 2026-11-03 report of 229 static reachability passes, 4 derived roll-ups not applicable, and 0 unknown/fail. Static reachability is not runtime serving.
- 60 AI domains: 57 partially implemented, 3 experimental, 0 runtime-verified in the 2026-11-08 register baseline.
- 320 original capability crosswalk rows: all 320 partially implemented, 0 runtime-verified in the 2026-11-08 baseline.
- Framework bridge source now exists in `ai/frameworks/`; the crosswalk says only ONNX Runtime had run against its real package in the recorded baseline. Other bridges remain unverified against real packages.
- Explicit production-caller gaps include durable task execution, context assembly, knowledge registry, evaluation/real-model trajectories, improvement lifecycle, voice browser E2E, and multiple domain-specific paths.

**New work items REF-01 through REF-15** are detailed in the reconciliation document. They cover recovering the 91 research records, normalising duplicate reference identities without deleting IDs, mapping each reference to the 60/320/233 capability inventories, recording native-equivalent/adoption decisions, real-package adapter tests, durable worker/AgentSpec wiring, voice and Presence E2E, RAG/memory integration, evaluations/observability, media/licensing and confirming the canonical register path.

**Branch discipline:** the reviewed branch was 204 commits ahead and 3 behind `main` at the comparison baseline. Do not merge or rebase as part of this work without reviewing the three missing commits and confirming the designated branch. No live trading or financial permissions are changed. Live trading remains NO-GO.

The reconciliation is a source/document baseline only. No local tests, browser/device sessions, hosted CI, external provider calls or production actions were run. Do not mark any of these rows runtime-verified until fresh reproducible evidence is recorded.


**2026-11-17 evidence correction:** follow-up source inspection found two stale gaps in `docs/ai/specs/AI_60_DOMAINS.toml`. Domain 21 now records the optional `ai/perception` OCR/YOLOX/MediaPipe providers, app-startup registration, pinned weights and their limited 2026-11-09 synthetic/sample evidence; it remains PARTIALLY_IMPLEMENTED. Domain 31 now records the single approved READ_ONLY chat AgentSpec registered at startup and passed by the chat loop; it still has no specialist-agent roster, no production DurableTaskRunner worker, and no production credential presenter. The 60-domain status counts are unchanged. Full evidence and limitations are in `docs/ai/REFERENCE_CAPABILITY_RECONCILIATION_2026-11-17.md` §12.


**2026-11-17 reference lineage correction:** the exact `docs/ai/research/2026-10-17/...` research-note files remain absent from the inspected checkout, but the separate `claude/hopefx-60-domain-register` branch contains 43 substantive per-reference reports, 48 generated static-only reports and 0 missing report files in its 2026-10-31 matrix. These are audit reports, not the original research notes. The integration branch also contains `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md` and `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`; R-91 is a partial native capability with 38/38 focused tests recorded, while browser/device/provider proof remains open. The 2026-10-31 product decisions remain in force: LangGraph, AutoGen, CrewAI and many other upstream tools are reference-only/not adopted even though later framework bridge source exists without production callers. R-64 GenAI semantic conventions remain reference-only until approved/wired/conformance-tested. Details are in `docs/ai/REFERENCE_CAPABILITY_RECONCILIATION_2026-11-17.md` §13.


**2026-11-17 applicability correction:** the first-pass reference reconciliation is superseded by §14 of `docs/ai/REFERENCE_CAPABILITY_RECONCILIATION_2026-11-17.md` and the authoritative `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md` / `docs/ai/REFERENCE_UTILIZATION.md`. Most R-44–R-90 references are deliberate non-adoption, device-gated or design guidance—not features to install. R-45/R-91 playback and R-46/R-47 Three.js/R3F have partial native implementations; R-51 WebXR is not applicable to the current trading workflow; R-54–R-56 framework adapters remain optional contracts with no production caller and are not adopted; R-58 Browser Use is blocked; R-61 is a partial native read-only MCP boundary; R-64 remains reference-only despite a mapper file; R-68's Python Plotly package is not Plotly.js. Presence/agents may not drive the sandbox terminal; financial authority remains excluded. Do not treat the first-pass §3 list as adoption approval.

**Next priority order:** (1) verify the live READ_ONLY chat AgentSpec → ToolBus flow and denial tests; (2) durable-task worker integration only after its idempotency/lease/crash/retry/escalation contract is reviewed; (3) browser E2E for the existing voice playback lease; (4) workspace-scoped knowledge/context production wiring; (5) real-model evaluation and agent/tool observability; (6) browser/device accessibility and performance proof. No additional framework, chart, 3D, avatar, media or browser automation dependency should be added absent a measured product need and the required owner/legal approval. No financial permissions or release gates change.


**2026-11-17 row-level matrix:** `audit/REFERENCE_CAPABILITY_MATRIX_2026-11-17.md` now inventories all 91 unique R-IDs and joins the 91-register status, historical audit-report population/status, R-44–R-91 adoption decisions, provisional 60-domain families and runtime-proof state. Exact 233 capability IDs and 320 crosswalk IDs remain explicitly unmapped; provisional domain families must be validated against original intended-use records before becoming authoritative. No runtime verification is implied.


**2026-11-17 chat governance source trace:** `POST /api/chat` reaches `ai.assistant.agentic`, `ensure_chat_agent()`, `run_loop(agent_id="hopefx.assistant.chat")`, per-agent tool authorization and `ToolBus.invoke`; the bus then checks the permission registry, constitutional invariants and any required approval before dispatch. Targeted tests exist for approved READ_ONLY chat, unknown/unapproved agents, out-of-spec tools and budget/timeout bounds. This is source-wired but was not executed in this review. The registry remains process-local; specialist agents, durable approval history, credential presentation and durable task workers remain open. Stale docstrings in `ai/agent/registry.py` and `ai/tools/bus.py` were corrected to reflect the current caller and limitations. Full trace: reconciliation document §15. No permissions or runtime behavior changed.


**2026-11-17 AI Core frontend wiring gap:** `api/ai_core.py` implements the 233-row capability registry and readiness APIs, and `frontend/src/hooks/useApi.ts` exposes client methods. However, the inspected `frontend/src/pages/AICore.tsx` does not call `capabilityRegistry()` or `capabilityReadiness()`; its Governance tab shows caller-specific permissions, not the complete 233-row specification/readiness registry. No reference-catalogue browser was found in the inspected AI component/hub directories. The backend registry is therefore API-wired, but complete registry/readiness/reference navigation is not yet surfaced in the inspected AI Core UI. Add a read-only flow prototype and obtain explicit owner approval before production UI changes (owner directive 5 / flow-by-flow v2.0.1). Details: reconciliation §16.


**2026-11-17 candidate capability crosswalks:** `audit/REFERENCE_233_CAPABILITY_CANDIDATES_2026-11-17.md` maps all 91 references to 83 distinct candidate IDs validated against the 233-row AI Core registry; `audit/REFERENCE_320_CAPABILITY_CANDIDATES_2026-11-17.md` maps all 91 references to 78 distinct candidate IDs validated against the 320-row crosswalk and derives 60-domain IDs. These are provisional semantic candidates only: owner-approved exact mapping is 0/91 and runtime proof is 0/91. Next work is to trace candidate implementation locators and consumers through API/department/ToolBus/frontend paths and verify execution.


**2026-11-17 supervisor/evaluation wiring correction:** domains 31, 32, 40 and 58 were updated without changing their PARTIALLY_IMPLEMENTED status. AIOperations and safe-platform APIs do provide a tested operator review/approval/delegation/execution workflow; the prior domain-40 claim that no review queue/API existed was stale. A manual provider-backed eval route is also wired, but no successful real-provider report was found and tests mock the provider. Critical new REF-16: supervisor delegation uses a static `_AGENTS` roster and `CentralNucleus` without AgentRegistry, synthetic IDs and keyword-selected divisions; it calls ToolBus without per-AgentSpec identity/allowlist/budget. ToolBus general permissions and invariant gates remain in force, and human approval/2FA remain mandatory. Unify the supervisor roster with approved AgentSpecs before claiming a governed specialist workforce. Details: reconciliation §16 and `audit/REFERENCE_WIRING_EVIDENCE_2026-11-17.md`.


**REF-16 implementation proposal prepared:** `docs/ai/REF16_AGENT_REGISTRY_UNIFICATION_PROPOSAL.md` defines the target AgentSpec/ToolBus binding, migration sequence, threat model, required negative/integration/runtime tests and rollback. It is PROPOSED only. Because it changes a security-sensitive agent authorization boundary, no code implementation is authorized until the owner explicitly approves it. This does not authorize live trading or financial tool access.

## 2026-11-19 — consolidation: one item recorded OPEN, not fixed (landed 2026-11-26)

- **MCC-CONFIDENCE-SIZING-REFUSED-UNDER-280K — not recorded; superseded on the tip.** Measured on
  2026-11-19: the master control loop's `max(1, confidence*10)` size was refused by F279's gate for gold
  on accounts under roughly 280k. Landed 2026-11-26 onto a tip where the owner had already decided it:
  fdec33c1e ("size down to the cap; the cap does not move") and 25043073e (a stop loss on every
  master-loop order). The gate was not loosened. Evidence run 2026-11-26 on the landing branch:
  `tests/unit/test_mcc_orders_carry_a_stop_loss.py::TestTheStopLetsTheDefaultAccountTrade::test_a_100k_account_sizes_at_least_one_unit_with_the_stop`
  passes, and `TestThePaperBrokerStoresTheStop` drives a real BrokerManager + PaperTradingBroker on a
  100k account to outcome "submitted" with >= 1 unit carrying the stop; both of its cases then fail a
  later assertion (`order.brackets_requested is True` reads False), on the untouched tip as well. So
  the loop does trade under 280k now; whether the paper broker reports the bracket is a separate,
  pre-existing defect, recorded in the landing disposition. No register entry is added for the sizing.
- **ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS (P1, OPEN).** Three sites in `enhanced_ml_predictor.py`
  have the ndarray defect fixed elsewhere in 68027b676 and cb40ede15. The fix is parked as
  `docs/audit/evidence/enhanced_ml_predictor_ndarray_fix_2026-11-19.md`, because the coverage hook
  holds the module at 44% and it needs real tests past 80% first. Post-merge task.
  `python scripts/correction_register.py --id ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS`

## 2026-11-26 — landing the consolidation onto the tip: items recorded OPEN

Measured on `claude/brave-hamilton-f9ih9s` at a3708c9fe and on the landing branch; each has a probe in
`scripts/correction_register.py`, so the register, not this list, carries the current state.

- **RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE (P1).** `TradeExecutor.reconcile_unknown_fill` is a service call
  only; a superadmin + 2FA route is still missing. The register entry carries the manual procedure.
- **FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK (P2).** `api/portfolio.py::portfolio_summary` reports 0
  open positions when the broker read raises (the brain half is already fixed on the tip).
- **TRAINING-JOB-ORPHANS-NEVER-RECONCILED (P2).** `ops.training_job_runner.reconcile_orphans()` has no
  caller, so a dead-process `running` row blocks identical retrains.
- **CACHED-SERIES-DESCRIBE-HIDES-REPAIR (P2).** `describe()` of the default frozen XAUUSD series does not
  disclose the 441 reconstructed bars (owner confirmed 2026-11-20 that it must).
- **MULTIPLE-TESTING-TEST-KEYERROR-MODELS (P2)** and **PAPER-CLOSE-TEST-ORDER-MISMATCH (P2).** Two unit
  failures on the tip, each probed by running the test.
- **LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE (P2).** 388 `ruff check` errors and 246 files to reformat on
  the tip; cleared by module after the merge, riskiest first (owner decision 2026-11-20).
- **TRUNK-TEST-FILES-INHERITED-OUTSIDE-THE-QUALITY-RATCHET (P2).** The 2026-11-28 merge of
  `origin/claude/brave-hamilton-f9ih9s` grew the audited base in `scripts/audit_test_quality.py` from
  1,813 test modules to 2,015 and re-measured every file: 222 weak assertions appeared, 175
  disappeared, net +47 across five kinds (VACUOUS +13, NO-PRODUCTION +17, MOCK-ONLY +13, TAUTOLOGY +1,
  RANGE-OK-4XX +3). The ceilings in `tests/integration/test_test_quality_ratchet.py` were moved to the
  merged measurement — a widening, not a repair — and this line is the obligation that makes it
  defensible. Repair the queue largest first and lower each ceiling with the commit that clears it:
  `test_stage_completion.py` +20; `test_finance_foundation.py` +18; `test_superadmin.py` +18; `test_risk_notification_extended.py` +12; `test_execution_modules.py` +10; `test_risk_enforcement_routes.py` +10; `test_distributed_approval_credentials.py` +9; `test_broker_factory_selection.py` +7; `test_mt5_connect_failure_paths.py` +6; `test_core_main_loop.py` +5. A file in that list is not being accused of anything except carrying findings nobody had
  counted here before; a ceiling that rises for any other reason is the bug this entry exists to catch.

## 2026-12-07 — S-01: the /api/security heal and AV read routes now require admin

Page audit 2026-12 (S-01), measured: a starter-plan trader's token got 200 from
11 GET routes — `/api/security/heal/{status,drift,patches,code-analysis/issues,
log-analysis/issues,claude-queue,diagnostics/report,diagnostics/remediation-log,
full-status}` and `/api/security/av/{status,threats}` (file paths, YARA matches).
Their read routes checked only that the token decoded; the pages (`/security`,
`/auto-heal`) are `adminOnly` in `navConfig.ts`. Fixed by a router-level
`Depends(require_role("admin"))` on the heal and AV routers (eager and instance).
Route inventory at the fix (every route in each router):

| Router | Gate before | Gate after |
|---|---|---|
| `security/self_healer.py` eager `/api/security/heal/*` (15 route-methods) | reads: token decodes; writes: role admin/superadmin from the token | `require_role("admin")` on every route, plus the old per-route checks |
| `security/antivirus.py` eager `/api/security/av/*` (5 route-methods) | same | same |
| `api/security_dashboard.py` `/api/security/*` (18 route-methods, incl. duplicate `/heal/*`, `/av/*` paths) | `require_role("admin")` per route | unchanged |
| `security/global_fortress.py` `security_router` (3) | router-level `require_role("admin")` | unchanged |
| `api/security/fixes.py` `/api/security/fixes/*` (7) | router-level `require_role("admin")` | unchanged |
| `security/authorized_scan` at `/api/superadmin/scans` | `require_superadmin_2fa` | unchanged (two-person rules untouched) |

Evidence: `tests/unit/test_security_routes_refuse_non_admins.py` (22 of 108 fail
pre-fix; gate row `security_heal_av_routes_require_admin`). Still OPEN, found on
the way and not changed: the heal/AV modules' own token helpers skip the check
when `auth.jwt` cannot be imported (fail-open `ImportError` branch); with the
router-level gate this no longer opens a route, but the branch remains. In the
test harness an admin token got 401 from every `GET /api/security/fixes*` route
(its own auth helper); not investigated.

## 2026-12-07 — unmeasured figures in `api/trading.py` and `api/admin.py`: fixed, and what is still zero

**Fixed (each with a test that failed on the pre-fix tree):** `/trading/regime` (futures fetch and
starting defaults → own spot bars or `null` + reason), `/admin/overview` (every failed or unmeasured
KPI → `null`, `unmeasured`, `unmeasured_reasons`), `/admin/redteam/observability` (unreadable
findings were "0 open" → `null`, reason, `degraded`), `/trading/performance/{strategy_id}`
(hard-coded flat record → `null`, `measured: false`), `/trading/brain-state` (confidence 0.75 or
`1 - latency/1000` → the brain's own reported confidence or `null`). Frontend consumers of the
regime (`Trading.tsx` regime panel, `AIChartDashboard.tsx` regime strip) now print "Unavailable".

**Still zero-by-default, not changed (larger than this change, or decided earlier):**

1. `GET /api/admin/dashboard-data` (`api/admin.py::get_dashboard_data` and its `_dashboard_*`
   helpers) starts nine trading figures at `0`/`0.0` (`total_trades`, `open_positions`,
   `daily_pnl`, `total_pnl`, `win_rate`, `active_orders`, `total_signals`, …) and keeps them when
   a source is absent or raises (failures logged at DEBUG). `risk_status` defaults
   `daily_pnl`/`drawdown_pct`/`current_balance` to `0.0`, and `market_data.data_feed` is the
   literal `"Yahoo Finance"` whatever feed is configured. Its template renders all of them, so
   changing the contract needs the template changed with it.
2. `GET /api/trading/risk` keeps zero fields beside `available: false` on its unavailable path —
   a 2026-10-02 decision "so nothing that renders them breaks". Consumers that ignore
   `available` still show a flat account.
3. `/api/admin/redteam/observability` `adapter_health` counts adapters whose spec is intact as
   "healthy" — a structural check, not a health probe.
4. ~~Frontend follow-up for PR #427 (`AdminPanel.tsx`): the "Total Users" and "Trades Today"
   sub-labels printed "null active (24h)" / "null open positions".~~ Fixed on
   `claude/admin-null-labels`: every KPI reads through `measuredFigure` / `unmeasuredReason`; a null
   sub-label is "Unavailable — <reason from `unmeasured_reasons`>", a "—" main value carries the
   reason as its `title`. Evidence: `frontend/src/test/admin_overview_null_is_unavailable_with_reason.test.tsx`
   (3/3 red on main `fce36dd36`, 3/3 green after).

(This entry was written on PR #428 and did not survive that PR's merge into main; restored here.)
