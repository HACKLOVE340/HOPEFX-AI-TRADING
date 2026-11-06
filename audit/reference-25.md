# R-25 audit — Tavus CVI — HOPEFX AI Hub reference

Date: 2026-10-25  
Repository: `/home/ubuntu/HOPEFX-AI-TRADING`  
Branch: `arena/eeb9ce1b-hopefx-ai-trading`  
Audit mode: read-only; no code, dependencies, runtime services, providers, or trades were changed or run.

## Structured result

| Field | Evidence-backed value |
|---|---|
| ID | `R-25` |
| Title | `Tavus CVI — HOPEFX AI Hub reference` |
| Local record | `docs/ai/research/2026-10-17/items/10-tavus.md` — **missing in this checkout**. The supplied index names this path, but `test -f` failed and no matching Tavus item was found under `docs/`. |
| Upstream sources | `https://github.com/Tavus-Engineering/tavus-examples` (the exact URL supplied by the reference index; the index also maps `Tavus-Engineering/tavus-examples` to R-25). |
| Capability | Tavus CVI / conversational video interface as an interactive avatar or realtime video-presence provider for the HOPEFX AI Hub. This is an external reference capability, not evidence that HOPEFX has a Tavus adapter. |
| Implementation paths | Generic, non-Tavus presence implementation: `frontend/src/hub/PresenceCore.tsx`; `frontend/src/hub/LivePresence3D.tsx`; `frontend/src/hub/PresenceStage.tsx`; `frontend/src/hub/PresencePicture.tsx`; `frontend/src/hub/PresenceAnywhere.tsx`; `frontend/src/hub/PresenceAnywhereMount.tsx`; `frontend/src/hub/PresenceReferenceCards.tsx`; `api/ai_core.py`; `api/ai_core_actions.py`. The relevant server contract explicitly returns `avatar: { forms: ["neutral", "robot", "human"], local_assets_only: true, biometric_likeness: false }` in `api/ai_core_actions.py:228-239`; this is local presentation, not Tavus/CVI. No Tavus-specific implementation path was found by repository-wide search. |
| Routes | Frontend: `/ai-core` in `frontend/src/App.tsx:712-713`, guarded by `superAdminOnly`; legacy `/ai` redirects to `/ai-core` at `frontend/src/App.tsx:602`; the authenticated super-admin-only ambient mount is at `frontend/src/App.tsx:748`. Backend: `/api/ai-core/presence` in `api/ai_core.py:771-834`; `/api/ai-core/presence-capabilities` in `api/ai_core_actions.py:228-240`; `/api/ai-core/capabilities/app` is consumed by `frontend/src/hub/PresenceAnywhereMount.tsx:48,127-129`. None is a Tavus/CVI session or video route. |
| Tests | Generic presence tests exist: `frontend/src/test/presence_core.test.tsx` (text equivalent, accessible state, measured/unknown risk, reduced motion); `frontend/src/test/presence_reference_cards.test.tsx` (five cards, live/unknown readings, dialog/focus behavior, provider absence/failure); `frontend/src/test/hub_live_presence_3d.test.tsx` (headless WebGL fallback and accessible reason); `frontend/src/test/governed_action_panel.test.tsx` (local avatar-form capability and opt-in presentation controls). `tests/unit/test_ai_core_surface.py` is cited by `docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md:24-27` for the generic Presence API. **No test names, fixtures, mocks, or assertions mention Tavus, CVI, Tavus session creation, Tavus credentials, realtime video, WebRTC negotiation, provider callbacks, or Tavus failure behavior.** These tests do not verify R-25. |
| Runtime requirements | For the generic local presence, the repository evidence requires the HOPEFX frontend, the `/api/ai-core` backend, authenticated super-admin access for the Hub surface, browser canvas/WebGL where the 3D path is used, and configured model/data endpoints for live readings; unavailable data is intentionally shown as unknown/degraded. For Tavus/CVI specifically, the required Tavus account/provider credentials, SDK or API adapter, session/token exchange, realtime transport (for example WebRTC or the provider's documented transport), callback/lifecycle handling, authorization, observability, and a credentialed canary are **not present or evidenced in this checkout**. `frontend/package.json` contains `@react-three/fiber`, `three`, and `@types/three`, but no Tavus package; the searched manifests contain no Tavus/CVI provider variable. |
| Status | `reference-only` |
| Verification level | `unverified` |
| Missing work | Restore or add the supplied-index local record at `docs/ai/research/2026-10-17/items/10-tavus.md` with provenance and rights/licensing notes; decide whether Tavus is a required product capability or informative reference; if required, select and pin an approved Tavus integration, add a server-side credential/token boundary and client adapter, define route and typed session contracts, enforce the existing Hub authorization boundary, add lifecycle/error/timeout/disconnect/retry states, add audit/telemetry and explicit generated/live/unavailable truth states, and add unit/component/integration tests plus a paper-safe or non-financial provider canary. Do not infer Tavus support from the existing local 2D/3D presence. |
| Blockers | The exact local R-25 record named by the supplied index is absent. No Tavus/CVI code, dependency, configuration variable, route, provider credential evidence, session exchange, realtime transport, callback handler, or Tavus-specific test exists in the repository search. A live Tavus verification would require external credentials/provider access and was not attempted under this read-only audit. |
| Evidence summary | The supplied reference index identifies R-25 at lines 771-774 as `Tavus CVI — HOPEFX AI Hub reference`, local record `docs/ai/research/2026-10-17/items/10-tavus.md`, and upstream `https://github.com/Tavus-Engineering/tavus-examples`; it also maps that repository to R-25 at line 1259. The local record is missing. HOPEFX does have a generic, evidence-oriented AI presence surface and tests, but `api/ai_core_actions.py:228-240` labels avatar forms as local assets only, while `frontend/src/hub/LivePresence3D.tsx` implements a Three.js primitive figure and `frontend/src/hub/PresenceCore.tsx` implements a canvas/text presence. The route wiring in `frontend/src/App.tsx:602,712-713,748` and backend endpoints in `api/ai_core.py:771-834` are HOPEFX presence routes, not Tavus routes. Because no Tavus-specific chain from reference → adapter → authorization → provider → observable evidence → canary exists, R-25 is reference-only at unverified level. |

## Detailed evidence notes

### Supplied reference index

The exact local index entry is in `/home/ubuntu/upload/Pasted_content_07.txt:771-774`:

- `R-25 — Tavus CVI — HOPEFX AI Hub reference`
- `Local record: docs/ai/research/2026-10-17/items/10-tavus.md`
- `Full GitHub source URLs: https://github.com/Tavus-Engineering/tavus-examples`

The repository cross-reference is `/home/ubuntu/upload/Pasted_content_07.txt:1259`, mapping `Tavus-Engineering/tavus-examples` to `R-25`.

### Missing local record

A direct filesystem check found no `docs/ai/research/2026-10-17/items/10-tavus.md`; `find docs` also returned no Tavus item. This is missing reference evidence, not evidence of a failed provider integration.

### What exists locally

The generic AI Core presence architecture is documented in `docs/ai/AI_CORE_LAYOUT_DECISION_2026-10-23.md:39-49` and `docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md:11-18,20-36`. The latter explicitly says the visual Presence scene is not proof that a provider answered and that the artwork is presentation only (`:13,18,36`). It records generic Presence API/test status, not Tavus status.

`frontend/src/hub/LivePresence3D.tsx` constructs a primitive Three.js figure, uses a fallback when WebGL is unavailable, and exposes an accessible button. `frontend/src/hub/PresenceCore.tsx` draws the local canvas presence and supplies text/live-region equivalents. These are presentation surfaces and do not contain Tavus imports, session APIs, or provider calls.

`frontend/src/hub/PresenceReferenceCards.tsx` fetches HOPEFX status endpoints for feed, risk, model route, and agents. Its own comments state that readings are live or unknown and that provider-down is only shown when measurable from those endpoints. This supports truthful generic UI behavior but does not establish a Tavus media path.

The server-side capability response in `api/ai_core_actions.py:228-240` is especially dispositive for the avatar question: it reports local avatar forms and `local_assets_only: True`, with cloud TTS separately reported. No external avatar provider is named.

### Dependencies and configuration

`frontend/package.json` includes Three.js presentation dependencies (`@react-three/fiber`, `three`, `@types/three`) but no Tavus SDK. Repository manifest/configuration searches across `pyproject.toml`, `requirements*.txt`, `frontend/package.json`, `.env.example`, frontend environment files, and config JSON found no Tavus/CVI dependency or provider variable. Existing generic `avatar` mentions concern profile uploads, tutorial-provider placeholders, or local presentation and are not Tavus evidence.

### Verification boundary

No live provider call, external credential check, browser session against Tavus, or trading action was performed. The generic presence test files may be unit/component evidence for HOPEFX presentation behavior, but R-25 remains `unverified` because no assertion covers the Tavus/CVI capability itself.
