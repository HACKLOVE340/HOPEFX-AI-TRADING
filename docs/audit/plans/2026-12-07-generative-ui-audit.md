# Generative UI and conversational interface: read-only audit

**Tier:** T3 (dated record) · **Owner:** hacklove340 · **Date:** 2026-12-07 ·
**Base:** `origin/main` at `78c0e080c`

The owner's engineering specification "HOPEFX: AI-Native Conversational
Interface and Generative UI Framework" says in its §20 that the first step is a
read-only audit. This is that audit. It changes no product code.

Every statement below was measured from the code at the base commit, with
`file:line`, unless it says otherwise. Documents are cited only for decisions,
not as evidence that something exists. The section "What could not be verified"
lists everything that was not run.

The specification text itself is not in the repository. Its requirements are
taken from the coordinator's summary. **Its acceptance-test identifiers AC-01
to AC-14 were not available, so §7 maps the first slice onto the named
requirements and does not quote or number AC wording.**

---

## Summary

- A small, **deterministic** form of generative UI already runs in production.
  1. The chat model picks one allow-listed read-only tool.
  2. The server calls the platform's own `GET` route as the signed-in user.
  3. The structured result goes back in the `done` frame and is saved with the message.
  4. The browser renders a fixed card per tool (`frontend/src/components/ai/ChatToolResults.tsx`).

  The model never chooses a component, a layout or an action. That property is
  the right foundation, and the design below keeps it.
- Missing: a typed, versioned UI-description schema; a component registry; a
  validator; a renderer that refuses unknown input; presentation modes beyond
  inline; and a UI-event audit path. Three of the six chat tools render only a
  header today.
- Local models get no constrained decoding: the Ollama request carries no
  `format` or schema. The text tool-call protocol has two paths that show raw
  protocol text to the user (§4). For that reason the design does not let the
  model write UI descriptions at all. The server derives them from validated
  tool results, and every failure falls back to today's plain text.
- Durable progress for floating panels exists in two of the three job systems.
  The AI job runner has a Redis store with leases plus a private WebSocket
  channel. Admin jobs have a SQLite store and an owner lock. AI Core tasks keep
  only finished tasks durable. Progress is a list of step strings everywhere;
  nothing reports a percentage, and none should be invented.
- No path from chat reaches order placement today: the chat caller has only
  `get`, and the chat spec is read-only. The design keeps every action
  non-financial, with actions chosen from a client-side enum and never from a
  URL the model wrote.
- Smallest real first slice: StatusPanel (`platform_status`), MetricCard
  (`risk_status`) and ChartPanel (`market_chart`). All three are existing tools
  with no new spec, no new route and no actions.
- Sandbox code execution from chat (owner decision 2026-12-07) is analysed in §9
  and drafted as **proposed ADR 0074**. Nothing for it is built. Its
  prerequisites are ADR 0064 item 2 (the code-run tool, accepted, not built)
  and the terminal release gates T-01 to T-28 (ADRs 0065, 0067, 0068 and 0070).

---

## 1. What exists today, and what is really wired

| Piece | Where (measured) | Wired? |
|---|---|---|
| Chat core: one stream hook, message list, composer | `frontend/src/components/chat/core/useChatStream.ts`, `ChatMessageList.tsx`, `ChatComposer.tsx` | **Wired.** `/assistant` (`AIChat`) uses it; `/admin/assistant` (`AIAssistantSection.tsx`) has its own panel on the same `/api/chat/stream` (`AIAssistantSection.tsx:724`). |
| Chat transport | `POST /api/chat/stream`, NDJSON over `fetch` (`api/chat.py:563`, read with `response.body.getReader()` at `frontend/src/hooks/useApi.ts:1994`, `:2072`) | **Wired.** It is NDJSON over POST, not SSE. |
| Other transports | WebSocket `api/ws_live.py` with private channels `{"account","equity","risk","positions","alerts","ai_jobs","support_queue"}` (`api/ws_live.py:265-266`); SSE `GET /api/ai-core/tasks/{id}/stream` (`api/ai_core_tasks.py:355`, read by `frontend/src/hub/aiTasks.ts:115`) | **Wired.** |
| Tool loop | `ai/assistant/agentic.py` calls `ai.agent.loop.run_loop` (`ai/agent/loop.py:177`), which keeps READ_ONLY actions only (`loop.py:152`); every call goes through `ToolBus.invoke` (`ai/tools/bus.py:216`) | **Wired** on both chat routes. |
| Chat tools | **Six**, not five: `market_chart`, `risk_status`, `account_balance`, `platform_status`, `recent_incidents`, `internal_research` (`ai/assistant/agentic.py:68-109`; department actions `ai/departments/__init__.py:585-640`, all `ToolRisk.READ_ONLY`). CLAUDE.md's "five" is stale. | **Wired.** |
| How a tool reaches data | `UserCaller.get` only, an in-process HTTP `GET` with the user's own token (`ai/assistant/caller.py:55`). The class has no `post`, `put`, `patch` or `delete`. | **Wired.** |
| Governed chat agent | `ai/agent/specs/chat.py`: `hopefx.assistant.chat`, tier READ_ONLY, tools = `CHAT_TOOLS` (`:43`, `:51-66`), self-registered and approved by a platform constant (`:77-90`) | **Wired.** |
| Agent credentials and A2A | `ai/agent/credentials.py`, `ai/agent/a2a.py` | **Documented, no caller** (CLAUDE.md row; not re-measured here). |
| Structured tool results to the browser | `done` frame `tools` field (CHAT_CONTRACT); saved in `assistant_messages.tools_json` (`database/assistant_models.py:65`, written at `ai/assistant/conversations.py:368`, read back at `:109`) | **Wired.** Results survive reload, inline. |
| Rendered "cards" | `frontend/src/components/ai/ChatToolResults.tsx`, mounted at `ChatMessageList.tsx:129`. Fixed `if` chain on the tool name (`:81-140`): bodies for `market_chart` (sparkline + rows), `risk_status`, `account_balance`. **`platform_status`, `recent_incidents` and `internal_research` render only a header** (the `Body` function returns `null` at `:139`). A failed lookup shows its reason and no numbers (`:83-85`). | **Wired, partial.** This is the existing deterministic "generative UI". |
| Typed tool schemas | `ai/assistant/toolcalling.py` (`ToolSpec` with JSON Schema, `ToolCaller`) | **Not wired.** No production importer; it is cited only as evidence in `ai/governance/gates.py:254` and in its tests. |
| Model-proposed plans | `ai/gateway/planner_slot.py` (frozen `PlanProposal`, dispatch through `GovernedToolset`) | **Not wired** (its own docstring says "Not wired into chat, trading or startup"). |
| Charting | `lightweight-charts` ^5.1.0 (`frontend/package.json:50`), imported in 20 non-test files. No recharts, echarts or plotly. | **Wired** on pages. Chat uses its own SVG sparkline. |
| Reusable display primitives | `frontend/src/components/MetricCard.tsx`, `DataTable.tsx`, `system/Data.tsx` (`MetricStrip`, `KeyValue`, `Tag`), `system/RiskHeadroomPanel.tsx` | **Wired** on pages. `components/workspace/*` are layout prototypes that fetch nothing (`WorkspaceShell.tsx:1-10`). |
| Admin jobs | `api/admin_jobs.py` | **Wired**, superadmin + 2FA. See §3. |
| AI job runner | `ai/jobs/runner.py`, `ai/jobs/store.py`, `ai/jobs/progress.py` | **Wired.** Durable only when `REDIS_URL` is set (`ai/jobs/store.py:447-475`). |
| Presence signals | `GET /api/ai/presence/signals`, `require_role(PRESENCE_ROLE)` (`api/ai_presence_signals.py:186-187`) | **Wired**, superadmin. |
| Capability registry | `ai/hub/capabilities.py` (`Capability` `:64`, `verify` `:3073`) | **Wired** as a self-verifying inventory. It does not hold UI components. |
| Proactive notices | `ai/assistant/proactive.py` (text composed from figures, never generated) | **Wired.** |
| A UI schema, component registry or generative renderer | grep for `ui_schema`, `component_registry`, `generative_ui` and `genui` across `ai/`, `api/`, `core/` and `frontend/src`: nothing (the one hit, `ai/twin/model.py:75`, is an unrelated startup registry) | **Missing.** |
| Raw HTML injection | `dangerouslySetInnerHTML` in non-test `.tsx` files: **0**. Chat text goes through `renderText.tsx`, which handles bold, code and line breaks only and creates no links. | Safe today; this must stay true. |

## 2. Reuse, improve, or build

**Reuse as is**
- Tool selection, `run_loop` and `ToolBus`.
- `UserCaller` (GET-only).
- The read-only chat AgentSpec.
- The `done`-frame `tools` field and `tools_json` persistence.
- `ai.guardrails.untrusted.guard` (`ai/guardrails/untrusted.py:182`) for anything that goes back into a prompt.
- `lightweight-charts`, `MetricCard`, `DataTable` and `KeyValue`.
- The private `ai_jobs` channel and the AI Core task SSE.
- `require_superadmin_2fa` (`api/superadmin/_shared.py:33`) and the step-up routes (`api/superadmin/step_up.py`).
- The route auth matrix (`docs/ROUTE_AUTH_MATRIX.json`).

**Improve**
- `ChatToolResults.tsx`: replace the `if` chain with a registry lookup and give the three header-only tools real bodies.
- The tool-call protocol's two leak paths (§4).
- `AIAssistantSection.tsx` is not on the chat core (CLAUDE.md row). The renderer should live in the core so the admin page gets it through the core, not through a second copy.
- `ensure_chat_agent` approves its own spec with a platform constant. Any widening of the spec (§9) needs a human approver instead.

**Build (missing)**
1. A versioned UI-description schema: `ui/v1`, Pydantic on the server and a hand-written TypeScript type with a validator on the client. The frontend has no `zod` or `ajv` dependency; `zod` is only a transitive dev dependency in `package-lock.json:12187`.
2. A component registry on both sides, keyed by component id, with a props schema per component.
3. A server-side builder that maps a validated tool result to a descriptor.
4. A client renderer that refuses unknown ids, invalid props and unknown actions.
5. A presentation selector (inline, fullscreen, floating, carousel). Today only inline exists.
6. Persistence of workspace state beyond the message: which panels are open and floating.
7. A UI-event audit path. No endpoint records "user opened or confirmed panel X". The decision ledger (`ai/ledger/decisions.py:242`) records model tool decisions only (`agentic.py:202-235`).

## 3. Job state for floating progress panels

The brief said admin jobs keep their state in process memory. **That is out of date**: the MASTER_OUTSTANDING line saying so is struck through (`docs/ai/MASTER_OUTSTANDING.md:3065`).

| System | Live state | Durable state | Multi-worker read | Progress shape |
|---|---|---|---|---|
| Admin jobs (`api/admin_jobs.py`) | `_RUNS` dict (`:343`), output tail in memory | `DurableTaskStore` SQLite file `HOPEFX_ADMIN_JOBS_STORE` (`:385-400`); a dead owner is detected by its `flock` and the run is reported `interrupted`, never resumed | **Yes, on one host.** `GET /runs/{id}` falls back to the recorded run when the run is not in this process (`:783-793`). Not across hosts: the store is a local file. | Status plus an output tail; no steps or percentage |
| AI job runner (`ai/jobs/runner.py`) | In-process jobs | `RedisJobStore` (`ai/jobs/store.py:329`) with a 30 s owner lease and WATCH/MULTI transitions, **only when `REDIS_URL` is set** (`:447-475`); otherwise not durable, and the runner reports that | **Yes**, through Redis leases (`store.py:1-40`) | `JobRecord.progress: list[str]` (`store.py:104`), pushed over the private `ai_jobs` channel (`ai/jobs/progress.py`) |
| AI Core tasks (`api/ai_core_tasks.py`) | `_REGISTRY` in memory, at most 32 | Only **finished** tasks, through `api.db_store` (`:217`, `:230`); an in-flight task is lost on restart, and its docstring says so | No, for in-flight tasks | `steps` streamed as SSE `progress` events (`:355-385`); role `admin` (`:301`) |

**Build before any floating progress panel:**
1. Pick **one** job source per panel kind. The AI job runner with Redis is the only one that is multi-worker and durable while a job runs. Admin jobs are durable per host.
2. A ProgressPanel shows only the states and step strings the source reports, plus `interrupted` and `outcome_unknown`. **No percentage bar unless the job emits a numeric fraction.** None does today, so it shows steps and elapsed time.
3. A deployment without `REDIS_URL` must show "progress is not durable on this deployment" rather than imply that it is.
4. The panel restores from a plain `GET` (job id held in workspace state), so a refresh re-reads it and never re-runs the job.

## 4. Model risk with small local models

**What the gateway routes to**
- Hosted defaults include `anthropic/claude-opus-5`, `openai/gpt-5.5` and others (`ai/gateway/chain.py:61-77`). They are blocked until a superadmin saves the egress policy (`egress_policy_state`, `:183`; `local_only_unsaved`, `:196`).
- So an unconfigured deployment answers with the local leg. Its model is `llm_local_model`, then `OLLAMA_MODEL`, then the first pulled text model, then `llama3` (`:219`, `:320-351`), plus `LOCAL_MODEL_FALLBACKS`, up to 4 legs.
- The owner's GGUF imports are served through Ollama (`scripts/import_unsloth_gguf.py`), so they use the same adapter.

**What the model is asked to do**
- The protocol is text: reply with exactly one `<tool_call>{"tool":…,"params":…}</tool_call>` (`agentic.py:111`, `:122-133`).
- The Ollama request body is `{"model","prompt","stream"}` plus `num_predict` and `num_ctx` options (`ai/gateway/adapters.py:996-1020`). **There is no `format`, JSON schema or grammar.** No adapter in `ai/gateway/` sends one (grep for `format`, `json_schema`, `grammar`, `tool_choice`: no request-body hits). Decoding is not constrained.

**Parser behaviour, run here.** I ran `agentic.parse_tool_call` and `agentic.resolve` on these inputs:

| Input | Result |
|---|---|
| well-formed call | parsed |
| prose followed by a call | parsed |
| single quotes | `malformed` |
| trailing comma | `malformed` |
| unknown tool `place_order` | parsed; `resolve()` returns None, so it is refused before the bus (`agentic.py:349`, `:544`) |
| **call with no closing tag** (as when `num_predict` cuts it) | **`None`**, which is treated as the final answer |
| **call in a fenced json block** | **`None`**, which is treated as the final answer |

**What the user then sees, read from the code (not run end to end)**
- *Unclosed call.* On the buffered path it becomes `turn.final` (`agentic.py:339`), and the cleanup at `:412` cannot match an unclosed tag, so the raw `<tool_call>{…` text is returned. On the stream path the held text starts with the marker and is never emitted inside `consume` (`:474`, `:482`); the planner then emits it whole (`:536`). **The raw protocol text reaches the UI and is saved.**
- *Prose then a call, on the stream path.* The prose makes `direct = True` (`:474-478`), so the rest, including the tag, streams live. The planner treats the turn as answered (`:520-523`), and the final cleanup is skipped because `streamed_final` is set (`:605`). **The tag is shown and saved.** No tool runs; this is a display and honesty defect, not a safety one.
- *Malformed or unknown call.* Refused, recorded as a failed outcome, and the model is asked again; at most 3 tool calls per turn (`:57`).

**Measured reliability of small models:** none. `llama_cpp` is not installed in this environment, no `.gguf` file is on disk, and Ollama is not reachable. CHAT_CONTRACT.md's latency figures are not a tool-format measurement. This is **UNMEASURED** and is the first thing to measure (§7, step 0).

**Design, so a weak model cannot render a broken or unsafe UI**
1. **The model never writes a UI description.** It does what it does today: it chooses one allow-listed tool with typed parameters. The server builds the descriptor from the tool's validated result with a pure function per tool (`ui_for(tool_result) -> UIDescriptor | None`). The `data_source` is the tool's endpoint and the time it was read, which is already in the result (`endpoint`, `status`). A small model can therefore only produce "this tool ran" or "it did not".
2. **Optional presentation hints, validated or dropped.** A later stage may let the model add a hint such as `{"present":"fullscreen"}`. It is parsed by the same strict parser, checked against an enum, and dropped on any error. A dropped hint means the default inline card, never an error.
3. **Constrained decoding where the backend supports it.** Add Ollama `format` (a JSON schema) to the tool-planning call only. The output is still validated server-side; constrained decoding lowers the failure rate but is not the safety control.
4. **Fallback ladder.** On an invalid descriptor, the card is not rendered and the text answer plus a plain key-value view of the tool's numbers is shown. On a failed tool, only the reason is shown, as today. On a failed model, today's offline or retrieval answer is shown. Each fallback is counted (a refusal counter per reason), so a model that keeps failing is visible.
5. **Fix the two leak paths** with fail-first tests:
   - treat an unclosed or fenced call as malformed rather than as an answer;
   - on the stream path, hold back any `<tool_call>` that appears after prose, and strip it before saving.

## 5. Security map

| Control | Where it attaches | Exists? |
|---|---|---|
| Payload validation | Server: Pydantic `UIDescriptor` built from the tool result, before the `done` frame. Client: the validator before render. | To build. |
| Who may call a tool | `ToolBus.invoke` with the AgentSpec allowlist (`agentic.py:_chat_agent_id`) and `run_loop`'s READ_ONLY filter (`loop.py:152`) | Yes |
| Role and plan gating of data | The data route's own dependency, because `UserCaller` calls it as the user; e.g. `/api/trading/risk` is starter (`ROUTE_AUTH_MATRIX.json:873`) and `/api/ml/drift/status` is admin (`:400`) | Yes. A component can never show what its route would refuse. |
| Component-level role gating | The registry entry carries `min_role`; the server omits the descriptor and the client refuses it too | To build |
| Per-user isolation | Conversations and `tools_json` are filtered on the token `sub` (`conversations.py`); the private WS channels go only to their owner (`ws_live.py:265`) | Yes; workspace state must use the same keying |
| Rate limits and quota | `ai_quota(feature="chat")` on both chat routes (`api/chat.py:299`, `:567`); tool data routes keep their own limits through `UserCaller` | Yes |
| Untrusted text | `ToolResult.as_prompt_data` and `guard()` (`untrusted.py:182`); descriptors carry data and never go back into a prompt | Yes |
| Audit | `ToolBus` records every call and refusal, including `handler_failed` (`bus.py:454-468`); tool decisions go to the ledger (`agentic.py:202-235`). Missing: a UI-action record. | Partial |

**Paths from a UI action to order placement**
- Today the chat caller can only `GET` (`caller.py:55`). The chat spec is READ_ONLY. `run_loop` refuses non-READ_ONLY actions. `markets_execution.place_order` is not a chat tool (`agentic.py:33-41`).
- The one mutating path in chat today is `/admin/assistant`'s **user-typed** control phrases: kill switch, pause and resume (`AIAssistantSection.tsx:220-303`). They are parsed by the client, never by the model, and shown on a confirmation card. They call `POST /api/superadmin/engine/*`, which requires superadmin and 2FA (`ROUTE_AUTH_MATRIX.json:2202-2203`), and the card reports only what the server confirms (`:309-334`). This is the pattern a ConfirmationCard should copy.
- **The new risk** is a descriptor whose action carries a URL or method the model chose. The browser's API client holds the user's token, so a generic "call this endpoint" button could reach `POST /api/trading/orders` (`ROUTE_AUTH_MATRIX.json:2293`, trader + KYC).

**How the design closes it**
1. Actions are a **closed enum of action ids**. Each id maps in the client registry to a fixed handler. The descriptor never carries a URL, a method or a body.
2. Slice 1 has no actions. Later actions are non-financial only: navigate to a catalogued page (`ai/assistant/platform_pages.json`), copy, re-run the same read-only tool, open fullscreen.
3. Nothing at `paper_trading`, `live_trading` or `irreversible`, and no order, position, balance, payment, risk-limit or kill-switch change is ever an action id. Those stay on their existing pages and gates (ADR 0062 item 1 excludes them).
4. "Prefill an order ticket" is **excluded**, because a prefilled size is a model-chosen size.
5. A test scans the registry for any action whose handler reaches `tradingApi`, `superadminApi`, or `api.post`/`patch`/`delete`, and fails on a hit.

## 6. Changes required, on the real layout

The specification's `backend/app/...` paths do not exist here. Mapped onto this repository:

| Layer | Change |
|---|---|
| `ai/assistant/` | New `ui_schema.py` (Pydantic `UIDescriptor` v1, component and action enums), `ui_builders.py` (one pure builder per chat tool), and the leak fixes in `agentic.py` |
| `api/chat.py` | Attach `ui` (a list of descriptors) to each tool outcome in the `done` frame; save it with the message. Optionally a later `POST /api/chat/ui-events` (starter, own-`sub` only) for the UI-event audit |
| `database/assistant_models.py` + `alembic/versions/` | Either keep descriptors inside `tools_json` (no migration, recommended for slice 1, because the descriptor is derivable from the saved result) or add a `ui_json` column (one guarded `add_column`). Workspace layout (open and floating panels) needs a small per-user table, or `api.db_store` keyed by `sub`, plus a migration if it is a table |
| `frontend/src/components/chat/core/` | `uiRegistry.ts` (id to component, props validator, `min_role`, allowed presentations), `UIRenderer.tsx` (validate or fall back), and `ChatToolResults.tsx` rewritten on top of it |
| `frontend/src/components/chat/core/` (later) | A presentation shell for fullscreen, floating and carousel, reusing `PageShell` widths. Floating state goes in the persisted store per user (only ids, as chat threads do) |
| `core/ai_tool_permissions.py` | No change for slices 1-2. A code-run tier is §9's question |
| Docs and gates | CHAT_CONTRACT.md (`done` frame `ui`), the route matrix (`--add-new` for any new route), INSTITUTIONAL_PAGE_STANDARD (flow prototype first, directive 5) |

## 7. Safest sequence, with the smallest real slice first

**Step 0 (measure; no product change).** Run the tool protocol against the owner's actual local model on 30 fixed prompts. Record the rate of well-formed calls, malformed calls, unclosed calls (truncation), wrong-tool calls and leaked tags. Without that number every reliability claim here is a guess.

**Step 1: three read-only components on existing tools, inline only, no actions.**

| Component | Tool and route | Role needed by the route |
|---|---|---|
| StatusPanel | `platform_status`, `GET /api/status` | public (`ROUTE_AUTH_MATRIX.json:665`) |
| MetricCard | `risk_status`, `GET /api/trading/risk` | starter (`:873`) |
| ChartPanel | `market_chart` → chart history | as today; must keep the stale-bar warning (`ChatToolResults.tsx:101-105`) |

Each component is reviewable alone. Each renders only through the registry and the validator. Each falls back to text plus key-value rows. None needs a new tool, a spec change, a route or a migration.

**Why model-evaluation cards are step 2, not step 1:** they need a new chat tool (for example over `GET /api/ml/health`, starter, `:405`). That widens `CHAT_TOOLS` and therefore the AgentSpec. `GET /api/ml/drift/status` is admin-only (`:400`), so the component would have to be omitted for most users.

**Requirements step 1 can satisfy** (the AC numbering was not available):
- typed, versioned schema;
- registry of approved components;
- unknown component or invalid schema rejected, with text fallback;
- no model-generated JS or HTML;
- retrieval separate from rendering;
- data traceable to a verified source (endpoint and read time on every card);
- no fabricated data (failed lookup shows its reason only);
- per-user isolation;
- survives refresh (inline, through `tools_json`);
- audit of the tool call (ToolBus and the ledger).

**Not satisfied by step 1:** fullscreen, floating and carousel presentation; ProgressPanel; ConfirmationCard; UI-action audit; workspace layout persistence.

**Tests to write first** (each must fail on the base):
1. An unknown component id renders the text fallback.
2. Invalid props render the fallback.
3. A descriptor carrying a URL or method field is refused.
4. A failed tool renders no numbers.
5. The registry scan finds no mutating handler.
6. `parse_tool_call` rejects unclosed and fenced calls.
7. The stream never emits a tag after prose.
8. A reload re-renders the same cards from `tools_json`.

**Later steps, each separately approved**
- Step 2: ComparisonPanel or MetricCard for model health; DataTable for incidents; ReportViewer for `internal_research` with provenance.
- Step 3: ProgressPanel on the AI job runner (Redis required).
- Step 4: presentation selector (fullscreen and floating) and workspace persistence, behind an approved flow prototype.
- Step 5: non-financial actions (navigate, re-run) with a UI-event audit route.

ConfirmationCard for anything mutating waits for ADR 0062's S1-S3 (step-up, approver fields).

## 8. Risks to existing functionality, and conflicts with open work

**Risks**
- Rewriting `ChatToolResults.tsx` touches every assistant reply. Keep its tests (stale-bar warning, reason-only failure) passing unchanged.
- Changing the `done` frame must be additive (a new `ui` key), because saved conversations and older clients read `tools`.
- The leak fixes change what users see on bad model output. They make it more honest, but tests that pin current text may need updating, and the reason must be stated in the commit.
- `AIAssistantSection.tsx` is a 5,000+ line file that is not on the chat core. Putting the renderer only in the core leaves the admin page without it until that page moves onto the core.

**Open work**
- Chat history (PR #433) is merged on main (`api/chat.py` `attach_experience`, `:211`).
- PRs #434 (arena recovery), #436 (XAUUSD margin), #438 (community chat) and #439 (arena follow-ups) are open. File lists read through the GitHub API on 2026-12-07:
  - none of them touches `api/chat.py`, `ai/assistant/` or `frontend/src/components/chat/`;
  - #438 touches `api/community_chat.py`, a different router;
  - all four touch `ARCHITECTURE.md` and `docs/ai/MASTER_OUTSTANDING.md`, and #434 and #438 touch `CLAUDE.md`. This audit adds one row or section to each, so any conflicts will be textual.
- #434 takes MASTER_OUTSTANDING §A33; this audit adds no `### A<n>.` heading.

## 9. Sandbox code execution from chat

**Owner decision, 2026-12-07** (relayed by the coordinator): once the sandboxed superadmin terminal exists, the chat AI may run code freely inside the sandbox, because the platform is used for research, data analysis, backtests, code drafts and tooling, not only trading. Nothing is built by this audit. The decision is drafted for the owner as **proposed [ADR 0074](../../decisions/0074-chat-ai-may-run-code-in-the-terminal-sandbox.md)**. The next free number was checked across `origin/main` and every local and remote branch; the highest existing is 0073.

### 9.1 Two layers

- **Layer A: the assistant code-run tool, accepted in ADR 0064 item 2 (2026-11-25).**
  - Separate from the terminal, with no network, a scrubbed environment and resource limits.
  - Every run recorded; output fenced through `guard()`.
  - Only through `ToolBus` under an AgentSpec approved by someone other than its owner.
  - No financial tools and no live platform data.
  - A subprocess boundary, not a kernel jail.

  **Not built.** The shared sandbox `ai/sandbox/runner.py` is used by `ai/inference/verify.py:225`, `ai/evals/hcb/scorers.py:128`, `core/strategy_dry_run.py:61` and `ai/redteam/executor.py:375`. No department action, chat tool or AgentSpec registers a code-run tool (grep of `ai/`, `api/`, `core/`).
- **Layer B: the owner's 2026-12-07 decision.** The chat AI may run code freely inside the gVisor terminal sandbox of ADR 0065 once it is built and its gates pass. This reverses ADR 0059 guardrail 4 ("the presence, the chat orchestrator and every AgentSpec are refused at the terminal routes") **for one new superadmin-only spec only**. It does not make Layer A unnecessary: Layer A stays the tool for any user tier and has no terminal dependency.

**The walls.** The coordinator's first note said "separate VM". That was superseded by **ADR 0065** (accepted): ONE VPS, gVisor `runsc` with `--network=none`, the runner unit masked, the flag off. ADR 0065 replaced ADR 0059 guardrail 1 and ADR 0060 answer 3 in part. ADR 0070 adds that a **second VM is required before live trading**, not before the terminal.

### 9.2 What refuses agents at the terminal today, and what would change

| Item | Today | Change needed for layer B |
|---|---|---|
| ADR 0059 guardrail 4 | Refuses agents (document) | ADR 0074 supersedes it in part, for the named spec only |
| `docs/security/TERMINAL_DESIGN.md` E3 (`:123`) and the failure table (`:261`) | Routes refuse agent credentials and AgentSpec ids; "no ToolBus tool targets the terminal" | Add a single governed tool and exclude it from E3's refusal by spec id; T-02 gains a case for that spec |
| Terminal routes and `SUPERADMIN_TERMINAL_ENABLED` | **Not in code** (grep: no hit). The refusal exists only in documents. | Built with terminal phases P1-P4 |
| `ai/agent/specs/chat.py` | `hopefx.assistant.chat`, READ_ONLY, tools = `CHAT_TOOLS` (`:51-66`); ADR 0062 item 1 says it is "not widened by this record" | **Not widened.** A new spec (for example `hopefx.assistant.sandbox`) with one tool, superadmin owner, human approver (ADR 0062 items 5-7) |
| `ai/agent/loop.py:152` | `run_loop` keeps READ_ONLY actions only | Either the code-run action is classified READ_ONLY (it reads and writes nothing in the platform, which is arguable), or it runs outside `run_loop` through `ToolBus.invoke` with an approval. ADR 0074 chooses the second. |
| `core/ai_tool_permissions.py:81-85` | Four tiers: read_only, paper_trading, live_trading, irreversible | No tier fits a code run. The proposal is a separate `SANDBOX_EXEC` tier, non-financial by construction |
| `ai/automation/plan.py:52` | `_FORBIDDEN` refuses plan text mentioning order, trade, broker, risk, etc. | Unchanged: automation plans are a different surface |

### 9.3 Mapping to generative UI

- A **TerminalPanel / CodeRunPanel** registry entry with `min_role: superadmin`.
- Rendered only when all of the following hold:
  - the token carries `two_factor_verified` (`api/superadmin/_shared.py:50`);
  - `SUPERADMIN_TERMINAL_ENABLED` is true;
  - the runner health check passes;
  - the persisted kill switch is clear.
- It shows **the recorded session**: the hash-chained recording, read back, never the model's description of it.
- Presentation is fullscreen or floating. Progress comes from the terminal gateway's session state (`running`, `terminated`, `outcome_unknown`), never simulated.
- Output reaches the chat as data, fenced. A "use this result" action produces only a **draft** (condition 1 below).

### 9.4 The walls that stay (ADRs 0059, 0065, 0067, 0068 and 0070, all accepted)

- gVisor with no network.
- No secrets; the runner self-check refuses to start if a denied name appears (T-06).
- No container API in the runner path.
- No host mounts.
- Read-only root with one scratch directory.
- CPU, memory, pids and time caps in a dedicated slice below the trading engine.
- A hash-chained recording; a session that cannot be recorded does not run (T-08 to T-10).
- A persisted kill switch: any superadmin trips it; only the pinned owner `sub` with fresh 2FA clears it (ADRs 0062 item 6 and 0070 item 4).
- A per-deployment flag and a visible banner.
- Detection and response (ADR 0067): Tetragon kill, canary credentials, ending terminal sessions, revoking agent credentials, refusing new orders until the owner clears with fresh 2FA.

**Prerequisites for layer B, all unbuilt**
- T-01 to T-14 (TERMINAL_DESIGN §10).
- **T-15 to T-28** (TERMINAL_RED_BLUE_2026-11-30 §; ADR 0070: "The terminal stays off until these are built and their tests T-15 to T-28 pass"). For an AI user these matter most:
  - T-17: every order submit path reads the new-order latch;
  - T-19: identity guard by cgroup and uid;
  - T-22: no canary or detector policy in the runner snapshot;
  - T-25: approval digest consumed once;
  - T-26: signed image;
  - T-27: detector visibility on the VPS.
- ADR 0070 item 1's host-independent controls: broker-side IP allowlist, withdrawal lock and key-scope limits, off-host reconcile (T-28), heartbeat, and WebAuthn for the terminal and the halt clear.
- Directive 39's `/dev/kvm` and gVisor host check on the real VPS has **not** been run.

### 9.5 The two conditions to design for

1. **Nothing leaves the sandbox except as a draft a human applies.** ADR 0022 stands, as narrowed by ADR 0062 item 4: an AI draft may become a branch and a PR, and merge stays human. Sandbox output never auto-applies, auto-merges, auto-promotes or writes to the repository, models, config or the database. Mechanism: the runner has no network and no mounts. The only egress is the recording and a size-capped output artifact, which the platform stores as a `drafts/` item (like `draft_improvement`, `api/admin_jobs.py`) under a `NOT APPLIED` header.
2. **The AI may start a run only inside a live superadmin chat turn that is 2FA-verified, and never from flows triggered by untrusted content.**
   - Today `/api/chat/stream` is gated by `ai_quota(feature="chat")` (starter, `api/chat.py:567`), and the admin page uses that same route (`AIAssistantSection.tsx:724`). **No chat path checks 2FA.**
   - Mechanism:
     - the tool's handler requires the bound caller's token to carry `role == superadmin` and `two_factor_verified is True`, plus a step-up no older than N minutes (`api/superadmin/step_up.py`);
     - the turn must originate from `POST /api/chat/stream`, the only route that binds a `UserCaller` (`caller.py:102`), with no run from `ai/jobs/triggered.py` (startup-wired task names only), `ai/bus`, proactive notices or A2A;
     - **any turn that has already absorbed a tool result or retrieved text is refused a run.** The run must be the first planned step after the human's own message, so injected text from an earlier tool cannot ask for it;
     - every start, refusal and outcome goes to `ToolBus` and the terminal recording.

### 9.6 Injection risk

The AI's context contains untrusted text: retrieval, tool results, news and research. The controls:
- `guard()` fencing, with high-severity content marked data-only (`untrusted.py:182-195`);
- the first-step-only rule above;
- no route from the runner to the broker, database or Redis (`--network=none`, and ADR 0067's vault netns);
- no secrets in the runner;
- `ToolBus` audit with outcomes, including `handler_failed`;
- the recorded session;
- the kill switch and the automatic response;
- **the draft-only rule**: the worst case is a malicious draft that a human must still read, not a change.

What remains: code that runs freely inside the box can use its CPU budget and can produce misleading output. Both are contained by the caps and the human review of drafts.

---

## What could not be verified

- The specification text and its AC-01 to AC-14 wording.
- Small-model tool-call reliability: no `llama_cpp`, no `.gguf` and no Ollama here.
- The leak paths in §4, which were confirmed by running the parser and reading the stream code, not end to end through the API.
- Anything on the production VPS: KVM, gVisor, eBPF visibility and Redis presence.
- Whether a deployment sets `REDIS_URL`, which decides whether AI job progress is durable.
- Browser rendering. No UI was run; this is a code reading.
- The other four PRs were inspected only through their file lists.

## Evidence index

`ai/assistant/agentic.py`, `ai/assistant/caller.py`, `ai/agent/specs/chat.py`, `ai/agent/loop.py`, `ai/tools/bus.py`, `ai/departments/__init__.py`, `ai/departments/assistant_ops.py`, `ai/gateway/chain.py`, `ai/gateway/adapters.py`, `ai/jobs/store.py`, `ai/jobs/progress.py`, `api/admin_jobs.py`, `api/ai_core_tasks.py`, `api/chat.py`, `api/ws_live.py`, `api/superadmin/_shared.py`, `database/assistant_models.py`, `ai/assistant/conversations.py`, `frontend/src/components/ai/ChatToolResults.tsx`, `frontend/src/components/chat/core/*`, `frontend/src/pages/superadmin/AIAssistantSection.tsx`, `docs/ROUTE_AUTH_MATRIX.json`, ADRs 0022, 0059, 0062, 0064, 0065, 0067-0070, `docs/security/TERMINAL_DESIGN.md`, `docs/security/TERMINAL_RED_BLUE_2026-11-30.md`.
