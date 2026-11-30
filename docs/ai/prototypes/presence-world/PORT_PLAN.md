# Presence world: port readiness and test-first work breakdown (2026-11-27)

PRIVATE REVIEW ONLY: the prototype page embeds Mixamo-derived models (Michelle, Xbot) and the owner's picture; the repository is private.

Status: **the React port is IN PROGRESS** (started 2026-11-30). The owner approved the flow prototype and decided that the 3D world
replaces the AI Core presence page, superadmin only (directive 49; directive 5 satisfied), that everything shown is real and measured
(directive 50), and that the face is the CC0 VRM "Rose" with the built-in 3D figure as fallback and a text status without WebGL
(directive 44, ADR 0066). Step 0 below is therefore settled for the world; open owner items stay listed in `REMAINING.md`.
Facts in the tables below were read on the branch tip on 2026-11-27; the progress table is measured from the code.

## Port progress (2026-11-30)

| Step | State | Evidence |
|---|---|---|
| 1. Adapter in TypeScript | DONE | `frontend/src/hub/presenceAdapter.ts`; the prototype's 22 checks in `frontend/src/test/presence_world_adapter.test.ts` against the real-output fixture `frontend/src/test/fixtures/presence_route_fixtures.json`. Deviation (directive 50): no `mock` state or MOCK marker; unbound panels are `unavailable` with "Unavailable: <why>", the market reads the `market` block of `GET /api/ai-core/presence`. B-2/B-3 Python half not done (no pytest on the porting host). |
| 2. Single shared poll store | DONE (presence half) | `frontend/src/hub/presenceSignals.ts` `subscribeSignals` / `useSignalsSnapshot`: one poll of the signals route for the face and the world, re-read on `presence_signals_changed`, HTTP outcome kept (a 429 is an outcome, never data); `frontend/src/test/presence_world_shared_poll.test.ts`. The Security page half of B-5 is NOT done. |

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
