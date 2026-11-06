# R-04 audit — AgentOps deep inspection — HOPEFX AI Hub

**Audit scope:** exactly R-04 from `/home/ubuntu/upload/Pasted_content_07.txt` on branch `arena/eeb9ce1b-hopefx-ai-trading`.

**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`

**Audit mode:** read-only. No code, dependency, configuration, or test files were changed. No live trade or provider call was executed.

## Reference identity

The supplied reference index identifies the row as:

- **ID:** R-04
- **Title:** AgentOps deep inspection — HOPEFX AI Hub
- **Local record named by the index:** `docs/ai/research/2026-10-17/deep/04-48.md`
- **Upstream sources named by the index:**
  - `https://github.com/AgentOps-AI/agentops`
  - `https://github.com/AgentOps-AI/agentops-ts`
  - `https://github.com/AgentOps-AI/agentops/blob/f8e907b92dabe47232978023fdcb01e2a7d4b752/examples/openai/openai_example_sync.py`
  - `https://github.com/AgentOps-AI/agentops/blob/f8e907b92dabe47232978023fdcb01e2a7d4b752/pyproject.toml`

Evidence for the identity and URLs is `/home/ubuntu/upload/Pasted_content_07.txt:568-572`. The supplied completion plan requires one evidence-backed row per reference and says a reference is not implemented merely because it appears in documentation (`/home/ubuntu/upload/Pasted_content_08.txt:29-57`).

## Local-record result

The exact local record is **missing from this checkout**. `test -e docs/ai/research/2026-10-17/deep/04-48.md` returned `missing`; `git ls-files 'docs/ai/research/2026-10-17/deep/*'` returned no tracked files. The repository's `docs/ai/research/` directory contains broader research files but not the prescribed R-04 record. Therefore, the reference-specific findings, intended adapter boundary, and license/rights disposition cannot be recovered from the local record. This is a blocker to claiming exact reference parity.

## Capability assessed

Based on the R-04 title and the repository evidence, the relevant capability is **agent/model observability and inspection**: recording model-call metadata without retaining prompts, correlating requests, measuring provider/model latency and fallback attempts, emitting distributed spans, exporting telemetry through OpenTelemetry, and exposing operator-facing health/telemetry surfaces. This is a bounded interpretation; the missing R-04 local record means the precise AgentOps feature subset cannot be established.

The repository has native equivalents and adjacent infrastructure, but no evidence that it implements or embeds AgentOps itself.

## Repository implementation evidence

### Native model-call audit and performance evidence

- `ai/gateway/audit.py` implements append-only model-call records, prompt SHA-256 fingerprints rather than prompt text, correlation IDs, provider attempts, served provider/model, latency, cost, token counts, timing fields, and explicit durable-sink health. The module documents that its in-memory list is only a bounded cache and that durable persistence is only confirmed after an acknowledged sink write.
- `ai/gateway/performance.py` derives provider/model/role profiles, attempt latency, gateway latency, provider-call latency, first-output-chunk timing, output-token rate, fallback counts, and explicit unmeasured reasons from sanitized audit records.
- `api/ai_core.py:834-870` exposes `GET /api/ai-core/telemetry`, combining host/neural/provider and audit-derived readings, with durable snapshot handling. `tests/unit/test_ai_core_surface.py:164-190` checks speed-profile output, prompt non-disclosure, and superadmin-only access.
- `ai/hub/capabilities.py` registers `stack.observability` as “Metrics, logs, traces and audit events” with `ai.gateway.audit` as the implementation path, and maps telemetry capabilities such as `telemetry.latency`, `telemetry.model_availability`, `telemetry.spend`, and `telemetry.no_decorative_values` to repository modules. This is a native capability registry claim, not AgentOps evidence.

### Distributed tracing evidence

- `tracing/setup.py` configures optional OpenTelemetry providers, sampling, OTLP/console-style exporter selection, FastAPI/SQLAlchemy/Redis/aiohttp instrumentation, and W3C trace-context propagation. It returns disabled/failed setup when the SDK or configuration is unavailable.
- `api/tracing.py:1-20,41-85,129-210` provides an OpenTelemetry wrapper, optional OTLP HTTP exporter, service naming, sampling, and a no-op fallback when the SDK is unavailable.
- `api/tracing.py:242-301` defines `TracingMiddleware`, which wraps requests in spans, records request metadata into a process-local ring buffer, and returns `X-Trace-ID` and `X-Span-ID` headers.
- `app.py:460-478` calls `setup_tracing(app)` and installs `TracingMiddleware` at application construction. `.env.example:1185-1205,2040-2045` documents OTEL settings; `requirements.txt:279-294` and `requirements-ci.txt:167-176` declare OpenTelemetry dependencies.
- `api/observability.py:1-30,80-390` defines admin-gated metrics, traces, alerts, services, and latency-histogram endpoints with explicit measured/unavailable/unmeasured states and no-zero-sentinel behavior.
- `frontend/src/pages/Observability.tsx` consumes `/api/observability/metrics`, `/services`, and `/alerts`, refreshes every 15 seconds, exposes degraded telemetry states, and renders the engine grid in the page shell. `frontend/src/hooks/useApi.ts:1205-1213` also declares client methods for `/traces` and `/latency-histogram`.

### Authorization and tests

- `ai/policy/roles.py:101-108` classifies `ai_core_telemetry` as view-only.
- `tests/unit/test_api_tracing.py` covers no-op tracing behavior, trace/span ID shape and uniqueness, middleware response headers, span buffering, duration recording, ring-buffer cap, and request naming. These are unit/component-style static test definitions; they do not prove a live collector or AgentOps backend.
- `tests/unit/test_tracing_setup_paths.py` covers disabled setup, missing SDK behavior, and idempotent provider/instrumentation setup.
- `tests/unit/test_ai_core_surface.py:44-190` covers route classification, authorization, prompt non-disclosure, telemetry speed profiles, and presence evidence.
- `frontend/src/test/telemetry_contract.test.ts` covers unavailable-vs-measured values and zero-sentinel scrubbing. `frontend/src/test/observability_is_one_page.test.tsx` covers the page composition and placement of the engine grid.

## Route findings

- The AI Core telemetry route is `/api/ai-core/telemetry`, defined in `api/ai_core.py:834` and tested in `tests/unit/test_ai_core_surface.py`.
- The operator observability routes are `/api/observability/traces`, `/metrics`, `/alerts`, `/services`, and `/latency-histogram`, defined in `api/observability.py:138-390`; the frontend route is `/observability`, registered in `frontend/src/App.tsx:710` and gated with `adminOnly`.
- The dedicated tracing router declares `/api/tracing/config`, `/api/tracing/spans`, and `/api/tracing/test` in `api/tracing.py:410-528`. Repository search found no `include_router` registration for `api.tracing.router`; `app.py` installs only `TracingMiddleware` (`app.py:469-478`). Therefore those route handlers exist in source but are not evidenced as reachable through the application route table. The middleware's in-process ring buffer is nevertheless installed by `app.py`.
- The frontend's observability page does not call the tracing-router endpoints directly. It calls the `/api/observability/*` methods through `observabilityApi`.

## Dependency and configuration findings

- No tracked repository file contains `agentops`, `agentops-ai`, `agentops_ts`, or `agentops-ts` according to `git grep`.
- `pyproject.toml` delegates dependencies to `requirements.txt:68-70`; neither manifest declares AgentOps. `requirements.txt` declares OpenTelemetry, Prometheus, and structlog-related infrastructure but no AgentOps package.
- OTEL configuration is environment-dependent. `.env.example` sets `OTEL_ENABLED=false` in the later runtime block, while `tracing/setup.py` defaults tracing off outside production; no collector endpoint or live exporter health was verified in this audit.
- No live provider, collector, AgentOps workspace, or telemetry backend was contacted. No runtime canary was run.

## Assessment

**Status: `partial`.** The repository implements a substantial native observability/tracing and model-call audit capability that overlaps the likely operational purpose of AgentOps. It does not implement AgentOps integration: there is no AgentOps dependency, import, adapter, configuration, route, or explicit upstream-derived adapter. The exact R-04 local record is also missing, preventing a precise comparison against the reference's intended scope. The unmounted `/api/tracing/*` router is an additional completeness gap.

**Verification level: `static`.** Conclusions are based on repository paths, source inspection, manifest/config inspection, and existing test definitions. The focused tests were inspected but not executed; no integration, collector, AgentOps, provider, or live-canary evidence exists in this audit.

## Missing work and blockers

1. Restore or provide the exact local record `docs/ai/research/2026-10-17/deep/04-48.md`, including its capability findings and license/rights disposition.
2. Decide and document whether R-04 is informative only or whether HOPEFX requires a bounded AgentOps adapter. Do not label native OpenTelemetry as AgentOps equivalence without that decision.
3. If AgentOps is required, add a reviewed/pinned dependency and adapter with explicit initialization, session/trace/span mapping, prompt-redaction policy, authorization, failure behavior, provider/runtime requirements, and tests. No such adapter is present now.
4. Mount or remove the dedicated tracing router (api/tracing.py); if it is intended to be operational, add route registration and authorization/integration tests for `/api/tracing/config`, `/spans`, and `/test`. Current evidence only proves middleware installation and standalone router definitions.
5. Run the focused Python and frontend tests in an environment with declared dependencies, then record results. Existing test files are not execution evidence.
6. Run a non-trading observability canary against a real collector/provider only if credentials and infrastructure are intentionally supplied; verify trace export, correlation, latency, fallback, durable audit acknowledgment, and failure visibility. No such runtime evidence is available here.

## Structured row

The machine-readable row returned with this report uses the exact fields required by the shared schema and cites the same evidence.
