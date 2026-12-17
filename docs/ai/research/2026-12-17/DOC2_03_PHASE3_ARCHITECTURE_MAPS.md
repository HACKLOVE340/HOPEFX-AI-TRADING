# Document 2 — Phase 3: Evidence-Backed System Architecture Maps (6 Views)

**Date:** 2026-12-17 · **Basis:** Direct inspection of `HACKLOVE340/HOPEFX-AI-TRADING` (`6c00f46` + PR `#551` snapshot). Unverified/blocked links are explicitly marked.

---

## 1. Repository Relationship Map

```mermaid
graph LR
  PRIMARY["HACKLOVE340/HOPEFX-AI-TRADING<br/>(CONFIRMED · ADMIN · primary)"]
  RUNNER["HACKLOVE340/hopefx-ai-job-runner<br/>(REFERENCED · BLOCKED 403/integration)"]
  KITS["HACKLOVE340/hopefx-ai-execution-kits<br/>(REFERENCED · BLOCKED · pin 2412e620...)"]
  GHCR["ghcr.io/hacklove340/hopefx-api<br/>(CONFIRMED · release.yml)"]
  CRUNCH["Crunchies<br/>(UNRESOLVED · 0 repo refs)"]
  FOURTH["4th repository<br/>(UNRESOLVED · not found)"]

  PRIMARY -. "ai/job_runner_client.py<br/>HMAC-SHA256 + X-Runner-Secret<br/>(INERT: env empty by default)" .-> RUNNER
  RUNNER -. "runs pinned kits<br/>(UNVERIFIED: no source access)" .-> KITS
  PRIMARY -->|"release.yml builds & pushes"| GHCR
  PRIMARY -.-x|"no evidence"| CRUNCH
  PRIMARY -.-x|"no evidence"| FOURTH
```

---

## 2. Runtime Component Diagram

```mermaid
graph TB
  SPA["React/Vite SPA (frontend/)<br/>AI Core · ChatPage · Trading · Academy"]
  NGINX["nginx / Caddy reverse proxy"]
  API["FastAPI app (app.py / api/server.py :8000)<br/>core/router_registry.py · core/middleware.py"]
  ENGINE["Standalone Trading Engine<br/>(hopefx_engine.py / run.py)"]
  CELERY["celery-worker & celery-beat<br/>(celery_app.py)"]
  PG["PostgreSQL (data network)<br/>60 Alembic migrations"]
  REDIS["Redis (data network)<br/>auth revocation · lockdown · kill switch · cache"]
  OLLAMA["Ollama (optional local LLM)"]
  OBS["Prometheus · Alertmanager · Grafana · Langfuse"]

  SPA --> NGINX --> API
  API --> PG
  API --> REDIS
  API -. "local-first / opt-in" .-> OLLAMA
  ENGINE --> PG
  ENGINE --> REDIS
  CELERY --> PG
  CELERY --> REDIS
  API --> OBS
```

---

## 3. Data-Flow Diagram (Source → Execution → Reconciliation → UI)

```mermaid
flowchart LR
  SRC["Feeds: data/ (streaming)<br/>data_layer/ (access) · market_data/"]
  FEAT["data_layer/orchestrator.py<br/>& data_layer/quality/engine.py"]
  STRAT["strategies/strategy_brain.py<br/>(consensus)"]
  ML["ml/inference_engine.py<br/>(BLOCKED: xgb_horizon5_v3 174d stale)"]
  DEC["core/decision/HOPEFXDecisionEngine.py<br/>(5-phase pipeline)"]
  GATE["Risk & Gates:<br/>kill_switch · risk/gatekeeper · risk/manager<br/>execution/order_gate (reduce_only)<br/>invariants/enforcement · core/live_order_gate"]
  OMS["execution/oms.py · smart_router · fix_router<br/>(OrderStatus + client_order_id)"]
  BRK["brokers/ (paper default · oanda · ibkr · mt5)<br/>BrokerOutcomeUnknown on uncertain errors"]
  REC["core/position_reconciler.py<br/>& ai/ledger/ + forensics/replay.py"]
  UI["api/ws_live.py + REST + SPA UI"]

  SRC --> FEAT --> STRAT --> DEC
  FEAT --> ML -. "when fresh & Gate D/M pass" .-> DEC
  DEC --> GATE -->|"approved"| OMS --> BRK --> REC --> UI
  GATE -->|"refused (fail-closed)"| UI
```

---

## 4. AI / Agent Interaction Diagram

```mermaid
flowchart TB
  USER["Authenticated User / Superadmin<br/>(api/chat.py · api/ai_core*.py · api/brain.py)"]
  QUOTA["ai_quota / get_current_user / require_role"]
  GUARD_IN["ai/guardrails/input.py<br/>(safety_model_verdict: adopt=true)"]
  SVC["ai/assistant/service.py + agentic.py<br/>(LLMAgent backend='gateway')"]
  LOOP["ai/agent/loop.py<br/>(max_steps=12, max_tool_calls=6, deadline)"]
  BUS["ai/tools/bus.py (ToolBus)<br/>ToolPermissionRegistry → enforce_agent_action → approval"]
  CALLER["ai/assistant/caller.py (UserCaller)<br/>in-process ASGI GET w/ user's own JWT (20s)"]
  CTX["ai/context/assembler.py + ai/guardrails/untrusted.py<br/>(injection_model_verdict: adopt=true)"]
  MEM["ai/memory/{tiers,store,consolidation,procedural}.py"]
  GW["ai/gateway/client.py (GatewayClient)<br/>cache · budget hold/settle · breakers · retention · audit"]
  VEND["Anthropic / OpenAI / Gemini / Ollama<br/>(supports_system=True on Anthropic only)"]
  GENUI["ai/generative_ui/ (ui/1.0 closed registry)<br/>+ api/chat.py application/x-ndjson stream"]
  GUARD_OUT["ai/guardrails/output.py (scan_output)"]

  USER --> QUOTA --> GUARD_IN --> SVC
  SVC --> LOOP --> BUS --> CALLER -->|"reads authenticated API routes"| SVC
  SVC --> CTX
  SVC --> MEM
  SVC -->|"brain/llm_agent.py ModelRequest"| GW --> VEND
  GW --> GUARD_OUT --> GENUI --> USER
```

---

## 5. Deployment Diagram (from `docker-compose.yml`, `k8s/`, `helm/`)

```mermaid
graph TB
  subgraph Public["External / Ingress"]
    INET["Clients (HTTPS / WSS)"]
    BRK_EXT["Broker APIs (when BROKER_TYPE != paper)"]
    LLM_EXT["Hosted LLM APIs (opt-in egress policy)"]
  end
  subgraph DefaultNet["Docker network: default (or K8s pod net + NetworkPolicy)"]
    PROXY["nginx / Caddy / K8s Ingress"]
    APP["app (FastAPI :8000)"]
    TRD["trading worker"]
    CW["celery-worker / celery-beat"]
    OL["ollama (optional)"]
    MON["prometheus / alertmanager / grafana / langfuse"]
  end
  subgraph DataNet["Docker network: data (internal: true — no external route)"]
    PG["postgres (postgres_data)"]
    RD["redis (redis_data)"]
  end
  subgraph Unbuilt["External Runner (NOT in Compose — BLOCKED)"]
    JR["hopefx-ai-job-runner<br/>(AI_JOB_RUNNER_URL empty)"]
  end

  INET --> PROXY --> APP
  APP --> PG & RD & OL & MON
  TRD --> PG & RD
  CW --> PG & RD
  APP -.-> LLM_EXT
  TRD -.-> BRK_EXT
  APP -.-x JR
```

---

## 6. Trust-Boundary Diagram

```mermaid
flowchart LR
  subgraph TB1["Untrusted: External & Browser"]
    EXT_USER["Browser / Mobile Client"]
    EXT_DATA["Market feeds · News · Web · Uploaded images"]
    EXT_LLM["External LLM Responses / Tool Args"]
    EXT_IFRAME["Academy.tsx video_url iframe (NO sandbox!)<br/>GeopoliticalRiskPage iframe"]
  end
  subgraph TB2["Auth & Sanitization Boundary"]
    AUTH["JWT + Redis revocation + 2FA + ai_quota"]
    FENCE["untrusted.guard() (strip invisible, NFKC, defang)<br/>input.py + output.py + credential_guard"]
    GENUI_VAL["GenUI closed registry + is_catalogued(route)"]
  end
  subgraph TB3["Trusted App Control Plane"]
    FASTAPI["FastAPI + ToolBus + UserCaller (no model creds)"]
    SAND["ai/sandbox/runner.py (subprocess+rlimits, net=False)"]
    OWNER["OwnerPageStage (superadmin, sha256-pinned)"]
  end
  subgraph TB4["Money-Moving Boundary (Fail-Closed)"]
    RISK["KillSwitch · PreTradeGate · Invariants · EngineLimits"]
    BROKER["Broker Adapter (paper default)"]
  end

  EXT_USER --> AUTH --> FASTAPI
  EXT_DATA --> FENCE --> FASTAPI
  EXT_LLM --> FENCE
  EXT_LLM --> GENUI_VAL --> EXT_USER
  FASTAPI --> SAND
  FASTAPI --> RISK --> BROKER
  OWNER --- FASTAPI
  EXT_IFRAME -.-x|"verify origin/sandbox"| EXT_USER
```

---

## 7. Component Status Table (Selected Key Components)

| Component | Path | Status | Evidence |
|---|---|---|---|
| FastAPI server & router registry | `app.py`, `api/server.py`, `core/router_registry.py` | **Active** | Entry point, mounts routers + `mobile/api_v2.py` |
| Gateway client & Anthropic adapter | `ai/gateway/{client,adapters,audit,genai_semconv}.py` | **Active** *(new opt-ins unused)* | Called by `brain/llm_agent.py`, `api/brain.py`, etc.; 0 callers pass `system`/`prompt_cache`/`thinking_mode`/`effort` |
| Unified gateway wrapper | `ai/gateway/unified.py` | **Broken / Unverified callers** | `L435` `ModelRequest(model=...)` & `L458` `stream_sync(model=...)` fail and are swallowed |
| Assistant chat & NDJSON stream | `api/chat.py`, `ai/assistant/service.py`, `useChatStream.ts` | **Active** | Authenticated endpoints; `application/x-ndjson` stream; `user` profile only (`superadmin` refused) |
| Generative UI (`ui/1.0`) | `ai/generative_ui/`, `frontend/.../chat/core/genui/` | **Active (slices 1–2)** | 15 typed components, closed registry; slices 3–5 open (`MASTER_OUTSTANDING.md`) |
| Agent loop & ToolBus | `ai/agent/loop.py`, `ai/tools/bus.py` | **Active** | Bounded steps/calls/deadline; `READ_ONLY` chat tools via `UserCaller` |
| Read-only MCP JSON-RPC | `ai/tools/mcp_readonly.py` | **Active / Implemented** | `initialize`, `ping`, `tools/list`, `tools/call`; no `resources/*`/`prompts/*` |
| External AI job runner bridge | `ai/job_runner_client.py`, `api/ai_core_jobs.py`, `api/devices.py` | **Inert (env empty) + Env-var mismatch** | `L91` reads `AI_JOB_RUNNER_BASE_URL` vs `L278` `AI_JOB_RUNNER_URL`; runner source blocked |
| Planner slot / tier router / escalation / swarm consensus | `ai/gateway/{planner_slot,tier_router,escalation}.py`, `ai/swarm/consensus.py` | **Unused (unwired)** | Docstrings & gap map confirm intentionally unwired |
| Guardrail models (`safety`, `injection`, `pii`) | `ai/guardrails/*_model.py` + `*_verdict.json` | **Partial (`adopt: true` ×2, `false` ×1)** | `safety` & `injection` `adopt: true`; `pii` `adopt: false`; `guard_model_gate.py` unwired |
| ML inference engine (`xgb_horizon5_v3`) | `ml/inference_engine.py`, `ml/saved_models/registry.json` | **Blocked (stale + no edge)** | `trained_at: 2026-06-26` (174d > 30d); `Gate D` fails (`sharpe=0.6822`) |
| Mobile API v2 orders | `mobile/api_v2.py:561` | **Active** | Delegates to `api.trading.place_mobile_order` (market-only, gated) |
| `MobileTradingEngine` / `CopyTradingEngine` / `AdvancedCopyTradingEngine` | `mobile/trading.py`, `social/copy_trading*.py` | **Unused / Disconnected (ungated)** | Not wired to `api_v2.py`; `social/__init__.py:20` sets `broker=None`; direct `broker.place_order` |
| `risk/har_shadow_monitor.py` | `risk/har_shadow_monitor.py` | **Unused (dead file)** | Flagged by `Gate E` |
| Standalone LLM strategy `exec()` | `brain/llm_agent.py:89,593` | **Disabled by default** | `LLM_CODE_EXECUTION_ENABLED=false` |
| Sandboxed superadmin terminal | `docs/security/TERMINAL_DESIGN.md` | **Design only (unbuilt)** | `OWNER_DIRECTIVES.md` #14 (ADR 0065/0067) |
