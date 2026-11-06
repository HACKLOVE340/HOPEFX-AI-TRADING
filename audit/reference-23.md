# R-23 audit — Synthesia — research note

**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`
**Audit mode:** read-only repository inspection. No code, dependency, configuration, provider, browser, runtime, or trading operation was executed or changed. This report is the only requested file written.

## Structured result

| Field | Evidence-backed finding |
|---|---|
| ID | `R-23` |
| Title | `Synthesia — research note` |
| Local record | **Missing in this checkout:** the supplied reference index identifies docs/ai/research/2026-10-17/items/08-synthesia.md (record not in this checkout) as the exact local record (`/home/ubuntu/upload/Pasted_content_07.txt:758-761`), but no docs/ai/research/2026-10-17/ directory, Synthesia record, or equivalent R-23 file is present. A repository-wide filename and content search found no exact local record. |
| Upstream sources | `https://github.com/synthesia-ai/interactive-avatar-quickstarts` — the sole upstream URL supplied for R-23 (`/home/ubuntu/upload/Pasted_content_07.txt:758-761`); the same repository-to-reference mapping appears at `/home/ubuntu/upload/Pasted_content_07.txt:1303`. No commit, release, license URL, or rights note is supplied in the index. |
| Capability | Synthesia interactive-avatar quickstarts are relevant as a reference for a hosted synthetic-avatar/presenter or interactive-avatar experience. The repository does **not** evidence a Synthesia adapter, hosted avatar session, provider media transport, or Synthesia-specific capability. HOPEFX instead contains a first-party local Three.js/React Three Fiber Presence analogue and a separate generic tutorial avatar-provider abstraction. These are architectural neighbours only, not implementation of R-23. |
| Implementation paths | **No R-23 implementation path found:** no Synthesia SDK import, API client, provider URL, adapter, session/token service, webhook, asset, or Synthesia-specific environment variable. Adjacent non-Synthesia evidence: `frontend/src/hub/LivePresence3D.tsx:1-22,24-41` (local primitive 3D figure, accessible DOM control, WebGL fallback); `frontend/src/hub/AIHubThreeScene.tsx:284-329` (explicitly decorative WebGL layer with pointer events disabled); `api/ai_core_actions.py:228-241` (admin-gated local avatar forms and “presentation only; no background action”); `tutorials/generator.py:224-240` (generic paid avatar-provider seam that only checks `TUTORIAL_AVATAR_API_KEY` and reports `provider_key_missing`, without selecting or calling Synthesia). |
| Routes | **No Synthesia route exists.** Related first-party routes/surfaces are the frontend hub routes `/analytics`, `/community`, `/account`, and admin-gated `/operations` (`frontend/src/App.tsx:598-606`), plus the AI redirect `/ai` → `/ai-core` (`frontend/src/App.tsx:602`). The backend registers `api.ai_core_actions` (`core/router_registry.py:211-221`) and exposes `GET /api/ai-core/presence-capabilities` through `api/ai_core_actions.py:228-241`; that endpoint reports browser/cloud speech, local avatar forms, and an explicit presentation-only boundary. There is no `/synthesia`, avatar-session, provider-token, media/WebRTC, or Synthesia webhook route. |
| Tests | No test imports or names Synthesia or the indexed quickstart repository. Adjacent static test evidence includes `frontend/src/test/hub_live_presence_3d.test.tsx:1-49` (headless no-WebGL fallback and presence-reason behavior), `tests/unit/test_spatial_capabilities.py:1-28,151-198` (spatial-register evidence/gap rules and shipped-register checks), and `tests/unit/test_spatial_world.py` (typed local graph/refusal behavior). These tests do not verify Synthesia SDK compatibility, provider authentication, hosted avatar session creation, media exchange, webhook handling, or live runtime behavior. No tests were executed during this audit. |
| Runtime requirements | A real Synthesia capability would require a reviewed/pinned provider integration, Synthesia account/credentials, server-side secret and session/token boundary, tenant/role authorization, provider endpoint reachability, browser media/session transport, observable status/error/freshness states, and mocked plus integration/live-canary tests. None is declared for R-23. The adjacent local 3D surface requires frontend dependencies `@react-three/fiber` 9.8.2 and `three` 0.186.1 (`frontend/package.json:39,56`), but those dependencies do not provide Synthesia functionality. The generic tutorial seam requires `TUTORIAL_AVATAR_API_KEY` (`tutorials/generator.py:224-240`), but no provider identity or Synthesia contract is bound to it. |
| Status | `reference-only` |
| Verification level | `static` |
| Missing work | Restore or supply the exact indexed local record, including reviewed upstream revision, license/rights/attribution notes, intended capability boundary, and acceptance criteria. If Synthesia is product-required, decide whether the target is a hosted interactive-avatar integration or only a first-party local Presence analogue; then add a bounded provider adapter, declared SDK/API contract, secret/config schema, authenticated session/token route, tenant and role authorization, media transport, refusal/degraded states, correlation/audit evidence, and mocked/integration/live-canary coverage. Prove the full chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary → UI truth state` required by `/home/ubuntu/upload/Pasted_content_08.txt:11-17,29-57,93-117`. If it is not product-required, retain the explicit reference-only disposition in the R-01…R-91 matrix. |
| Blockers | The exact R-23 local record is absent (`/home/ubuntu/upload/Pasted_content_07.txt:758-761`). No Synthesia code, SDK/API dependency, provider configuration, route, session adapter, media transport, or R-23-specific test was found. The upstream URL is unpinned and the index supplies no license/rights or revision details, so version-specific behavior and reuse obligations cannot be assessed. No credentialed Synthesia provider or browser/media canary was available or run. The repository's local WebGL/3D Presence is explicitly decorative or local and cannot establish hosted Synthesia capability (`frontend/src/hub/AIHubThreeScene.tsx:284-329`; `api/ai_core_actions.py:239-240`). |
| Evidence summary | The supplied index defines R-23 as `Synthesia — research note`, points to the missing docs/ai/research/2026-10-17/items/08-synthesia.md (record not in this checkout), and supplies only `https://github.com/synthesia-ai/interactive-avatar-quickstarts` (`/home/ubuntu/upload/Pasted_content_07.txt:758-761`; mapping at `:1303`). Static repository inspection found no Synthesia-specific implementation, dependency, configuration, route, media/session adapter, or test. HOPEFX does have a local Three.js/React Three Fiber Presence (`frontend/package.json:39,56`; `frontend/src/hub/LivePresence3D.tsx:1-22`) and generic tutorial avatar-provider seam (`tutorials/generator.py:224-240`), but the former is a local visual analogue and the latter is provider-agnostic and key-gated; neither proves Synthesia integration. The defensible disposition for this exact reference is therefore `reference-only` at `static` verification, with the local record, rights/revision review, provider contract, runtime evidence, and canary verification missing. |

## Detailed evidence

### 1. Reference identity and local-record check

The exact supplied R-23 entry is:

- `R-23 — Synthesia — research note`
- Local record: docs/ai/research/2026-10-17/items/08-synthesia.md (record not in this checkout)
- Upstream source: `https://github.com/synthesia-ai/interactive-avatar-quickstarts`

These facts are recorded at `/home/ubuntu/upload/Pasted_content_07.txt:758-761`. The repository has no matching local record or indexed research directory. The source-to-reference table independently maps `synthesia-ai/interactive-avatar-quickstarts` to R-23 at `/home/ubuntu/upload/Pasted_content_07.txt:1303`.

The completion plan requires one row per reference with local evidence, upstream sources, capability, implementation, routes, tests, runtime requirements, status, verification level, missing work, and blockers (`/home/ubuntu/upload/Pasted_content_08.txt:29-57`). Because the exact local record is absent, its research findings, reviewed revision, rights/attribution status, and intended acceptance criteria cannot be recovered from this checkout.

### 2. No Synthesia implementation

A repository-wide case-insensitive search outside the audit reports found no `synthesia`, `synthesia-ai`, or `interactive-avatar-quickstarts` identifier except the generic documentation comment in `tutorials/generator.py:225`. That comment says the provider may be “e.g. HeyGen/Synthesia,” but the implementation only reads the generic `TUTORIAL_AVATAR_API_KEY` and returns `provider_key_missing` when it is absent (`tutorials/generator.py:224-240`). It does not identify a provider, import an SDK, call a Synthesia endpoint, create a hosted avatar session, or exchange media.

The local 3D Presence is a separate first-party implementation. `frontend/src/hub/LivePresence3D.tsx:1-22` describes a jointed figure built from primitives, loaded lazily, with a caller-provided fallback when WebGL cannot run. `frontend/src/hub/AIHubThreeScene.tsx:284-329` explicitly labels its layer decorative, assigns `aria-hidden="true"`, and disables pointer events. These facts support a local visual analogue only; they do not establish an external avatar-provider integration.

The backend Presence capability endpoint likewise reports only browser-native/cloud speech, local avatar forms, and a hard boundary of `presentation only; no background action` (`api/ai_core_actions.py:228-241`). It does not mention Synthesia or provide a provider session.

### 3. Routes and authorization boundary

No route contains Synthesia or an avatar-provider session contract. The frontend routes relevant to the broader hub are `/analytics`, `/community`, `/account`, and admin-only `/operations` (`frontend/src/App.tsx:598-606`), while `/ai` redirects to `/ai-core` (`frontend/src/App.tsx:602`). The backend router registry imports and registers the first-party AI Core actions router among core routers (`core/router_registry.py:211-221`).

`api/ai_core_actions.py:228-241` defines the related `GET /api/ai-core/presence-capabilities` operation and guards it with the admin dependency. Its response is a capability description, not a Synthesia session or media endpoint. No provider-token, avatar-session, WebRTC/media, callback, or Synthesia webhook route was found.

### 4. Tests and verification boundary

The local tests establish only adjacent behavior. `frontend/src/test/hub_live_presence_3d.test.tsx:1-49` covers headless fallback behavior when WebGL is unavailable and verifies that Presence states have reasons. `tests/unit/test_spatial_capabilities.py:1-28,151-198` tests the spatial register's evidence/gap/status discipline and shipped-register resolution. `tests/unit/test_spatial_world.py` tests the local typed component graph and refusal semantics. None imports a Synthesia package or exercises Synthesia authentication, session creation, avatar streaming, media exchange, or provider failure handling.

No tests were run. Therefore the verification level is `static`, not `unit`, `component`, `integration`, or `live-canary`.

### 5. Dependency, configuration, and rights gaps

The frontend declares `@react-three/fiber` and `three` (`frontend/package.json:39,56`) for the local 3D visual layer. No Synthesia SDK/API package, provider URL, or Synthesia-specific environment variable is declared in the inspected manifests/configuration. The only generic avatar configuration evidence is `TUTORIAL_AVATAR_API_KEY` in `tutorials/generator.py:224-240`; this is not tied to Synthesia and does not prove provider reachability.

The supplied R-23 entry has no pinned revision, license URL, or attribution/rights note (`/home/ubuntu/upload/Pasted_content_07.txt:758-761`). Consequently, upstream version behavior and reuse obligations cannot be assessed from the supplied materials. Any future integration would need explicit provider and rights review before being treated as product capability.

### 6. Disposition

The completion plan says configuration, visual assets, and reference entries are non-operational until runtime proof exists, and requires explicit blocked/missing evidence rather than a “READY” claim (`/home/ubuntu/upload/Pasted_content_08.txt:19-27,93-117`). R-23 has no local record and no Synthesia adapter or runtime chain. The local Presence and generic avatar-provider seam are useful architectural context but are not evidence of Synthesia implementation. The defensible status is therefore `reference-only`, with `static` verification.
