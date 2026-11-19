# R-01 audit — OpenHands / Agent Canvas — HOPEFX AI Hub deep assessment

**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`
**Audit mode:** read-only; no code, dependency, configuration, or runtime state was changed; no live trades were run.

## Reference identity and source evidence

The supplied reference index identifies the item as:

- **ID/title:** `R-01 — OpenHands / Agent Canvas — HOPEFX AI Hub deep assessment` (source: `/home/ubuntu/upload/Pasted_content_07.txt:510`).
- **Expected local record:** `docs/ai/research/2026-10-17/deep/01-42.md` (source: `/home/ubuntu/upload/Pasted_content_07.txt:512`).
- **Upstream sources recorded by the index:**
  1. https://github.com/All-Hands-AI/OpenHands
  2. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/LICENSE
  3. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/config/defaults.json
  4. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/docs/SELF_HOSTING.md
  5. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/docs/architecture.md
  6. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/package.json
  7. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/components/features/conversation/conversation-main/conversation-main.tsx
  8. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/components/features/conversation/conversation-main/conversation-mobile-panel-page.tsx
  9. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/components/features/conversation/conversation-tabs/conversation-tab-content/conversation-tab-content.tsx
  10. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/contexts/conversation-websocket-context.tsx
  11. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/fixtures/canvas-demo-conversation.ts
  12. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/hooks/use-websocket.ts
  13. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/src/routes/conversation.tsx
  14. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/tests/e2e/conversation-markdown-render-performance.spec.ts
  15. https://github.com/OpenHands/OpenHands/blob/045290739f0af2ae4cc89d2a209c6bd930bb81ee/tests/e2e/mock-llm/conversations/mock-llm-conversation.spec.ts
  16. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/LICENSE
  17. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/README.md
  18. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/examples/02_remote_agent_server/02_convo_with_docker_sandboxed_server.py
  19. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/openhands-agent-server/openhands/agent_server/conversation_router.py
  20. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/openhands-agent-server/openhands/agent_server/dependencies.py
  21. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/openhands-agent-server/openhands/agent_server/session_socket.py
  22. https://github.com/OpenHands/software-agent-sdk/blob/5966c781ed014efc96c028a99bddd4ff78426741/openhands-agent-server/pyproject.toml

The supplied completion plan requires each row to distinguish reference, capability, route/adapter, authorization, provider, evidence, canary, and UI truth state (`/home/ubuntu/upload/Pasted_content_08.txt:11-17`) and explicitly forbids calling a configured provider or visual asset proof of runtime capability (`:19-27`).

**Local-record result:** the exact cited file does not exist in this checkout. A repository-wide filename search found no `01-42.md` or OpenHands-named file. Therefore the detailed comparison, caveats, rights analysis, and source-specific notes expected from that local record are **missing evidence**, not inferred from the title or upstream URLs.

## Capability assessed

R-01 informs the HOPEFX AI Hub / Agent Canvas capability: a governed, authenticated AI workspace that can present conversational/agent activity and dynamically create, update, focus, reorder, pin, restore, and remove typed surfaces; it also informs multi-agent decomposition and lifecycle tracking. This interpretation is grounded in repository-native capability registry entries rather than treating OpenHands itself as installed:

- `ai/hub/capabilities.py:536-642` registers `workspace.engine`, surface types, concurrent surfaces, priority tiers, auto-layout, pinning, layouts, natural-language commands, history/snapshots, and graceful degradation as live repository capabilities.
- `ai/hub/capabilities.py:784-807` registers `agents.orchestrator` with decomposition, allocation, tracking, merging, refusal of unknown/non-read-only actions, and production execution through `ai.agent.runtime` / `ai.agent.sweep`.
- `ai/hub/contracts.py:148-184` defines validated/frozen `SurfaceRequest`; `:186-281` defines the structured `AgentMessage`; `:284-364` defines `Scene`/`ScenePanel` resolution and topmost/priority behavior.

This is an adapter/native reimplementation of the architectural idea, not evidence that OpenHands or the OpenHands SDK is integrated.

## Implementation paths and route evidence

### Backend and policy

- `/home/ubuntu/HOPEFX-AI-TRADING/ai/hub/capabilities.py` — capability registry and evidence notes cited above.
- `/home/ubuntu/HOPEFX-AI-TRADING/ai/hub/contracts.py` — typed surface, agent-message, and scene contracts.
- `/home/ubuntu/HOPEFX-AI-TRADING/ai/agent/orchestrator.py` — decomposition/allocation/tracking/merge/resolve logic; repository search shows it explicitly refuses writes and delegates execution to runtime.
- `/home/ubuntu/HOPEFX-AI-TRADING/ai/agent/runtime.py` — bounded read-only orchestration execution and lifecycle publication.
- `/home/ubuntu/HOPEFX-AI-TRADING/ai/agent/sweep.py` — consumer path invoking production orchestration through scheduled health sweeps.
- `/home/ubuntu/HOPEFX-AI-TRADING/api/ai_core.py:48-80` — `/api/ai-core` router and exact `superadmin` Hub gate; `:154-210` exposes capabilities/chain/runtime evidence; `:300-318` exposes bounded call history.
- `/home/ubuntu/HOPEFX-AI-TRADING/api/ai_core_actions.py` — governed AI Core actions and widget-workspace API surface (the file contains the widget workspace section around line 244).
- `/home/ubuntu/HOPEFX-AI-TRADING/ai/policy/roles.py` — role/capability admission policy consumed by `api/ai_core.py`.

### Frontend workspace and presence

- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/workspace.ts:111-300` — workspace engine. It validates surface kinds, updates by stable key instead of duplicating, tracks focus, supports close/clear/pin, resolves semantic references, snapshots/restores, enforces capacity, and evicts lower-priority unpinned surfaces.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/SurfaceView.tsx` — surface rendering registry; `ai/hub/capabilities.py:547-560` cites it as the renderer evidence and explicitly records map/simulation as unrendered.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/components/ai/PresencePanel.tsx:1-25` — presence is hosted in the AI Core surface rather than a separate `/hub`; `:228-275` sends assistant questions through the authenticated gateway with cancellation, provider/model provenance, and refusal/error messages; `:277-300` owns a persistent workspace engine and review tracking.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/PresenceStage.tsx` — renders the plane and presence stage; repository grep shows it consumes layout/workspace/presence outputs.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/workspaceStore.ts` and `frontend/src/hub/history.ts` — workspace persistence/history support; `history.ts:48` uses browser storage key `hopefx.hub.workspaces.v1`.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/intent.ts`, `layout.ts`, `resolveReference.ts`, `sceneFrom.ts`, `spatial.ts`, and `summary.ts` — natural-language workspace commands, placement, semantic reference resolution, scene construction, spatial navigation, and cross-surface summaries.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/public/hub/ai-core-presence.webp` — visual asset only; per the supplied completion plan, it is not runtime proof.

### Canonical routes and aliases

- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/App.tsx:617-624` defines authenticated `/ai-workspace` with Chart, Dashboard, Strategy, and Assistant tabs.
- `frontend/src/App.tsx:602` redirects legacy `/ai` to `/ai-core`; `:625-628` preserves legacy AI chart aliases.
- `frontend/src/App.tsx:712-713` defines `/ai-core` behind `superAdminOnly(<AICore />)` and documents the single-surface decision.
- `frontend/src/components/sidebar/navConfig.ts:201` lists `/ai-workspace`; `:262` lists `/ai-core` as `superAdminOnly`.
- `frontend/src/hooks/useApi.ts:595-672` maps the AI Core read/action/job endpoints, including `/ai-core/summary`, `/presence`, `/capabilities`, `/chain`, `/budget`, `/calls`, `/telemetry`, widget layout, tools, and jobs.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/PresenceAnywhereMount.tsx:48,85-156` reads `/api/ai-core/capabilities/app` and gates the overlay to superadmin; `/home/ubuntu/HOPEFX-AI-TRADING/frontend/src/hub/useFrameBudget.ts:97` reads `/api/ai-core/telemetry`.

The route evidence supports a native AI Hub/Canvas surface, but does not show an OpenHands conversation route, OpenHands websocket adapter, OpenHands agent-server boundary, or SDK import.

## Dependency and configuration audit

- `/home/ubuntu/HOPEFX-AI-TRADING/pyproject.toml:40-70` declares Python 3.11–3.12 and reads runtime dependencies from `requirements.txt`; no OpenHands dependency is declared in `pyproject.toml` or `requirements*.txt`.
- `/home/ubuntu/HOPEFX-AI-TRADING/frontend/package.json:28-57,70-96` declares React, React Router, Zustand, Three, React Grid Layout, MediaPipe, and test/build tooling; there is no OpenHands package or OpenHands SDK dependency.
- `.env.example:90-108,520-544` documents `DATABASE_URL`, `REDIS_URL`, Anthropic/OpenAI keys, and `OLLAMA_BASE_URL`; these are generic HOPEFX runtime requirements, not OpenHands integration evidence.
- `frontend/src/hub/flag.ts:25-26` makes the Hub opening behavior dependent on `VITE_HUB_ENABLED`; a configured flag only selects the native UI and does not prove provider/agent execution.

## Tests and verification

Repository test evidence exists for the native implementation:

- Frontend: `frontend/src/test/workspace_engine.test.ts`, `workspace_primitives.test.tsx`, `hub_architecture.test.ts`, `hub_staged_contracts_reach_plane.test.tsx`, `ai_core_page.test.tsx`, `ai_core_opens_on_presence.test.tsx`, `ai_hub_is_superadmin_only.test.tsx`, and numerous `hub_*` reachability/accessibility/presence tests.
- Python: `tests/unit/test_ai_hub_is_superadmin_only.py`, `tests/unit/test_ai_core_widget_layout.py`, `tests/unit/test_agent_bus_and_task_graph.py`, and `tests/unit/test_agent_runtime_refusals.py`.
- `tests/unit/test_ai_hub_is_superadmin_only.py:33-81` asserts 403 for starter/user/trader/admin/anonymous callers and 200 for superadmin on Hub input endpoints; `:84-99` asserts admin/trader refusal on AI Core; `:102-115` protects against a future role ranked above superadmin.

I attempted to run the focused frontend and Python suites without installation or modification. The frontend run was blocked because frontend dependencies are not installed; the Python run was blocked because `pytest` is not installed (`command not found`). No test result is therefore claimed. No integration, live-canary, provider, OpenHands server, websocket, or end-to-end evidence was observed.

## Assessment

**Status: `partial`.** The repository has a substantial, typed, policy-gated native AI Hub/Agent Canvas implementation with route and unit/component test sources. It is not `implemented` for the exact R-01 reference because the expected local record is missing, OpenHands/OpenHands SDK is not declared or imported, and runtime/provider/integration evidence was not available. The native implementation should be treated as an adapter/informed design, not as upstream product integration.

**Verification level: `static`.** Conclusions are based on source, route, manifest, configuration, and test-file inspection. Focused test execution was attempted but blocked by missing test tooling; no higher verification level is justified.

## Missing work and blockers

1. Restore or supply the exact local record `docs/ai/research/2026-10-17/deep/01-42.md`, including its rights/license analysis and source-specific conclusions.
2. Decide and document whether R-01 is intended as an architectural reference only or whether an actual OpenHands/OpenHands SDK adapter is required. If required, add a bounded adapter, dependency/license review, auth/tenant isolation, timeout/cancellation, audit/correlation IDs, and explicit provider/runtime acceptance tests; none is currently evidenced.
3. Install dependencies only under an approved validation workflow (not performed in this read-only audit), then run the listed frontend and Python focused suites and record pass/fail counts.
4. Run an authenticated component/integration canary against the native Hub with a real configured model/provider or explicitly record provider-unavailable refusal. The repository source alone cannot establish runtime readiness.
5. Verify websocket/stream behavior, agent task lifecycle, persistence/restore, authorization, failure/retry, and no-false-success behavior in an executable environment. No live-canary evidence is present.
6. Preserve the no-live-trades safety fence from `/home/ubuntu/upload/Pasted_content_08.txt:19-27`; R-01 does not justify enabling broker execution.

## Structured conclusion

R-01 is **partially represented** by HOPEFX-native Hub/workspace/orchestration code and route/test definitions, but the supplied local evidence record is absent and there is no OpenHands/SDK runtime integration or executable verification evidence. The appropriate disposition is `partial` at `static` verification, with runtime integration and canary work blocked by missing local record, absent test dependencies, absent OpenHands dependency/adapter, and unavailable live/provider evidence.
