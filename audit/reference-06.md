# R-06 audit — APEX-UI — HOPEFX AI Hub inspection

Date: 2026-10-25
Repository: `/home/ubuntu/HOPEFX-AI-TRADING`
Branch: `arena/eeb9ce1b-hopefx-ai-trading`
Scope: one-reference, read-only repository audit. No code was edited, no dependencies were installed, and no trades were run.

## Reference identity and local evidence

The supplied reference index identifies the row as **R-06 — APEX-UI — HOPEFX AI Hub inspection** (source index `/home/ubuntu/upload/Pasted_content_07.txt:584-587`). Its exact local record is specified as `docs/ai/research/2026-10-17/deep/06-01.md`, and its exact upstream URL is `https://github.com/RubenM1990/APEX-UI`.

The exact local record does **not** exist in this checkout: no `docs/ai/research/2026-10-17/deep/` tree or `06-01.md` file was found. This is a missing supplied-record condition, not evidence that the research was never performed. Related repository records do exist:

- `docs/ai/REFERENCE_RESEARCH.md:31` identifies the pinned APEX-UI revision `a8732fad1078a809cadfa810cb0d89cf4445dbed`, describes it as a UI-only agent map/status-card reference, records MIT code licensing, excludes Apex/Reznikov branding, and explicitly says no runtime/trading/mobile-voice/latency capability was verified.
- `docs/ai/research/DESIGN_REFERENCES_2026-10-23.md:19,24-39` describes the inspected spatial command-centre/presence pattern and states that the 3D element is a focal element rather than the layout.
- `docs/ai/research/AI_CORE_BOPS_PARITY_2026-10-23.md:7` calls APEX-UI a layout pattern only, re-implemented locally.
- `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:11` records the central-node/agent-ring pattern as re-implemented in `ai/council/` and `CouncilPanel.tsx`; it separately notes that the presence picture is a different surface.

The supplied completion plan (`/home/ubuntu/upload/Pasted_content_08.txt:29-57`) requires each reference to be mapped to capability, implementation paths, routes, tests, runtime requirements, status, and verification level; this report follows that requirement.

## Capability disposition

R-06 informs a **spatial AI command-centre / AI Hub presentation and interaction pattern**, not an upstream runtime integration. The local implementation provides a central AI presence, surrounding/reference cards, a council/agent visualisation, optional Three.js scenes, route navigation, live source readings, reduced-motion behavior, focus/Escape handling, and server/UI authorization. The implementation deliberately does not claim that APEX-UI itself supplies trading, model inference, or operational runtime capability; the repository’s own reference records prohibit that interpretation (`docs/ai/REFERENCE_RESEARCH.md:31`, `docs/ai/research/AI_CORE_BOPS_PARITY_2026-10-23.md:7`).

Static evidence of implementation:

- `frontend/src/pages/AICore.tsx:215-252` defines the Presence tab as the AI Hub entry view and makes the tab available only to a Super Admin; `:4-22` documents live endpoint reads, explicit loading/error/empty handling, and no decorative controls.
- `frontend/src/components/ai/CouncilPanel.tsx` (referenced by `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:11`) re-implements the APEX reasoning-web/agent-ring pattern rather than vendoring the upstream application.
- `frontend/src/hub/PresenceAnywhereMount.tsx:79-208` derives the presence from WebSocket state, feed staleness, job counts, risk headroom, alerts, speech state, and live capability/source requests. It fails toward absent/unknown rather than fabricating healthy state.
- `frontend/src/hub/presenceSources.ts:1-145` reads `/api/data-layer/feed-status`, `/api/trading/risk`, `/api/ai-core/models`, and `/api/ai-core/departments`, preserving unavailable/stale/unknown distinctions.
- `frontend/src/hub/PresenceStage.tsx:1-45,200-220` supplies the spatial plane, lazy-loaded Three.js presence/background, explicit Escape/exit behavior, and focus restoration. `frontend/src/hub/PresencePicture.tsx` and `frontend/src/hub/PresenceReferenceCards.tsx` provide the image-led reference composition; the image is explicitly treated as visual reference, not operational evidence in `docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md:36`.
- `api/ai_core.py:48-80` defines `/api/ai-core`, makes the AI Core/Hub Super Admin-only, and applies an exact-role check. Relevant read endpoints are at `:427` (`/models`), `:529` (`/departments`), `:604` (`/capabilities/app`), `:771` (`/presence`), and `:834` (`/telemetry`).

## Routes and authorization

- `frontend/src/App.tsx:602` keeps `/ai` as a compatibility redirect to `/ai-core`.
- `frontend/src/App.tsx:712` maps `/ai-core` to `AICore` behind `superAdminOnly`.
- `frontend/src/App.tsx:748` mounts `PresenceAnywhereMount` only when the authenticated user is an exact Super Admin.
- `api/ai_core.py:50-80` enforces the corresponding server-side Super Admin boundary; the UI guard is not the only control.
- `frontend/src/test/ai_hub_is_superadmin_only.test.tsx:64-117` statically/behaviorally covers non-Super-Admin absence/no-request behavior, Super Admin source requests, route wiring, nav flags, and placement of trader-accessible AI pages.

## Tests and verification

Relevant tests found:

- `frontend/src/test/ai_hub_is_superadmin_only.test.tsx`
- `frontend/src/test/ai_core_opens_on_presence.test.tsx`
- `frontend/src/test/presence_picture.test.tsx`
- `frontend/src/test/presence_reference_cards.test.tsx`
- `frontend/src/test/presence_reference_zoom.test.tsx`
- `frontend/src/test/presence_anywhere_overlay.test.tsx`
- `frontend/src/test/presence_budget_and_headroom.test.tsx`
- `frontend/src/test/presence_greeting_is_true.test.tsx`
- `frontend/src/test/hub_scene_reaches_the_plane.test.tsx`
- `frontend/src/test/hub_spatial_reaches_the_plane.test.tsx`
- `frontend/src/test/hub_a11y_guard.test.ts`
- `tests/unit/test_ai_hub_is_superadmin_only.py`

A focused Vitest command was attempted for the principal Hub/presence tests, but execution was blocked because frontend dependencies are not installed. No dependency installation was performed per the audit constraints. No browser or live-canary evidence was run. The repository itself records this limitation for visual work: `docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:99,108,127` says browser rendering, live-region timing, focus restoration, reduced-motion appearance, and visual matching remain unverified in the sandbox.

Therefore the appropriate verification level for this row is **static**, not unit/component/integration/live-canary. Test source presence and assertions are repository evidence, but they are not a passing test result.

## Dependencies and runtime requirements

- Frontend runtime uses React/Vite/Vitest and includes `three: 0.186.1` and `@react-three/fiber: 9.8.2`; these are declared in `frontend/package.json:39,51-56,92-96`.
- The browser must support the authenticated frontend, React rendering, and optionally WebGL/Three.js for the enhanced scene. `frontend/src/hub/PresenceStage.tsx` lazy-loads the 3D pieces and includes a non-WebGL/reference fallback path.
- Operational presence readings require an authenticated Super Admin session and reachable backend endpoints `/api/ai-core/capabilities/app`, `/api/data-layer/feed-status`, `/api/trading/risk`, `/api/ai-core/models`, and `/api/ai-core/departments`; source behavior is defined in `frontend/src/hub/PresenceAnywhereMount.tsx:79-208` and `frontend/src/hub/presenceSources.ts:20-145`.
- Live model/provider state, risk state, feed freshness, WebSocket/job state, and backend authorization are runtime prerequisites. Configuration alone is not proof of provider reachability; `api/ai_core.py:183-210` distinguishes configured/local runtime status and `frontend/src/hub/presenceSources.ts:70-145` preserves unknown/unavailable states.
- No live trading capability is implied by this reference. The AI Core router is read-only by design (`api/ai_core.py:12-25`); no trade was placed or attempted.

## Status, missing work, and blockers

**Status: partial.** The APEX-inspired capability is materially re-implemented in local code and wired to guarded routes and live-read surfaces, but the exact R-06 local record is missing, focused tests could not execute in the current checkout, and browser/visual runtime verification is not evidenced. The status is not `implemented` because the supplied completion standard rejects implementation claims based only on source presence or unexecuted tests.

Missing work:

1. Restore or provide the exact local record `docs/ai/research/2026-10-17/deep/06-01.md`; its absence prevents direct audit of the original inspection findings and any exact upstream revision/license evidence contained there.
2. Install/use the repository’s already-declared frontend dependencies in an authorized environment and run the focused Hub/presence tests; this audit intentionally did not install them.
3. Run a real browser pass for `/ai-core` and the presence overlay, including Super Admin/non-Super Admin authorization, route redirect, visual composition, WebGL fallback, reduced motion, live-region timing, focus restoration, Escape, and mobile layout. The repository’s own gap map says these remain unverified.
4. Execute authenticated integration/readiness checks for the AI Core and source endpoints; static route definitions do not prove backend/provider/feed availability.
5. Preserve the APEX-UI MIT attribution/branding boundary if additional upstream code is ever copied; current records say the implementation is a local reimplementation and branding is excluded (`docs/ai/REFERENCE_RESEARCH.md:31`).

Blockers:

- Exact R-06 local record missing at `docs/ai/research/2026-10-17/deep/06-01.md`.
- Frontend dependencies are not installed, so focused Vitest execution was blocked without installing them.
- No browser runtime evidence is available in this sandbox; visual and accessibility runtime claims remain unverified (`docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:99,108,127`).
- Live provider, feed, risk, WebSocket, and authenticated Super Admin service availability was not tested; no live-canary claim is made.

## Conclusion

R-06 is best classified as a **partial, statically evidenced local reimplementation of an APEX-UI-inspired spatial AI Hub/presence pattern**. The repository contains explicit APEX research/disposition records and a substantial local implementation, with route and server authorization plus truthful degraded-state handling. It does not contain the exact indexed deep record, and neither executable tests nor browser/runtime canaries were available in this read-only audit. No evidence supports claiming that the upstream APEX-UI project provides HOPEFX runtime, trading, model, or provider capability.
