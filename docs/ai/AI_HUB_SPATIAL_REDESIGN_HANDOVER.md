# HOPEFX AI Hub spatial redesign — handover

> **Superseded (owner, 2026-10-20).** The static concept image is no longer the art layer, and the AI Hub page is retired: `/ai` redirects to AI Core, whose Destinations tab carries these capabilities. See `docs/ai/AI_HUB_DECISIONS.md`, "Owner direction, 2026-10-20". The rest of this handover describes the spatial work as it was built.


**Date:** 2026-10-20
**Repository/branch:** `HACKLOVE340/HOPEFX-AI-TRADING`, `arena/eeb9ce1b-hopefx-ai-trading`
**Base:** `997518726e62358b797ec7308859fe3cf364e37a` — “Remediate truth-audit findings: Hub boundary, 2FA refresh, signal and deploy fixes”
**Status:** UI implementation and documentation are prepared on top of that base. This is a branch push only; no deploy, publication, trading operation or production API write was performed.

## What changed

The existing `/ai` Hub is now an immersive, image-led spatial navigator. It uses the approved HOPEFX AI Hub concept as the art layer, retaining the central luminous humanoid, five glass capsule portals, orbital observatory, distant citadel, planets, reflective platform and the exact concept copy. The page adds an actual Three.js orbital/architectural layer, a zoomable/pannable outer scene, an enterable stylized chamber, a citadel return path, contextual workspace inspector, route-backed seven-destination architecture map, keyboard command launcher, and a mobile landmark rail. Navigation carries selected workspace context into existing application routes.

The five capsules and meaningful landmarks are accessible DOM controls; the decorative WebGL canvas itself is `aria-hidden` and non-interactive. This prevents an unlabeled canvas from becoming the only interface. The embedded “ONLINE” and risk-level copy is concept artwork, not live state. The page separately reports the real app-store feed/WebSocket/job status and labels unverified feeds accordingly. Its scope banner states that no live market, portfolio or risk values are displayed and no write actions are available.

### Changed files

| Path | Purpose |
|---|---|
| frontend/src/pages/Hub.tsx (deleted 2026-12-07 by ADR 0073; the sidebar no longer has hubs) | Delegates only the existing `ai` hub to the new experience; other hubs keep their current shell and behavior. |
| AIHubScene.tsx (removed 2026-10-23, see `docs/ai/OWNER_DIRECTIVES.md`) / `.css` | Semantic scene, five portals, seven landmarks, context-preserving routes, details, zoom/pan, command search, mobile rail and responsive treatment. |
| `frontend/src/hub/AIHubThreeScene.tsx` | Lazy-loaded, reduced-motion-aware Three.js outer architecture and inner chamber, renderer cleanup and WebGL fallback. |
| the concept WebP in the public folder | Approved 2560×1440 concept image, optimized to about 702 KiB and included in the static PWA precache. |
| `frontend/package.json` / `package-lock.json` | Exact-pinned `three` and `@types/three`. |
| `frontend/vite.config.ts` | Adds the static concept WebP to the PWA asset precache. |
| ai_hub_scene_interactions.test.tsx (removed 2026-10-23) | Regression coverage for portals, routes, citadel transition, keyboard/search, accessible concept copy, source status and mobile waypoints. |
| `docs/ai/AI_HUB_DECISIONS.md` | Adds the user-approved page-scope spatial redesign decision without changing D5. |
| `docs/ai/AI_HUB_REMAINING_PLAN.md`, `docs/ai/MASTER_OUTSTANDING.md`, `docs/audit/FRONTEND_HANDOVER.md` | Current UI status, correct D5/2FA distinction, known gaps and pointers to this handover. |
| `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md` | Records the owner-supplied BOPS URL, reviewed commit and design-only role. |

## Route and authorization policy — do not change casually

The page remains the existing `/ai` route, protected by the exact Super Admin UI guard. Its Hub GET inputs remain protected by server `_hub_operator` and are not given a new client-side access path. The Hub reads only existing sanitized capability/telemetry inputs and existing app-store feed/job status. It creates no API endpoint and provides no unregistered write, job submit/cancel, broker, account, live-trading or integration-enable action. `/ai-core` remains a separate Admin/Super Admin page with its existing tabs and contracts.

The latest Arena base enforces TOTP on the existing `api/superadmin/*` route family. Migration `e2f3a4b5c6d7` persists `user_sessions.two_factor_verified`; login records the claim and token refresh carries it forward. Pre-migration sessions default to unverified and need a new TOTP login. **D5 intentionally excludes the two AI Hub GET endpoints from TOTP.** Keep that explicit scope: do not weaken the Super Admin route family, do not claim every AI/Core read endpoint has 2FA, and do not add TOTP to Hub reads without a new owner decision.

OrgoAI/BOPS was inspected read-only at commit `62c7f98d8873707cf792ee518e06868d4f622cde`. Only abstract workflow patterns were used: workspace-first grouping, context retention, global summon/search, status, follow/pin and distinct inspect/approve/execute states. No BOPS code, screen, asset, branding or copy was reused; its FSL-1.1-ALv2 restriction remains relevant to any future reuse.

## Verification on the latest base

| Check | Result |
|---|---|
| `npm run typecheck` | Passed. |
| `npm test` | 230 test files passed. The runner reported 68.72 seconds elapsed. |
| `npm run build` | Passed; production bundle and PWA service worker generated. |
| Changed-file ESLint | Passed for the Hub TS/TSX and Vite config files. |
| `git diff --check` | Passed. |
| Desktop and 390 CSS-pixel mobile visual review | Captured at `/home/ubuntu/screenshots/hopefx-ai-hub-desktop.png` and `/home/ubuntu/screenshots/hopefx-ai-hub-mobile.png`; the mobile rail scrolls horizontally. |
| Focused backend 2FA/Hub tests from this sandbox | Not run: neither `.venv/bin/pytest` nor a system `pytest` executable is available (exit 127). This is an environment limitation, not a test failure. The UI change does not modify backend auth/session files. The latest branch retains its own auth tests and remediation evidence. |

The new lazy Three.js chunk is 577.50 KiB raw / 146.08 KiB gzip and is loaded only when the `/ai` scene needs it. The static PWA precache is 99 entries / 4,861.04 KiB. The build emitted a non-blocking existing `[INEFFECTIVE_DYNAMIC_IMPORT]` warning for `src/hub/handRuntime.ts`, which is also imported statically by `useHandGestures.ts`; that warning is unrelated to this change.

## Explicit remaining work

1. **Authenticated application smoke test:** in the normal staging/preview environment, open `/ai` as a Super Admin and confirm the existing sanitized read/status paths. Verify that an Admin and trader remain blocked from `/ai` and the two Hub server reads, while `/ai-core` continues to follow its separately recorded Admin/Super Admin policy. No credentials or authenticated external app were available in this sandbox.
2. **Backend test execution:** run the focused 2FA refresh, Super Admin route and Hub-boundary tests in the repository's standard Python environment/CI, because `pytest` was unavailable locally. Do not treat the inability to launch pytest as a pass.
3. **True architectural 3D depth:** the approved concept is a static WebP art layer; the current Three.js layer adds procedural orbits, planets, arch/pillars and a stylized inner chamber. The citadel control enters that chamber, but this is not a fully authored navigable 3D city/castle or GLB interior. If the user wants each building physically explorable, that is a distinct next visual-asset and scene-authoring phase, not something this commit should claim is complete.
4. **Mobile/offline performance:** the seven-point mobile rail is present and horizontally scrollable. Validate it on a real narrow device and measure first-load/offline behavior with the 4.86 MiB precache; optimize the hero image or cache strategy only if those measurements require it.
5. **Review and release:** this branch push is not deployment. Any merge/release must follow the existing evidence- and digest-gated workflow. The still-open `SuperAdminGuard` route-disclosure question and the deliberate D5 decision about Hub TOTP are separate owner/security decisions, not silently changed by this UI work.

## Preview and design records

The standalone Webdev prototype at `/home/ubuntu/hopefxhub` remains disconnected from live APIs and has auto-publish off. Obsidian's design vault is `/home/ubuntu/hopefx-ai-hub-vault`, with `AI Hub Design Brief.md`, `HOPEFX AI Hub.canvas` and the approved concept asset. This handover and the source-controlled scene are the authoritative record of the implemented repository work.


## Separate repository-wide security notice

GitHub's response to the Arena push reported **37 vulnerability alerts on the repository's default branch: 4 critical, 17 high and 16 moderate**. This notice names the default branch; it does not say the AI Hub feature branch introduced them, and this UI change did not attempt to remediate them. Add a separate dependency/security triage at [the repository Dependabot alerts page](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/security/dependabot).
