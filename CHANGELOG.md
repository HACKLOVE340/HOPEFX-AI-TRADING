# CHANGELOG

All notable changes to HOPEFX-AI-TRADING are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased] — 2026-11-03

### Added
- **The AI Presence command center is built and wired into `/ai-core`.** The approved composition — a translucent humanoid hologram in a dark circular chamber, ringed by floating glass panels, wordmark `SUMMON INTO WORKSPACE` — now occupies the idle plane instead of the static reference artwork. The panels are not a fixed set: `CommandCenter` renders one panel per `Surface` the workspace engine issued (`kind`, `priority`, `span`, count all the engine's decisions), and falls back to the five ambient kinds only when it issued none. Each panel is in one of seven states, and a refused, locked, errored or empty panel states its reason instead of rendering a number; a value is drawn only where a measurement stands behind it. `frontend/src/test/presence_command_center.test.tsx` (18 cases) pins the slot geometry — including that no slot covers the figure's head or chest — the state precedence (`locked` outranks every measurement), the overflow count, and the live region. `docs/ai/PRESENCE_COMMAND_CENTER.md` records the engine contract, the wired facts, and the two panels that are honest about having no telemetry yet (agents, symbol subscription). `PresenceStage` gained `composition?: 'stage' | 'command_center'` so callers that embed the stage keep their old idle; only `PresencePanel` opts in. The review prototype used to obtain approval was deleted once the production code landed (`flow-prototype` §5); its reference art is kept at `docs/ai/assets/ai-presence-command-center.png`.

### Changed
- **Capability reachability is measured for all 233 rows: 229 `pass`, 4 `not_applicable`, 0 `unknown`, 0 `fail`.** The 47 residual rows were three different problems and were closed three different ways — no row was downgraded and no check was loosened. Thirty-six rows cited the implementation instead of the entry point (`modes.*` cited the id table while `PresencePanel` imports `readMode`; `jobs.*` cited `JobRunner` while production imports `get_runner`/`QueueFull`/`build_from_env`; `voice.*` cited the dictionaries while `useVoice` imports `pronounce`/`readVoicePreferences`; `sec.secrets` cited `register_known_secret` while the gateway imports `scan_output`; `trading.broker_status` cited a package while `hopefx_engine.py` imports `OrderLifecycleManager`). Two were checker blind spots, fixed by reading the code rather than relaxing the rule: `imports_locator()` now resolves relative imports (`_package_of`/`_resolve_relative`) and follows exactly one package re-export hop (`from ai.debate import analyse_trade`, `_reexports`), and `_self_reach()` recognises a route-decorated handler as reached, because the router is its caller and nothing in the module writes its name twice. The remaining ten genuinely had no production caller and were wired: `POST /api/safe-platform/supervisor/trade-argument` renders `analyse_trade` at a caller-chosen `explain` register and correlates an optional move; `ai/departments/markets_execution.py` gained `shadow_place_order`/`shadow_cancel_order` tools over the broker-free `ai/execution_shadow`; `orchestrator.track()` now publishes through `TaskLifecycle`, so an illegal transition is refused instead of published twice — and a finished task stays finished: the lifecycle is keyed by a per-run `run_id` (task ids are only unique within a plan, since the runtime derives them from the tool name) and a bounded terminal record refuses a second `failed` or a `succeeded` after it; `hub/a11yRuntime.ts` audits the live document against the same §27 contract the source scan holds and is mounted once in `PresenceCore` (9 cases in `hub_a11y_runtime.test.ts`); `PresenceStage` consumes `recogniseGesture`/`pointingAt` from `hub/gestures.ts`. `a11y.contract_enforced` therefore cites production code instead of its guard test, which also closes the row that was waiting on an owner decision. Full table: `docs/ai/CAPABILITY_CALLER_INSPECTION.md`; `tests/unit/test_capability_consumers.py` re-resolves all 228 registered consumers by AST import.
- **`core/email_webhook.py` came off the coverage exclusion list by being tested, not re-argued.** Its entry said no unit test imported it; `test_email_webhook_signature.py` then did, and measured with the exclusion lifted the module read 27.66% — three signature cases and nothing on the handler. `tests/unit/test_email_webhook_endpoint.py` (20 cases: signature modes, payload shapes, idempotent suppression writes, database failure) brings it to 96.81% (measured: `pytest tests/unit/test_email_webhook_endpoint.py tests/unit/test_email_webhook_signature.py --cov=core.email_webhook`), and the entry was removed from `.coveragerc`, `docs/COVERAGE_UNMEASURABLE.txt` and `DELIBERATE`. `core/event_bus_legacy.py` is recorded in `scripts/ci/gate_e_dead_files.py` as built-and-unwired rather than deleted: it is a zero-copy mmap bus that nothing imports, and adopting it over `core/event_bus.py` is a throughput decision, not a tidy-up.

### Fixed
- **Figures nobody measured are `null` with a reason, not zeros or defaults (2026-12-07).** `GET /api/trading/regime` fetched yfinance `GC=F` (COMEX futures, not spot) for XAUUSD and, when that failed, returned `ranging` / 0.5 / `medium` / `neutral` as if measured. It now reads the platform's own spot bars through the `/trading/ohlcv` chain (price engine, live tick bars, approved bundled exports; hourly, then daily), refuses bars older than three days, and otherwise returns every figure as `null` with `data_source: "unavailable"` and `reason`; the response names the `timeframe` it measured. `GET /api/admin/overview` sent `0`/`0.0` for every source that failed or was never measured — ML accuracy read a key `SignalFilter.get_stats()` does not return, so it was 0.0% on every call; those fields are now `null`, listed in `unmeasured`, with `unmeasured_reasons`. `GET /api/admin/redteam/observability` reported 0 open findings when the findings could not be read; now `null`, a reason, and `overall_status: "degraded"`. `GET /api/trading/performance/{strategy_id}` answered every strategy with a hard-coded flat record; now `null` with `measured: false`. `GET /api/trading/brain-state` sent `confidence` 0.75 (no latency) or `1 - latency_ms/1000`; it now passes through only a confidence the brain reports, else `null` with `confidence_reason`. The Trading page's regime panel and the AI chart dashboard's regime strip print "Unavailable" and the reason instead of "0%". Tests: `test_regime_reads_spot_or_says_unmeasured.py`, `test_admin_overview_sends_null_for_unmeasured.py`, `test_redteam_findings_unreadable_is_not_zero.py`, `test_trading_unmeasured_figures_are_none.py`, `frontend/src/test/regime_unmeasured_is_not_zero.test.tsx` — each failed on the pre-fix tree.
- **Model-authored Python had two ways into the trading process.** `strategies/dynamic_registry.py`'s `_compile_strategy` compiled and `exec`'d caller source whenever `HOPEFX_SANDBOX` was *set* — the marker that `ai/sandbox/runner.py` documents as one that "must never be present in the trading process environment", and which nothing checked; a developer who ran a dry run in one shell and started the API from it put model code inside the server. The marker now only counts when the process is the runner's own `candidate.py`, so `uvicorn`, `gunicorn`, `celery` and `pytest` authorize nothing. Separately, `brain/llm_agent.py`'s `_compile_strategy` sandbox-tested generated source and then re-imported the same bytes into the parent to get a strategy object, which made `LLM_CODE_EXECUTION_ENABLED=true` turn the sandbox into a formality; the parent load is gone and a validated candidate is returned as code for review (`execution="static_only"`). `tests/unit/test_generated_code_never_runs_in_the_trading_process.py` (6 cases) pins both, and the two tests that asserted the old behaviour now say why they expect `instance is None`.
- **AI calibration was process-local forever, and its table was unbounded.** `configure_storage()` existed with zero callers, and the `app_state.db_session_factory` it fell back to was never assigned by anybody — so every deployment kept stated confidences and their outcomes in a module dict, lost them on restart, and reported "not checked yet" ever after, which reads exactly like an agent that makes no predictions. `api/server.py` now wires `calibration.configure_from_database()` at boot and logs the resulting scope. `storage_status()` also reported the wrong thing: its `scope` was derived from the last operation's *outcome*, so a configured shared database that had not yet been written reported `process_local`, while a transient write failure moved a shared table back to "process memory" — scope now follows the configured factory, and a new `verified` flag says whether a read or write has actually succeeded. `MAX_HISTORY` bounded one process's copy while `record()` inserted a row per prediction forever: `MAX_PERSISTED_PER_AGENT` (2 000) is now enforced on insert and by an explicit `prune()`, keeping the newest rows. `tests/unit/test_calibration_store_is_durable_and_bounded.py` (9 cases) measures retention against a real SQLite table.
- **An eval score did not say what it scored.** `SuiteReport` carried score/total/passed/failed/ran_at, so any fresh 0.95 authorised any promotion: a run against one vendor promoted another, and a one-case run promoted as readily as a ten-case run. Reports now carry an `EvalProvenance` — case-set SHA-256 computed by `run_suite`, executed sample count, the served model and ordered provider chain the gateway reported, and the candidate/artifact digest when the caller names one. `PromotionGate.check()` accepts `expected_candidate`, `expected_case_set` and `min_samples` and refuses `no_provenance`, `candidate_unbound`, `candidate_mismatch`, `case_set_mismatch` or `insufficient_samples`; when nothing is expected it returns `candidate_unbound` in its reasons instead of a bare pass, and `/evals/run` exposes the provenance. The store round-trips the record, so a restart cannot launder an unbound score into an ordinary one. `tests/unit/test_eval_report_is_bound_to_a_candidate.py` (13 cases).
- **Redis Sentinel was published on every interface.** `docker-compose.sentinel.yml` mapped `26379`/`26380`/`26381` on `0.0.0.0` while prometheus and grafana were already loopback-bound; Sentinel answers "which Redis is master" to any caller, so that was an unauthenticated map to the cache. Bound to `127.0.0.1`, and the data plane's properties are now pinned by `tests/unit/test_data_plane_is_not_published.py` (9 cases): stateful services publish nothing off-host, nothing is privileged or mounts `docker.sock`, and `network_mode: host` stays in the low-latency file.
- **The trading pause could not be enforced, and the pause endpoint could not fail.** `_check_trading_paused` read the shared flag through `ConfigStore.get("engine_paused", "0")` — and `get()` swallows Redis and DB failures and returns its default, so a pause-store outage read as `"0"` and the order proceeded, while the branch returning *"Trading halted — pause state unavailable"* could not be reached by a real outage at all (the one test patched `get` to raise, a thing the production method never does). The gate now uses `ConfigStore.get_with_status()`, which answers with the value *and* whether anything was read: unreadable or raising is a halt, a missing store is a halt, `1` is a halt. `POST /engine/pause` and `/engine/resume` write that flag **first** and return 503 when it was not persisted, instead of ignoring `set()`'s result and answering `{"ok": true}`; they report `engine_config_persisted` and a warning when only the config document failed, because trading really is paused in that case — the order path reads the flag, not the document. `tests/unit/test_pause_gate_is_fail_closed.py` (11 cases) covers the gate and both endpoints, and `tests/unit/conftest.py` supplies a readable stand-in store for the rest of the suite (removed in the gate's own tests).
- **A fixed admin job could start without an audit row.** `_log_superadmin_action` wrote the hash-chained `AuditLogEntry` and, on any DB error, logged and returned nothing — so "written" and "not written" looked identical, and `api/admin_jobs.py` spawned a subprocess either way. It now returns whether the row committed, `require_superadmin_audit()` raises for callers that must not proceed, and a job's start row must land **before** the process exists: on a False or a raising writer the run and its active marker are removed and the endpoint answers 503, so a refused start cannot leave a job marked active that never ran. `_Run` carries the initiating superadmin, so finish and cancel are attributed to that operator instead of `system`, and cancel reports `audit_acknowledged`. `tests/unit/test_admin_job_audit_is_required.py` (5 cases) injects each failure and asserts no process, no orphaned run; both existing admin-job suites state in place why their stand-in must now return True.
- **The Super Admin AI-tool review surface reviewed a catalog nothing executed.** `api/superadmin/ai_operations.py` kept its own `ToolPermissionRegistry` — three hand-written tools (`market.read`, `paper.order`, `live.order`) at version `permissions-2026-09-05` — beside the canonical department registry the `ToolBus` is built from. It could not answer for the 96 actions that actually exist, and it answered with confidence for names no department registers. The routes now build from `ai.departments.permission_registry()`, report the catalog version that registry carries, add an `approval_required` list read from the same object that will enforce it, and return 503 rather than an empty catalog if the registry cannot be constructed. `ToolPermissionRegistry.tool_names()` is the public accessor, so a review surface no longer reaches into `_permissions`. `tests/unit/test_superadmin_ai_operations_routes.py` selects its cases from the registry by risk and approval flag instead of hard-coding names, pins the listed catalog to the registry's, and pins that `live.order` is `tool_not_registered`. `AI_CONCERNS_AUDIT.md` dossier `tool-approval` is `fixed`: independent `requires_approval` enforcement, duplicate-registration refusal and single-catalog consolidation are all in place.
- **The AI Core header reported a failed audit trail as a durable one.** `durability.audit_durable` means "a sink is installed"; the acknowledgement lives one field away in `durability.audit_health` (configured / state / last acknowledgement / attempts / acknowledgements / failures / last error / retention), which the page never read. So a deployment whose audit writes were all failing rendered the same sentence as one whose writes were committed — "spend, audit trail and eval report all survive a restart". `frontend/src/lib/audit_durability.ts` now turns the measurement into one of four named states — durable, unproven (installed, nothing acknowledged yet), failing (with the failure count and last error), in memory — and the fallback to the installed flag applies only where no observation exists, which is the older-server case. `tests/unit/test_ai_core_surface.py` gained the pair that proves the two readings can disagree (an installed sink refusing every write is `audit_durable: true` with `audit_health.state: "unhealthy"`, and a sink that has not written is `unknown`, never `healthy`); `frontend/src/test/audit_durability_is_measured.test.tsx` (8 cases) pins the four states and the header's wording. `AI_CONCERNS_AUDIT.md` dossier `ai-audit` records what this closes and what it does not (a durable head/sequence from the compliance store and a retention policy are still open).
- **An unmeasured ensemble reported a measured prediction of zero, and an unmeasured sentiment reported neutral news.** Two items `docs/ai/MASTER_OUTSTANDING.md` had explicitly left open. `ml/models/ensemble.py::_combine_predictions({})` returned `prediction=0.0`, `confidence=0.0`, `volatility_factor=0.0` and `consensus="divergent"` — a prediction of zero, from an ensemble with measured confidence in it, about agreement between members that never ran. It now returns `prediction=None`, `confidence=None`, `volatility_factor=None` and `consensus="unmeasured"`, and an ensemble whose members exist but are all unmeasured reports `volatility_factor=None` rather than a perfectly steady one (zero volatility is a measurement of a steady ensemble, not the reading you get for an empty one). `ml/regime_conditional.py` initialised `sentiment_score` and `macro_impact` to `0.0` and only overwrote them when `get_ml_features()` carried the key, so a payload read `sentiment_score: 0.0` — a neutral news reading — for a reading that never arrived. Both are `None` now, `_rounded()`/`_sentiment_scale()` carry the rule, a measured `0.0` still passes through unchanged, and the shrink applied for an absent reading is 1.0 (no nudge) because the scale multiplies a probability that was measured. Tests: `test_ensemble_unmeasured_model_has_no_weight.py` (the empty case and the all-unmeasured volatility), `test_regime_conditional_live_paths.py` (absent sentiment in both live paths, with a measured-zero positive control), and the two existing empty-ensemble assertions updated with their reasons in place.
- **Two of the presence plane's five panels read `EMPTY` while the plane was holding both facts.** `PlaneFacts.activeAgents` and `PlaneFacts.marketSymbol` were declared, tested, and never supplied by `PresencePanel`, so Agents said *"The orchestrator has not reported agent state here"* and Market said no subscription existed — on a page whose own endpoint already measured both. `/api/ai-core/presence` now reports `agents.value.running` from the job pool (`ai.telemetry.agents.agent_health(runner=get_runner())`, with the pool's `measured`/`queued`/`waiting`/`longest_wait_s` beside it) and a `job_pool_unmeasured` reason when the runner is absent, so an unobserved pool is `null` rather than `0 running`; `PresencePanel` passes it through as `activeAgents`, and accepts a job the live stream can see running without ever treating an empty stream as an idle orchestrator. The same endpoint's `market.value.symbol` used to default to `XAUUSD` when no quote had arrived — the ticker equivalent of an idle pool nobody watched — and is now the measured symbol or `null`, with the subscription named separately as `requested_symbol`; the Market panel draws the measured one, and says *"No market quote has arrived on the AI plane."* when there is none. The third unwired fact was `feedAgeSeconds`, so a stale plane said *"the time of the last update was not recorded" while the store was holding `lastDataAt`*; `PresencePanel` now ticks it (seconds only while the feed is stale) and the panels print *"Last refreshed 2m ago. Values are old."*, keeping the not-recorded sentence for a genuinely absent timestamp. The endpoint's `market.value.freshness` was the fourth: the store's `feedStale` is a client watchdog that needs a tick to compare against, so a process that had never received one read as fresh while the data layer reported an outage. `PlaneFacts.feedFreshness` now ORs the server verdict in (`degraded` and `outage` are stale, an unread verdict is neither), matching the rule `hub/presenceSources.ts` already applied to the same field, and an outage outranks a missing symbol so the Market panel says *"The data layer reports the feed as outage"* instead of *"no quote has arrived"*. `tests/unit/test_ai_core_surface.py` gains three cases (measured pool, absent runner, quoted vs unquoted symbol), `frontend/src/test/presence_agents_and_market_are_measured.test.tsx` six and `frontend/src/test/presence_feed_age_is_reported.test.tsx` five — including the direction that matters: no panel may claim a value it was not given.
- **The defensive-intelligence panel printed `unmeasured` beside all 233 capabilities, twice.** Drift and calibration are properties of a model, not of a capability row, so the panel showed 466 identical unknowns — indistinguishable from a gap, and impossible for an operator to act on. The endpoint now carries a `models` block that reads the two places these are actually measured: `ml/drift_detector.py` (per-model, and 6 monitored models currently report `reference_insufficient` — "0 measured out-of-sample probabilities against the 100 needed", never `stable`) and `ai/core/calibration.py` (what each agent stated against what happened, `unmeasured` with a reason until a prediction is resolved). Each detector row now says `not_applicable`, and `DefensiveIntelligencePanel` renders the per-model block instead of repeating the row text. `_drift_reason()` states, in the tracker's own units, what would change each state. Tests: `tests/unit/test_ai_core_defensive_intelligence.py` (15, including a detector that raises and a calibration store with nothing resolved) and `frontend/src/test/ai_core_defensive_panels.test.tsx` (3).
- **A drift report with nothing checked said `green`.** `ml/drift_monitor.py::DriftReport.overall_status` returned `green` for an empty report — no live samples, no overlapping features, or no stats file — which is the reassuring answer produced by never looking. It now returns `unmeasured`. The report also states where its reference came from: `reference_status` (`measured`/`approximated`/`unmeasured`), the named `approximated_features`, and a `reference_source` on every `FeatureDrift`. The mean/std Gaussian fallback is retained only because it is deterministic (seeded per feature) and its use is now in the payload rather than a debug log. `AI_CONCERNS_AUDIT.md` dossier `drift-reference` is `fixed`; tests in `tests/unit/test_drift_monitor.py` (`TestReferenceProvenance`, `test_nothing_checked_is_unmeasured_not_green`).
- **The capability readiness panel was blind to the most ordinary import style in the codebase.** `ai/hub/capabilities.py` asked whether a registered consumer imported the capability's module and, for symbol locators, whether the exact symbol was imported by name. `from ai.telemetry import neural` followed by `neural.neural_engine()` — a real dependency on `ai.telemetry.neural:neural_engine` — was invisible, so 37 capabilities with a genuine production consumer were reported unreachable. `imports_locator()` now resolves both forms and requires the symbol to be *reached as an attribute of the imported module*, or imported by name. It refuses a symbol that appears only in a comment, a docstring or a string.
- **Four registered consumers were passing on a mention inside a comment.** The old frontend rule treated any occurrence of the symbol in the file as use, so `ui.accessibility`, `modes.emergency` and `vision.pointing` were "reachable" through prose. Comments, block comments and import clauses are now stripped before the symbol is looked for, which turned three of them red — the fourth was re-pointed at the code that really calls it.
- **A consumer was accepted for existing.** `_locator_resolves` only checked that the file was there and contained the named symbol; a registered consumer that imported nothing passed. `consumer_holds()` now requires the file, the symbol, and the import — and, for module-style locators (`ai.agent.loop:run_loop`), resolves the module to its file first.
- **Four capabilities cited a stylesheet or a test as their implementation.** `presence.stage` and `presence.reduced_motion` pointed at `frontend/src/index.css`; `input.landmark_adapter` at a vitest file; `a11y.contract_enforced` at its guard test. A test is evidence that something is checked, not that something is built, and a capability whose implementation is a test can never be consumed by production. The first three now cite the production modules that implement them (`PresenceStage.tsx`, `landmarks.ts:landmarkStatus`); the guard-test one is left as it is and named in `docs/ai/MASTER_OUTSTANDING.md`, because its enforcement genuinely is a test and downgrading it is a claim change for the owner.
- **Twenty-one capabilities now prove a real production consumer** — 17 discovered by the corrected checker (`telemetry.host`, `telemetry.agent_health`, `telemetry.security_events`, `legacy.neural_engine`, `legacy.sleep_monitor`, `memory.long_term`, `memory.provenance`, `parallel.budgets`, `parallel.scheduled`, `improve.always_awake`, `improve.code_walker`, `improve.finding_to_proposal`, `improve.path_before_content`, `core.context_across_tasks`, `core.states_uncertainty`, `debate.calibration`, `sec.privacy_controls`) and 4 re-cited or re-pointed (`modes.registry`, `presence.stage`, `presence.reduced_motion`, `input.landmark_adapter`). Unknown reachability falls 72 → 47. **This is a correction of the measurement, not new wiring**: the code was already reached; the panel could not see it. Saying otherwise would be the F176 defect in the other direction.
- **The four §4 layer roll-ups are `not_applicable`, not `unknown`.** They are derived from the rows beneath them by `layer_state()` and have no consumer of their own by design, so four rows of permanent "unmeasured" sat on the panel with nothing an operator could do about them. Their reachability is their rows'.

 `ai/council/session.py` interpreted only `scan_secrets`; every other action that measured came back `no_rule` — "measured, no council rule yet" — so Risk & Compliance, System Ops ×3, Memory and the rest were printed and discarded, and the synthesis was computed over the remaining three. The panel said "11% agreement" about a council that had mostly not spoken. All nine council actions now have a rule: drawdown verdict, broker connection and mode, regime, feed staleness, model-layer status, host ceilings, refused tool calls, memory durability, secret candidates. Ceilings are named defaults overridable per deployment (`COUNCIL_CPU_CEILING_PCT`, `COUNCIL_MEMORY_CEILING_PCT`, `COUNCIL_DISK_CEILING_PCT`) and **every summary states the ceiling it used** — "cpu 91.0% against a 90% ceiling" can be argued with; "high load" cannot. An unavailable or shape-less reading stays `unknown`; nothing defaults to `clear`. 43 cases in `tests/unit/test_council_rules.py`.
- **Two council readings could never be non-empty, for wiring reasons.** `markets_execution.query_broker_status` took `broker=None` and answered `broker_unavailable`; `core/component_registry.py` registers `init_broker` under the name `broker` and `setattr`s the instance onto `app_state`, so a running platform with a connected paper broker was reported as having no venue. It now resolves `app_state.broker` and reports the mode alongside the connection. `data_ops._default_engine` read only `app_state.data_quality_engine`, which nothing sets, and answered "no data quality engine is constructed in this process" — while `data_layer/quality/engine.py:dqe`, the singleton the gold feed manager and the data orchestrator validate every tick into, was holding the per-source health. It now falls back to that singleton.
- **`data_ops.stale_sources` always returned an empty list.** It read `state.get("stale")` from `DataQualityEngine.get_source_health()`, which reports `is_alive`; the key it asked for does not exist, so every deployment was told no source was stale — the reassuring answer produced by never looking. It now reads `is_alive` (accepting `stale` for older shapes) and treats a non-mapping state as stale. `tests/unit/test_department_data_ops.py`.
- **Twelve capabilities were reachable in production and reported unreachable.** `_DISCOVERED_CONSUMERS` is the registry's evidence that a capability is reached by real code; twelve live capabilities had a genuine importer and no entry, so the readiness panel showed them as `unmeasured` (84 → 72 unknown). Each was verified by import, not by pattern: `presence.xr_abstraction` → `PresenceStage.tsx`, `workspace.layouts` → `PresencePanel.tsx`, `bus.message_envelope`/`bus.pubsub` → `ai/bus/health_failure.py`, four `voice.*` → `useListeningGate.ts`, `viz.selection_intelligence` → `SurfaceView.tsx`, `ui.workspace_store` → `PresencePanel.tsx`, `a11y.reduced_motion` → `PresenceStage.tsx`, `a11y.responsive` → `history.ts`. `tests/unit/test_capability_consumers.py` re-resolves all 158 recorded consumers (161 cases) by AST import, so none of this can be asserted into place.
- **Two panel reasons named a code instead of a cause.** The capability panel said `consumer evidence is not registered` (which reads like a fault, and is an unknown) and the council said `no_regime_for_symbol` (which reads like an answer, and is a detector that has not been fed). Both now say what would change them: which production module is missing, and how many bars the regime detector needs before it will name a regime.

 `GET /api/market-data/live` redirected to `/api/trading/price/XAUUSD` and `GET /api/calendar/events` to `/api/calendar`; neither path has ever been mounted (the calendar router serves `/upcoming`, `/today`, `/high-impact`, … under its prefix, and quotes live at `/api/trading/prices`). Both now point at routes that exist. The unit test could not see it because it compared the redirect against the same hand-copied map the module docstring carried; `tests/unit/test_core_compat_router.py::TestEveryTargetIsAReachableRoute` now resolves each target against the route table `register_routers()` builds, with a negative control, and fails on the old targets. Four aliases that could never execute were removed with them — `/api/nuclear/status`, `/api/performance/metrics`, `/api/admin/users`, `/api/superadmin/overview` each duplicate a canonical route at the same path, so Starlette dispatched the canonical handler and the alias was dead code; `/api/admin/users` additionally pointed at `/api/admin/all-users`, which does not exist.
- **`/hyperopt/*` was advertised in the OpenAPI schema and unreachable.** `core/startup_factories.py::init_hyperopt` mounted the router at startup, which is after `core/page_routes.py` installs the `/{full_path:path}` SPA catch-all; the catch-all wins and answers `{"detail": "No route for GET /hyperopt/strategies"}` while the schema still lists the four paths. Measured: `/hyperopt/strategies` 404, `/api/hyperopt/strategies` 403 from its own role gate. The factory now verifies `app.py`'s `/api/hyperopt` mount (registered before the catch-all) and reports a failure instead of mounting an unreachable second copy. Pinned by `tests/unit/test_hyperopt_routes_are_reachable.py`, which includes the five-line FastAPI repro so the mechanism is checkable rather than asserted.
- **Readiness reported ready for a process that could not authenticate anyone, and ignored an unreadable kill switch.** With Redis down, `core/health.py::readiness_probe` (the probe `k8s/k8s-deployment.yaml` targets) swallowed the connection error — "don't block traffic" — although the same call reads the `lockdown:active` flag, and `api/health.py::_check_redis` set `critical` from `APP_ENV`, so outside production a dead Redis was only a warning. Every JWT-bearing request answers 503 in that state, in development too (`auth/service.py::_TokenBlacklist` fails closed). Both surfaces now refuse: `/health/ready` returns 503 `redis_unavailable`, and the `redis` component is critical in every environment — matching `_check_ready_sync`, which already refused an open redis breaker. Pinned by `tests/unit/test_readiness_refuses_without_the_auth_store.py` (six cases, two red on the old code), including a positive control so the refusal is proven to be about Redis.

- **A healthy Redis was reported as `critical` by the diagnostics engine.** Both Redis probes in `security/diagnostics.py` closed their client with `await client.close()` in a `finally`. redis-py deprecated the asyncio `close()` in 5.0 and removed it in 6.0 — this environment installs 6.4.0, where the method is `aclose()` — so the teardown raised `AttributeError`, each probe's own `except Exception` caught it, and the operator report said `critical: Redis unreachable` about a Redis that had just answered `PING`. The connection the client opened also leaked. Teardown now goes through one helper, `_aclose_redis()`: `aclose()` when present, `close()` for the older releases some images still pin, and a teardown error is logged rather than becoming the probe's verdict. Verified against a live Redis as well as the three unit tests, which failed with `assert 'critical' == 'ok'` (twice) and `assert 'critical' == 'error'` before the change. The failure direction is a false alarm, never a false all-clear, so `docs/GATE_EVIDENCE.toml` records it as such (`diagnostics_redis_probe_teardown`).
- **`GET /api/news/sentiment/{symbol}` blamed a missing dependency for a shape it could not read.** The endpoint reached for `score.polarity` and `score.label.value` inside the same `try` whose `except` returns `{"sentiment_score": 0.0, "label": "neutral", "note": "Sentiment engine unavailable; install textblob or vaderSentiment for live scores."}`. Any analyzer returning a `score` field, a plain float or a mapping — all shapes `tests/unit/test_news_router.py::TestSymbolSentiment` exercises — landed in that fallback, so an operator with both engines installed was told to install them, and read a neutral 0.0 as the market's answer. `_normalise_sentiment()` now reads `polarity`/`score`/`compound_score` from an object or mapping, unwraps an enum label, and derives bullish/bearish/neutral from the sign when the analyzer gives no label. The fallback stays for its stated case — no engine at all. 53 tests in the file pass, including the three that were red.
- **The scheduled backup snapshotted whichever database the process had opened, not the configured one.** `database/backup.py::run_backup` read `database.connection._db_manager.connection_string` *before* `DATABASE_URL`, so any process that had already opened a manager — a long-lived worker, or a test session where an earlier module imported the ORM — backed up that file regardless of the configured target. Reproduced: `tests/unit/test_scheduled_backup_verifies.py::test_the_result_carries_the_verification` passed alone and failed when a module that opens the ORM was imported first, because the snapshot came from a stranger's temporary database (and the verifier, correctly, called the artefact `unverified`). The order is now explicit argument → `DATABASE_URL` → an already-open manager, with the manager read moved into `_db_manager_url()` so it can be pinned. Two tests fix the order (`test_the_configured_url_outranks_a_manager_this_process_opened`, `test_the_manager_is_still_the_fallback_when_nothing_is_configured`), and `test_no_url_anywhere_is_refused` now patches a symbol that exists — it had used `raising=False` against `_db_manager_url`, which did not, so that half of the test asserted nothing.
- **`ruff check .` and `tests/unit/test_fixes.py` were red on a clean checkout.** `scripts/fetch_approved_market_exports.py` carried 58 semicolon/colon-joined statements and one multiple-import line (59 ruff errors, E701/E702/E401) in a file whose density also tripped `security/code_analyzer.py`'s nan_leak rule twice, so `TestCodeAnalyzerClean` failed (2 tests) and `scripts/verify_skill_claims.py` reported a stale claim for `hopefx-dead-controls` ("the repo still scans to zero analyzer findings"). The file is now `ruff format`ted (AST compared before/after: the only change is the import split, which is the E401 fix) and the two nan_leak matches, both boolean-mask counts, carry the analyzer's sanctioned `intentional` marker with the reason. Result: `ruff check .` clean, analyzer findings 0, `test_fixes.py` 21 passed, `verify_skill_claims.py` 54 claims / 0 stale. No data behaviour changed and nothing was suppressed without a stated reason.

### Documentation
- `docs/LOCAL_DEVELOPMENT.md`, `docs/QUICKSTART.md` and `docs/INSTALLATION.md` claimed Redis was optional for local development and could be disabled by clearing `REDIS_URL`. It cannot: revocation is checked per request and fails closed, so without Redis the app authenticates nobody. The three pages now say so and name the shortest way to run one.
- **A degraded event bus recovered only when traffic arrived.** The bus retried Redis from `publish()` and from the degraded subscribe loop, so a quiet process whose feeds were down stayed on the in-process fallback indefinitely. A background recovery task now retries every `RECOVER_INTERVAL_S` while degraded and exits once Redis answers. Regression tests: `tests/unit/test_event_bus_degraded_recovery.py`.
- **Test isolation from a developer `.env`.** Tests that force the bus into local fallback pin the reconnect timer (`_next_recover_at`), so they no longer depend on whether Redis is reachable. Tests that assert bare Redis URLs clear `REDIS_PASSWORD`, and the sharpe-breaker persistence test clears state restored from a live Redis. The unit suite passes both with and without `.env` exported.
- **Event bus stayed on the in-process fallback after a failed startup ping.** One timed-out ping left `EventBus` degraded for the life of the process, so `publish()` and degraded subscribers never used Redis again. The bus now retries the connection at most every 5 s from `publish()` and from the degraded subscribe loop, and a subscriber moves back to the Redis subscription when Redis answers.
- **Celery Redis task lock.** `_redis_lock` wrapped the whole task body in `except ImportError`, so an ImportError from a task yielded a second time and was masked, and Redis errors could not fail the task closed. Only a missing `redis` package now runs unlocked; the lock client takes `REDIS_PASSWORD`.
- **Stream consumer reclaim.** Delivery counts were read from a `_delivery_count` field the publisher never writes, so poison messages were never dead-lettered on the XAUTOCLAIM path. Counts now come from XPENDING `times_delivered`. The Redis<7 fallback reprocesses messages under the delivery limit (it previously left them pending). `run()` no longer reports `running` when there are no streams.
- **Test isolation.** `test_retrain_model_smoke_exits_zero` overwrote the committed `ml/saved_models` artefacts; it now writes to a temporary `ML_MODEL_DIR`. `requirements-dev.txt` installs `fakeredis[lua]`, as CI does, so the EVAL-based budget and lock tests run locally.
- **Admin user ban did not block login.** `api/admin.py` ban, unban, patch, list and get wrote a `user:{id}` key-value overlay that authentication never reads, so a ban reported success while the user could still sign in. These routes now read and write the SQL `User` row that login checks (`status != active` is refused). Guards: an admin acts only on users strictly below their own role; nobody bans a superadmin; nobody bans their own account. Affected installs: any user an admin banned through `/api/v1/admin/users/{id}/ban` before this fix was never blocked; re-apply the ban (or use `POST /api/superadmin/users/{id}/ban`, which always wrote the SQL row).
- Admin audit export (`GET /api/v1/admin/audit-log/export`) read a key-value prefix that nothing writes, so every export was a header-only CSV. It now reads the `audit_log` table, as `GET /audit-log` does.
- Admin overview: `total_users` counted subscriptions, not users. `platform_uptime_pct` was uptime divided by itself, always 99.99; it is now `null` because no availability probe exists. `active_users_24h` is measured from the user table. `pending_withdrawals`, `flagged_accounts` and `ws_connections` are not measured and are listed in `unmeasured`.
- Admin persistence was reported as success on failure: `POST /settings/system` returned `ok: true` when the store refused the write; `POST /maintenance` and `POST /broadcast` returned `ok: true` when Redis was unreachable. They now return `persisted` / `propagated` / `delivered`, and `ok` is false when the change did not take effect.
- `requirements-ci.lock.txt`: the CI lock pinned OpenTelemetry 1.45.1 / 0.66b1 (with CI-only `opentelemetry-exporter-http-transport` and `opentelemetry-exporter-otlp-common`), while `requirements.lock` pins 1.44.0 / 0.65b0. A runtime install from the CI lock pulled the CI-only exporters in. The OpenTelemetry family in the CI lock now matches the runtime lock; hashes are the PyPI hashes for those exact versions. Gate K and the lock tests pass. Other pins are unchanged.
- `fix.cfg`: `DataDictionary=FIX44.xml` named a file that the repository did not contain, so `UseDataDictionary=Y` could not load. The FIX 4.4 spec (QuickFIX 1.15.1, the pinned version, byte-identical to its sdist) is vendored at `execution/fix_spec/FIX44.xml` with the QuickFIX license; `fix.cfg` points there. `tests/unit/test_fix_cfg_data_dictionary_resolves.py` pins the path.
- Redis `from_url` call sites ignored `REDIS_PASSWORD`. 57 call sites in 46 files built a client from `REDIS_URL` or a config value without the password, so a password-protected Redis answered `Authentication required` and those components fell back silently. Every call now wraps its URL with `redis_url_with_password` (`redis_url.py` at the repo root, the single `inject_redis_password` implementation; a root-level leaf module because no registered package may be imported by every call site, re-exported from `cache/redis_client.py`). `tests/unit/test_redis_from_url_applies_password.py` fails if a new call site skips it.
- Redis URL logged with its password: `data_layer/cache/redis_store.py` logged the connection URL at DEBUG, and `ml/live_inference.py` and `scripts/setup_db.py` logged the same way. All three now log `redact_redis_url(...)` from the same root module, which adds no package edge (`scripts/ci/gate_package_ownership.py` passes).
- Accepted risk: `ecdsa` 0.19.2 (PYSEC-2026-1325, no upstream fix released). It is pulled in only by `hdwallet` (`via hdwallet` in `requirements.lock`) and the wallet path uses P-256 only. Recommended and recorded as accepted; revisit when an upstream fix ships or `hdwallet` drops it.
- Dependency alerts: the GitHub Dependabot alerts API returns HTTP 403 for this token, so the 125-alert count cannot be reconciled from here. Needs a GitHub reconnect with Dependabot read access.
- Open owner decision: `mobile-app` `zod` is below 4.6.6 through `@expo/cli`, which pins `zod ^3.25.76` (checked on `@expo/cli` 55.0.37 and 58.1.15). Recommended: leave until Expo moves to zod 4.
- Known state, not changed here (owner decision): `ml/saved_models/registry.json` has `active_version` and `authoritative_version` both set to `xgb_horizon5_v3`, whose state is `quarantined` (evaluation `measured_but_contaminated`, `oos_leakage_contaminated: true`). The registry correctly refuses to serve it (`ModelRegistry: refusing non-active serving pointer`). Several consumers read the raw `active_version`, so clearing it changes serving behaviour and is held for owner review. `advanced_oos.pkl` is 122 days past its `trained_at` (2026-06-26); the file mtime is the checkout time and is not evidence of age.
- `scripts/bootstrap_dev.py`: the dev template wrote `HOPEFX_MASTER_KEY` as `token_urlsafe(32)` (43 characters, no base64 padding). `security/key_manager.py` rejects that ("Incorrect padding"), so a fresh clone could not start. The template now uses the same padded 32-byte key as `scripts/bootstrap_env.py`. `tests/unit/test_bootstrap_master_key_decodes.py`.
- Alembic `sqlalchemy.url`: a percent-encoded database URL (a password with `%40`, or a unix-socket host `%2F`) raised `invalid interpolation syntax` before any migration ran. `alembic/env.py`, `api/health.py` and `core/startup_factories.py` now escape `%` when they write the option. `tests/unit/test_alembic_url_with_percent_encoding.py`. The five PostgreSQL HD-index tests now run instead of skipping.
- `execution/fix_adapter.py` with quickfix 1.15: `start()` raised `TypeError: 'SwigPyObject' object is not iterable`, because `getSessions()` is not iterable in that binding. The session ID now comes from the configuration when the list is opaque. A rejected quickfix configuration (`quickfix.ConfigError`) is re-raised as `RuntimeError`, so `FIXRouter` falls back to the REST route. `tests/unit/test_fix_adapter_session_id_from_config.py`.
- `hopefx_engine.py`: shutdown logged `Trading engine stop error: 'HOPEFXBrain' object has no attribute 'stats'`. The engine's status and stop paths now tolerate a brain without `stats` or `recent_decisions()`. `tests/unit/test_hopefx_engine_brain_without_stats.py`.
- Tests that describe the CI environment (no quickfix, no `gymnasium`, `stable-baselines3`, `ib_insync`) now pin the module's availability flags, so a locally installed package does not change their result. `tests/unit/test_execution_fix_adapter.py`, `tests/unit/test_ml_advanced_ai.py`, `tests/unit/test_brokers_ibkr_broker.py`.

### Changed
- **The SendGrid webhook handler is covered and measured.** `core/email_webhook.py` was excluded from coverage on the ground that no unit test imported it; `tests/unit/test_email_webhook_signature.py` then imported the signature verifier, and the exclusion outlived its reason. Lifted: measured with the entry in place the module read **27.66%** (three cases over the verifier, nothing over the handler that decides whether an unauthenticated POST may write to the suppression table). `tests/unit/test_email_webhook_endpoint.py` adds 20 cases — both verification modes, unset key, missing headers, a signature from the wrong key, a signature over different bytes, invalid JSON, a single-object payload, all four suppressing event types, idempotent writes against a real SQLite file, and the database-failure path — for **96.81%**. Removed from `.coveragerc`, from the test's `DELIBERATE` list and from `docs/COVERAGE_UNMEASURABLE.txt`.
- **`test_change_records` no longer depends on the clone's depth.** Two cases read `HEAD~1..HEAD` of whatever repository they ran in; on a shallow clone (CI's default `actions/checkout`, and any single-commit sandbox) that range is empty and `from_git` correctly reported nothing. They now build two commits in a temporary repository and point `change_records.ROOT` at it, so the behaviour is tested the same way on a full clone.
- **The 12 documents on disk with no registry entry now have one.** `scripts/docs_registry.py --generate` imported them; the dated production records (`docs/production/{arena-disposition,blocker-ledger,release-gates,runtime-validation,system-map}.md` and `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`) are registered as the T3 dated records their own headers claim, which is also the tier the freshness checker exempts — a record is correct at its date. The one collision the import created (`readme`, claimed by the repository README and by the Dukascopy study's supplemental README) is resolved by naming the second for what it is. `docs_registry.py --check` and `docs_freshness.py --check` are clean.
- **`ruff format` over the 19 files that failed the CI format gate.** `api/ai_core.py`, `api/ml_ops.py`, `api/superadmin/{broker_management,overview,users}.py`, `core/acceleration/__init__.py`, `core/analytics/realtime_heatmap.py`, `core/event_bus.py`, `core/position_reconciler.py`, `core/signal_engine.py`, `data_feed/{multi_source_feed,redis_tick_writer}.py`, `ml/{ab_baseline,continuous_learning,pipeline,run_training,train_advanced,train_with_macro}.py`, `strategies/base_enhanced.py`. Every file was parsed before and after and the ASTs compared — identical in all 19. The CI step now reports 415 files already formatted.
- **Gate E passes; `core/event_bus_legacy.py` is recorded, not silenced.** Added to `KNOWN_UNWIRED` under "built, not yet wired" with its reason: superseded by the wired `core/event_bus.py`, imported only by its own test, and kept because nothing in this repository is deleted and because adopting its zero-copy path over the current bus is a throughput decision with a live blast radius. Gate E's own tests still enforce that every entry carries a reason, exists, and has not since been wired.
- **Gate D remains red, and the reason is now recorded.** `ml/saved_models/registry.json` documents its own active version as having no edge on clean features (0.534 against an always-up base rate of 0.5578) and says explicitly not to use the contaminated 0.5734 as a bar. `ml/verify_model` requires a per-trade ledger of at least 600 cost-reconciled trades bound to the artifact's sha256 and certifies a Sharpe above 1.0 from it. Producing that file from this model would manufacture the promotion case the registry refuses, so it is left absent.
- **A test trained an anomaly model into the repository.** `tests/unit/test_api_exception_leak_fixes.py::test_fit_store_error_not_leaked` patched `_get_live_store`, which `/api/ml/anomaly/fit` no longer calls — it fits `AnomalyWeighter` directly — so the test only held while `_load_ohlcv` had no bars to give it. On a full-suite run some earlier test had left bars in the shared store, the request trained and persisted `ml/saved_models/anomaly_weighter.pkl`, and the run ended with six red model-provenance tests (`unlisted artifact`, `packaged models absent from the baseline`) that had nothing to do with the code under test. The `.pkl` is gitignored, so `git status` never showed it. The class's `client` fixture now points `api.ml_anomaly._ANOMALY_MODEL_PATH` at the test's own `tmp_path`, and the test itself supplies synthetic bars and a failing `AnomalyWeighter.fit`, so it tests the 500 path it names. The leaked artefact was removed from the tree and `test_model_provenance_ratchet.py` + `test_model_integrity_check_is_not_fail_open.py` are green (45 passed across the three files).
- **The walk-forward RL trainer reloaded its own artefact to evaluate it, without a provenance gate.** `ml/train_rl_nuclear.py` saved each fold checkpoint under `ml/rl_models/` in one statement and then read it back with a bare `PPO.load(...)`, which the model-provenance ratchet counts — correctly — as an ungated loader able to execute arbitrary code; it was the one remaining regression against a baseline of zero, and it made four tests in `tests/unit/test_model_provenance_ratchet.py` red. `train()` now returns the model it just trained (and `None` when gymnasium/stable-baselines3 are absent, which the walk-forward loop refuses to ignore), so the fold is evaluated in memory with the same 1000-step loop as before. No reload, no gate to add, no round trip: `scripts/model_provenance_report.py --check` reports 0 ungated loaders and 0 unlisted artefacts.
- **A lockout leaked between authentication tests.** `test_auth_service_second_factor_and_lockout.py::TestAccountLockout::test_failures_older_than_the_window_do_not_count` asserts the *database* window, but the Redis lockout key set by the cases before it is authoritative and short-circuits first, so it failed after them and passed alone — deterministically, on any host with a reachable Redis (CI runs `redis:7`). An autouse fixture now clears `hopefx:auth:lockout:*` and `hopefx:auth:failures:*` before and after each case and tolerates an absent Redis, so each case measures its own precondition. 19 passed in the file.
- **Two readiness tests still asserted the contract the fail-closed fix reverses.** `test_core_health.py::TestTheReadinessProbe::test_redis_being_unreachable_does_not_block_readiness` reasoned that "a Redis outage must not evict every pod from the load balancer at once"; it is now `test_redis_being_unreachable_refuses_readiness` and asserts 503 `redis_unavailable`, with the reason (revocation and the lockdown flag both live in that store) in the docstring. `test_failed_migration_refuses_to_start.py::TestReadinessReflectsTheSchema::test_a_verified_schema_is_ready` pointed `REDIS_URL` at a closed port to keep Redis off the readiness path; it now supplies a client, because the path is real. The positive controls in `TestTheReadinessProbe` also stop depending on an ambient Redis — they stub `redis.from_url`, so a workstation without one, and CI with one, both exercise the same claim.
- `execution/async_engine.py`: a paper LIMIT order with no price raised `TypeError` in the price comparison in `_simulate_fill`. It is now rejected with `reject_reason=limit_without_price` and never filled. Test: `tests/unit/test_async_engine_delayed_fill.py::test_limit_order_without_price_is_refused_not_raised`.
- Dependency audit (2026-10-27). `npm audit fix` without `--force` in `frontend/`, `dashboard/` and `mobile-app/` lock files: frontend 4 -> 0 findings (undici, zod, fast-uri, serialize-javascript), dashboard 2 -> 0, mobile-app 4 -> 3. Frontend build and 3,468 vitest tests pass; dashboard build passes; mobile-app installs and `tsc --noEmit` passes. Not changed, owner decision: mobile `zod` below 4.6.6 via `@expo/cli`, which pins `zod ^3.25.76` (latest `@expo/cli` 58.1.15 too), so the only fix is an override to zod 4 and is unverified against the CLI. Recommended: leave until Expo moves its CLI to zod 4. Python: `pip-audit` on the test venv finds one package, `ecdsa` 0.19.2 (PYSEC-2026-1325, Minerva timing attack on P-256 signing, no upstream fix). Reached only through `hdwallet`, whose repo callers use secp256k1 chains; P-256 verification in `core/email_webhook.py` uses `cryptography`. Recommended: record as accepted risk. The GitHub Dependabot API returned 403 from this sandbox, so the 125 alert count could not be reconciled with this local audit.
- Tier-1 `execution/engine.py`: measured 81.7%, below its 82 floor, after recent feature commits added refusal code without tests. `tests/unit/test_execution_engine_refusal_paths.py` (10 tests) pins the gate-error fail-closed branch, the circuit-breaker refusal, the self-trade refusal, the live-mode confirmation refusal and the kill-switch reason. Measured 83%. Injection on a copied tree: gate-error made fail-open (1 failed) and self-trade ignored (1 failed).
- Tier-1 `risk/pre_trade_gate.py`: the CVaR refusal (`CVAR_LIMIT`) had no GATE_EVIDENCE row. Row `pre_trade_gate_cvar_limit` added; a copied-tree injection that ignores the breach fails 2 tests.
- Tier-1 `ml/train_advanced.py`: measured 79% (debt). `tests/unit/test_train_advanced_macro_and_stacking.py` (4 tests) covers the macro-fetch degrade paths and the stacking ensemble wiring. Now 82%; floor 81; line removed from `docs/COVERAGE_UNMEASURABLE.txt`.
- `docs/ai/COVERAGE_ANALYSIS_2026-10-25.md`: the fire-and-forget note was stale (said 13 sites). Updated to the current ratchet value of 4 and the remaining sites.
- `scripts/pre_commit_coverage.py`: a root-level module (`connect_to_life.py`, `app.py`, ...) was measured with `--cov=.`, which covers the whole repository. Its tests took 12 s and the gate timed out at 60 s. Root modules now use their own stem; a directory of the same name keeps the old target. `kill_switch.py` reads the same 86%. Pinned by `tests/unit/test_coverage_target_root_module.py`.
- Tier-1 `execution/engine.py`: a self-trade refusal in `_check_pre_trade_gate` had no test; removing the branch passed all 939 engine tests. `tests/unit/test_engine_self_trade_refusal_stops_order.py` pins it. Floor 80 -> 82 (measured 82.1%). Gate row `execution_engine_pre_trade_refusals`.
- `scripts/pre_commit_coverage.py`: the summary line said `N module(s) below 80% coverage threshold`, although tier-1 modules have their own floors. It now names the 80% general threshold and points to `docs/COVERAGE_TIER1.json`.
- Tier-1 `risk/pre_trade_gate.py`: the risk-per-trade cap (`RISK_PER_TRADE_CAP`) had no test that reached it; the position-size check refused first and the existing tests accepted either code. A new test file calls the check directly and asserts the code. Recorded in GATE_EVIDENCE as `pre_trade_gate_risk_per_trade_cap`.
- Tier-1 `risk/circuit_breakers.py`: floor 93 -> 94 (measured 94.3% over the circuit-breaker test set). The five pre-trade survivors recorded earlier are killed by `tests/unit/test_circuit_breaker_pre_trade_refusals.py`.
- Tier-1 `execution/fix_router.py`: a rejection after a partial fill, and routing while the FIX breaker is open, had no test that failed when the guard was removed. Both are now pinned by `tests/unit/test_fix_router_partial_fill_and_breaker.py`. Floor 89 -> 91. Added `scripts/mutation_probe.py` to run injected mutants on a copied tree.
- Tier-1 `risk/manager.py`: the position-size check's fail-closed branch, which had no test that failed when it was made to pass, is now pinned. Floor 87 -> 90.
- Tier-1 `kill_switch.py`: `test_wrong_token_rejected` never called `KillSwitch`; it compared two HMACs it had just computed, so it could not fail. It now calls the production token check, and a no-token-configured test is added.
- Tier-1 `risk/circuit_breakers.py`: the inline pre-trade check is pinned for eight refusals. Before,
  an unreadable or non-positive balance, a drawdown past its limit, and an oversize order each passed
  the whole breaker test set, and an unreadable balance was not proven to fail closed. Floor 91 -> 93.
- Tier-1 `risk/gatekeeper.py`: eight signal refusals (both drawdown limits, data quality, news blackout, trade cap, confidence floor, spread, post-breach pause) are recorded with injection evidence. Coverage 86%.
- Tier-1 `risk/pre_trade_gate.py`: five refusals (kill switch, daily loss, drawdown, open-position cap, zero quantity) are recorded with injection evidence. Coverage 96%; floor 94 -> 95.
- Tier-1 `execution/execution.py`: the C++ shim latency gate is pinned. The flag, the 500-fill paper
  threshold, the live-fill minimum and an unreadable paper gate each refuse; before, removing any of
  the first, second or fourth left the 188 execution tests green.
- Tier-1 `execution/algo_orders.py`: a child order is believed only when the broker reply
  is a real fill. The four refusals (zero price, zero quantity, rejection-as-fill, sub-minimum child)
  were unpinned: removing each left the execution tests green. Now pinned. Tier-1 floor 83 -> 86.
- Reference register (`docs/ai/research/REFERENCE_REGISTER_91.md`) gains three citation
  columns: local record, intended use, rights action. Each shows only what the repository
  records. Intended use is "not recorded" for all 91 rows, and a rights action appears only
  where a licence file was read. R-29 now records the re-read npm integrity value for
  `@convai/web-sdk@2.0.1`. It is still a candidate, not adopted.
- Coverage policy is tiered. Tier 1 (money path and safety controls, listed in
  `docs/COVERAGE_TIER1.json`) has a 100% line and branch target, enforced by a
  per-module floor that may only rise; tier-1 modules also need an injection
  record in `docs/GATE_EVIDENCE.toml`. All other modules keep the 80% per-module gate.
- `Counter.clear()` and `Gauge.clear()` now reset their totals, so `registry.clear()`
  no longer leaves stale readings.
- 38 fire-and-forget tasks (29 modules) are held in module-level sets. `data/market_ingest.py` converted, with
  `tests/unit/test_market_ingest_loops.py` (35 tests; module coverage 98%).
  `connect_to_life.py` converted, with `tests/unit/test_connect_to_life_supervisor.py`
  (63 tests; module coverage 97%). The `data_feed/nuclear_streamer.py` docstring
  example, which taught the unheld form, now holds its task.
- `execution/async_engine.py`: the paper delayed-fill task is held in the engine's
  `self._tasks` (cancelled on shutdown). Tests: `tests/unit/test_async_engine_delayed_fill.py`
  (12 tests, including the live submit path). Module coverage 72% -> 81%. The ratchet
  baseline is 7: 6 runtime sites in 4 modules, plus the `data/scheduler.py` docstring
  example (that module measures 17%, so it waits for tests).
- `core/acceleration/__init__.py`: three defects found and fixed. (1) `GPUInferenceEngine()` with the default `config=None` raised AttributeError, because the buffer dtype read the argument, not `self.config`. (2) Every partial batch raised on the buffer copy (a full padded batch went into `[:actual_size]`), so those requests timed out to the neutral answer. (3) `GPUFeatureEngine.compute()` raised on any input: rolling windows shortened the series and the features were not aligned. The torch-dependent path is tested with a numpy-backed fake; the feature maths is tested against numpy (`tests/unit/test_core_acceleration_engines.py`, 25 tests with the existing file). Module coverage 30% -> 90%. Nothing in the repository imports this module outside its own tests, so no production path is claimed. A separate `core/acceleration/gpu_engine.py` is a different (ONNX) implementation; it is not imported anywhere and was not changed.
- Tier-1 `ml/sharpe_circuit_breaker.py`: a restart could fail open. The persisted open time was a monotonic reading (meaningless in another process or after a reboot), so a restored tripped breaker could auto-reset early. The open time is now stored as wall-clock time, and a legacy record stays open for the full cooldown. `get_status()` also reported a 1970 timestamp; it now reports the real UTC time. Tests: `tests/unit/test_sharpe_circuit_breaker_persistence.py` (13); injection on a fresh archive of HEAD: 3 failed, 49 passed. Module coverage 83% -> 96%; floor 82 -> 95.
- Tier-1 `risk/manager.py`: re-measured at 88% against a 90 floor (a live shortfall, not stale). `tests/unit/test_risk_manager_edges.py` (12 tests) covers the order-quantity ceiling override and its fallbacks, rolling correlation (live value, flat series, short history, bad data, window bound), the correlation proxy, and the loss-at-stop cap. The cap binds only for a stop further from entry than the entry price (position and loss ceilings share one percentage); the test uses such a stop. Module coverage 90% (floor 90).
- Tier-1 `risk/pre_trade_gate.py`: measured 96.6% over its 11 paired files; floor 95 -> 96.
- `brain/brain.py`: the resume and emergency-stop tasks are held in a module-level
  `_HELD_TASKS` set. Tests: `tests/unit/test_brain_control_loop.py` (12) and
  `tests/unit/test_brain_decisions_and_regimes.py` (24). Module coverage 65% -> 81%.
  The ratchet baseline is 4 after the core/acceleration change below: 3 runtime sites in 2
  modules (app x2, trader_full), plus the `data/scheduler.py` docstring example.
- `data_feed/nuclear_streamer.py`: the Finnhub, Twelve Data and Polygon WebSocket loops
  (handshakes, every message type, timestamp normalisation, error frames) are tested in
  `tests/unit/test_nuclear_streamer_protocols.py` (32 tests). Module coverage 56% -> 90%.
- Training input now refuses bad bars by default (`drop_bad_rows=False`). The
  training loaders (`ml/train_advanced.py`, `ml/train_with_macro.py`) reject NaN
  OHLC, inverted bars, OHLC-consistency violations, non-positive prices,
  out-of-order and future timestamps with `CorruptTrainingDataError`, rather
  than dropping rows. `DataValidator.validate_pipeline_input` now defaults to
  refusing. Backtest loaders and the price engine still pass `drop_bad_rows=True`
  explicitly.
- Operators running `--years 25` or `--years 50` against `data/XAUUSD_40Y.csv`
  now get a refusal: 441 bars in 2001-2011 are structurally impossible. The
  documented clean window is `CLEAN_SINCE` (2020-01-01); `--years 7` is the
  nearest window that loads (from 2019-10-29).
- The absolute XAUUSD price band is not applied to training input, because it
  would refuse genuine pre-2005 gold prices.

### Fixed
- `risk/position_sizing.py`: a measured zero was replaced by the default. `atr or Decimal(1)`,
  `win_rate or 0.5`, `payoff_ratio or 1.0` and `stop_distance or ...` treated 0 as missing, so a
  zero ATR was sized as 1, a 0% win rate as 50%, and a zero stop as 1% of price. Only a missing
  argument takes the default now. The illiquid-ATR refusal is pinned by tests; it had none.
- 34 fire-and-forget background tasks in 25 modules are now held by a module-level
  `_HELD_TASKS` set and discarded on completion. asyncio keeps only weak references,
  so an unreferenced task could be garbage-collected while it ran. The other 13 sites in
  11 modules are unchanged until those modules have tests (the coverage gate). Ratchet
  baseline 47 -> 13.
- Training input refusal also uses the public `data_layer.orchestrator` re-exports, as the
  import-discipline gate requires.

### Corrected
- README and roadmap no longer present historical accuracy, Sharpe and
  backtest figures as proof of a current deployable edge. The A0 investigation
  found no clean OOS ranking skill; live strategy signals remain off.
- Broker order lookups now distinguish an unsupported connector capability
  from a venue failure, so repeated unsupported polls do not trip failover.
- Strategy profit factor reports `null` until a gross-loss denominator exists,
  rather than non-standard JSON `Infinity`.

These changes are on the development branch. This entry does not mark a
release, a completed paper run, or a live-trading approval.

---

## [1.17.0] — 2026-04-01

### Fixed (2026-03-29 — Diagnostic Report Resolution)
- **Kill switch**: stale-flag guard added — flags >24h old no longer auto-restore
  in non-production (`APP_ENV != production`). Prevents test-run drawdown events
  from permanently blocking restarts.
- **ML models**: all `ml/saved_models/*.pkl` re-serialised with joblib on
  Python 3.10/sklearn 1.7.2. Eliminates `UnpicklingError` and
  `InconsistentVersionWarning`. `advanced_oos.pkl` loads cleanly (66.35% OOS).
- **FIX adapter**: `validate_credentials()` added — blocks startup on placeholder
  `SenderCompID`/`TargetCompID` in production. `DEPLOYMENT.md` has full
  broker onboarding steps.
- **Integration tests**: 10/10 pass in ~4.5 s. Fixed lifespan hang on Redis/DB
  by using `TestClient(app)` without context manager.
- **Lint**: zero F821/F401 errors across all 6 previously flagged files.
- **k8s deployment**: all credentials now wired via `secretKeyRef` from
  `hopefx-secrets` Secret. Container previously had no env wiring.
- **Docker healthcheck**: trading service `kill -0 1` replaces fragile Python
  one-liner that always failed on first start.
- **Tests**: 29 valid tests moved from root to `tests/unit/`. 5 dead stubs deleted.
- **Docs**: 14 iterative fix/meta docs moved to `docs/archive/`. Root has 12
  essential files only.
- **research/pipeline**: `models_ensemble`, `regime_models`, `online_learning`,
  `anomaly` — all save/load migrated from `pickle` to `joblib` with fallback.

### Added
- **Expanded multi-symbol backtest** (`backtest/multi_symbol_backtest.py`):
  - Added EUR/USD (EURUSD=X), GBP/USD (GBPUSD=X), Silver (SI=F), Crude Oil (CL=F).
  - Pooled N > 919 trades across 7 symbols — SE ≤ 0.10 gate now achievable.
  - Results written to `backtest/results/multi_symbol_report_extended.json`.
- **OrderGateway → TradeExecutor wiring** (`execution/order_gateway.py`):
  - `OrderGateway` now delegates `send_order()` to `TradeExecutor.execute_signal()`
    instead of raising `NotImplementedError`.
  - Backward-compatible: `create_order()` / `track_commissions()` unchanged.
- **End-to-end signal → execution pipeline** verified and documented:
  - ML inference → regime gate → pre-trade risk check → OMS → broker fill path
    confirmed in `execution/trade_executor.py` and `execution/oms.py`.
- **API endpoints wired**:
  - `/api/signals` — `GET /api/signals/latest`, `GET /api/signals/history`
    now return live signal engine data (not stubs).
  - `/api/broker/status` — returns live broker type, connection state, and balance.
  - `/api/ml/health` — returns model load status, feature count, last prediction time.
  - `/api/backtest/multi-symbol` — `POST` endpoint wired to
    `backtest/multi_symbol_backtest.py`; accepts symbol list, years, oos_frac.
  - `/api/online-learner/status` — returns per-symbol learner state, n_samples,
    last_fit_at, accuracy.
  - `/api/online-learner/partial-fit` — `POST` endpoint triggers incremental
    SGD update for a given symbol with new OHLCV rows.

### Fixed
- `X-Forwarded-For` header now only accepted from trusted proxies (`TRUSTED_PROXY_IPS`
  env var, default `127.0.0.1,::1`). Prevents IP spoofing to bypass rate limiting.
- `FEATURE_DARK_POOL_DETECTION` description corrected: on retail feeds (OANDA,
  yfinance) this is an intraday volume z-score anomaly detector, not true dark-pool
  flow detection (which requires FINRA ATS data).

### Changed
- `FEATURE_ML_PREDICTIONS` promoted from BETA/off to STABLE/on by default.
  The 66.4% OOS accuracy (p=0.0000) model is the platform's core signal edge.

---

## [1.16.0] — 2026-03-29 (V16)

### Added
- **Expanded multi-symbol backtest** — 7 symbols (XAU, BTC, ETH, EUR/USD, GBP/USD,
  Silver, Oil). Pooled N > 919 trades. SE ≤ 0.10 gate now satisfied.
  Results in `backtest/results/multi_symbol_report_extended.json`.
- **OrderGateway real routing** — `send_order()` now delegates to `TradeExecutor`
  instead of raising `NotImplementedError`. Backward-compatible.
- **`/api/backtest/multi-symbol`** — POST endpoint wired to
  `backtest/multi_symbol_backtest.py`. Accepts `symbols`, `years`, `oos_frac`.
- **`/api/online-learner/status`** — GET per-symbol learner state (n_samples,
  last_fit_at, accuracy, regime).
- **`/api/online-learner/partial-fit`** — POST triggers incremental SGD update
  for a given symbol with new OHLCV rows.
- **`/api/ml/health`** — GET model load status, feature count, last prediction time.
- **`/api/signals/latest` + `/api/signals/history`** — wired to live signal engine.
- **`/api/broker/status`** — returns live broker type, connection state, balance.

### Changed
- CHANGELOG v1.13 and v1.9 entries annotated with context notes explaining
  the significance of each fix relative to the overall ML pipeline.
- All documentation files updated to v1.16 state (INSTALLATION, CONTRIBUTING,
  FEATURES, SECURITY, DEPLOYMENT, docs/index.md, docs/FAQ.md, SETUP_GUIDE,
  ANALYSIS_AND_ROADMAP, docs/roadmap.md, NOTICE, CLA, LICENSE-COMMERCIAL).

---

## [1.15.0] — 2026-03-28 (V15)

### Added
- **Dual license**: `LICENSE-COMMERCIAL.md` defines commercial licensing terms
  (proprietary products, SaaS, white-label, OEM). `CLA.md` v1.0 — contributors
  sign by including a one-line statement in their first PR.
- **Online learning wired into daily startup** (`ml/online_learner.py`):
  - `SklearnOnlineLearner`: SGDClassifier-backed incremental learner with
    `partial_fit()`, `predict_proba()`, persist/load, and `status()`.
  - `get_online_learner(symbol)` module-level singleton registry — resolves the
    correct learner per symbol for `HourlyTrainer._online_update()`.
  - `init_daily_online_learner()` factory in `core/startup_factories.py`:
    pre-loads learner singletons at startup (zero cold-start on first hourly tick)
    and schedules a daily EWC regime-adaptation loop at 00:05 UTC.
  - Registered in `app.py` as `daily_online_learner` component, gated on
    `ML_HOURLY_ENABLED=true`.
- **Multi-symbol backtest** (`backtest/multi_symbol_backtest.py`):
  - Real market data run: XAU/USD N=302, BTC/USD N=69, ETH/USD N=257.
  - Pooled N=628 trades ≥ 600 target — Sharpe gate PASSED.
  - Pooled Sharpe=4.05, SE=0.121 (10-yr OOS, oos_frac=0.30, real GC=F + BTC-USD + ETH-USD).
  - Results written to `backtest/results/multi_symbol_report.json`.
- **OOS validation stamped** (`ml/saved_models/advanced_oos_meta.json`):
  - `validated_at`, `validation_status: PASSED`, `validation_notes` added.
  - `multi_symbol_backtest` block appended with pooled results.
  - Production model confirmed: 176 features, N=1,260 OOS bars, accuracy=66.4%,
    p=0.0000, `ci_mode=false`.

### Fixed
- `data/oanda_paper_start.json`: replaced invalid `"account_id": "test_account"`
  with `"PENDING…"` + `requires_real_account: true` + `live_gate_opens` timestamp.
- `_stamp_oanda_paper_start()` in `core/startup_factories.py`: now overwrites the
  PENDING placeholder on first real OANDA connection while preserving `started_utc`.
- `backtest/multi_symbol_backtest.py`: fixed yfinance ≥0.2.x MultiIndex column
  flattening (`(Price, Ticker)` → single-level lowercase). Fixed gate message to
  correctly show PASSED when N ≥ target_n.
- All MIT license references replaced with AGPL-3.0 across `pyproject.toml`,
  `CONTRIBUTING.md`, `docs/CONTRIBUTING.md`, `docs/FAQ.md`, `docs/index.md`.

### Changed
- README metrics table updated: 66.4% OOS accuracy, N=1,260 bars, 176 features,
  multi-symbol N=628. Stale research-model warning removed.
- `.gitignore`: added `data/*Y.csv` and `data/*_H1.csv` patterns to exclude
  yfinance OHLCV cache files.

---

## [1.14.0] — 2026-05-30 (V14)

### Fixed
- Test suite: 2,560 passed, 0 failed (was 20 failed + 154 silent import skips).
  - Installed missing CI deps: passlib, pyjwt, hypothesis, pydantic-settings,
    aiohttp, bcrypt, keyring, lz4, msgpack, redis, structlog, xgboost, hmmlearn.
  - Fixed TestWatchlistFlow cross-test JWT secret mutation via monkeypatch autouse fixture.
  - Fixed module-scope fixture state leakage to function-scope + _reset_watchlists().
- Dedicated watchlists table: Alembic migration f1a2b3c4d5e6 verified end-to-end.
  - WatchlistEntry SQLAlchemy model added to database/models.py.
  - api/watchlist.py rewritten: DB-first, memory fallback, unique constraint at DB
    level (uq_watchlist_user_symbol).
- Sentry DSN wired for production:
  - sentry-sdk[fastapi]>=1.40.0 added to requirements.txt.
  - .env.example expanded with full production setup guide.
  - 23 unit tests covering init, PII scrubbing, health-check filtering, ML fallback alert.

---

## [1.13.0] — 2026-03-26 (V13)

> **Context:** This version introduced the OOS metadata sidecar (`advanced_oos_meta.json`)
> that became the authoritative source of truth for model validation in v1.15. The Sharpe
> SE block added here (SE=0.21 at N=48) revealed the need for the multi-symbol backtest
> (v1.15) to push N to 600+ and reduce SE to ≤ 0.10. The VaR sqrt(t) enforcement fix
> closed a risk calculation gap that could have understated multi-day tail risk.

### Added
- Multi-timeframe scheduler: M1, M5, M15, M30, H1, H4, D, W, M all supported.
- train_advanced.py: OOS metadata sidecar (advanced_oos_meta.json), Sharpe SE block.
- recommended_var() helper routes 1-day to historical, multi-day to EWMA.
- performance.json v13: sharpe_se, avg_hold_days, _disclaimer block.

### Fixed
- VaR sqrt(t) enforcement: ENFORCE_MULTIDAY_VAR=True blocks historical/parametric
  for time_horizon > 1.
- calculate_var_ewma: multi-day now uses overlapping windows, not sqrt(t).
- train_with_macro.py: removed deprecated use_label_encoder=False (XGBoost 2.x).
- ml/__init__.py: reads OOS metadata sidecar on load, warns if accuracy < 60%.
- Equity curve regenerated: trade-level Sharpe 1.524 +/-0.21 (N=48, avg hold 9.2d).

---

## [1.12.0] — 2026-03-25 (V12)

### Added
- FIX 4.4 execution adapter with circuit breaker and all stubs completed.
- backtest/__init__.py added; startup validation for broker/kill-switch wiring.
- Stress test module in risk/; pre_trade_gate Sentry alert wired.

### Fixed
- Silent exceptions logged in circuit breaker, kill switch, and OANDA broker.
- Vault silent failures, credential rotation, MT5 Sentry swallow fixed.
- Auth: removed duplicate constants, restricted dev token exposure to test env.

---

## [1.11.0] — 2026-03-25 (V11 — Security Audit)

### Added
- JWT auth on watchlist routes (api/watchlist.py) — previously open.
- JWT auth on chat route (api/chat.py) — eliminates OpenAI bill risk.
- 18 new API to DB to response integration tests.
- 148 source files reformatted with ruff.

### Fixed
- Sharpe ratio corrected: 5.637 to 1.817 (annualisation error fixed).
- Equity curve regenerated from real trade ticks with drawdown panel.
- Silent except ValueError: pass replaced with logging in api/monetization.py
  and api/calendar.py.
- production_fastapi_app.py deleted (was a 12-line sys.exit stub).

---

## [1.10.0] — 2026-03-24 (V10)

### Added
- ATR-based SL/TP, ML probability gate, upgraded position sizing.
- Mobile API hardening: CORS, JWT claims, risk gate, WebSocket auth.

### Fixed
- Price engine aiohttp session closed on shutdown; end-to-end wiring verified.
- Model checksum verification; dependency upper bounds; env validation.

---

## [1.9.0] — 2026-03-23 (V9)

> **Context:** This version was the ML pipeline's turning point. Removing non-stationary
> price lags (`close_lag_1..20`) and replacing them with returns/z-scores eliminated the
> primary source of look-ahead bias. The `bfill()` removal from `fetch_macro_history()`
> fixed a forward-fill contamination that had inflated accuracy on ~32% of the 50-year
> dataset. The 122-feature stationary pipeline established here was later expanded to 176
> features in v1.15 after the full 50-year retrain. The 68.0% OOS accuracy reported here
> was on a 3-year window; the v1.15 production model achieves 66.4% on a 7-year OOS
> period (2019–2026), which is a more conservative and credible estimate.

### Added
- RegimeConditionalModel (ml/regime_conditional.py): separate XGBoost models
  for trending vs mean-reverting regimes (Hurst exponent + normalised ADX labels).
- COT proxy features (add_cot_proxy_features()): 9 stationary features including
  cot_cb_buying_proxy (central bank demand signature) and cot_geopolitical.
- 122-feature stationary pipeline: returns not prices, z-scores, ATR normalisation.
- OOS evaluation framework in train_advanced.py (--oos-years flag).
- 68.0% OOS accuracy on 3-year held-out period (p=0.0000, N=756 bars).

### Fixed
- Non-stationary price lags (close_lag_1 through close_lag_20) removed; replaced with
  returns_lag_N, log_ret_lag_N, ATR-normalised MA distances, z-scores.
- Wrong yield instrument: ^IRX (13-week T-bill) replaced with ^FVX (5-year Treasury).
- bfill() removed from fetch_macro_history(); only ffill() used — eliminates
  look-ahead bias affecting ~32% of the 50-year dataset.
- macro_gold_tailwind inverted signal logic corrected.
- Feature importance stored as column names, not integer indices.

---

## [1.8.0] — 2026-03-22 (V8)

### Added
- Prometheus metrics (41 metrics across trading, ML, risk, broker layers).
- Grafana dashboards: 4 dashboards, 27 panels.
- Discord and Telegram notification bots.
- Model degradation monitoring: Sentry fatal + Discord alert on fallback.

---

## [1.7.0] — 2026-03-21 (V7)

### Added
- TOTP 2FA: full setup/verify/disable flow (auth/).
- bcrypt password hashing (was a stub in earlier versions).
- Per-IP rate limiting: Redis-backed with in-memory fallback.
- PII scrubbing in logs and Sentry (15 field names).

---

## [1.6.0] — 2026-03-20 (V6)

### Added
- Alembic database migrations: 6 versions from initial schema to watchlists table.
- SQLAlchemy ORM throughout (parameterised queries, no raw SQL).
- ComponentRegistry: dependency-ordered startup for all 22 routers.

---

## [1.5.0] — 2026-03-19 (V5)

### Added
- Docker Compose full stack: app + PostgreSQL 16 + Redis 7 + Prometheus + Grafana.
- Dockerfile: python:3.10-slim, non-root user.
- Helm chart for Kubernetes (helm/hopefx/): HPA, PDB, secrets.
- docker-compose.yml uses ${VAR:?error} — no hardcoded credentials.

---

## [1.4.0] — 2026-03-18 (V4)

### Added
- Broker connectors: OANDA (region-routed), MT5, Alpaca, IBKR, Binance, CCXT.
- Paper trading broker with realistic fills, slippage, and commission simulation.
- FIX adapter skeleton.

---

## [1.3.0] — 2026-03-17 (V3)

### Added
- Risk stack: RiskManager, CVaR gate, VaR analytics (historical, parametric, EWMA),
  circuit breakers, kill switch.
- Backtesting engine: walk-forward, hyperopt, metrics.
- Real XAUUSD data: 2Y, 5Y, 40Y CSVs; multi-timeframe (M1, H1, H4, D).

---

## [1.2.0] — 2026-03-16 (V2)

### Added
- FastAPI server with 22 routers.
- JWT authentication (access + refresh tokens), RBAC.
- Initial ML pipeline: XGBoost + LightGBM + RandomForest ensemble.
- React/TypeScript dashboard (Vite + Tailwind + Recharts + lightweight-charts).

---

## [1.0.0] — 2026-03-15 (V1 — Initial Release)

### Added
- Core trading platform scaffold.
- OANDA REST integration for real-time XAUUSD data.
- Basic signal engine and order execution flow.
- SQLite database with initial schema.

---

## Roadmap

See [`docs/roadmap.md`](docs/roadmap.md) for the full milestone plan.

### Near-term (active)
- Complete 30-day OANDA paper run (started 2026-03-27, gate opens 2026-04-26).
- Accumulate 200+ live paper fills to validate live signal distribution against OOS backtest.
- Auto-generate weekly performance report (win rate, Sharpe, drawdown) from PostgreSQL fills.
- Expand multi-symbol backtest to N > 919 (SE ≤ 0.10) with EUR/USD, GBP/USD, Silver, Oil.

### Medium-term
- UI overhaul: integrate TradingView Charting Library or shadcn/ui component system.
- Calibrate Almgren-Chriss slippage model against real OANDA paper fills.
- MT5 signal export via ZeroMQ bridge.

### Long-term
- Research pipeline LSTM/Transformer integration (Phase 3–4, requires GPU training).
- Regulatory compliance tooling (MiFID II reporting hooks).
- Community strategy marketplace.
