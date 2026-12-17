# HOPEFX AI Ecosystem Audit — Master Report & Index (Document 2)

**Date:** 2026-12-17 · **Tier:** T3 — dated audit record (unregistered until owner approves commit)  
**Primary repository:** `HACKLOVE340/HOPEFX-AI-TRADING` (`/home/user/HOPEFX-AI-TRADING`)  
**Branch / Local HEAD:** `arena/7787a2c8-hopefx-ai-trading` at `6c00f4609673d9064f98996f7a65566856bc322d` *(with PR `#551`'s 20-file patch restored uncommitted after sandbox restart)*  
**Remote `origin/main`:** `fd7b9da6a8abb81c7a7389269e53ab87a8e92190` *(includes PR `#551` merge commit `bfb3b061ff36a3731564053324afd4b1cfcd1bb2`, head `27ed978e40e3a77140e3448e9763653a85e8f139`)*  
**Brief source:** `docs/ai/research/2026-12-17/raw/DOC2_RAW.md` (verbatim, SHA-256 `08eb448c8b48664813d21c420b48e6605439aebf246c52299cff723d51927a4a`)  
**Mode:** **Read-only audit only** — zero production code edited, zero commits, zero pushes, zero PRs in this pass (per owner's explicit study-first directive).

> **Why this report lives in `docs/ai/research/2026-12-17/` instead of the proposed "docs/ai-ecosystem-audit.md" path:**  
> Document 2 §9 specifies using a location consistent with existing repository structure. Per `CLAUDE.md` and `docs/REGISTRY.toml`, dated audit/research records live in dated subdirectories (e.g. `docs/ai/research/2026-11-27/`) and are registered as `T3` records, and the owner requested writing each topic down separately.

---

## Companion Files (One Topic per File)

| File | Document 2 Sections Covered | Status |
|---|---|---|
| `raw/DOC2_RAW.md` | Verbatim copy of Document 2 brief (§1–§11) | Complete (`773` lines, `29,767` bytes) |
| `DOC1_00_INDEX_AND_BOUNDARIES.md` | Document 1 (9 drafts) boundaries & compaction disclosure | Complete (structural/verified only) |
| `DOC1_01_REPO_AUDIT_TOPICS.md` | Document 1 topic-by-topic audit (`T-01`–`T-23`) | Complete (read-only) |
| `DOC2_00_MASTER_REPORT_AND_CHECKLIST.md` | **This file** — §9 A, B, E, F, G, H, I + §10 checklist | Complete (read-only pass) |
| `DOC2_01_PHASE1_ACCESS_AND_REPOS.md` | Phase 1 — Repo access, git state, Crunchies & sibling repos, deps | Complete |
| `DOC2_02_PHASE2_INSTRUCTIONS_AND_DOCS.md` | Phase 2 — Instruction precedence, doc inventory, 8 conflicts | Complete |
| `DOC2_03_PHASE3_ARCHITECTURE_MAPS.md` | Phase 3 — 6 required diagrams + component status table | Complete |
| `DOC2_04_AI_ORCHESTRATION_TOOLS_CHAT.md` | §5.1–§5.4 & §5.10 — Ecosystem, orchestration, prompts/memory, tools/MCP, chat UI | Complete |
| `DOC2_05_DATA_ML_RISK_EXECUTION.md` | §5.5–§5.9 — Market data, ML lifecycle, decisions, risk, execution | Complete |
| `DOC2_06_SECURITY_RELIABILITY_TESTS.md` | §5.11–§5.13 & §6 — Cross-repo, security, reliability, checks run | Complete |
| `DOC2_07_FINDINGS_AND_FIX_PLAN.md` | §7 & §9D — Findings `F-01`–`F-18` (12-field schema) + prioritized plan | Complete |

---

## A. Executive Summary

- **Overall state:** `HOPEFX-AI-TRADING` is a mature, extensively guarded **paper-active** Python/FastAPI + React/Vite trading platform for XAUUSD with real fail-closed safety machinery (`ToolBus`, `core/live_order_gate.py`, `execution/order_gate.py`, `ai/gateway/`, `invariants/`, 49 gates verified able to fail via `scripts/gate_evidence.py`, 60 linear Alembic migrations, zero circular imports across 595 guarded modules). However, it carries **significant disconnected/duplicate code**, **two real bugs caught directly by this audit**, **an unreachable sibling-repo boundary**, **a quarantined/stale ML model**, and **several instruction-file contradictions**.
- **Most important findings** (full 12-field records in `DOC2_07_FINDINGS_AND_FIX_PLAN.md`):
  1. **Cross-repo blocked (`F-01`, `Blocked`):** Only `HACKLOVE340/HOPEFX-AI-TRADING` is accessible under the current GitHub token. **Crunchies** has **zero** references in the repo (only `.vscode/extensions.json:20` `"42crunch.vscode-openapi"`). Two real companion repos were discovered in code/docs — `HACKLOVE340/hopefx-ai-job-runner` and `HACKLOVE340/hopefx-ai-execution-kits` — both returned `GraphQL: Resource not accessible by integration (repository)`. A 4th repo was not found.
  2. **Broken wrapper silently swallows failures (`F-02`, High / P1):** `ai/gateway/unified.py:435` calls `ModelRequest(model=provider, ...)` (field `model` does not exist on `ModelRequest`) and `458` calls `gw.stream_sync(model=provider, ...)` without a `ModelRequest`; both exceptions are silently swallowed at `DEBUG`.
  3. **Env-var split breaks device job-runner wiring (`F-03`, High / P1):** `ai/job_runner_client.py:91` (`runner_wiring_from_env()`, called by `api/devices.py:227`) reads `AI_JOB_RUNNER_BASE_URL` (and does not check `AI_JOB_RUNNER_EXPECTED_COMMIT`), whereas `RunnerClient.__init__` (`L278`, called by `api/ai_core_jobs.py`), `.env.example:1584`, `docker-compose.yml:131`, and `deployments/docker-compose.hostinger.yml:121` all use `AI_JOB_RUNNER_URL`. Two tests assert the mismatched `AI_JOB_RUNNER_BASE_URL` name.
  4. **Unwired ungated order-placement classes (`F-04`, Medium / P0-preventive):** `mobile/trading.py:75–125` (`MobileTradingEngine.place_order_async`), `social/copy_trading.py:156` (`CopyTradingEngine.broadcast_trade`), and `social/copy_trading_engine.py:271` (`AdvancedCopyTradingEngine`) call `broker.place_order(...)` directly without `pre_trade_gate` or `engine_order_refusal`. Confirmed **not** used by `mobile/api_v2.py:561` (which delegates to `api.trading.place_mobile_order`) and `social/__init__.py:20` sets `broker=None`, so none is currently firing live — but they remain loaded-gun modules if wired with a broker. Also check `core/arbitrage/cross_exchange.py:385,402`.
  5. **ML model stale & lacks real-trade edge (`F-05`, High / Owner Decision):** Active `xgb_horizon5_v3` was trained `2026-06-26` (**174 days old** vs. `MODEL_MAX_AGE_DAYS=30`; fail-closed blocked by `_STALE_MODEL_BLOCK=true`). `Gate D` (`ml.verify_model`) failed: `sharpe=0.6822 < 1.0`, `sharpe_gate_passed=False`, and `trade_evidence.json` is `reconstructed_from_oos_probabilities`, not realised trades.
  6. **Invariant mode `monitor` outside `APP_ENV=production` (`F-06`, Medium / P1):** `invariants/enforcement.py:100`, `.env.production.example:212`, `docker-compose.yml:89`, and `deployments/docker-compose.hostinger.yml:82` default `HOPEFX_INVARIANT_MODE=monitor`. `core/startup_factories.py:206–218` calls `sys.exit(1)` when `broker_type != "paper"` **only** when `is_production` is true; in `development`/`staging` it logs a warning and continues.
  7. **Zero live callers of PR `#551` gateway opt-ins & missing multi-turn (`F-07`, Medium / P1):** `0` callers outside `ai/gateway/` & `tests/` pass `system=`, `prompt_cache=`, `thinking_mode=`, `thinking_budget_tokens=`, or `effort=`; only 1 adapter sets `supports_system = True`; `ModelRequest` lacks `messages` and signed `thinking`/`redacted_thinking` pass-back.
  8. **Tool output caps & per-tool timeouts (`F-08`, Medium / P1):** `UserCaller._aget` (`ai/assistant/caller.py:77–80`) caps non-JSON text to `2000` chars, but parsed JSON is uncapped. `ai/tools/bus.py` and `ai/tools/mcp_readonly.py` have no per-tool timeout wrapper for arbitrary handlers, and `mcp_readonly.py:178` returns unbounded `json.dumps(outcome.value)`.
  9. **Frontend iframe without `sandbox` (`F-09`, Medium / P1):** `frontend/src/pages/Academy.tsx:285` renders `<iframe src={ep.video_url}>` with no `sandbox` attribute and no `referrerPolicy`. `GeopoliticalRiskPage.tsx:228–236` sets `sandbox="allow-scripts allow-same-origin allow-popups allow-forms"` (confirm `iframeUrl` is strictly cross-origin).
  10. **Gate A false positive vs. real auth (`F-11`, Low / P2):** `gate_a_auth_coverage.py` failed on `api/ws_live.py:2861` (`create_ws_ticket`), but `_stats_caller()` (`L2279`) returns `api.auth.get_current_user` — so the endpoint **is** authenticated; only the static gate parser misses the helper indirection.
  11. **8 instruction-file conflicts/drifts (`F-12`, Low–Medium / P2)** including ADR 0079/0080 (solo owner live-order self-approval) vs. ADR 0081 D1 (says "non-financial only"), `AGENTS.md` claiming `DRIFT_BLOCK=false` (code is now `true`), stale `.github/copilot-instructions.md`, and 2 pre-existing unregistered docs (`docs/ai/ASSISTANT_LOCAL_MODEL.md`, `docs/decisions/0081-owner-decisions-d1-d7.md`).
  12. **Sandbox git-snapshot state (`F-18`, Info / P1-ops):** Local `HEAD` is `6c00f46` with PR `#551`'s 20 files uncommitted, while `origin/main` is already `fd7b9da` (including PR `#551` merge `bfb3b06`), and remote `refs/heads/arena/7787a2c8-hopefx-ai-trading` no longer exists on `origin`. Reconcile cleanly before pushing any future commit.
- **Work completed:** Full Phase 1–3 and §5.1–§5.13 read-only audit + 20 static gate/script checks (12 PASS, 6 FAIL, 2 TIMEOUT); all artifacts written under `docs/ai/research/2026-12-17/`. Earlier PR `#551` (Steps A–D, Haiku 4.5 pricing, opt-in Anthropic gateway capabilities, `CLAUDE.md` layering) was already merged at `bfb3b06`.
- **Work remaining:** All code/doc fixes (`F-02`–`F-18`), pytest/vitest/ruff/mypy runs (no installed `pytest`, `ruff`, `xgboost`, or frontend `node_modules` after sandbox restart), and cross-repo audits (`F-01`).

---

## B. Scope & Evidence

- **Repository examined:** `HACKLOVE340/HOPEFX-AI-TRADING`, branch `arena/7787a2c8-hopefx-ai-trading`, local HEAD `6c00f4609673d9064f98996f7a65566856bc322d` (with PR `#551` diff applied uncommitted; `origin/main` = `fd7b9da6a8abb81c7a7389269e53ab87a8e92190`).
- **Tools used:** `git`, `gh`, `python3` (`3.11.2`), `read_file`, `write_file`, `bash` (`git grep`, `sed`, `head`, `find`, `ls`, `wc`, `sha256sum`).
- **Areas not accessible / blocked:**
  - `HACKLOVE340/hopefx-ai-job-runner` (GitHub App token returns `Resource not accessible by integration`).
  - `HACKLOVE340/hopefx-ai-execution-kits` (same).
  - Crunchies and any 4th repository (not found in repo references or GitHub listing).
  - Live broker accounts, production VPS/Kubernetes clusters, secret managers, Redis/Postgres runtime instances.
  - Runtime test suites requiring `pytest`, `ruff`, `fastapi`, `numpy`, `xgboost`, or frontend `node_modules` (not installed in the fresh container; `/tmp/hopefx-venv` was cleared on restart).
  - Verbatim text of Document 1 Drafts 1–9 (compacted on Turn 21 before persisting; see `DOC1_00_INDEX_AND_BOUNDARIES.md`).
- Full check commands and outcomes are logged in `DOC2_06_SECURITY_RELIABILITY_TESTS.md`.

---

## C. Current Architecture

See **`DOC2_03_PHASE3_ARCHITECTURE_MAPS.md`** (all 6 required diagrams + component status table) and **`DOC2_04` / `DOC2_05`**.

---

## D. Detailed Findings

See **`DOC2_07_FINDINGS_AND_FIX_PLAN.md`** (`F-01`–`F-18` using the exact 12-field schema + severity scale + cross-reference to `DOC1_01_REPO_AUDIT_TOPICS.md` `T-01`–`T-23`).

---

## E. Implemented Changes

- **In this audit pass:** **None** (documentation-only under `docs/ai/research/2026-12-17/`, untracked, not committed, not pushed).
- **Previously merged in PR `#551` (`bfb3b061ff36a3731564053324afd4b1cfcd1bb2`, 2026-12-17T11:33:13Z):**
  - Haiku 4.5 `PRICING` `(0.80, 4.0)` → `(1.0, 5.0)` + stale docstrings.
  - Opt-in Anthropic gateway `system`, `prompt_cache` (`5m`/`1h`), cache multipliers & audit/OTel GenAI fields, `MAX_TOKENS_CEILING = 128_000`, `thinking_mode` (`adaptive`/`enabled`), `effort` (with `claude-mythos-preview` cap), strict `text_delta` filtering.
  - `CLAUDE.md` layered into `docs/ai/CLAUDE_ROUTING.md` and `docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md`, plus `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md`.

---

## F. Remaining Implementation Plan

See **`DOC2_07_FINDINGS_AND_FIX_PLAN.md` §2** (ordered batches: Batch 1 High-value bug & contract fixes, Batch 2 Hardening & runtime checks, Batch 3 Gateway wiring & owner decisions, Batch 4 Blocked / external).

---

## G. Operational Guidance (Verified from Repo)

- **Bootstrap (one-time):** `python scripts/bootstrap_dev.py` (generates `.env` with random secrets, seeds `superadmin@hopefx.io` / `admin@hopefx.io` / `trader@hopefx.io`, installs pre-commit hooks). Never copy `.env.example` directly.
- **Run API (port 8000):** `python run.py --mode api` (valid modes: `paper | live | api | backtest`). Requires Redis (revocation & lockdown checks fail closed; `api/health.py` returns 503 without Redis).
- **Run frontend dev (port 5173):** `cd frontend && npm ci && npm run dev` (typecheck/build: `npm run typecheck && npm run build`; tests: `npm test`). Note `Dockerfile:10` uses `--legacy-peer-deps` for npm arborist workaround.
- **Run Docker Compose stack:** `docker compose up` (`docker-compose.yml` defines `app`, `trading`, `celery-worker`, `celery-beat`, `postgres`, `redis`, `ollama`, `prometheus`, `alertmanager`, `grafana`, `nginx`, `langfuse-web`, `langfuse-worker`; `data` network is `internal: true`).
- **Key safety env vars (no secret values):**
  - `BROKER_TYPE` (`.env.example:195` = `paper`; `k8s/k8s-configmap.yaml:34` = `oanda`; `deployments/k8s/configmap.yaml:33` = `paper`)
  - `FEATURE_LIVE_TRADING` (`.env.example:502` = `false`)
  - `HOPEFX_INVARIANT_MODE` (code default `monitor`; `k8s/k8s-configmap.yaml:40` & `helm/hopefx/values.yaml:108` = `enforce`)
  - `STALE_MODEL_BLOCK` (`true`), `MODEL_MAX_AGE_DAYS` (`30`), `DRIFT_BLOCK` (`true` at `ml/inference_engine.py:131`)
  - `HOPEFX_LIVE_ORDER_APPROVALS` (`off`), `HOPEFX_SOLO_OWNER_APPROVALS` (`off`)
  - `LLM_CODE_EXECUTION_ENABLED` (`false` at `brain/llm_agent.py:89`)
  - `AI_JOB_RUNNER_URL` / `AI_JOB_RUNNER_SECRET` / `AI_JOB_RUNNER_EXPECTED_COMMIT` (all default empty `""`; see `F-03` for `AI_JOB_RUNNER_BASE_URL` split)
  - `AI_ZERO_RETENTION` (fail-closed routing) · `WS_AUTH_REQUIRED` (`true`) · `REDIS_FORCE_TLS` (`false` default, `true` in prod)
- **Run tests & gates:**
  - `pytest tests/unit/ -m "not slow"` · `pytest -m "not slow and not e2e"`
  - `ruff check .` · `python scripts/ruff_ratchet.py --check` (pinned `ruff==0.16.0`)
  - `python scripts/doc_metrics.py --check` · `python scripts/docs_registry.py --check` · `python scripts/gate_evidence.py --check`
  - Structural gates: `python scripts/ci/gate_*.py`
- **Health, logs & metrics:** `GET /api/health` (and `/ready`), Prometheus (`prometheus.yml`), Alertmanager (`prometheus_alerts.yml`), Grafana (`grafana/`), OTel (`OTEL_SERVICE_NAME=hopefx-trading`), optional Langfuse (`ai/observability/langfuse_integration.py`).
- **Pause / stop trading safely:**
  - `kill_switch.py` supports: `KillSwitch.activate(reason)`, creating `kill_switch.flag` next to `kill_switch.py`, `HOPEFX_KILL_SWITCH=1`, Redis latch, or K8s ConfigMap `hopefx-kill-switch`. Note `kill_switch.py:18` explicitly warns it is a **software** kill switch (pair with broker-level cancel-on-disconnect / network ACL for real money).
  - `execution/order_gate.py:227–234` allows verified `reduce_only` orders capped at `min(requested_qty, abs(held), abs(venue))` to unwind exposure without reversing; `core/live_order_gate.py:28` does not block close paths.
- **Known limitations:** Python must be `>=3.11,<3.13` (`pyproject.toml:35`, `Dockerfile` uses `3.12-slim`); active ML model is stale (174 days) and lacks realised-trade Sharpe `>= 1.0`; external job runner is inert/unaudited until source access is granted.

---

## H. Cross-Repository Status

See **`DOC2_01_PHASE1_ACCESS_AND_REPOS.md`** for full evidence. Summary:

| Repository / Name | Status | Identity / Role | Access |
|---|---|---|---|
| `HACKLOVE340/HOPEFX-AI-TRADING` | `Confirmed` | Primary platform (API, engine, AI, ML, frontend, ops) | `ADMIN` (local clone + `gh`) |
| `HACKLOVE340/hopefx-ai-job-runner` | `Confirmed` (referenced) / `Blocked` | Private execution plane for bounded AI jobs (`ai/job_runner_client.py`) | **Blocked** (`Resource not accessible by integration`) |
| `HACKLOVE340/hopefx-ai-execution-kits` | `Confirmed` (referenced) / `Blocked` | Execution-kit source repo pinned at commit `2412e62056a82a0048049c63861196cc15131621` (`ai/job_runner_client.py:24–25`) | **Blocked** (`Resource not accessible by integration`) |
| **Crunchies** | `Unresolved` | **0 references** in `HOPEFX-AI-TRADING` (only `.vscode/extensions.json:20` `"42crunch.vscode-openapi"`) | Not visible |
| 4th repository | `Unresolved` | Not identified in repo config, workflows, or docs | Not visible |

---

## I. Anthropic-Inspired Patterns (Grounded Only)

*No proprietary Anthropic internals are claimed; every row references public documentation/reports verified on 2026-12-17 in `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md`.*

| Pattern | Public Source | What Source Supports | Application to HOPEFX | Status |
|---|---|---|---|---|
| Prompt caching (`5m`/`1h`) & stable prefix | Anthropic Prompt Caching docs | Explicit breakpoints; `1.25×` 5m / `2×` 1h write; `0.1×` std (`0.05×` Opus/Sonnet 5.5, `0.025×` Fable/Mythos 5.1–5.2) read | Gateway support landed in PR `#551`; wire callers + canonical `sort_keys=True` (`F-07`, `F-13`) | `PARTIAL` |
| Adaptive thinking & signed block pass-back | Anthropic Thinking docs / Draft 9 #36 | Adaptive thinking on 4.6+/5.x; preserve signed `thinking`/`redacted_thinking` inside tool loops | Gateway supports opt-in; add multi-turn `messages` + pass-back before tool-loop thinking (`F-07`) | `PARTIAL` |
| Deterministic retrieval over free-form | *Paving the way for AI agents in biology* (VirBench, `PRIMARY`) | Deterministic tool raised all frontier agents above 90% and shrank variance | Supports HOPEFX's `ToolBus`, closed-registry GenUI cards, and CPU BM25 retrieval | `ALREADY IN REPO` |
| Least-privilege MCP & schema validation | Model Context Protocol spec / Anthropic | JSON-RPC 2.0 `tools`, `resources`, `prompts`; strict validation & timeouts | `ai/tools/mcp_readonly.py` restricts to `READ_ONLY`; add per-tool timeout & output cap (`F-08`) | `PARTIAL` |
| Cross-origin sandboxed UI artifacts | Anthropic Artifacts docs (`claudeusercontent.com`) | Untrusted HTML/JS isolated from host origin & network (`connect-src 'none'`) | `renderText.tsx` is pure React (safe); audit `Academy.tsx:285` & `GeopoliticalRiskPage.tsx:233` (`F-09`) | `PARTIAL` |
| Entropy collapse & cross-dataset validation | *Automated Weak-to-Strong Researcher* (`PRIMARY`) | Parallel runs collapse without diversity; within-domain OOD tricks fail across datasets | Reinforces `ai/swarm/consensus.py` dissent reporting & `Gate M` cross-regime OOS checks | `ALREADY IN REPO` |
| Verification scales with generation | *Working with AI* (Nov 2026) & *Evidence from scaling agents* (Dec 2026, `PRIMARY`) | Output review is the top bottleneck (49 mentions, `SECONDARY`); 100 vs 10 agents ~10× faster at 1.14× output tokens | Reinforces HOPEFX's `gate_evidence.py`, deterministic `verify.py`, and read-only `ai/verification/checker.py` | `ALREADY IN REPO` |
| Binding non-agent bottlenecks | *Can coding agents accelerate social science?* (Dec 7, 2026 RCT, `PRIMARY`) | +14% started projects, null effect on submitted papers/quality due to data/writing bottleneck | Matches HOPEFX `Gate D`/`Gate M`: better agent plumbing does not create trading edge without valid data & signal | `CONFIRMED` |

---

## §10 Completion Criteria Checklist

- [x] Inspected `CLAUDE.md`, `AGENTS.md`, `frontend/src/hub/AGENTS.md`, `.github/copilot-instructions.md`, and `AGENTS-IMPROVEMENT-SPEC.md` (plus `OWNER_DIRECTIVES.md`, `ADR 0081`, `MASTER_OUTSTANDING.md`, `UNFINISHED_WORK.md`).
- [x] Inventoried relevant AI documentation and code (`DOC2_02`, `DOC2_04`, `DOC2_05`).
- [x] Identified and documented blockers for Crunchies and the other repositories (`DOC2_01`).
- [x] Mapped the actual AI, chat, data, risk, and execution flows (`DOC2_03`, 6 diagrams).
- [x] Distinguished working functionality from placeholders and disconnected code (`DOC2_03`–`DOC2_06`).
- [x] Identified and prioritized security and trading-safety issues (`DOC2_07`, `F-01`–`F-18`).
- [x] Implemented feasible, authorized improvements *(Batches 1 & 2 plus discovered pre-existing CI/gate failures applied on 2026-12-17; see remediation summary below and `DOC2_07_FINDINGS_AND_FIX_PLAN.md`)*.
- [x] Added or updated relevant tests *(`tests/unit/test_audit_fixes_2026_12_17.py`, plus updates to `test_devices_operative_api.py`, `operative_surface_contract.test.tsx`, `test_order_route_gate_matrix.py`, `test_gateway_anthropic_capabilities.py`, `test_phase3_observability_and_guardrails.py`, `test_local_ci_supply_chain_job.py`)*.
- [x] Run safe, available static checks, gates, linters, and targeted tests in `/tmp/hopefx-venv` and `frontend/node_modules` and reported real outcomes (including blocked/owner-gated items).
- [x] Produced the complete Markdown report and remaining plan (`DOC2_00`–`DOC2_07`).
- [x] Clearly stated any unverified assumptions and blocked work (`DOC2_00`, `DOC2_01`, `DOC1_00`).
- [x] Reported exact branch (`arena/7787a2c8-hopefx-ai-trading`), commit SHA, and push status in the final turn summary.

---

## §11 Remediation Update (2026-12-17, Batches 1–2 + Pre-Existing CI Fixes)

Executed on branch `arena/7787a2c8-hopefx-ai-trading` (fast-forwarded to `origin/main` at `fd7b9da6` before applying edits; `raw/DOC2_RAW.md` preserved verbatim):

- **Batch 1 & 2 completed:** `F-18` (git fast-forward), `F-02` (`ai/gateway/unified.py` `_generate_external`/`_stream_external` use valid `ModelRequest(role=..., require_durable_audit=False)` and stop swallowing `TypeError`/`ValueError`), `F-03` (`ai/job_runner_client.py::runner_wiring_from_env` unified on `AI_JOB_RUNNER_URL` + `AI_JOB_RUNNER_SECRET` + 40-char `AI_JOB_RUNNER_EXPECTED_COMMIT`), `F-04` (`mobile/trading.py`, `social/copy_trading.py`, `social/copy_trading_engine.py` require an injected `pre_trade_gate` and fail closed; `mobile/trading.py` also awaits `engine_order_refusal` and stops fabricating `order_id`; `social/copy_trading.py` stops unconditionally reporting `"filled"`; `core/arbitrage/cross_exchange.py` was verified to already gate both legs via `PreTradeGate` in `_require_authorization`), `F-08` (`UserCaller._aget` JSON output cap `MAX_RESPONSE_CHARS = 65_536`; `ai/tools/mcp_readonly.py` `MAX_RESULT_CHARS = 65_536` + bounded `DEFAULT_TOOL_TIMEOUT_S = 20.0` wait), `F-09` (`frontend/src/pages/Academy.tsx` adds `sandbox`, `referrerPolicy="no-referrer"`, and cross-origin `https:` validation; `GeopoliticalRiskPage.tsx` enforces cross-origin `https:` validation), `F-10` (`api/trading.py::partial_close_position` no longer blocks on `_check_kill_switch()`, matching `close_position` and `close_all_positions`), `F-11` (`api/ws_live.py::create_ws_ticket` depends directly on `_get_current_user` so Gate A passes), `F-12` (`AGENTS.md` skill/workflow counts updated to 72/23; `ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §6 synced with §7; 14 docs registered in `docs/REGISTRY.toml`; `DOC1_01_REPO_AUDIT_TOPICS.md` & `docs/FRESHNESS_BASELINE.toml` cleaned up), `F-13` (canonical `sort_keys=True` compact JSON in `ai/gateway/adapters.py` for prompt-cache-capable providers), `F-15` (`execution/oms.py` `Order.client_order_id` widened from 8 to 32 hex chars via `uuid.uuid4().hex`), `F-16` (`ai/gateway/genai_semconv.py` mypy `[no-redef]` fixed; confirmed `EVAL_OPERATOR` is never sent to vendors).
- **Pre-existing CI/gate failures fixed:** `scripts/bootstrap_env.py` (`ruff format`), `frontend/src/components/ai/DefensiveIntelligencePanel.tsx` (`--r-control` → `--r-sm`), `package_register.toml` + `docs/architecture/package-ownership.md` (`ml -> ai` for stdlib-only `ai.supply_chain.manifest`), `scripts/ci/gate_e_dead_files.py` (recorded `risk/har_shadow_monitor.py`), `artifacts/requirements_traceability.json` & `docs/TESTING_TRACEABILITY.md` (1546 → 1548), `ml/finetune/assistant_eval_set.json` (rebuilt via `scripts/build_assistant_eval_set.py`), `docs/frontend/CAPABILITY_MAP.md` (regenerated), `docs/ROUTE_AUTH_MATRIX.json` (recorded 4 token-gated POST routes, `GET /kyc` SPA shell, and migrated `/docs`/`/redoc` → `/api/docs`/`/api/redoc` keeping `UNDECIDED` count at 25), `ai/assistant/corpus_pins.toml` (re-approved `document_registry` and `docs/AI_PROVIDER.md`), `docs/decisions/0081-owner-decisions-d1-d7.md` (reformatted to standard ADR headings without altering D1–D7) + `docs/decisions/outcomes/0081.md`, `tests/unit/test_phase3_observability_and_guardrails.py` (`workspace_id` kwarg in monkeypatch), `tests/unit/test_local_ci_supply_chain_job.py` (`-S` so editable installs do not leak `ai`).
- **Owner-gated / blocked (left untouched or unweakened):** `F-01` (private sibling repos blocked), `F-05` & `Gate M` (genuine ML edge failure: ML Sharpe `-0.374` vs `always_long` `1.098` & `rule` `0.227` after 4.11 bps; PSR `0.3310`, DSR `0.7195` over N=86 trials; AUC LB `0.4489`; `test_gate_m_ml_edge_injections.py::test_the_committed_model_gets_the_combined_verdict` still asserts `< floor 0.520` because `ml_acc` is `0.5265` after dropping 813 flat bars — left unweakened for owner review), `F-06` (`HOPEFX_INVARIANT_MODE=monitor`), `F-07` (0 live callers of PR #551 opt-ins), `F-14` (`PRICING` & `anthropic-version: 2023-06-01`), `C-2` / ADR 0081 D1 (`/etc/hopefx/owner_account`), `F-17` (Docker daemon unavailable in sandbox; `mediapipe==0.10.21` conflicts with `numpy>=2` / `protobuf>=5`; `requirements-frameworks.txt` optional owner-gated frameworks beyond `transformers`/`onnxruntime` not installed; `ruff` `0.17.0` in `ci.yml` vs `0.16.0` in `scripts/ruff_ratchet.py`; `requirements-ci.lock.txt` pins `opentelemetry-instrumentation-redis==0.66b2` from `79ac4cc4`).
