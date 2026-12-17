# Document 2 — §5.11–§5.13 & §6: Cross-Repo, Security, Reliability & Checks Run

**Date:** 2026-12-17 · **Repo & Commit:** `HACKLOVE340/HOPEFX-AI-TRADING` @ `6c00f46` (+ PR `#551` snapshot) · **Mode:** Read-only.

---

## §5.11 Cross-Repository Integration

1. **How it currently works:**
   - Only one explicit cross-repo integration contract exists in code: `ai/job_runner_client.py`, bridging to private `HACKLOVE340/hopefx-ai-job-runner` (execution plane) running kits from `HACKLOVE340/hopefx-ai-execution-kits` (pinned at `SOURCE_REVISION = 2412e62056a82a0048049c63861196cc15131621`, `SOURCE_TREE_SHA256 = bf916e61...`, 4 kits: `report:v1.0.0`, `backtest:v1.0.0`, `walk_forward:v1.0.0`, `monte_carlo:v1.0.0`, plus legacy `test_suite`, `docs_check`).
   - Auth/signing: HMAC-SHA256 over canonical `sort_keys=True` JSON payload + `X-Runner-Secret` header; requires 40-char lowercase hex `AI_JOB_RUNNER_EXPECTED_COMMIT` (`L72–75,286`). Inert by default (all env vars empty in `.env.example:1584–1586` and `docker-compose.yml:131–133`).
   - **Crunchies** and a **4th repository** were **not found** anywhere in the repo (only `.vscode/extensions.json:20` `"42crunch.vscode-openapi"`).
2. **Incomplete / risky / inconsistent:**
   - **Confirmed env-var mismatch inside `ai/job_runner_client.py` (`F-03`):**
     - `runner_wiring_from_env()` (`L91`, called by `api/devices.py:227,315`) reads **`AI_JOB_RUNNER_BASE_URL`** and `AI_JOB_RUNNER_SECRET` — and ignores `AI_JOB_RUNNER_EXPECTED_COMMIT`!
     - `RunnerClient.__init__()` (`L278`, called by `api/ai_core_jobs.py:19,35`) reads **`AI_JOB_RUNNER_URL`**, `AI_JOB_RUNNER_SECRET`, and `AI_JOB_RUNNER_EXPECTED_COMMIT`.
     - `.env.example:1584`, `docker-compose.yml:131`, and `deployments/docker-compose.hostinger.yml:121` all declare **`AI_JOB_RUNNER_URL`** (0 occurrences of `AI_JOB_RUNNER_BASE_URL` in any env/compose file).
     - Two tests lock in the mismatch: `tests/unit/test_devices_operative_api.py:255` and `frontend/src/test/operative_surface_contract.test.tsx:90,245` assert `AI_JOB_RUNNER_BASE_URL`.
     - Result: configuring `AI_JOB_RUNNER_URL` per docs leaves `api/devices.py` returning `RefusingExecutor`, while configuring `AI_JOB_RUNNER_BASE_URL` leaves `api/ai_core_jobs.py` returning `503 not configured`.
   - **Source blocked (`F-01`):** Both `HACKLOVE340/hopefx-ai-job-runner` and `HACKLOVE340/hopefx-ai-execution-kits` return `GraphQL: Resource not accessible by integration (repository)`. Sibling contract tests skip when `RUNNER_ROOT` is absent (`artifacts/test_quality_audit.json:11467–11468`).
3. **Best practical improvement:** Keep the runner disabled/inert until source access is granted. Once approved, unify `runner_wiring_from_env()` on `AI_JOB_RUNNER_URL` (and include `AI_JOB_RUNNER_EXPECTED_COMMIT` check) + update the two tests (`F-03`). Do **not** add guessed Compose services/ports/images.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-01`, `F-03`.

---

## §5.12 Security & Privacy

1. **How it currently works:**
   - **Secrets & credentials:** `.env` and `WORDMAP.json` gitignored; `k8s/k8s-secrets.yaml` is a placeholder template (`L1–10`, recommends External Secrets / Sealed Secrets / Vault); `prop_firm_mode.json` tracked with placeholders only (not inspected line-by-line in this pass); `.secrets.baseline` + `detect-secrets` configured. No active secrets were discovered in files read in this pass.
   - **Auth & WS:** JWT auth + fail-closed Redis revocation/lockdown; `WS_AUTH_REQUIRED=true`; `api/ws_live.py:2861` (`create_ws_ticket`) issues single-use 30s WS tickets behind `Depends(_stats_caller())`, which returns `api.auth.get_current_user` (`L2279–2283`) — **authenticated** (despite Gate A's static flag; see `F-11`).
   - **LLM code execution:** `brain/llm_agent.py:89,593` gates `_compile_strategy` OFF by default (`LLM_CODE_EXECUTION_ENABLED=false`). Note the comment at `L82–87`: when enabled, `ai/sandbox` only smoke-tests instantiation; the parent process re-imports and `exec()`s in-process relying solely on an AST denylist (vulnerable to dunder-traversal escapes).
   - **Network isolation:** `docker-compose.yml:786–788` defines `data` network with `internal: true` (isolates Postgres and Redis). `k8s/network-policy.yaml` exists. *(Note: `AI_CONCERNS_AUDIT.md:488` from 2026-10-10 is outdated on this point.)*
   - **Prompt injection & guardrails:** `ai/guardrails/untrusted.py` strips invisible/bidi chars, NFKC-normalizes, defangs `<untrusted>` tags, and runs `injection_model` (`adopt: true`). `input.py:58` runs `safety_model` (`adopt: true, strict: true`). `ModelRequest.__post_init__` checks `assert_no_credentials`. `ai/gateway/audit.py` is digest-only (no raw prompts).
   - **Camera consent:** Owner Directive #20 flagged hardcoded `{ consented: true }` at `VisualIntelligenceWorkspaces.tsx:156`; `git grep` shows **no** `consented: true` there now (only `frontend/src/hub/useHandGestures.ts:81` inside a post-consent constructor, plus unit tests).
   - **Frontend XSS / CSP:** `0` `dangerouslySetInnerHTML` matches; `renderText.tsx` emits React elements only; `core/review_surfaces.py:90` sets `connect-src 'none'`; `core/middleware.py:133` sets `connect-src` from `ALLOWED_ORIGINS`; GenUI drilldowns validated via `is_catalogued`.
   - **Supply chain:** `ai/supply_chain/{sbom,manifest,pickle_scan}.py`, `security-scan.yml` (`pip-audit`, `bandit`, `detect-secrets`), `codeql.yml`, `fortify.yml`, `codacy.yml`, `.trivyignore*`, `Gate K` (lockfile consistency passed).
2. **Incomplete / risky / inconsistent:**
   - `frontend/src/pages/Academy.tsx:285` `<iframe src={ep.video_url}>` has **no `sandbox`** and **no `referrerPolicy`**; `GeopoliticalRiskPage.tsx:233` uses `allow-scripts allow-same-origin allow-popups allow-forms` (`F-09`).
   - `AGENTS.md:290` overstates `brain/llm_agent.py` as sandboxed in a subprocess (`F-12` / `C-8`).
   - `ai/guardrails/pii_model_verdict.json` is `adopt: false`; `guard_model_gate.py` is unwired (`F-16`).
   - `Gate A` fails on `api/ws_live.py:2861` because of `_stats_caller()` indirection (`F-11`).
   - `k8s/k8s-secrets.yaml` contents beyond line 10 and `prop_firm_mode.json` were not scanned in this pass (`detect-secrets` not installed in fresh sandbox).
3. **Best practical improvement:** Fix `Academy.tsx:285` / verify `GeopoliticalRiskPage.tsx` (`F-09`), fix Gate A vs. `create_ws_ticket` (`F-11`), clarify `AGENTS.md:290` (`F-12`), and never set `LLM_CODE_EXECUTION_ENABLED=true` on a host holding broker/DB secrets.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-09`, `F-11`, `F-12`, `F-16`, plus running `detect-secrets` / `bandit` once tooling is installed.

---

## §5.13 Reliability, Performance & Observability

1. **How it currently works:**
   - Health & readiness: `api/health.py`, `core/health.py` (fail-closed 503 when Redis is down per `MASTER_OUTSTANDING.md`), `heartbeat_monitor.py`, `health_check_service.py`.
   - Resilience: `ai/gateway/breakers.py`, `execution/broker_circuit_breaker.py`, `resilience/`, `rate_limiting/`.
   - Observability: Prometheus (`prometheus.yml`, `prometheus_alerts.yml`), Grafana (`grafana/`), OTel (`ai/gateway/genai_semconv.py`, `tracing/`), Langfuse (`docker-compose.yml:729,751`), `hopefx_observability.py`, `ai/observability/`.
   - LLM calls are **not** inside `execution/order_gate.py` or `execution/oms.py` (deterministic execution path).
2. **Incomplete / risky / inconsistent:**
   - `ai/gateway/unified.py:435,458` silently swallows exceptions at `DEBUG` (`F-02`).
   - No per-tool timeout wrapper in `ai/tools/bus.py` / `mcp_readonly.py` (`F-08`).
   - Pre-existing `mypy` `[no-redef]` at `ai/gateway/genai_semconv.py:27` (`T-08`).
   - `scripts/backlog_report.py` timed out at 30s and `scripts/verify_skill_claims.py` timed out at 20s in this sandbox.
   - No live latency / queue-depth / restart-recovery benchmarks were run (offline sandbox).
3. **Best practical improvement:** Eliminate silent exception swallowing in `unified.py` (`F-02`), add tool timeouts/caps (`F-08`), keep LLM calls off the hot order-execution path.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-02`, `F-08`, plus live metrics/load profiling in a running stack.

---

## §6. Checks Executed in This Pass (Real Commands & Outcomes)

**Environment:** System interpreter `3.11.2` (`Dockerfile` targets `3.12`), `node`/`npm` present at `/usr/local/bin/`. **Not installed** (cleared on sandbox restart): `pytest`, `ruff`, `mypy`, `detect-secrets`, `bandit`, `fastapi`, `numpy`, `xgboost`, and frontend `node_modules`.

| Command | Outcome | Exit | Exact Measured Output / Reason |
|---|---|---|---|
| `python3 scripts/doc_metrics.py --check` | **PASSED** | `0` | `14 living documents · 56 stated figures · 0 drifted` |
| `python3 scripts/gate_evidence.py --check` | **PASSED** | `0` | `49 gates · 49 proven able to fail · 0 unproven` |
| `python3 scripts/ci/gate_b_env_consistency.py` | **PASSED** | `0` | `all 65 docker-compose env vars have .env.example entries (1034 total)` |
| `python3 scripts/ci/gate_c_docker_compose.py` | **PASSED** | `0` | `docker-compose.yml structural validation OK` |
| `python3 scripts/ci/gate_f_doc_consistency.py` | **PASSED** | `0` | `checked 3 docs, no violations` |
| `python3 scripts/ci/gate_g_import_discipline.py` | **PASSED** | `0` | `checked 15 packages, no new legacy imports` |
| `python3 scripts/ci/gate_h_wordmap_schema.py` | **PASSED** | `0` | `8 categories, 44 keywords, all weights in [0.0, 10.0]` |
| `python3 scripts/ci/gate_i_migration_chain.py` | **PASSED** | `0` | `60 migrations form a valid linear chain (1b0666c43575 → 84b09a0e15f5)` |
| `python3 scripts/ci/gate_j_circular_imports.py` | **PASSED** | `0` | `no circular imports across 595 modules` |
| `python3 scripts/ci/gate_k_requirements_consistency.py` | **PASSED** | `0` | `requirements.txt (116), requirements.lock (300), requirements-ci.txt (111) consistent` |
| `python3 scripts/ci/gate_l_safety_invariants.py` | **PASSED** | `0` | `8 safety invariant(s) verified` |
| `python3 scripts/ci/gate_broken_imports.py` | **PASSED** | `0` | `no new broken local imports (2 known: kill_switch.py S-38 forward-compat)` |
| `python3 scripts/ci/gate_a_auth_coverage.py` | **FAILED** *(pre-existing)* | `1` | Flags `api/ws_live.py:2861 create_ws_ticket()` — verified authenticated via `_stats_caller()` (`L2279` → `get_current_user`); static parser miss (`F-11`) |
| `python3 scripts/ci/gate_d_model_accuracy.py` | **FAILED** *(expected/substantive)* | `1` | `xgb_horizon5_v3`: `sharpe=0.6822 < 1.0`, `sharpe_gate_passed=False`, `trade_evidence.json` is `reconstructed_from_oos_probabilities` (`F-05`) |
| `python3 scripts/ci/gate_e_dead_files.py` | **FAILED** *(pre-existing)* | `1` | `1 potentially dead file(s): risk/har_shadow_monitor.py` (`F-17`) |
| `python3 scripts/ci/gate_m_ml_edge.py` | **FAILED / BLOCKED** | `1` | `No module named 'xgboost'` (missing dep in sandbox; `F-17`) |
| `python3 scripts/docs_registry.py --check` | **FAILED** | `1` | 13 unregistered (re-run after writing `DOC2_00`–`DOC2_07`): 2 pre-existing (`docs/ai/ASSISTANT_LOCAL_MODEL.md`, `docs/decisions/0081-owner-decisions-d1-d7.md`) + 11 untracked files under `docs/ai/research/2026-12-17/` (`F-12`) |
| `python3 scripts/docs_freshness.py --check` | **FAILED** *(untracked files only)* | `1` | 2 false-positive `stale_path` matches inside our untracked `docs/ai/research/2026-12-17/` files (`DOC1_01_REPO_AUDIT_TOPICS.md:103` and verbatim `raw/DOC2_RAW.md:633`); **0** on all tracked repo docs |
| `python3 scripts/backlog_report.py` | **TIMED OUT** | `timeout` | Exceeded 30s timeout (not re-run unchanged) |
| `python3 scripts/verify_skill_claims.py` | **TIMED OUT** | `124` | Exceeded 20s timeout |
| `pytest`, `ruff`, `mypy`, `detect-secrets`, `bandit`, `npm test` | **BLOCKED (not run)** | — | Not installed in fresh sandbox; **do not report as passed** |
