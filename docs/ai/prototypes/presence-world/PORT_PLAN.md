# Presence world: port readiness and test-first work breakdown (2026-11-27)

PRIVATE REVIEW ONLY: the prototype page embeds Mixamo-derived models (Michelle, Xbot) and the owner's picture; the repository is private.

Status: **the React port is IN PROGRESS** (started 2026-11-30). The owner approved the flow prototype and decided that the 3D world
replaces the AI Core presence page, superadmin only (directive 49; directive 5 satisfied), that everything shown is real and measured
(directive 50), and that the face is the CC0 VRM "Rose" with the built-in 3D figure as fallback and a text status without WebGL
(directive 44, ADR 0066). Step 0 below is therefore settled for the world; open owner items stay listed in `REMAINING.md`.
Facts in the tables below were read on the branch tip on 2026-11-27; the progress table is measured from the code.

> **2026-12-01, owner instruction and correction: the owner's built page is staged AS IS.** The React port below is
> superseded. AI Core's Presence tab now IS the owner's page
> (`built/rebuild-2026-11-27-camera-removed/`, sha256 `e8a5b386...57b91`), unchanged and full size, with no switch
> or control around it. It is served to superadmins only by `api/presence_world_page.py` and framed by
> `frontend/src/hub/stage/OwnerPageStage.tsx`, and three@0.186.1 comes from the local `node_modules` through a scoped
> service worker. The old presence (`PresencePanel`: Stage / Command center) is only its fallback (no WebGL, no
> worker, a refused route). The agents' 3D scene in `frontend/src/hub/world/` is retired by owner decision. Design,
> options and proof: `docs/ai/presence/STAGING_THE_OWNER_PAGE.md`; evidence:
> `docs/audit/evidence/owner-page-staged-2026-12-01/`. Any later adjustment to the page is the owner's call. The
> page shows mock data (its README); that conflicts with directive 50 and is staged as is, by instruction.

> **2026-12-01, later: v2 with real readings.** With the owner's leave ("Yes, do it"), a new pinned version
> (`built/v2-2026-12-01-real-data/`, sha256 `3a36efdc...`) is built from the owner's source plus
> `source/overlay-v2` by `tools/rebuild_page.py`. It reads real platform routes or says Unavailable, hides plugin
> agents and the reviewer controls (`#review` shows them), and is AI Core's default; the original stays committed,
> unchanged, as the fallback and at `/ai-core?page=original`. Record: `docs/ai/presence/OWNER_PAGE_V2_REAL_DATA.md`.

## Port progress (2026-11-30)

| Step | State | Evidence |
|---|---|---|
| 1. Adapter in TypeScript | DONE | `frontend/src/hub/presenceAdapter.ts`; the prototype's 22 checks in `frontend/src/test/presence_world_adapter.test.ts` against the real-output fixture `frontend/src/test/fixtures/presence_route_fixtures.json`. Deviation (directive 50): no `mock` state or MOCK marker; unbound panels are `unavailable` with "Unavailable: <why>", the market reads the `market` block of `GET /api/ai-core/presence`. B-2/B-3 Python half not done (no pytest on the porting host). |
| 2. Single shared poll store | DONE (presence half) | `frontend/src/hub/presenceSignals.ts` `subscribeSignals` / `useSignalsSnapshot`: one poll of the signals route for the face and the world, re-read on `presence_signals_changed`, HTTP outcome kept (a 429 is an outcome, never data); `frontend/src/test/presence_world_shared_poll.test.ts`. The Security page half of B-5 is NOT done. |
| 3. Token layer | DONE for the ported code | No colour literal, inline font size or glyph in `frontend/src/hub/world/`; the scene reads `--holo`, `--holo-bright`, `--hologram-*`, `--text-muted` at runtime through `hub/themeTokens.ts`. Colour, size, emoji and page-shell ratchets at baseline (612 / 0 / 0 / 1) on 2026-11-30. The prototype's own CSS was not ported. |
| 4. Shell | DONE (corrected 2026-12-01: two layouts, and the world IS Stage; the interim third `world` value opens Stage, and without WebGL Stage shows the artwork as its 2D fallback) | `world` was the default `PresenceLayout` (`frontend/src/lib/presenceLayout.ts`); AI Core (inside `PageShell`, `PageSurface` stamps the route) lazy-loads `hub/world/PresenceWorld.tsx`. Stage and Command center stay one click away; the tests that pinned the stage default were re-homed to `?layout=stage`, none deleted (`presence_layout_switch`, `presence_picture_hotspots_go_somewhere`). Reduced motion comes from the OS setting (`usePrefersReducedMotion`): the scene stops turning and renders on demand. `frontend/src/test/presence_world_page.test.tsx`. |
| 5. Static scene | DONE (software GL only) | `hub/world/WorldScene.tsx` (R3F): ring floor, dais, a seeded star field, one room per drawable department on an arc behind the character (`worldLayout.ts`, tested; no room between camera and face). Character: Rose via `hub/character/PresenceCharacter`, fallback the built-in figure, no WebGL = text status. Screenshot of the BUILT app at `/ai-core`: `docs/audit/evidence/presence-world-2026-11-30.png` (+ `.json`). NOT done: instanced draws (G-5; 13 rooms do not need them yet), real-GPU and phone measurement (G-1, G-2), glTF/VRM loading of Rose on this host (the asset host is blocked by the session proxy, so the evidence shows the fallback figure with its reason). |
| 6. Bind panels | PARTIAL | Bound: presence (latest event), refusals, risk headroom, learning loop, vision (signals route); model route (`/api/chat/status`); alerts (`/api/chat/notices`); market and agents (blocks of `/api/ai-core/presence`, already read by AI Core). Each has a test that a missing value renders "Unavailable/Unmeasured: <why>" (`presence_world_model.test.ts`). NOT bound (shown "Unavailable: ... not bound in the world yet"): attacks, geopolitical events, geospatial, devices; `/api/ai-core/agents` (registered agents) not read yet. |
| 7. Rooms from departments | DONE (static) | Rooms = `drawable` departments of `GET /api/ai-core/departments` (ADR 0037); every department is listed with "N of M actions wired". No resident, no activity (J-4): nothing measured drives one. |
| 8. Safety surface | PARTIAL | The world has no control that acts: the only buttons are the layout switch (test: no control name reaches a financial word). No L2 card, no terminal tile, no incident view were ported. |
| 9. Accessibility | PARTIAL | The scene is `aria-hidden`; a text equivalent (lists "Panels" and "Departments") carries every value; a status line says why there is no scene. Not done: on-screen contrast measurement (H-1), screen-reader pass (H-2), keyboard walk in a real browser. |
| 10. Evidence | PARTIAL | vitest suites, `npm run typecheck`, `npm run build`, ratchets, Playwright captures of the built app at 1440x900 and 390x844 with route-intercepted API responses (the backend could not run on the porting host: no fastapi): `frontend/scripts/presence_world_capture.cjs`, record `docs/audit/evidence/presence-world-2026-11-30.json`. No real-backend walk, no `scripts/frontend_page_walk.py` run. |

## What already exists (read first, do not rebuild)

| Need | Already in the repo | Note |
|---|---|---|
| Where it mounts | AI Core Presence tab: `frontend/src/pages/AICore.tsx`; layouts Stage and Command center via `frontend/src/lib/presenceLayout.ts` and `hub/presence/LayoutSwitch.tsx` (`?layout=` or stored choice) | Owner decision: the 3D world lives inside AI Core (directive 18). A third layout or a tab is REMAINING C-3, still open. |
| Presence components | `hub/PresenceStage.tsx`, `PresenceCore.tsx`, `LivePresence3D.tsx` (lazy R3F), `PresenceAnywhere*.tsx`, `hub/presence/CommandCenter.tsx`, `panelField.ts`, `headModes.ts`, `speechBus.ts` | `hub/AGENTS.md`: the head artwork `assets/ai-core/library-gold-head.png` is owner-approved and must not be replaced by a procedural head; the 3D prototype conflicts with that unless the owner decides (ADR 0061). |
| Real signals | `hub/presenceSignals.ts` already reads `GET /api/ai/presence/signals` (refusal and reaction), re-reads on the `presence_signals_changed` frame | The prototype adapter (`source/proto/presence_adapter.js`) maps more blocks; port its tested rules into TypeScript. |
| Measured agents and market | `/api/ai-core/presence`, `panelField.ts`, test `presence_agents_and_market_are_measured.test.tsx` | See `MOCK_TO_REAL.md`. |
| Superadmin gate | server: `PRESENCE_ROLE` in `api/ai_presence_signals.py`; `/api/ai-core/*` uses `_viewer` (superadmin) | Verify every other endpoint the port calls (REMAINING C-1). |
| Three.js | `three` 0.186.1 and `@react-three/fiber` 9.8.2 in `frontend/package.json`; no glTF loader code in `frontend/src` (REMAINING F-6) | Add a loader through R3F, lazy-loaded (page weight G-4). |
| Page standard and density | `components/system/PageShell.tsx`, `PageSurface.tsx`, `data-density`, tokens in `src/index.css`, `frontend/src/lib/densityPref.ts` | AI routes get the instrument palette; a data surface never loosens below `ultra`. |
| No fake figures | `src/test/ai_pages_show_no_fake_live_figures.test.ts` | Every figure from a route or "Unavailable". |
| Ratchets (pre-commit) | `scripts/frontend_colour_ratchet.py`, `frontend_size_ratchet.py`, `frontend_emoji_ratchet.py`, `frontend_page_shell_ratchet.py`, `frontend_data_reachability.py` | The prototype's literal hex colours, pixel font sizes and glyphs would count as new debt. |
| Tests to extend | `ai_core_opens_on_presence.test.tsx`, `hub_live_presence_3d.test.tsx`, `presence_layout_switch.test.tsx`, `nav_hub_reachability.test.ts`, `no_page_is_a_dead_end.test.tsx` | |

## Ordered, test-first work breakdown

Each step: write the failing test first, watch it fail, then implement (CLAUDE.md rule). Docs ship with every push.

0. **Gates before any code (owner):** flow-prototype approval of the prototype; ADR 0061 option; where it mounts (C-3); licensed
   replacement models (F-1); decide MARKET source (A-4), geo enrichment (K-2), roster policy (J-1). Without these, stop.
1. **Adapter in TypeScript** (`frontend/src/hub/presenceAdapter.ts`): port `presence_adapter.js` and its 22 checks to vitest using
   the real-output fixtures; add the HTTP-outcome table for every bound route (B-2) and a test that a superadmin passes `require_role("admin")` (B-3, Python).
2. **Single shared poll store** for presence and the Security page (B-5) so a 429 is never recorded as an attack event; subscribe to
   `presence_signals_changed` (B-4).
3. **Token layer:** map the prototype's `--bg`/`--holo` literals to `index.css` tokens, read at runtime for canvas; run the colour,
   size and emoji ratchets; replace glyph icons with Lucide.
4. **Shell:** mount inside AI Core as a lazily loaded layout, wrapped by `PageShell`/`PageSurface`; honour `data-density`; reduced-motion
   from the OS setting (H-3); `/terminal` stays outside.
5. **Static scene first:** world, rooms and head without data, R3F, instanced draws (G-5), glTF loader, measure on a real GPU (G-1) and a phone (G-2).
6. **Bind panels one at a time**, each with a test that a missing value renders "Unavailable: reason" and never a default: signals
   blocks, chat status, notices, `/api/ai-core/presence` (market symbol, agents), `/api/ai-core/agents`, departments.
7. **Rooms from `/api/ai-core/departments`;** unregistered residents are empty desks; no resident activity unless a measured event (J-4).
8. **Safety surface:** L0 to L1 only; L2 stays disabled until approver binding exists (C-4); L3 refusals; no financial words reachable
   (directive 15); terminal tile stays locked (E-5); incident view shows the map and the "No camera connected" state until the camera design and privacy impact assessment exist (directive 23).
9. **Accessibility:** accessible names (`controls_use_icons_not_glyphs` style test), keyboard path for every pointer action, contrast
   measured on screen (H-1), screen-reader pass (H-2).
10. **Evidence:** vitest suites green, `npm run typecheck && npm run build`, ratchets at baseline, `python scripts/frontend_data_reachability.py`,
    a browser walk (`scripts/frontend_page_walk.py`), and a documented decision record.

## Asked of the owner

Approve the prototype through `flow-prototype` (or reject it), choose ADR 0061 option (a), (b) or (c), and confirm the mount (layout or tab).
