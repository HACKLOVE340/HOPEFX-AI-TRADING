# R-07 audit — D-ID Agents

**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`  
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`  
**Audit mode:** read-only; no code, dependencies, credentials, providers, or trades were changed or executed.

## Exact reference record and upstream sources

The supplied reference index (`/home/ubuntu/upload/Pasted_content_07.txt:590-593`) identifies:

- **ID/title:** `R-07 — D-ID Agents — deep inspection for HOPEFX AI Hub`
- **Local record:** `docs/ai/research/2026-10-17/deep/07-07.md`
- **Indexed upstream URL string:**
  `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/RISK_MANAGEMENT.mdhttps://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/ai/AI_HUB_DECISIONS.mdhttps://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/ai/research/2026-10-17/voice-playback-ownership.mdhttps://github.com/de-id/agents-sdkhttps://github.com/de-id/agents-sdk-demohttps://github.com/de-id/agents-sdk/blob/main/LICENSE`

The concatenated index value resolves to these six source URLs:

1. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/RISK_MANAGEMENT.md`
2. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/ai/AI_HUB_DECISIONS.md`
3. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/arena/340fc2bc-hopefx-ai-trading/docs/ai/research/2026-10-17/voice-playback-ownership.md`
4. `https://github.com/de-id/agents-sdk`
5. `https://github.com/de-id/agents-sdk-demo`
6. `https://github.com/de-id/agents-sdk/blob/main/LICENSE`

The same index cross-reference lists `de-id/agents-sdk` and `de-id/agents-sdk-demo` against R-07/R-22 at `/home/ubuntu/upload/Pasted_content_07.txt:1271-1272`.

The indexed local record does **not** exist in this checkout: `test -e docs/ai/research/2026-10-17/deep/07-07.md` returned false and `git ls-files` returned no path. The repository’s own phase report independently records this absence and says no D-ID code was used (`docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md:77-83`).

## Capability interpretation

R-07 is a research/reference input for an AI Hub presence or agent presentation using D-ID Agents. It does not establish that HOPEFX has a D-ID runtime. The relevant product capability would require a D-ID provider adapter/SDK, credential/configuration contract, authenticated session or media route, authorization and quota policy, observable provider state, and a canary proving a provider response. None of those D-ID-specific elements is present in the repository.

The repository does have adjacent, deliberately bounded local capabilities:

- `api/ai_core_actions.py:228-241` exposes `GET /api/ai-core/presence-capabilities`; it reports browser-native speech, optional ElevenLabs/OpenAI cloud voice, opt-in haptics, and local avatar forms. It explicitly returns `local_assets_only: true`, `biometric_likeness: false`, and `boundary: presentation only; no background action`.
- `api/voice.py:1-23,47-188` implements optional authenticated TTS/STT through ElevenLabs/OpenAI, not D-ID. It returns 503 when no configured provider exists and does not place orders.
- `frontend/src/hub/PresenceCore.tsx:1-31,123-151` draws a local canvas presence whose canvas is decorative and whose text is authoritative.
- `frontend/src/hub/head.ts:1-55` implements deterministic local grapheme-derived mouth movement from measured speech progress, with an explicit unmeasured state; this is not a D-ID face, avatar, or provider integration.
- `frontend/src/hub/speechBus.ts:1-43` transports local speech frames to presence surfaces; `frontend/src/hooks/useVoice.ts:1-25` uses browser Web Speech and optional cloud TTS/STT.
- `api/profiles.py:273-329` and `tests/unit/test_profile_avatar_upload.py:1-50` implement user-uploaded image avatars only. This is unrelated to D-ID Agents.

## Routes and authorization

Relevant existing routes/surfaces are adjacent implementations, not R-07 routes:

- `GET /api/ai-core/presence-capabilities` — admin-gated by `_admin` in `api/ai_core_actions.py:228-229`.
- `GET /api/voice/status`, `POST /api/voice/tts`, `POST /api/voice/stt` — authenticated/quota-gated cloud voice routes in `api/voice.py:20-23,47-188`; registration is attempted in `core/router_registry.py:312-320`.
- `POST /api/profiles/me/avatar`, `GET /api/profiles/avatar/{name}` — authenticated upload/static retrieval routes in `api/profiles.py:273-329`.
- The frontend consumes the presence and capability endpoints through `frontend/src/hooks/useApi.ts:636-665`; voice through `frontend/src/hooks/useApi.ts:1860-1875`.

No route contains a D-ID provider/session/stream/agent operation, and no D-ID authorization or plan entitlement is defined. The route list above therefore must not be interpreted as proof of D-ID support.

## Tests and verification

Existing tests verify local adjacent behavior only:

- `frontend/src/test/hub_head.test.ts:1-118` covers deterministic mouth shapes, measured versus unmeasured progress, reduced motion, and gaze bounds.
- `frontend/src/test/the_presence_everywhere_talks.test.tsx:1-118` verifies speech-bus wiring into the presence head and that speech stops correctly.
- `frontend/src/test/hub_speech_highlight_reaches_the_plane.test.tsx:1-150` verifies speech-driven panel highlighting and accessibility state.
- `frontend/src/test/presence_core.test.tsx:1-180` verifies textual presence state, accessible canvas treatment, measured risk headroom, and reduced-motion behavior.
- `frontend/src/test/governed_action_panel.test.tsx:1-45` verifies opt-in presentation controls and that auto-start speech/haptics remain off.
- `tests/unit/test_ai_core_governed_actions.py:1-54` verifies the local presence capability response, including `auto_start: false`, opt-in haptics, and non-biometric local avatar forms.
- `tests/unit/test_profile_avatar_upload.py:1-50` verifies image upload persistence, media-type rejection, and traversal rejection.

These are static/component/unit evidence for HOPEFX-owned presentation and voice boundaries. There is no D-ID-specific unit, component, integration, provider, or live-canary test. No test was run as part of this read-only audit; verification is based on repository inspection and the cited test source files.

## Dependency and configuration audit

`frontend/package.json:30-56` contains React, Three.js, and `@react-three/fiber`, but no D-ID package. `requirements.txt`/`requirements-ci.txt` contain OpenAI-related dependencies, but no D-ID Agents SDK. The inspected environment templates contain `OPENAI_API_KEY` (`.env.example:525`, `.env.production.example:149-150`) and no D-ID-specific key or endpoint. The only related cloud-voice configuration read by implementation is `ELEVENLABS_API_KEY`/`OPENAI_API_KEY` in `api/voice.py:60-77`; this is not evidence of D-ID access.

## Classification

- **Status:** `reference-only`
- **Verification level:** `static`

`reference-only` is the appropriate status because R-07 is present in the supplied index and is discussed as an external reference, but its local record is missing and no D-ID capability is implemented. The adjacent local presence/voice behavior is real code with tests, but it is not a D-ID implementation and must not be promoted to `implemented` for R-07.

## Missing work and blockers

1. Restore or otherwise supply the missing local record at `docs/ai/research/2026-10-17/deep/07-07.md`; its absence is directly evidenced by the filesystem and by `docs/ai/AI_CORE_PRESENCE_PHASE1_REPORT_2026-10-25.md:78`.
2. Decide whether D-ID is required or merely informative. If required, define a bounded adapter rather than treating the local canvas/avatar as equivalent.
3. If integration is approved, add a declared D-ID dependency or documented HTTP adapter, secret names and environment contract, provider/session lifecycle, authorization/entitlement checks, timeout/error/refusal behavior, audit/correlation fields, and a non-live canary using an isolated test account/session. None currently exists.
4. Add D-ID-specific route/component/integration tests and explicit UI truth states for unavailable, unconfigured, refused, stale, and provider-failure cases.
5. Review and record license/terms/attribution for the D-ID SDK and demo before redistribution; the indexed license URL is evidence of a required rights review, not evidence that review has occurred in this checkout.

**Blockers:** missing local record; no D-ID SDK or adapter; no D-ID credential/configuration; no D-ID route or authorization contract; no D-ID provider evidence; no D-ID canary or integration test. Live provider capability cannot be claimed from the local avatar, browser speech, OpenAI/ElevenLabs voice, Three.js, or passing local presentation tests.
