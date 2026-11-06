# Reference audit: R-18 — OpenTerminal

Date: 2026-10-25
Repository: `/home/ubuntu/HOPEFX-AI-TRADING`
Branch: `arena/eeb9ce1b-hopefx-ai-trading`
Audit mode: read-only repository inspection; no code, dependencies, or runtime state changed.

## Structured result

| Field | Evidence-backed finding |
|---|---|
| ID | `R-18` |
| Title | `OpenTerminal — reference notes` |
| Local record | **Missing:** `docs/ai/research/2026-10-17/items/03-open-terminal.md` does not exist in the checked-out repository. The supplied index names this exact path. |
| Upstream sources | `https://github.com/ErTasselli/OpenTerminal`; `https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/Workspace.tsx`; `https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/widgets/ChartWidget.tsx`; `https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/widgets/HeatmapWidget.tsx` (all from `/home/ubuntu/upload/Pasted_content_07.txt:713-716`). |
| Capability | Provider-backed research/workspace pattern: composable widgets/grid, saved layouts, command palette, per-widget error isolation, and market-data presentation. Repository research further describes OpenTerminal as a provider-backed research/workspace reference with provider adapter isolation, fallback, source attribution, health, and latency observability (`docs/ai/REFERENCE_RESEARCH.md:29-35`). It is a pattern reference, not trading authorization or execution capability. |
| Implementation paths | `frontend/src/components/ai/WidgetWorkspace.tsx`; `frontend/src/pages/AICore.tsx`; `api/ai_core_actions.py`; `ai/core/widget_layout.py`; `frontend/src/components/CommandPalette.tsx`; `frontend/src/components/ai/PresencePanel.tsx`; `frontend/src/hub/workspace.ts`; `frontend/src/hub/surfaceData.ts`; `frontend/src/features/chart-bot/components/MicrostructurePanel.tsx`; frontend/src/pages/Positioning.tsx (absent from this checkout); `frontend/package.json`; `frontend/package-lock.json`. |
| Routes | `GET /api/ai-core/widget-layout` and `PUT /api/ai-core/widget-layout` in `api/ai_core_actions.py:261-303`; `/ai-core` mounted to `AICore` and guarded by `superAdminOnly` in `frontend/src/App.tsx:710-713`; `/terminal` is the separate classic trading-terminal route in `frontend/src/App.tsx:628-631`; `/trading-terminal` is the separate trader-terminal route in `frontend/src/App.tsx:585-587`. No route named for OpenTerminal or a dedicated OpenTerminal provider adapter was found. |
| Tests | `frontend/src/test/widget_workspace.test.tsx:57-210` covers layout packing, spans, saved/default/unreachable states, unknown-not-zero behavior, live readings, add/remove/move/resize/save/refusal/session expiry/reset/focus; `tests/unit/test_ai_core_widget_layout.py:21-145` covers allowlist, uniqueness, limits, spans, persistence, invalid storage, 422/503 responses, and non-superadmin 403; `frontend/src/test/command_palette_follows_nav.test.tsx:55-103` covers navigation derivation, role filtering, icons, and keyboard-driven palette opening. Additional chart/heatmap tests exist at `frontend/src/test/hub_viz.test.tsx`, `frontend/src/test/hub_war_room.test.ts`, `frontend/src/test/hub_h4_consumers.test.tsx`, `tests/unit/test_realtime_heatmap.py`, and `tests/unit/test_core_strategy_orchestra.py`. No live-canary or browser execution was run or evidenced by this audit. |
| Runtime requirements | Frontend build/runtime with React and `react-grid-layout` (`frontend/package.json:48-54`, lockfile entries at `frontend/package-lock.json:9419-9424`); authenticated AI Core access, with layout read/write restricted to `superadmin` (`api/ai_core_actions.py:245-303`); database/config-store availability for persisted layout (`api/ai_core_actions.py:263-301`); the live source APIs invoked by `WidgetWorkspace` (`frontend/src/components/ai/WidgetWorkspace.tsx:94-115`); any real provider/market-data health or latency proof would require configured providers and an execution environment, neither of which is proven by static configuration. No live trade is required for this read-only workspace capability, and no live trade was run. |
| Status | `partial` |
| Verification level | `component` |
| Missing work | Restore or supply the exact local R-18 record at `docs/ai/research/2026-10-17/items/03-open-terminal.md`; deep-inspect the four cited upstream paths and record a reviewed commit/license note rather than relying on metadata; identify a first-party adapter boundary if provider-backed research is required; connect provider source attribution, fallback, health, and latency observations to a live evidence envelope; add route/integration/browser coverage for `/ai-core` and the widget-layout API; verify per-widget error isolation in a real browser; clarify whether the OpenTerminal pattern is required product functionality or only informative research. |
| Blockers | The exact local record is absent. `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md:16,35-39` records OpenTerminal as metadata-only and says deep inspection remains open. `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:97-100` says the widget workspace is production-built but the browser pass is still open, with no browser installed in the sandbox; it also states that OpenTerminal was used as a pattern and no code was copied. Provider credentials, live market-data entitlements, health/latency observations, and runtime canary evidence are not present in the audit evidence. |
| Evidence summary | HOPEFX implements an OpenTerminal-inspired, read-only AI Core widget workspace with a bounded widget allowlist, responsive grid, saved order/size persistence, role enforcement, explicit unavailable/unknown states, and command palette/navigation support (`frontend/src/components/ai/WidgetWorkspace.tsx:8-17,28-37,94-137,140-219`; `api/ai_core_actions.py:245-303`; `ai/core/widget_layout.py:1-17,64-116`; `frontend/src/components/CommandPalette.tsx:74-139,261-287`). However, the supplied R-18 local record is missing; repository research explicitly classifies OpenTerminal as metadata-only/patterns-only and notes the browser pass and provider-backed evidence are open (`docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md:1-7,16,35-39`; `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:93-109`). Therefore this is partial at component verification, not an implemented or live-verified upstream integration. |

## Detailed evidence

### Reference identity and source record

The supplied reference index identifies R-18 as “OpenTerminal — reference notes,” with the exact local record path `docs/ai/research/2026-10-17/items/03-open-terminal.md` and four GitHub URLs (`/home/ubuntu/upload/Pasted_content_07.txt:713-716`). A filesystem check found that local record missing. The repository does contain later summary documents, but these are not the exact record: `docs/ai/research/REFERENCE_RESEARCH.md:34` records an OpenTerminal pin and architectural finding, while `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md:16` explicitly calls the entry “Metadata only.”

The later research describes the OpenTerminal-relevant role as provider-backed research/workspace and records the pattern as provider adapter isolation, fallback, source attribution, health, and latency observability (`docs/ai/REFERENCE_RESEARCH.md:29-35`). It also states that external reference code, assets, prompts, branding, and weights were not copied (`docs/ai/REFERENCE_RESEARCH.md:1-3`).

### Existing workspace implementation

`frontend/src/components/ai/WidgetWorkspace.tsx:8-17` describes a production AI Core widget workspace with read-only widgets, a saved layout, keyboard alternatives to pointer drag/resize, and truthful save failure behavior. Its catalogue contains eight widgets, including council, directory, risk, incidents, notification, MCP, review, and budget (`frontend/src/components/ai/WidgetWorkspace.tsx:19-40`). Five is the maximum number of widgets (`frontend/src/components/ai/WidgetWorkspace.tsx:23-25`), and the backend independently enforces the same limit (`ai/core/widget_layout.py:26-38,64-81`).

The widget bodies call existing AI Core endpoints for council, capabilities, defensive intelligence, review tasks, and budget (`frontend/src/components/ai/WidgetWorkspace.tsx:94-115`). Widgets without a live source explicitly say the source is not connected and show “unknown, not zero” (`frontend/src/components/ai/WidgetWorkspace.tsx:117-125`). This is evidence of truthful UI state handling, not evidence that OpenTerminal providers are integrated.

The workspace loads the saved layout through `aiCoreApi.widgetLayout()` and only enables saving for a superadmin (`frontend/src/components/ai/WidgetWorkspace.tsx:140-153,201-205`). It preserves unsaved edits on database refusal and distinguishes session expiry, unreachable service, fallback/default, loading, and source errors (`frontend/src/components/ai/WidgetWorkspace.tsx:206-230,332-345`). The backend validates IDs, duplicates, count, and spans; persists via the DB store; returns 422 for invalid requests and 503 when storage refuses (`api/ai_core_actions.py:256-303`; `ai/core/widget_layout.py:64-116`).

### Command palette and adjacent workspace surfaces

The command palette is a first-party navigation/action facility, not an upstream OpenTerminal adapter. It derives navigable commands from the shared navigation registry and filters by role (`frontend/src/components/CommandPalette.tsx:74-139`). It supports Cmd/Ctrl-K, Escape, arrow navigation, and Enter activation (`frontend/src/components/CommandPalette.tsx:255-287`). The palette is mounted globally in `frontend/src/App.tsx:790`.

The AI presence plane has a separate in-memory `Workspace`/surface system, saved local history, responsive capacity, and evidence-aware surface data (`frontend/src/components/ai/PresencePanel.tsx:277-409`). That surface system should not be conflated with the OpenTerminal reference or with the persisted `WidgetWorkspace`: the former is presence interaction/local history; the latter is an AI Core widget grid backed by `/api/ai-core/widget-layout`.

### Routes and authorization

The AI Core page is mounted at `/ai-core` behind `superAdminOnly` (`frontend/src/App.tsx:710-713`). `AICore` mounts `WidgetWorkspace` (`frontend/src/pages/AICore.tsx:46,529`). The layout API is under `/api/ai-core/widget-layout`; both GET and PUT use the `_superadmin` dependency (`api/ai_core_actions.py:245-303`). The separate `/terminal` and `/trading-terminal` routes are trading surfaces, not OpenTerminal research routes (`frontend/src/App.tsx:585-587,628-631`). No dedicated OpenTerminal route or upstream adapter route was found in first-party code.

### Dependencies and configuration

The frontend declares `react-grid-layout` `^2.3.0` and `lightweight-charts` `^5.1.0` (`frontend/package.json:48-54`), and the lockfile resolves `react-grid-layout` 2.3.0 with MIT license metadata (`frontend/package-lock.json:9419-9424`). These support the local widget/chart UI, but a dependency declaration is not evidence of OpenTerminal integration, provider reachability, or market-data entitlement.

The repository’s own reference register says OpenTerminal is metadata-only and that deep inspection is still open (`docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md:1-7,16,35-39`). The pinned gap map says the widget workspace is production-built but its browser pass remains open, and states that OpenTerminal was used for the widget grid, command palette, and per-widget isolation pattern with no code copied (`docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:93-109`).

### Tests and verification boundary

The focused frontend test file covers pure layout helpers and user-visible component states, including saved/default/error/unknown/live source, role restriction, add/remove/move/resize, save failure, session expiry, reset, and focus restoration (`frontend/src/test/widget_workspace.test.tsx:57-210`). The backend unit tests cover policy and route behavior, including invalid layouts, persistence, 422/503 handling, and 403 for non-superadmins (`tests/unit/test_ai_core_widget_layout.py:21-145`). The command palette test covers shared navigation derivation and role filtering (`frontend/src/test/command_palette_follows_nav.test.tsx:55-103`).

These tests establish static/unit/component-level evidence for the local HOPEFX implementation. This audit did not execute the tests, install dependencies, launch the frontend/backend, contact upstream services, use provider credentials, run browser automation, or perform any trade. The repository notes independently identify the real-browser pass as open (`docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:97-100`).

## Final disposition

`R-18` is **partial** at **component** verification. The repository contains a bounded, read-only, OpenTerminal-inspired research/workspace capability with focused tests. It does not contain the exact local R-18 record, a documented deep inspection of the cited upstream files, a direct OpenTerminal integration, or live evidence for provider fallback, source attribution, health, and latency. Those absences prevent an `implemented`, `integration`, or `live-canary` classification.
