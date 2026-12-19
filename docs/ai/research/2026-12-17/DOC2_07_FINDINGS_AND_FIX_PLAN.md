# Document 2 — §9D Detailed Findings (`F-01`–`F-18`) & Unified Fix Plan

**Date:** 2026-12-17 · **Repository:** `HACKLOVE340/HOPEFX-AI-TRADING` · **Branch:** `arena/7787a2c8-hopefx-ai-trading` · **Commit:** `6c00f4609673d9064f98996f7a65566856bc322d` (+ PR `#551` snapshot; `origin/main` = `fd7b9da6a8abb81c7a7389269e53ab87a8e92190`)

**Severity scale:**
- **Critical:** Active, reachable path that can move real money ungated, leak active secrets, or bypass auth in default config. *(0 found in this pass.)*
- **High:** Broken core contract, silently swallowed execution failure, or blocked cross-repo / ML-edge gate blocking production readiness.
- **Medium:** Defense-in-depth gap, unwired loaded-gun code, missing timeout/cap/sandbox, or unexercised feature wiring.
- **Low:** Stale documentation, static-gate false positive, or pre-existing hygiene debt.
- **Info:** Operational/workspace state note.

---

## 1. Detailed Findings (12-Field Schema)

```text
ID: F-01
Title: Cross-repository access blocked (job runner & execution kits); Crunchies & 4th repo unresolved
Severity: High
Status: Blocked
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (and origin/main fd7b9da)
Evidence: gh repo list HACKLOVE340 returned only HOPEFX-AI-TRADING; gh repo view returned "GraphQL: Resource not accessible by integration (repository)" for HACKLOVE340/hopefx-ai-job-runner and HACKLOVE340/hopefx-ai-execution-kits; ai/job_runner_client.py:24-33; docs/audit/AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md:6; git grep -in "crunchies|crunchie" returned 0 matches (only .vscode/extensions.json:20 "42crunch.vscode-openapi").
Current behavior: Neither private companion repository can be audited or contract-tested; Crunchies and a 4th repo have zero references in the primary repo. Runner integration remains inert because AI_JOB_RUNNER_* env vars default empty.
Why it matters: Runner source, container hardening, network isolation, and pinned kit hashes (2412e620...) cannot be independently verified.
Recommended change: Keep runner integration disabled. Owner to grant read-only GitHub access (or reviewable archives) for hopefx-ai-job-runner and hopefx-ai-execution-kits, and supply exact URLs/names for Crunchies and any 4th repository.
Implementation status: Not started (blocked on external access).
Tests: None possible without source access.
Remaining risk or blocker: Missing GitHub App token scope and repository URLs.
```

```text
ID: F-02 (Doc 1 ref: T-07)
Title: ai/gateway/unified.py passes invalid kwargs to ModelRequest and GatewayClient.stream_sync, silently swallowing errors
Severity: High
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/gateway/unified.py:435-449 (_call_external calls ModelRequest(model=provider, ...) where ModelRequest at ai/gateway/client.py:210-264 has no `model` field; caught by `except Exception` at L449, returns None); ai/gateway/unified.py:458-466 (_stream_external calls gw.stream_sync(model=provider, prompt=prompt, ...) without ModelRequest; caught by `except Exception` at L465).
Current behavior: Every external call or stream through UnifiedGateway raises TypeError and is silently swallowed at DEBUG level, returning None or an empty iterator.
Why it matters: Classic "dead control / silent failure" defect — any caller routed through UnifiedGateway fails silently without error telemetry.
Recommended change: Audit all callers of UnifiedGateway / get_unified_gateway. Either fix both methods to construct valid ModelRequest(role=..., prompt=..., max_tokens=..., temperature=...) and surface/log TypeError, or deprecate/remove if unused.
Implementation status: Not started (awaiting owner approval).
Tests: Add unit regression tests covering _call_external and _stream_external with a mock GatewayClient (or verify Gate E after removal).
Remaining risk or blocker: None; wait to check all callers before choosing fix vs. delete.
```

```text
ID: F-03
Title: Env-var name mismatch inside ai/job_runner_client.py (AI_JOB_RUNNER_BASE_URL vs. AI_JOB_RUNNER_URL)
Severity: High
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/job_runner_client.py:91 (runner_wiring_from_env reads AI_JOB_RUNNER_BASE_URL and omits AI_JOB_RUNNER_EXPECTED_COMMIT), called by api/devices.py:227,315; ai/job_runner_client.py:278 (RunnerClient.__init__ reads AI_JOB_RUNNER_URL + AI_JOB_RUNNER_EXPECTED_COMMIT), called by api/ai_core_jobs.py:19,35; .env.example:1584, docker-compose.yml:131, and deployments/docker-compose.hostinger.yml:121 all declare AI_JOB_RUNNER_URL. Tests pinning the mismatch: tests/unit/test_devices_operative_api.py:255 and frontend/src/test/operative_surface_contract.test.tsx:90,245.
Current behavior: Two endpoints calling the same bridge module read different environment variable names. Setting AI_JOB_RUNNER_URL per .env.example/docker-compose leaves api/devices.py returning RefusingExecutor; setting AI_JOB_RUNNER_BASE_URL leaves api/ai_core_jobs.py unconfigured (503).
Why it matters: Operators following documented deployment configuration cannot activate the devices runner surface, and runner_wiring_from_env omits the immutable commit pin check.
Recommended change: Unify runner_wiring_from_env() on AI_JOB_RUNNER_URL (keeping empty default so runner stays inert) and validate AI_JOB_RUNNER_EXPECTED_COMMIT consistently; update tests/unit/test_devices_operative_api.py and frontend/src/test/operative_surface_contract.test.tsx (and check devices/execution.py).
Implementation status: Not started (awaiting owner approval).
Tests: Update and run test_devices_operative_api.py, test_job_runner_client_contract.py, and operative_surface_contract.test.tsx.
Remaining risk or blocker: Check if any external deployment script sets AI_JOB_RUNNER_BASE_URL (0 matches inside this repo).
```

```text
ID: F-04
Title: Disconnected order-placement classes bypass PreTradeGate and engine_order_refusal
Severity: Medium
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: mobile/trading.py:75-130 (MobileTradingEngine.place_order_async calls broker.place_order directly, invents uuid4 order_id if missing); social/copy_trading.py:156 (CopyTradingEngine.broadcast_trade calls self.broker.place_order directly, immediately marks status="filled"); social/copy_trading_engine.py:271 (AdvancedCopyTradingEngine calls self.broker.place_order directly); core/arbitrage/cross_exchange.py:385,402 (_place_limit_order & _emergency_hedge at 0.5x size). Note: mobile/api_v2.py:561 delegates to api.trading.place_mobile_order (gated), and social/__init__.py:20 sets broker=None.
Current behavior: None of these classes is wired to a live broker in default startup, so no active bypass was observed. However, injecting a broker into any of them would submit orders without PreTradeGate, kill-switch check, or engine_order_refusal.
Why it matters: Loaded-gun modules violate the principle that every order path enforces identical deterministic risk controls.
Recommended change: Inspect all callers and either gate these methods through PreTradeGate + engine_order_refusal (with BrokerOutcomeUnknown handling and real broker order IDs) or explicitly fail-closed / refuse / retire them as legacy code (matching mobile/api_v2.py).
Implementation status: Not started (awaiting owner approval).
Tests: Add unit tests asserting ungated broker injection is refused or routed through PreTradeGate and engine_order_refusal.
Remaining risk or blocker: Inspect core/arbitrage/cross_exchange.py:240-365 and mobile/api.py:435-760 before editing.
```

```text
ID: F-05
Title: Active ML model (xgb_horizon5_v3) is 174 days stale and fails Gate D (no realised-trade edge)
Severity: High
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ml/saved_models/registry.json (active_version="xgb_horizon5_v3", trained_at="2026-06-26T22:30:43.543760+00:00", 174 days old on 2026-12-17 vs MODEL_MAX_AGE_DAYS=30); ml/inference_engine.py:100,109 (_STALE_MODEL_BLOCK=true); python3 scripts/ci/gate_d_model_accuracy.py exited 1: sharpe=0.6822 < 1.0, sharpe_gate_passed=False, trade_evidence.json is reconstructed_from_oos_probabilities (not realised trades). Also data/XAUUSD_40Y.csv has 441 malformed bars (ml/cached_series.py:76,125).
Current behavior: Fail-closed staleness gate blocks ML inference by default; Gate D refuses promotion. (Safe behavior.)
Why it matters: Live ML trading remains legitimately blocked until a clean-data model passes out-of-sample, cost-aware (4.1 bps), and realised paper-trade gates.
Recommended change: Do NOT weaken Gate D, Gate M, or MODEL_MAX_AGE_DAYS. Treat data repair/replacement and model retraining/promotion as an owner-approved ML research milestone (MASTER_OUTSTANDING §A0).
Implementation status: Blocked on owner decision & ML research/paper-trading evidence.
Tests: Gate D executed (exit 1); Gate M blocked in sandbox (missing xgboost).
Remaining risk or blocker: Requires Python 3.12 ML stack, approved clean market data, and realised paper-trade evidence.
```

```text
ID: F-06
Title: HOPEFX_INVARIANT_MODE defaults to "monitor" and only hard-blocks startup when APP_ENV=production
Severity: Medium
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: invariants/enforcement.py:100 (_DEFAULT_MODE = "monitor"); .env.production.example:212, docker-compose.yml:89, deployments/docker-compose.hostinger.yml:82 default to monitor; core/startup_factories.py:206-218 calls sys.exit(1) when broker_type != "paper" and invariant_mode != "enforce" ONLY when is_production is True (logs WARNING otherwise). Compare k8s/k8s-configmap.yaml:39-40 and helm/hopefx/values.yaml:108 ("enforce").
Current behavior: Starting the app with BROKER_TYPE=oanda and APP_ENV=development or staging without setting HOPEFX_INVARIANT_MODE=enforce logs a warning and runs with all invariants allowing orders through.
Why it matters: Real-broker connections in staging/dev or misconfigured .env.production.example copies could run without invariant enforcement. Also verify standalone hopefx_engine.py runs the same check.
Recommended change: Owner decision — (a) refuse startup for broker_type != "paper" and app_env != "test" when invariant_mode != "enforce" regardless of is_production, and (b) set HOPEFX_INVARIANT_MODE=enforce in .env.production.example (and keep paper+monitor or paper+enforce consistent in compose).
Implementation status: Not started (requires owner approval before changing live/startup gate or .env.production.example).
Tests: Add startup-gate unit tests covering staging/dev + oanda + monitor.
Remaining risk or blocker: Owner decision; check scripts/verify_skill_claims.py:210 (which asserts _DEFAULT_MODE == "monitor") before changing the Python constant.
```

```text
ID: F-07 (Doc 1 refs: T-02, T-03, T-04, T-06)
Title: PR #551 gateway opt-ins have zero live callers; ModelRequest lacks multi-turn messages & signed thinking pass-back; non-Anthropic adapters lack supports_system
Severity: Medium
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: git grep outside ai/gateway/, tests/, scripts/ returned 0 callers of prompt_cache, thinking_mode, thinking_budget_tokens, .effort, cache_read_tokens, cache_creation_tokens, system_sha256; 0 ModelRequest(...) callers in ai/, api/, brain/ pass system= or effort=. ai/gateway/client.py:210-264 has prompt: str and system: str only (no messages list or thinking/redacted_thinking pass-back). ai/gateway/adapters.py:495,656 sets supports_system = True on Anthropic only (client.py:675,984 skips non-supporting legs).
Current behavior: Opt-in caching and adaptive thinking exist in the gateway adapter and are tested, but no production feature uses them yet. Passing system= today drops OpenAI/Gemini/Ollama fallback legs.
Why it matters: No prompt-cache cost/latency savings are realized in production, and tool-use loops cannot safely use extended/adaptive thinking without signed thinking-block pass-back.
Recommended change: (1) Add supports_system = True to OpenAI/Gemini/Ollama adapters; (2) audit ai/assistant/service.py prompt ordering (static before dynamic timestamps) and wire system= + prompt_cache= into targeted callers; (3) add optional messages + signed thinking/redacted_thinking pass-back to ModelRequest before enabling thinking in multi-turn tool loops.
Implementation status: Not started (awaiting owner approval).
Tests: Extend tests/unit/test_ai_gateway_adapters.py and test_gateway_anthropic_capabilities.py.
Remaining risk or blocker: Must also respect ADR 0081 D3 (local-first default; opt-in frontier escalation).
```

```text
ID: F-08 (Doc 1 refs: T-09, T-12)
Title: Uncapped JSON tool outputs in UserCaller & mcp_readonly; no per-tool timeout wrapper on ToolBus / mcp_readonly
Severity: Medium
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/assistant/caller.py:39,77-80 (REQUEST_TIMEOUT_S=20.0; non-JSON truncated to response.text[:2000], but response.json() is returned uncapped); ai/tools/mcp_readonly.py:159-182 (calls bus.invoke directly with no timeout wrapper; L178 returns unbounded json.dumps(outcome.value, default=str, sort_keys=True)); ai/tools/bus.py has no timeout/truncation logic; ai/agent/loop.py:378 notes sync Python handlers cannot be forcibly interrupted mid-call.
Current behavior: A large JSON endpoint or verbose read-only tool payload can flood the prompt/MCP response; a hung non-HTTP synchronous tool handler can block until it finishes.
Why it matters: Context-window starvation, inflated token cost/latency, and hung worker threads.
Recommended change: Add configurable max serialized output size (with explicit truncation metadata/marker) to UserCaller._aget JSON responses and mcp_readonly._call. Add explicit timeout guidance/enforcement (e.g. concurrent.futures wait with caveat note + cooperative deadline) where handlers are invoked.
Implementation status: Not started (awaiting owner approval).
Tests: Add unit tests for oversized JSON truncation and slow-handler timeout error payloads (is_error: true).
Remaining risk or blocker: Python threads cannot hard-kill arbitrary blocking C/CPU calls; note that clearly in code and docs.
```

```text
ID: F-09 (Doc 1 ref: T-20)
Title: Frontend iframe in Academy.tsx lacks sandbox and referrerPolicy; verify GeopoliticalRiskPage.tsx origin
Severity: Medium
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: frontend/src/pages/Academy.tsx:285 (<iframe src={ep.video_url} title={ep.title} allow="..." allowFullScreen> — no sandbox, no referrerPolicy); frontend/src/pages/GeopoliticalRiskPage.tsx:228-236 (sandbox="allow-scripts allow-same-origin allow-popups allow-forms", referrerPolicy="no-referrer").
Current behavior: Academy renders user/DB-supplied ep.video_url in an unsandboxed iframe; GeopoliticalRiskPage combines allow-scripts and allow-same-origin (only safe if iframeUrl is strictly cross-origin, never same-origin).
Why it matters: If ep.video_url is ever populated with a javascript: or attacker-controlled URL, an unsandboxed iframe can navigate the top frame or inherit privileges; allow-scripts + allow-same-origin on a same-origin page lets the framed script remove its own sandbox.
Recommended change: Inspect ep.video_url and iframeUrl origin allowlists (both frontend and backend). Enforce HTTPS + explicit host allowlist (e.g. approved video/map embeds), add referrerPolicy="no-referrer" and minimal sandbox flags on Academy.tsx:285, and ensure GeopoliticalRiskPage rejects same-origin URLs.
Implementation status: Not started (awaiting owner approval).
Tests: Add vitest unit tests rejecting javascript:/same-origin/unlisted iframe URLs.
Remaining risk or blocker: Needs frontend/node_modules to execute vitest; check real video embed requirements so legitimate player playback stays working.
```

```text
ID: F-10
Title: Cross-check kill switch interaction with emergency risk-reducing close orders
Severity: Medium
Status: Inferred
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: execution/order_gate.py:227-234 permits reduce_only orders capped at min(requested_qty, abs(held), abs(venue)), commenting at L232 "The router's halt latch and kill switch still run before this." core/live_order_gate.py:28 confirms close paths are not refused by standing limits. risk/circuit_breakers.py:442 calls broker.close_position directly during _execute_kill_switch.
Current behavior: Not yet verified end-to-end across api/trading.py, execution/smart_router.py, and execution/oms.py whether an operator's manual close/reduce-only order succeeds while KillSwitch is active.
Why it matters: Document 2 §3.5 requires verifying a kill switch does not inadvertently block emergency position reduction.
Recommended change: Trace api/trading.py close endpoints, smart_router.py, and oms.py with KillSwitch active; add an integration test proving new opening orders are refused while close/reduce-only orders remain possible (or confirm existing tests cover it).
Implementation status: Not started (audit-only follow-up before any change).
Tests: Existing kill-switch tests not yet run (no pytest installed).
Remaining risk or blocker: None — read-only code trace first.
```

```text
ID: F-11 (Doc 1 ref: T-23)
Title: Gate A reports false-positive missing auth on api/ws_live.py:2861 (create_ws_ticket is authenticated)
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: python3 scripts/ci/gate_a_auth_coverage.py exited 1 citing api/ws_live.py:2861 create_ws_ticket(). Reading api/ws_live.py:2861 shows `user: Any = Depends(_stats_caller())`, and L2279-2283 defines `_stats_caller()` returning `api.auth.get_current_user`.
Current behavior: The endpoint IS authenticated at runtime, so this is NOT an unauthenticated-endpoint vulnerability; however, Gate A fails CI on every PR because its static AST check does not resolve `_stats_caller()`.
Why it matters: Permanent red baseline gate hides real missing-auth regressions.
Recommended change: Either replace `Depends(_stats_caller())` with a direct `Depends(get_current_user)` (matching Gate A's recognized pattern) or teach Gate A to inspect local wrapper helpers (plus injection test in docs/GATE_EVIDENCE.toml).
Implementation status: Not started (awaiting owner approval; pre-existing baseline CI).
Tests: Run scripts/ci/gate_a_auth_coverage.py and WS ticket unit tests.
Remaining risk or blocker: Check why _stats_caller() uses a lazy import (likely avoiding circular import — verify Gate J passes if changed).
```

```text
ID: F-12 (Doc 1 ref: T-22)
Title: 8 instruction-file conflicts/drifts, gap-map §6 staleness, and unregistered docs
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: Full table in DOC2_02_PHASE2_INSTRUCTIONS_AND_DOCS.md §2 (C-1..C-8), notably: ADR 0079/0080 (solo-owner live-order approval) vs. ADR 0081 D1 ("non-financial only"); AGENTS.md:252,276 DRIFT_BLOCK=false (code at ml/inference_engine.py:131 is true); AGENTS.md:185 data_layer vs data/ (ADR 0013); AGENTS.md:32,622 skill count 55 vs 71; AGENTS.md:304 workflow count 19 vs 23; AGENTS.md:290 brain/llm_agent.py subprocess sandbox overstatement; stale .github/copilot-instructions.md; ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md §6 pre-Step-C/D lines. Also scripts/docs_registry.py --check failed on 2 pre-existing unregistered files: docs/ai/ASSISTANT_LOCAL_MODEL.md and docs/decisions/0081-owner-decisions-d1-d7.md (plus our untracked docs/ai/research/2026-12-17/*).
Current behavior: Contributors and AI agents receive contradictory guidance on DRIFT_BLOCK, data/, skill/workflow counts, brain/llm_agent.py sandboxing, and self-approval scope.
Why it matters: Directly violates the repo's standing rule ("documentation ships with every push") and causes misconfiguration or wasted audit cycles.
Recommended change: (1) Ask owner to confirm ADR 0079/0080 vs. ADR 0081 D1; (2) fix factual drifts in AGENTS.md, gap map §6, and .github/copilot-instructions.md; (3) register the 2 pre-existing docs + docs/ai/research/2026-12-17/* as T3 in docs/REGISTRY.toml before committing (never via --generate).
Implementation status: Not started (awaiting owner approval).
Tests: Run scripts/doc_metrics.py --check, scripts/docs_registry.py --check, scripts/docs_freshness.py --check, and scripts/ci/gate_f_doc_consistency.py.
Remaining risk or blocker: Owner decision on ADR 0081 D1 wording only; all other fixes are straightforward factual syncs.
```

```text
ID: F-13 (Doc 1 ref: T-05)
Title: Anthropic adapter sends json= without canonical sort_keys=True serialization
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/gateway/adapters.py:524,540 uses httpx `json=json` (no sort_keys=True).
Current behavior: Relies on Python dict insertion order when serializing request bodies for Anthropic prompt caching.
Why it matters: Once structured tool definitions or nested dicts are cached via cache_control, inconsistent key ordering silently busts provider-side prefix caches.
Recommended change: Serialize Anthropic JSON payloads with json.dumps(body, sort_keys=True, separators=(",", ":")) + explicit Content-Type: application/json when caching is enabled (or uniformly in AnthropicAdapter).
Implementation status: Not started (awaiting owner approval).
Tests: Unit test verifying byte-identical body regardless of input dict insertion order.
Remaining risk or blocker: None.
```

```text
ID: F-14 (Doc 1 ref: T-06)
Title: PRICING table over-estimates claude-opus-5 / claude-sonnet-5; anthropic-version is 2023-06-01
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/gateway/adapters.py:226-235 (claude-opus-5: (15.0, 75.0) vs live $5/$25; claude-sonnet-5: (3.0, 15.0) vs live $2/$10 legacy); adapters.py:674,764,821 (anthropic-version: "2023-06-01").
Current behavior: Safe direction (over-estimates trip budget caps early rather than under-counting). OpenAI/Google rows were not re-verified.
Why it matters: Budget caps trigger prematurely (3x on Opus 5, 1.5x on Sonnet 5); upgrading anthropic-version to 2026-10-21 removes temperature/top_p/top_k (HTTP 400).
Recommended change: Owner decision before lowering PRICING rates, updating DEFAULT_CHAINS away from legacy claude-sonnet-5, or bumping anthropic-version to 2026-10-21 (sync with docs/ai/MODEL_CATALOGUE.md).
Implementation status: Not started (owner decision).
Tests: test_ai_gateway_adapters.py, test_model_catalogue_freshness.py.
Remaining risk or blocker: Owner approval; verify OpenAI/Google rates if refreshing the full catalogue.
```

```text
ID: F-15
Title: Order.client_order_id defaults to 8 hex characters (32 bits) in execution/oms.py
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: execution/oms.py:60 (`client_order_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])`).
Current behavior: Generates 8-hex-char client order IDs when callers do not supply one.
Why it matters: Only 32 bits of entropy (~50% birthday collision risk at ~65k orders if broker enforces uniqueness across a long window).
Recommended change: Widen to full uuid4().hex (32 chars) or hyphenated uuid4 (36 chars) after checking broker/FIX ClOrdID length limits and existing OMS tests.
Implementation status: Not started (awaiting owner approval).
Tests: Check OMS unit tests & FIX adapter tests for client_order_id length assertions.
Remaining risk or blocker: Confirm max ClOrdID length across OANDA/IBKR/MT5/FIX adapters.
```

```text
ID: F-16 (Doc 1 refs: T-14, T-17, T-08)
Title: Guardrail runtime state & minor hygiene items to verify before production
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: ai/guardrails/safety_model_verdict.json (adopt: true, strict: true), injection_model_verdict.json (adopt: true), pii_model_verdict.json (adopt: false), guard_model_gate.py (unwired); ai/evals/runner.py:76 & hcb/runner.py:319 pass EVAL_ROLE / EVAL_OPERATOR; ai/gateway/genai_semconv.py:27 pre-existing mypy [no-redef]; ai/assistant/toolcalling.py:74 minimal JSON Schema validation.
Current behavior: safety_model and injection_model are marked adopt: true and imported in input.py:58 / untrusted.py:174; pii_model is off; guard_model_gate.py is unwired.
Why it matters: Gap map §6 overstated "only deterministic heuristics run live" — inspect what happens when ONNX/HF weights are absent vs. present. Confirm EVAL_OPERATOR never leaks into vendor prompts.
Recommended change: Read input.py, safety_model.py, and injection_model.py active_classifier() fail-closed/fallback behavior; optionally fix genai_semconv.py:27 mypy warning.
Implementation status: Not started (awaiting owner approval).
Tests: Guardrail unit tests + mypy on ai/gateway/genai_semconv.py.
Remaining risk or blocker: Missing pytest/mypy in fresh sandbox.
```

```text
ID: F-17 (Doc 1 ref: T-23)
Title: Pre-existing baseline CI failures & missing sandbox test dependencies
Severity: Low
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 (+ PR #551 snapshot)
Evidence: Gate E failed on risk/har_shadow_monitor.py; Gate M failed on missing xgboost; scripts/bootstrap_env.py:180 (ruff 0.17.0 format), frontend/src/test/design_tokens.test.ts:295 / DefensiveIntelligencePanel.tsx, and package ownership ml/__init__.py:308 were noted in prior CI runs (could not re-run without ruff/node_modules/pytest).
Current behavior: Several baseline checks fail across PRs; pytest, ruff, mypy, detect-secrets, bandit, xgboost, and frontend/node_modules are absent in the restarted sandbox.
Why it matters: Reduces CI signal-to-noise; full runtime test verification requires installing the relevant deps.
Recommended change: Keep baseline fixes in their own tightly scoped PR only if the owner asks. Re-create a throwaway venv under /tmp for unit tests + ruff/mypy when implementing approved fixes.
Implementation status: Not started (out of scope unless owner approves).
Tests: Gate E & Gate M executed above.
Remaining risk or blocker: Missing deps in fresh container.
```

```text
ID: F-18
Title: Local sandbox HEAD (6c00f46) has PR #551 restored uncommitted while origin/main is already at fd7b9da
Severity: Info
Status: Confirmed
Repository and commit: HACKLOVE340/HOPEFX-AI-TRADING @ 6c00f46 vs. origin/main fd7b9da
Evidence: git rev-parse HEAD -> 6c00f46; git status shows the exact 20 files of PR #551 (16 modified + 4 untracked) plus untracked docs/ai/research/2026-12-17/; gh pr view 551 -> MERGED at bfb3b06 (2026-12-17T11:33:13Z, head 27ed978); git ls-remote --heads origin shows only refs/heads/main at fd7b9da (remote branch arena/7787a2c8-hopefx-ai-trading absent).
Current behavior: Sandbox restart restored the base commit 6c00f46 plus the cumulative patchset (Owner Directive #13: do not reset the checkout).
Why it matters: Committing and pushing directly without accounting for origin/main (fd7b9da) would re-include PR #551's already-merged diff (and conflict if PR #551 files changed later).
Recommended change: Before committing any future approved changes, inspect git diff vs. fd7b9da and merge/reconcile cleanly on arena/7787a2c8-hopefx-ai-trading without switching branches or discarding work (and without forcing).
Implementation status: Not started (documented only; checkout left untouched per Owner Directive #13).
Tests: N/A.
Remaining risk or blocker: None — verify git diff before the next commit.
```

---

## 2. Unified Prioritized Implementation Plan (Awaiting Your Approval)

*(Nothing below will be edited until you explicitly say which batch(es) to implement.)*

| Batch | Items | Scope | Risk | Owner Approval Needed? |
|---|---|---|---|---|
| **Batch 1 — High-value bug & contract fixes (P1)** | `F-02`, `F-03`, `F-11`, `F-12` (factual syncs + registry), `F-18` (git sync check) | Fix/remove broken `ai/gateway/unified.py:435,458`; unify `AI_JOB_RUNNER_BASE_URL` → `AI_JOB_RUNNER_URL` (+ commit pin + 2 tests); fix Gate A on `api/ws_live.py:2861`; sync `AGENTS.md` / gap map §6 / `.github/copilot-instructions.md` & register `T3` docs in `docs/REGISTRY.toml` | Low | Standard "go ahead" |
| **Batch 2 — Hardening & runtime checks (P1/P2)** | `F-04`, `F-08`, `F-09`, `F-10`, `F-13`, `F-15`, `F-16` | Gate or refuse unwired `mobile/trading.py` & `social/copy_trading*.py`; cap JSON tool outputs in `caller.py` & `mcp_readonly.py` + per-tool timeout; harden `Academy.tsx:285` & verify `GeopoliticalRiskPage.tsx` iframe origins; trace `kill_switch` vs. `reduce_only` closes; canonical `sort_keys=True` in `adapters.py`; widen `Order.client_order_id`; verify `safety_model`/`injection_model` & `EVAL_OPERATOR` | Low–Medium | Standard "go ahead" |
| **Batch 3 — Gateway wiring & owner decisions (P2/P3)** | `F-06`, `F-07`, `F-12` (`C-2`), `F-14` | (a) Confirm `ADR 0079/0080` vs. `ADR 0081 D1` self-approval scope; (b) confirm blocking `BROKER_TYPE != paper` + `HOPEFX_INVARIANT_MODE != enforce` outside `production`; (c) add `supports_system` to non-Anthropic adapters, wire `system=`/`prompt_cache=`, and add multi-turn `messages` + signed thinking pass-back; (d) confirm `PRICING` / `DEFAULT_CHAINS` / `anthropic-version: 2026-10-21` refresh | Medium | **Explicit owner answers** |
| **Batch 4 — Blocked / external (Wait)** | `F-01`, `F-05`, `F-17` | Cross-repo access for `hopefx-ai-job-runner` & `hopefx-ai-execution-kits` + Crunchies/4th repo URLs; clean XAUUSD dataset & ML retraining (`Gate D`/`Gate M`); optional baseline CI cleanup (`risk/har_shadow_monitor.py`, `scripts/bootstrap_env.py:180`, `design_tokens.test.ts:295`, `ml/__init__.py:308`) | External / High | **External access / research milestone** |

---

## 3. Execution Status (2026-12-17)

- **Batch 1 (`F-02`, `F-03`, `F-11`, `F-12`, `F-18`):** **Done.** (Note: `F-18` fast-forwarded to `origin/main` `fd7b9da6`; `.github/copilot-instructions.md` had no remaining drift hits.)
- **Batch 2 (`F-04`, `F-08`, `F-09`, `F-10`, `F-13`, `F-15`, `F-16`):** **Done.**
  - *Correction to `F-04`:* `core/arbitrage/cross_exchange.py` (`ArbitrageExecutor.execute`) already invokes `_require_authorization` (`PreTradeGate(get_risk_manager()).check(...)`, fail-closed) on both legs before `_place_limit_order`. `mobile/trading.py`, `social/copy_trading.py`, and `social/copy_trading_engine.py` were updated to require an injected `pre_trade_gate` (fail-closed) and stop fabricating `order_id` or claiming `"filled"` before confirmation.
  - *`F-10` verification:* `api/trading.py::close_position` and `close_all_positions` already bypass `_check_kill_switch()`. `partial_close_position` (`api/trading.py:5117`) was blocked by `_check_kill_switch()` despite strictly reducing an isolated position (`gt=0`, `< position.quantity`); that call was removed.
  - *`F-16` verification:* `EVAL_OPERATOR = "eval-runner"` (`ai/evals/runner.py`) is used strictly for local gateway budget-lane accounting and audit logs and is never forwarded to external vendors (`ai/gateway/adapters.py`). `ai/gateway/genai_semconv.py:27` mypy `[no-redef]` was fixed.
- **Batch 3 (`F-06`, `F-07`, `F-12/C-2`, `F-14`):** **Deferred (owner-gated).**
- **Batch 4 (`F-01`, `F-05`, `F-17`):**
  - *Fixed from baseline CI:* `scripts/bootstrap_env.py` (`ruff format`), `DefensiveIntelligencePanel.tsx` (`--r-control` → `--r-sm`), `package_register.toml` (`ml -> ai`), `scripts/ci/gate_e_dead_files.py` (`risk/har_shadow_monitor.py`), `artifacts/requirements_traceability.json` + `docs/TESTING_TRACEABILITY.md`, `ml/finetune/assistant_eval_set.json`, `docs/frontend/CAPABILITY_MAP.md`, `docs/ROUTE_AUTH_MATRIX.json`, `ai/assistant/corpus_pins.toml`, `docs/decisions/0081-owner-decisions-d1-d7.md` + `docs/decisions/outcomes/0081.md`, `tests/unit/test_phase3_observability_and_guardrails.py`, `tests/unit/test_local_ci_supply_chain_job.py`.
  - *Still blocked (unweakened):* `F-01` (private sibling repos), `F-05` (`xgb_horizon5_v3` `sharpe=0.6822 < 1.0`, `Gate M` Sharpe `-0.374` vs `always_long` `1.098` & `rule` `0.227` after 4.11 bps, PSR `0.3310`, DSR `0.7195` over N=86, AUC LB `0.4489`, and `test_gate_m_ml_edge_injections.py::test_the_committed_model_gets_the_combined_verdict`), Docker daemon smoke test, `mediapipe==0.10.21` (`numpy<2`/`protobuf<5` conflict), `requirements-frameworks.txt` (owner-gated beyond `transformers`/`onnxruntime`), and `ruff_ratchet.py` `0.16.0` vs `ci.yml` `0.17.0`.
