# Document 2 — §5.1–§5.4 & §5.10: AI Ecosystem, Orchestration, Context, Tools & Chat UI

**Date:** 2026-12-17 · **Repo & Commit:** `HACKLOVE340/HOPEFX-AI-TRADING` @ `6c00f46` (+ PR `#551` snapshot) · **Mode:** Read-only (no code edited in this pass).

---

## §5.1 AI Ecosystem Inventory

1. **How it currently works:**
   - **LLM providers & gateway (`ai/gateway/`):** `GatewayClient` (`client.py`) routes across chains in `chain.py:62–79` (`reasoning`: `claude-opus-5` → `gpt-5.5` → `gemini-3.1-pro`; `fast`: `claude-sonnet-5` → `claude-haiku-4-5-20251001`), plus local Ollama (`ai/local_model.py`, `LOCAL_MODEL_AUTOSTART=false`, default `LOCAL_MODEL_NAMES=llama3`, `docs/ai/ASSISTANT_LOCAL_MODEL.md`). Includes `breakers.py`, `budget.py`, `budget_store.py`, `credential_guard.py`, `retention.py` (`AI_ZERO_RETENTION=1` fail-closed), `audit.py`, `genai_semconv.py`, `sampling.py`.
   - **ML & RL (`ml/` — 163 `.py` files, `brain/` — 6 `.py` files):** `ml/inference_engine.py`, `ml/saved_models/` (`xgb_horizon5_v3` → `advanced_oos.dc7454d8b0ca.pkl`), `ml/rl_models/nuclear_decision_ppo.zip`, `brain/nuclear_supervisor.py`, `brain/llm_agent.py`.
   - **Agents & orchestration (`ai/agent/`, `ai/departments/`, `ai/council/`, `ai/debate/`, `ai/swarm/`, `ai/improve/`):** `loop.py`, `orchestrator.py` (executes `ai/bus/graph.py` acyclic `TaskGraph`), `ai/council/session.py` (votes on 9 departments), `ai/debate/session.py` (no forced consensus), `ai/improve/{cycle,patcher}.py` (suggestions only).
   - **Tools & MCP (`ai/tools/`, `ai/assistant/`):** `bus.py` (`ToolBus`), `mcp_readonly.py` (JSON-RPC 2.0), `ai/assistant/toolcalling.py`, `ai/assistant/caller.py` (`UserCaller`), `ai/capabilities/` (228 registered AST-checked consumers per `MASTER_OUTSTANDING.md`).
   - **Retrieval & memory (`ai/assistant/`, `ai/memory/`, `ai/knowledge/`, `ai/graph/`):** `retrieval.py` (CPU BM25 via `ai.assistant.knowledge.rank`), `rerank.py`, `semantic.py`; `memory/tiers.py` (5 tiers), `consolidation.py` (Jaccard dedup plan), `procedural.py` (append-only verified SQLite), `sql_backend.py`.
   - **Guardrails & sandboxing (`ai/guardrails/`, `ai/sandbox/`):** `input.py`, `output.py`, `untrusted.py`, `safety_model.py` (`adopt: true, strict: true`), `injection_model.py` (`adopt: true`), `pii_model.py` (`adopt: false`), `guard_model_gate.py` (unwired); `sandbox/runner.py` (subprocess + rlimits + socket block when `net=False`).
   - **Chat & Generative UI (`api/chat.py`, `ai/generative_ui/`, `frontend/src/components/chat/`):** `ui/1.0` (15 typed components, slices 1–2 built, slices 3–5 open).
   - **Optional framework bridges (`ai/frameworks/`):** 18 bridge files (autogen, crewai, dspy, haystack, jax, langchain, langgraph, llamaindex, onnxruntime, openai_agents, ray, semantic_kernel, smolagents, tensorrt, transformers, vllm, wandb) — **not** audited individually for active callers in this pass.
   - **External job runner (`ai/job_runner_client.py`, `api/ai_core_jobs.py`, `api/devices.py`):** inert by default (env empty).
2. **Incomplete / risky / inconsistent:**
   - `ai/gateway/unified.py:435,458` is broken and silently swallows exceptions (`F-02`).
   - PR `#551` opt-in gateway fields (`system`, `prompt_cache`, `thinking_mode`, `thinking_budget_tokens`, `effort`) have **0** live callers (`F-07`).
   - `planner_slot.py`, `tier_router.py`, `escalation.py`, `swarm/consensus.py`, and `guard_model_gate.py` are intentionally unwired.
   - `PRICING` in `ai/gateway/adapters.py:226–235` still over-estimates `claude-opus-5` (`$15/$75` vs `$5/$25`) and `claude-sonnet-5` (`$3/$15` vs `$2/$10`, legacy) (`F-14`).
3. **Best practical improvement:** Fix/remove `unified.py` (`F-02`), wire `supports_system` across adapters before enabling `system=`/`prompt_cache=` in `brain/llm_agent.py` & `api/` callers (`F-07`), and keep unwired modules off unless tied to an explicit owner decision.
4. **Implemented & tested:** None in this pass (PR `#551` already merged `bfb3b06`).
5. **Remaining:** `F-02`, `F-07`, `F-14`, plus verifying whether any of the 18 `ai/frameworks/` bridges are live.

---

## §5.2 LLM Orchestration (10-Step Lifecycle)

1. **How it currently works:**
   - *Entry & Auth:* `api/chat.py:290,685` uses `Depends(ai_quota(feature="chat"))`; conversation/pin/status routes use `Depends(get_current_user)`. `api/ai_core_jobs.py:12` uses `require_role("admin")`.
   - *Context construction:* `ai/context/assembler.py` pins trusted instructions first (`ContextBudgetError` on overflow), fences untrusted items via `ai.guardrails.untrusted.guard`, drops lowest-ranked optional items with recorded reasons.
   - *Model selection:* `GatewayClient` iterates `ai/gateway/chain.py` legs; respects `AI_ZERO_RETENTION`, `supports_system`, `accepts_thinking`, `accepts_effort`, `max_output_tokens`, and local-first/Ollama flags.
   - *Tool selection & auth:* `ai/agent/loop.py:64–65,230–232,278` enforces `max_steps=12`, `max_tool_calls=6`, and one monotonic `deadline`. `ai/tools/bus.py` enforces `ToolPermissionRegistry` → `enforce_agent_action` → atomic approval consumption.
   - *Tool execution:* `ai/assistant/caller.py` (`UserCaller`) runs in-process ASGI `GET` requests carrying the signed-in user's own Bearer token via `ContextVar` (`REQUEST_TIMEOUT_S = 20.0`).
   - *Response handling & validation:* `AnthropicAdapter.stream` filters to `text_delta`; `ai/guardrails/output.py` (`scan_output`) checks for leaks/secrets; `ai/generative_ui/` validates descriptors against a closed registry.
   - *Persistence & audit:* `api/chat.py` persists server conversations & pins; `ai/gateway/audit.py` writes SHA-256 digest-only records; `tiers.end_turn(...)` cleans up working memory in `finally` (`api/chat.py:1042`); `emit_chat_turn_span` emits OTel spans (`ai/assistant/service.py:239`).
   - *Multiple orchestrators?* `ai/agent/loop.py` (chat agentic loop), `ai/agent/orchestrator.py` (DAG over `ai/bus/graph.py`), `ai/orchestration/` (dispatcher), `core/decision/HOPEFXDecisionEngine.py` (trading 5-phase), and `brain/llm_agent.py` (strategy generator). Distinct roles, though overlap between `ai/agent/orchestrator.py` and `ai/orchestration/` wasn't traced line-by-line.
2. **Incomplete / risky / inconsistent:**
   - `stream_sync` buffers via `call_sync()` whenever `thinking_mode`, `effort`, `sampling.is_sampled(request)`, or `require_durable_audit=True` is set.
   - `loop.py:378` explicitly notes Python cannot interrupt an arbitrary synchronous tool handler mid-call; deadline is checked after it returns.
   - `ModelRequest` has no multi-turn `messages` or signed `thinking` / `redacted_thinking` pass-back (`F-07`).
   - Small-model tool-call reliability (`llama3.2:1b`, `qwen2.5-1.5B`) is recorded **UNMEASURED** in `MASTER_OUTSTANDING.md` (previous runs OOM-killed).
3. **Best practical improvement:** Add timeout boundaries where handlers cross I/O, add `messages` + signed thinking pass-back before enabling tool-loop thinking, and keep deterministic GenUI selector until small-model reliability is measured. Do **not** add new multi-agent layers without an eval plan.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-07`, `F-08`, plus line-by-line audit of `ai/assistant/agentic.py` and `ai/orchestration/`.

---

## §5.3 Prompts, Context & Memory

1. **How it currently works:**
   - Trusted-first context assembly (`ai/context/assembler.py`), drop-based pruning (no LLM summarization compaction).
   - Untrusted text fenced by `ai/guardrails/untrusted.py:120–170` (strips zero-width/bidi chars, NFKC-normalizes for regex scan, defangs `<untrusted` / `</untrusted` tags, invokes `injection_model` when adopted).
   - Credential screening runs in `ModelRequest.__post_init__` (`assert_no_credentials`).
   - Five operator memory tiers (`ai/memory/tiers.py`), Jaccard dedup planner (`consolidation.py`), append-only verified SQLite procedural memory (`procedural.py`).
   - CPU offline retrieval via BM25 (`ai/assistant/retrieval.py`).
   - App-level cache (`ai/cache/store.py`) keyed by tool state and operator scope; provider-side prompt caching (`5m`/`1h`) exists in `ai/gateway/adapters.py` (opt-in, unused).
2. **Incomplete / risky / inconsistent:**
   - `ai/gateway/adapters.py:524,540` passes `json=json` to `httpx` without canonical `sort_keys=True` (`F-13`).
   - Static vs. dynamic prompt ordering (e.g. checking whether `datetime.now()` appears before static prefix text in `ai/assistant/service.py`) has not yet been audited line-by-line before enabling `prompt_cache`.
   - `ai/guardrails/pii_model_verdict.json` is `adopt: false` (no active ML PII filter).
   - Static XML fence (`<untrusted>`) rather than per-request random nonce (tags are defanged, so low risk unless parser quirks arise).
   - `ai/assistant/retrieval.py` is BM25-only (no Contextual Retrieval chunk prefixing; verify whether `rerank.py` is wired).
3. **Best practical improvement:** Canonicalize JSON keys (`sort_keys=True`) on cached Anthropic requests (`F-13`), verify static-prefix ordering when wiring `prompt_cache` (`F-07`), and keep drop-based pruning unless long-context overflow actually drops critical state.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-07`, `F-13`, line-by-line check of `ai/assistant/service.py` prompt builders and `ai/memory/` retention.

---

## §5.4 Tools, Permissions & MCP

1. **How it currently works:**
   - `ai/tools/bus.py` enforces `ToolPermissionRegistry` (`ToolRisk`) → `invariants.enforcement.enforce_agent_action` → atomic approval consumption server-side before dispatching any handler.
   - `ai/assistant/caller.py` guarantees a model never supplies, sees, or selects credentials; chat tools execute authenticated `GET` requests as the signed-in user (20s timeout; refuses if no caller bound).
   - `ai/tools/mcp_readonly.py:110–183` exposes a read-only JSON-RPC 2.0 MCP server (`initialize`, notification "notifications/initialized", `ping`, `tools/list` with `inputSchema` & `readOnlyHint: true`, `tools/call`), restricted to `ToolRisk.READ_ONLY`, no-approval, enabled tools routed through `ToolBus.invoke`; handler internals are not leaked on failure.
   - `ai/assistant/toolcalling.py:44–77` defines `ToolSpec` with explicit JSON schemas and `validate_args`.
2. **Incomplete / risky / inconsistent:**
   - `UserCaller._aget` (`caller.py:77–80`) truncates non-JSON text to `2000` chars, **but** parsed JSON bodies have **no** size cap (`F-08`).
   - `ai/tools/mcp_readonly.py:178` returns unbounded `json.dumps(outcome.value, default=str, sort_keys=True)` (`F-08`).
   - `ai/tools/bus.py` and `ai/tools/mcp_readonly.py` have **no** per-tool timeout wrapper for arbitrary/non-HTTP handlers (`F-08`).
   - `ai/assistant/toolcalling.py:74` notes *"Minimal JSON Schema validation: check required fields and types"* (verify nested objects/arrays/enums/`additionalProperties`).
   - `mcp_readonly.py` does not expose MCP resources or prompts (only add if actually needed).
   - Note: complete per-tool catalog across every registered department tool was not enumerated in this pass (check `ai/departments/*.py` and `core/ai_tool_permissions.py` before expanding beyond `READ_ONLY`).
3. **Best practical improvement:** Add explicit byte/char output caps (with truncation marker) on `UserCaller._aget` JSON responses and `mcp_readonly._call`, plus configurable deadline/timeout guidance on `ToolBus` / `mcp_readonly` (`F-08`).
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-08`, plus full per-tool enumeration if ADR 0059/0062 non-financial writes are implemented later.

---

## §5.10 Chat Interface & User Experience

1. **How it currently works:**
   - Frontend: `frontend/src/pages/{AICore,ChatPage}.tsx`, `frontend/src/components/ai/AIChat.tsx`, `frontend/src/components/chat/core/{useChatStream.ts,ChatComposer.tsx,ChatMessageList.tsx,ConversationList.tsx,renderText.tsx,serverHistory.ts,genui/}`.
   - Backend: `api/chat.py:685,1044–1048` streams **`application/x-ndjson`** (not SSE `text/event-stream`) with `Cache-Control: no-cache` and `X-Accel-Buffering: no`, emitting `waiting` frames, text chunks, and a final `done` frame containing `provider`, `model`, `mode`, `grounded`, `notice`, `tools`, `timing`, and `experience_event_id`.
   - `useChatStream.ts` supports streaming with fallback to `send`, user abort (*"Generation stopped by you."*), server refusal reasons, single send/clear lock, optional server history (`serverHistory`), and polls pending replies every 3 s. Refuses the `superadmin` profile until its backend exists.
   - `renderText.tsx` renders only `**bold**`, inline code, and `<br />` as React elements — **no** `dangerouslySetInnerHTML`, **no** raw HTML, **no** external Markdown image rendering (`![](https://...)`), immune to Markdown-image exfiltration. Zero `dangerouslySetInnerHTML` matches across all of `frontend/src/`.
   - `GenUICard.tsx:50–59` renders drilldown links whose `route` is validated server-side via `is_catalogued` (`ai/generative_ui/schema.py:154–157`).
   - `OwnerPageStage.tsx:250–256` embeds the superadmin-only sha256-pinned owner presence world page (`sandbox="allow-scripts allow-same-origin"`, intentional per `frontend/src/hub/AGENTS.md` and `docs/ai/presence/STAGING_THE_OWNER_PAGE.md`).
   - `core/review_surfaces.py:90` sets `img-src 'self' data:; font-src 'self' data:; connect-src 'none';`.
2. **Incomplete / risky / inconsistent:**
   - `frontend/src/pages/Academy.tsx:285` renders `<iframe src={ep.video_url} ...>` with **no `sandbox` attribute** and **no `referrerPolicy`** (`F-09`).
   - `frontend/src/pages/GeopoliticalRiskPage.tsx:228–236` sets `sandbox="allow-scripts allow-same-origin allow-popups allow-forms"` (`referrerPolicy="no-referrer"`) — must confirm `iframeUrl` is strictly cross-origin (`F-09`).
   - No `thinking_delta` UI accordion (0 matches in `frontend/src/`; matches `AnthropicAdapter.stream` filtering to `text_delta`).
   - Pre-existing baseline frontend test failure (`frontend/src/test/design_tokens.test.ts:295` / `DefensiveIntelligencePanel.tsx`, per prior CI triage; could not re-run without frontend `node_modules`).
   - GenUI slices 3–5 (ConfirmationCard / InteractiveForm, floating job panel, backtest/equity cards) remain open (`MASTER_OUTSTANDING.md`).
   - Accessibility, mobile responsiveness, and browser rendering could not be exercised live (no `node_modules` / Playwright).
3. **Best practical improvement:** Validate/allowlist `ep.video_url` and add `sandbox` + `referrerPolicy` on `Academy.tsx:285`, verify `GeopoliticalRiskPage.tsx` `iframeUrl` origin allowlist (`F-09`), and keep `renderText.tsx` dependency-free unless richer Markdown is requested (in which case add sanitization).
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-09`, `F-17` (baseline frontend failure), and runtime browser/vitest verification once `node_modules` is installed.
