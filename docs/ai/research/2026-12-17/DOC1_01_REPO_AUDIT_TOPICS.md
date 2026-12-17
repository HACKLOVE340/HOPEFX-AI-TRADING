# HOPEFX-AI-TRADING — Verified Read-Only Audit by Topic (`T-01`–`T-23`)

**Date:** 2026-12-17 · **Repo HEAD:** `27ed978` (PR `#551` merged into `main` at `bfb3b06`) · **Status:** Read-only audit (**no production code edited, no commits, no PRs**) · **Waiting on:** Document 2 (and optional verbatim Document 1 files)

> Every single file path, line number, and behavior below was verified directly via `read_file`, `sed`, `head`, or `git grep` on 2026-12-17, or read directly from `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md`. Nothing here is guessed from memory.
>
> **Note:** Checklists in Drafts 2–8 whose verbatim bullet text was lost to Turn 21 compaction will be appended line-by-line once Document 1 is attached as a file or sent in 1–2-draft chunks, and merged with Document 2 before any fixes begin.

**Status labels:**
- `DONE (PR #551)` — merged in PR `#551` (`bfb3b06`)
- `ALREADY IN REPO` — verified present in the codebase
- `PARTIAL` — exists, exact place where it stops is recorded
- `OPEN — NEEDS FIX` — missing or broken in the live repo
- `OWNER DECISION` — needs explicit owner approval before changing
- `OPEN — BASELINE CI` — pre-existing CI failure outside Document 1 scope
- `OUT OF SCOPE` — requires frontier model weights / GPU clusters / unrelated domains

---

## Track A — LLM Gateway, Pricing & Anthropic API

### T-01 — Opt-in `system`, prompt cache (`5m`/`1h`), cache multipliers & `128_000` ceiling
- **Status:** `DONE (PR #551)`
- **Files:** `ai/gateway/{adapters,client,sampling,audit,genai_semconv}.py`
- **Verified state:** Added optional `system` (credential-checked, SHA-256 in `_cache_state` & optional `system_sha256` audit digest, counted in `_hold_paid_attempt`, fail-closed via `supports_system`), `prompt_cache` (`"5m"`/`"1h"`), `cache_read_tokens` / `cache_creation_tokens` parsing + multipliers (`0.1×` std, `0.05×` Opus/Sonnet 5.5, `0.025×` Fable/Mythos 5.1–5.2; `1.25×` 5m / `2.0×` 1h writes), OTel GenAI `cache_read`/`cache_write` + summed `gen_ai.usage.input_tokens`, `MAX_TOKENS_CEILING = 128_000`, `claude-haiku-4-5-20251001` PRICING `(1.0, 5.0)`, and `text_delta` filtering in `AnthropicAdapter.stream`.

### T-02 — Opt-in adaptive/enabled thinking, `effort` & streaming buffering
- **Status:** `PARTIAL`
- **Files:** `ai/gateway/{adapters,client,sampling}.py`
- **Verified state:** Gateway supports `thinking_mode` (`"adaptive"`/`"enabled"` + `thinking_budget_tokens`), `effort` (`"low"`–`"max"`), and per-model `accepts_thinking` / `accepts_effort` / `max_output_tokens` (including `claude-mythos-preview` fixed in `27ed978`).
- **Where HOPEFX stops:**
  1. `stream_sync` buffers via `call_sync()` when `thinking_mode is not None` or `effort is not None` (so thinking is not streamed incrementally).
  2. No production caller passes `thinking_mode`, `thinking_budget_tokens`, or `effort` (verified by `git grep`).
  3. No typed handling of Anthropic `thinking_delta` / `redacted_thinking` / `pause_turn` stream events.

### T-03 — Multi-turn `messages` & signed `thinking` / `redacted_thinking` pass-back
- **Status:** `OPEN — NEEDS FIX` *(required before using thinking inside tool-use loops)*
- **Files:** `ai/gateway/client.py:210–264`, `ai/gateway/adapters.py`, `ai/assistant/agentic.py:22`
- **Verified state:** `ModelRequest` (`client.py:210–264`) accepts only `prompt: str` and `system: str` — there is **no** `messages` list and **no** storage/pass-back of signed `thinking` or `redacted_thinking` blocks. `ai/assistant/agentic.py:22` also notes the gateway speaks text to every vendor.

### T-04 — Wire `system` + `prompt_cache` into live callers (and check prompt ordering)
- **Status:** `OPEN — NEEDS FIX`
- **Files:** `brain/llm_agent.py:1470,1590`, `ai/improve/patcher.py:214`, `api/ai_core_actions.py:126`, `api/brain.py:1094`, `api/admin_jobs.py:861`, `api/safe_agent_platform.py:600`, `ai/vision/{detect,providers}.py`, `ai/evals/{runner,hcb/runner}.py`
- **Verified state:** `git grep` across `*.py` outside `ai/gateway/`, `tests/`, `scripts/` returned **0 callers** of `prompt_cache`, `thinking_mode`, `thinking_budget_tokens`, `.effort`, `cache_read_tokens`, `cache_creation_tokens`, or `system_sha256`, and **0** `ModelRequest(...)` callers in `ai/`, `api/`, `brain/` pass `system=` or `effort=`.
- **Where HOPEFX stops:** None of the opt-in PR `#551` caching/system features are used in production yet. Note: because `client.py:675,984` skips legs without `supports_system = True`, passing `system=` before T-06 would drop non-Anthropic fallback legs. Also audit whether `ai/assistant/service.py` places dynamic timestamps before static prompt text (not yet inspected line-by-line).

### T-05 — Canonical JSON serialization (`sort_keys=True`) on Anthropic requests
- **Status:** `PARTIAL`
- **Files:** `ai/gateway/adapters.py:524,540`, `ai/cache/store.py`
- **Verified state:**
  - `ai/cache/store.py` (app-level response cache) is already keyed by tool state and operator scope (`ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §6).
  - `ai/gateway/adapters.py:524,540` sends requests via `client.stream("POST", url, headers=headers, json=json, ...)` and `client.post(..., json=json, ...)` without canonical `json.dumps(..., sort_keys=True)` serialization (relevant once structured tool dicts/blocks are cached across calls).

### T-06 — `supports_system` on non-Anthropic adapters, `anthropic-version`, & `PRICING` catalogue
- **Status:** `OWNER DECISION` / `PARTIAL`
- **Files:** `ai/gateway/adapters.py:226–235, 495, 656, 674, 764, 821`, `docs/ai/MODEL_CATALOGUE.md`, `ai/gateway/chain.py:62–79`
- **Verified state:**
  1. Only one adapter sets `supports_system = True` (`adapters.py:656`); base default is `False` (`adapters.py:495`).
  2. `anthropic-version` is hardcoded to `"2023-06-01"` at `adapters.py:674, 764, 821` (note: Anthropic `2026-10-21` removes `temperature`/`top_p`/`top_k` → HTTP 400).
  3. `PRICING` (`adapters.py:226–235`) still holds `claude-opus-5: (15.0, 75.0)` (live docs `$5/$25`), `claude-sonnet-5: (3.0, 15.0)` (live docs `$2/$10`, marked legacy), `gpt-5.5: (10.0, 30.0)`, `gemini-3.1-pro: (2.50, 10.0)`, `gemini-3.5-flash: (0.30, 2.50)`, `text-embedding-3-large: (0.13, 0.0)`, `gemini-embedding: (0.15, 0.0)`. Changing `DEFAULT_CHAINS` or lowering `PRICING` needs owner approval.

### T-07 — Bonus bug: `ai/gateway/unified.py` passes invalid `ModelRequest` / `stream_sync` kwargs
- **Status:** `OPEN — NEEDS FIX` *(discovered during read-only audit; not in Document 1)*
- **Files:** `ai/gateway/unified.py:435–466`, `ai/gateway/client.py:210`
- **Verified state:**
  - `unified.py:435–442` (`_call_external`) calls `ModelRequest(model=provider, prompt=prompt, max_tokens=max_tokens, temperature=temperature, require_durable_audit=False)` — `ModelRequest` has **no** `model` field, so this raises `TypeError`, silently swallowed by `except Exception` at line 449 (returns `None`).
  - `unified.py:458–464` (`_stream_external`) calls `gw.stream_sync(model=provider, prompt=prompt, max_tokens=max_tokens, temperature=temperature, operator="unified_gateway")` without wrapping in `ModelRequest` — silently swallowed by `except Exception` at line 465.
  - Check whether `unified.py` has any active callers or tests before deciding whether to fix or remove dead code.

### T-08 — Pre-existing `mypy` `[no-redef]` in `ai/gateway/genai_semconv.py:27`
- **Status:** `PARTIAL`
- **Files:** `ai/gateway/genai_semconv.py:27`, `ai/gateway/{audit,retention}.py`
- **Verified state:** `audit.py` is digest-only with durable sink; `retention.py` fails closed on `AI_ZERO_RETENTION=1`. `mypy` on `genai_semconv.py:27` reports a pre-existing `[no-redef]`.

---

## Track B — Context, Memory, Agents, Tools & MCP

### T-09 — Tool-output size caps & context compaction
- **Status:** `PARTIAL`
- **Files:** `ai/context/assembler.py:9`, `ai/assistant/caller.py:77–80`, `ai/tools/mcp_readonly.py:178`
- **Verified state:**
  - `assembler.py` keeps trusted instructions first, never truncates them (`ContextBudgetError`), fences untrusted items, and performs drop-based pruning (no LLM summarization compaction module).
  - **Where HOPEFX stops:** `UserCaller._aget` (`caller.py:77–80`) truncates non-JSON text to `response.text[:2000]`, **but** parsed `response.json()` bodies have **no** size cap. `mcp_readonly._call` (`mcp_readonly.py:178`) calls `json.dumps(outcome.value, default=str, sort_keys=True)` with **no** output size cap.

### T-10 — Agent loop caps, DAG orchestration & unwired planner/routing/consensus modules
- **Status:** `PARTIAL` / `OWNER DECISION`
- **Files:** `ai/agent/{loop,orchestrator}.py`, `ai/bus/graph.py`, `ai/gateway/{planner_slot,tier_router,task_routing,escalation}.py`, `ai/swarm/consensus.py`
- **Verified state:**
  - `loop.py:64–65, 230–232, 278` enforces `max_steps = 12`, `max_tool_calls = 6`, and a single monotonic `deadline`.
  - `orchestrator.py` delegates acyclic ordering to `ai/bus/graph.py`.
  - **Where HOPEFX stops:** `planner_slot.py`, `tier_router.py` (docstring: *"Not wired into chat"*), `escalation.py` (gated on `TIER_ESCALATION_ENABLED="true"`), and `swarm/consensus.py` (docstring: *"Not wired to trading"*) remain unwired.

### T-11 — `ToolBus` permission/invariant gate & credential isolation
- **Status:** `ALREADY IN REPO`
- **Files:** `ai/tools/bus.py:1–35, 199–203`, `ai/assistant/caller.py`
- **Verified state:** `ToolBus.invoke` runs `ToolPermissionRegistry` (`ToolRisk`), `invariants.enforcement.enforce_agent_action`, and atomic approval consumption in order. `UserCaller` binds the signed-in user's token per turn via `ContextVar` so the model never supplies or sees credentials.

### T-12 — Per-tool timeouts, schema validation & MCP surface
- **Status:** `PARTIAL`
- **Files:** `ai/tools/bus.py`, `ai/tools/mcp_readonly.py:110–183`, `ai/assistant/caller.py:39`, `ai/assistant/toolcalling.py:74`
- **Verified state:**
  - `mcp_readonly.py` implements JSON-RPC 2.0 `initialize`, "notifications/initialized", `ping`, `tools/list` (`inputSchema`), `tools/call` over `ToolRisk.READ_ONLY` tools via `bus.invoke`.
  - `UserCaller` enforces `REQUEST_TIMEOUT_S = 20.0` for in-process HTTP calls.
  - **Where HOPEFX stops:**
    1. `ai/tools/bus.py` and `ai/tools/mcp_readonly.py` have **no** per-tool timeout wrapper for arbitrary/non-HTTP synchronous handlers (and `loop.py:378` notes synchronous Python code cannot be interrupted by a deadline without handler opt-in).
    2. `mcp_readonly._call` (`L178`) has **no** output size cap (see T-09).
    3. `mcp_readonly.py` does not implement `resources/*` or `prompts/*` (only needed if exposing those surfaces).
    4. `ai/assistant/toolcalling.py:74` comments `# Minimal JSON Schema validation: check required fields and types` (audit nested validation if needed).

### T-13 — Memory tiers & CPU retrieval
- **Status:** `PARTIAL`
- **Files:** `ai/memory/{tiers,consolidation,procedural}.py`, `ai/assistant/retrieval.py`
- **Verified state:** Five operator memory tiers (`tiers.py`), Jaccard near-duplicate consolidation planner (`consolidation.py`), and append-only verified SQLite procedural memory (`procedural.py`) exist. `ai/assistant/retrieval.py` uses BM25 (`ai.assistant.knowledge.rank`); contextual chunk prefixing (Contextual Retrieval) was not checked/implemented yet.

---

## Track C — Guardrails, Prompt Injection & Sandbox

### T-14 — Guardrail classifiers & `*_verdict.json` adoption state
- **Status:** `PARTIAL` *(also corrects stale wording in gap map §6)*
- **Files:** `ai/guardrails/{input,untrusted,safety_model,injection_model,pii_model,guard_model_gate}.py`, `ai/guardrails/{safety,injection,pii}_model_verdict.json`
- **Verified state:**
  - `safety_model_verdict.json`: `"adopt": true, "strict": true` — imported in `ai/guardrails/input.py:58` (and surfaced in `api/chat.py:1306,1311`).
  - `injection_model_verdict.json`: `"adopt": true, "threshold": 0.5` — imported in `ai/guardrails/untrusted.py:174`.
  - `pii_model_verdict.json`: `"adopt": false, "threshold": 0.5` (off).
  - `guard_model_gate.py`: unwired on the chat path (no imports found by `git grep`).
  - *(Note: `ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §6 wrote "Only deterministic heuristics run live" — inspect `input.py` & `safety_model.py` closely before editing to confirm runtime behavior when model weights are/aren't present, and update that sentence if inaccurate.)*

### T-15 — Untrusted-content fencing
- **Status:** `ALREADY IN REPO` *(worth checking against random-nonce option)*
- **Files:** `ai/guardrails/untrusted.py:120–170`
- **Verified state:** Strips zero-width and bidi characters (`strip_invisible`), NFKC-normalizes for heuristic scan, and defangs `<untrusted` / `</untrusted` tags (`_FENCE_TAG`) before wrapping via `_fence_block(..., kind="untrusted")`.

### T-16 — Subprocess sandbox & `ai/improve`
- **Status:** `PARTIAL`
- **Files:** `ai/sandbox/runner.py:18,72,153,194,260–269`, `ai/improve/{cycle,patcher}.py`, `ai/verification/checker.py`
- **Verified state:** `sandbox/runner.py` uses an isolated subprocess with scrubbed env, disposable cwd, rlimits, socket block when `net=False`, and wall-clock timeout with kill (`reason_codes=("timeout",)`). Not a VM/microVM boundary. `ai/improve/patcher.py` only writes suggestions and calls `scan_output(text)` (`L228–232`). Whether `ai/improve/cycle.py` hashes test files before/after or uses `git worktree` has **not** been inspected yet.

---

## Track D — Evals, Red Team & Trading Authority

### T-17 — Evals, reasoning verification & eval-env labeling
- **Status:** `PARTIAL`
- **Files:** `ai/evals/{eval_power,gate,reasoning_eval,fairness,runner,candor_reference}.py`, `ai/evals/hcb/runner.py:319`, `ai/inference/verify.py`
- **Verified state:** `eval_power.py` (Wald CI, MDE, McNemar, Holm), `gate.py`, `reasoning_eval.py` (flags `"lucky"` passes), `fairness.py` (demographic parity / disparate impact / equal opportunity), and `inference/verify.py` (answer-key-blind) exist. Note: `candor_reference.py` is the BetterUp CANDOR conversational reply-gap corpus for voice turn-timing (not an honesty benchmark). `evals/runner.py:76` and `hcb/runner.py:319` pass `EVAL_ROLE` / `EVAL_OPERATOR` — confirm these are audit-only and do not leak to vendors.

### T-18 — Red-team independence, authority ladder & debate
- **Status:** `ALREADY IN REPO` *(audit details once Doc 1/2 checklists are merged)*
- **Files:** `ai/redteam/{independence,acceptance_gates,isolation,sandbox,framework_mapping}.py`, `ai/authority/{ladder,live_order_queue,order_approval,engine_limits,solo_owner}.py`, `ai/debate/session.py`
- **Verified state:** `debate/session.py` enforces *"Do not force artificial consensus."* `redteam/independence.py` enforces structural reviewer independence. `invariants/` + `forensics/replay.py` exist.

---

## Track E — Frontend, Streaming UI & Iframes

### T-19 — Typed SSE streaming (no `thinking_delta` UI yet)
- **Status:** `PARTIAL`
- **Files:** `ai/gateway/adapters.py`, `frontend/src/`, `core/`
- **Verified state:** `git grep` for `thinking_delta|antArtifact` in `frontend/src/` and `core/` returned **0 matches**. `AnthropicAdapter.stream` filters to `text_delta` only (no thinking accordion in UI; see also T-02).

### T-20 — Frontend `<iframe>` sandboxing, CSP & `dangerouslySetInnerHTML`
- **Status:** `OPEN — NEEDS FIX` *(audit & tighten)*
- **Files:** `frontend/src/pages/Academy.tsx:285`, `frontend/src/pages/GeopoliticalRiskPage.tsx:228–236`, `frontend/src/hub/stage/OwnerPageStage.tsx:250–256`, `core/review_surfaces.py:90`, `core/middleware.py:83,133`, `frontend/package.json`
- **Verified state:**
  1. `Academy.tsx:285`: `<iframe src={ep.video_url} title={ep.title} allow="..." allowFullScreen>` — **no `sandbox` attribute** and **no `referrerPolicy`**; audit `ep.video_url` validation/allowlisting.
  2. `GeopoliticalRiskPage.tsx:228–236`: `<iframe src={iframeUrl} sandbox="allow-scripts allow-same-origin allow-popups allow-forms" loading="lazy" referrerPolicy="no-referrer" />` — audit `iframeUrl` origin (confirm strictly cross-origin, never same-origin).
  3. `OwnerPageStage.tsx:250–256`: `sandbox="allow-scripts allow-same-origin"` — documented/intentional in `docs/ai/presence/STAGING_THE_OWNER_PAGE.md` for the scoped service worker (per gap map §6).
  4. Good news: **0** `dangerouslySetInnerHTML` and **0** `DOMPurify` matches in `frontend/src/` and `core/`; `core/review_surfaces.py:90` sets `img-src 'self' data:; font-src 'self' data:; connect-src 'none';`. `frontend/package.json` has `lucide-react` and `zustand` (no `markdown`, `marked`, `purify`, `virtual`, `pdf`, `babel`, `highlight`, `prism`, `shiki`, `recharts`, or `mermaid` packages).

---

## Track F — Docs, Baseline CI & Out of Scope

### T-21 — `CLAUDE.md` layering
- **Status:** `DONE (PR #551)`
- **Files:** `CLAUDE.md` (683L), `docs/ai/CLAUDE_ROUTING.md` (191L), `docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md` (1,591L), `docs/REGISTRY.toml`

### T-22 — Gap-map §6 stale wording & registering `docs/ai/research/2026-12-17/`
- **Status:** `OPEN — NEEDS FIX`
- **Files:** `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` (§6), `docs/REGISTRY.toml`
- **Verified state:**
  - Gap map §6 still describes `CLAUDE.md` as `2,368 lines / 280,565 bytes` (before Step D), `ModelRequest` as lacking `system`/`prompt_cache`/`thinking` (before Step C), `MAX_TOKENS_CEILING = 2048` (before Step C), and says *"Only deterministic heuristics run live"* for guardrails (needs verification against `safety_model_verdict.json` / `injection_model_verdict.json` `adopt: true`).
  - Files under `docs/ai/research/2026-12-17/` are currently **untracked and unregistered** in `docs/REGISTRY.toml` (register before committing so `scripts/docs_registry.py --check` stays green).

### T-23 — Pre-existing baseline CI failures & Out-of-Scope items
- **Status:** `OPEN — BASELINE CI` / `OUT OF SCOPE`
- **Baseline CI (untouched across PRs; wait for owner scope):** `scripts/bootstrap_env.py:180` (`ruff 0.17.0` format), `frontend/src/test/design_tokens.test.ts:295` / `DefensiveIntelligencePanel.tsx`, Gate A (`api/ws_live.py:2861`), Gate E (`risk/har_shadow_monitor.py`), Gate M, package ownership (`ml/__init__.py:308`).
- **Out of scope (no frontier weights hosted):** Pre-training clusters, µP, custom Triton/FlashAttention/SAE kernels, PagedAttention, `W' = P_perp W`, HSM weight sharding, CBRN/DeFi/wet-lab programs.
