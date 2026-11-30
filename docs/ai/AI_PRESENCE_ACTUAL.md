# The AI presence, as the code actually runs it (2026-11-09)

Measured from code, the built app in Chromium, and the FastAPI app with every
presence endpoint called as a superadmin. Earlier notes described the presence
as "the hologram head driven by risk headroom". That is not the main surface any
more. Line numbers are for branch `work-presence2`.

## What it is

There are two presence surfaces. Both are **Super Admin only**.

1. **The AI Core Presence tab: the main surface.** `/ai-core` opens on the
   Presence tab for a superadmin (`pages/AICore.tsx`, `tabs`/`useState<Tab>`).
   It renders `components/ai/PresencePanel.tsx` (AICore.tsx:423), which renders
   `hub/PresenceStage.tsx` as a full-screen `role="dialog"` named "AI presence".
   When no workspace is open, the stage shows a **static illustrated scene**:
   `public/hub/ai-core-presence.webp` (PresencePicture.tsx:35). It depicts a
   luminous full-body figure in a chamber ringed by five glass panels (Presence,
   Model Route, Agents, Risk, Market) and an "AI HUB · Summon any workspace"
   band (screenshot `presence-evidence/2026-11-09-ai-core-presence.png`). The
   picture is drawn once. On top of it, `PresencePicture.tsx` adds:
   - SVG light animation (stops under reduced motion),
   - live state: the presence dot and word, a state caption, the AI budget line
     and the risk lamp, all from `hub/presence.ts::derivePresence`,
   - transparent hotspot buttons over each panel and the summon band.
   `?presenceDemo=1` replaces these inputs with a labelled demo scene (badge:
   "demo evidence — not live"), even in a production build.
   - **Conversation.** `PresencePanel` owns typed and spoken chat
     (`useVoice`, PresencePanel.tsx:185, and the `useListeningGate` mic gate).
     A turn streams through `aiAssistantApi.stream`, the same chat path the
     rest of the platform uses. The stage shows the last few lines and an
     "Explaining now" card.
   - **Workspace.** A spoken or typed intent (`hub/intent.ts`, `workspace.ts`,
     `surfaceData.ts`) opens *surfaces* (panels of real data). Once a surface is
     open, the picture is replaced by the procedural canvas figure
     (`PresenceCore`) or, when WebGL is ready, by `LivePresence3D` /
     `AIHubThreeScene` (both lazy-loaded at PresenceStage.tsx:38-40).
   - **Hands and camera.** Both are opt-in and off by default
     (PresenceStage.tsx:609-619: `useHandGestures`, `handDetector`,
     `handRuntime`). The camera opens only after the operator enables it.
   - **Layout switch (2026-11-09, owner decision).** The stage carries a
     "Presence layout" group (Stage / Command center, native buttons with
     `aria-pressed`). Command center renders `hub/presence/CommandCenter.tsx`:
     the figure ringed by five panels (Presence, Model route, Agents, Risk,
     Market) whose states and values come only from `planeFacts`
     (`/api/ai-core/presence` via AICore); unmeasured facts show a stated
     reason, never a number. Choice: `?layout=command|stage` deep link, then
     localStorage `hopefx.presence.layout` (try/catch), then (since
     2026-11-30) the world (`lib/presenceLayout.ts`). Screenshot
     `presence-evidence/2026-11-09-command-center-layout.png`.
   - **World layout, the default (2026-11-30, owner directive 49).** The 3D
     presence world replaces the presence page: `?layout=world` (and no
     stored choice) opens `hub/world/PresenceWorld.tsx` inside AI Core, with
     Stage and Command center still in the "Presence layout" group. Panels and
     rooms are read from real routes or say "Unavailable: <why>"; the face is
     Rose (CC0 VRM), then the built-in figure, then text. Status and evidence:
     `docs/ai/prototypes/presence-world/PORT_PLAN.md`,
     `docs/audit/evidence/presence-world-2026-11-30.png`.
2. **PresenceAnywhere: the overlay on every other page.** It is mounted in
   App.tsx:772 for superadmins only, through `PresenceAnywhereMount`. The mount
   checks the role a second time. On `/ai-core` the overlay steps aside
   (`OWNS_ITS_OWN_PRESENCE`, PresenceAnywhere.tsx:72/238). It is a small dock
   with the `PresenceCore` head. It appears only when the presence is summoned,
   speaking, or carrying an urgent severity (`isPresenceVisible`). The governed
   task panel (`AiTaskPanel`) sits beside it.

### What drives the state

`derivePresence` (`hub/presence.ts`) takes these inputs: WebSocket status,
stale feed, mic, speaking, AI job counts, risk headroom, the system alert, and
model-provider reachability. It returns one of: offline, alerting, listening,
speaking, degraded, thinking, idle, and so on. The canvas face's mood is
`chooseHeadMode` (`hub/headModes.ts`), with eleven modes picked from those same
measurements.

### Backend calls (all 200 as superadmin in a full environment)

| Endpoint | Used by |
|---|---|
| `GET /api/ai-core/presence`, `/summary`, `/chain`, `/budget` | AICore page → PresencePanel props, `presenceSources.ts` |
| `GET /api/ai-core/capabilities/app` | PresenceAnywhereMount |
| `GET /api/ai-core/models`, `/departments`, `/telemetry` | presenceSources, useFrameBudget |
| `GET/POST /api/ai-core/tasks`, `GET /api/ai-core/tasks/{id}/stream` (SSE) | AiTaskPanel / aiTasks.ts |
| `GET /api/ai-core/presence-capabilities` | voice/vision capability probe |
| `GET /api/data-layer/feed-status`, `/api/trading/risk`, `/api/risk/prop-firm-status` | presenceSources, usePresenceRisk |
| `GET /api/ai/presence/signals` | **new consumer, `hub/presenceSignals.ts`** |
| `WS /ws/live` `alerts` channel | `ai_notice`, and now `presence_signals_changed` |

In this sandbox, `/api/data-layer/feed-status` first returned 503 and the whole
app first failed to start. Both causes were missing packages (`aiohttp`,
`websockets`, `prometheus_client`): an environment problem, not a code defect.
The client reports the 503 honestly ("Feed status unavailable (HTTP 503)").

## Verification run

- Before the fixes, vitest over the 102 hub, presence, head and AI Core files:
  **1377/1377 pass**. After: **105 files, 1449/1449 pass**.
- `npm run typecheck` and `npm run build` are clean. The colour, size and emoji
  ratchets hold at baseline (626 / 0 / 0).
- Chromium (Playwright `docs/ai/presence-evidence/drive.cjs`): `vite preview` of
  the build, superadmin session, with `/api` answered from fixtures captured
  from the real FastAPI app. There were no page errors. The only console errors
  were the stubbed WebSocket and unstubbed non-presence dashboard calls.

## Defects (ranked)

| # | Defect | Evidence | Status |
|---|---|---|---|
| 1 | **The Agents and Risk hotspots could not be clicked on desktop.** The stage's caption column is a full-row grid item at `zIndex: 1` over the artwork. It passed the pointer through only below 768px. | Chromium 1440x900: `elementFromPoint` at both hotspots returned the column, and Playwright reported "<div> intercepts pointer events". | **Fixed**: the column always passes the pointer through, and its two hulls take it back on desktop. |
| 2 | **The Model Route and Agents hotspots were dead.** Both opened `/ai-core`, the page they are drawn on, so nothing happened. | Clicked in Chromium: the URL and dialog were unchanged. | **Fixed**: they name a tab (`/ai-core?tab=Model%20chain` / `Overview`). `AICore.tabFromPath` switches to that tab. Screenshot `2026-11-09-model-route-hotspot.png`. |
| 3 | **Three face modes could never fire.** No production caller passed `refused`, `visionLive` or a reaction age, and `PresenceCore` had no reaction prop. So `refusing`, `reaction` and `mimicking` existed only in tests. | grep of every `<PresenceCore` call site | **Fixed for refusing and reaction**: `presenceSignals.ts` reads `/api/ai/presence/signals` (`latest_event`), then feeds the overlay and the stage. A ledger refusal colours the face for 30s. `mimicking` remains open (see below). |
| 4 | **`GET /api/ai/presence/signals` had no consumer.** The ledger push frame `presence_signals_changed` was dropped by the socket hook. | grep, `useWebSocket.ts` switch | **Fixed**: the hook polls every 15s and re-reads when the push frame arrives. |
| 5 | `CommandCenter` was unreachable in the app: AICore never passed `composition`. Inside it, the panel layer was not a grid, so every panel stacked full-width over the figure; the corners claimed "secure channel" and "paper execution" with nothing measuring either. | PresencePanel.tsx:142; Chromium 1440x900 | **Fixed** 2026-11-09: selectable layout, panel layer is a grid, unmeasured corner claims removed (and added to the fake-literal list), Summon disabled when it has no handler. `src/test/presence_layout_switch.test.tsx` (6 of 8 fail on the old tree). |
| 6 | `mimicking` needs `visionLive` (frames are actually arriving). The stage knows its camera state but never passes it. The backend says no perception provider is registered. | PresenceStage `selectSource`; signals `vision.available=false` | Open. Pass the hand-camera frame state only once it is measured per frame. |
| 7 | The overlay hard-codes `micOpen: false`. The overlay has no mic, so `listening` cannot show off `/ai-core`. | PresenceAnywhereMount.tsx | Open, by design (the mic lives in the Presence tab). |
| 8 | `?presenceDemo=1` works in production builds. | presenceDemo.ts | Open, low risk: it is labelled on the face and feeds nothing. |
| 9 | Out of presence scope, but seen on the way: `/intelligence` (`pages/AIIntelligence.tsx` Markets / Strategy Lab) renders hard-coded figures as live: "GC JUN26 2,381.40", "DRIFT 0.18σ", "Walk-forward OOS 1.84 R", "Max drawdown 8.6%". | AIIntelligence.tsx:148-150 | Open. This should be its own fix. |

Tests added: `src/test/presence_picture_hotspots_go_somewhere.test.tsx` (it
fails on the old tree: the hotspots go to `/ai-core`, there is no
`tabFromPath`, and the column's pointerEvents is empty) and
`src/test/presence_signals_reach_the_face.test.tsx` (it fails on the old tree:
the module is missing and `PresenceCore` has no `reactedWithinMs`).
