# R-08 audit — OpenAI Realtime API

**Audit scope:** exactly R-08 from `/home/ubuntu/upload/Pasted_content_07.txt` against branch `arena/eeb9ce1b-hopefx-ai-trading` in `/home/ubuntu/HOPEFX-AI-TRADING`.

**Method and safety:** read-only repository inspection. No code, dependency, environment, or configuration changes were made. No live provider call, live trade, or runtime capability is claimed. The pre-existing untracked files `audit/reference-01.md` through `audit/reference-07.md` were not modified.

## 1. Reference identity and local record

The supplied reference index identifies:

- **ID:** R-08
- **Title:** OpenAI Realtime API — deep inspection for HOPEFX AI Hub
- **Exact local record named by the index:** `docs/ai/research/2026-10-17/deep/08-22.md`
- **Local-record finding:** the path does not exist in the working tree, and `git ls-tree -r --name-only HEAD` also contains no `docs/ai/research/2026-10-17/deep/08-22.md` or `reference-08` record. This is missing local evidence, not evidence that the upstream capability is implemented.

The completion plan requires each row to link reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state, and says a capability must not be marked complete from configuration or documentation alone (`/home/ubuntu/upload/Pasted_content_08.txt:11-17`). The plan also explicitly requires status and verification level per reference (`Pasted_content_08.txt:29-42`).

## 2. Upstream sources from the supplied index

The R-08 record supplies these exact upstream URLs:

1. https://github.com/openai/openai-realtime-agents
2. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/LICENSE
3. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/src/app/App.tsx
4. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/src/app/agentConfigs/chatSupervisor/supervisorAgent.ts
5. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/src/app/api/session/route.ts
6. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/src/app/components/Transcript.tsx
7. https://github.com/openai/openai-realtime-agents/blob/94c9e9116b581052655cff7b756cc5e02771cda1/src/app/hooks/useRealtimeSession.ts
8. https://github.com/openai/openai-realtime-console
9. https://github.com/openai/openai-realtime-console/blob/ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb/LICENSE
10. https://github.com/openai/openai-realtime-console/blob/ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb/client/components/App.jsx
11. https://github.com/openai/openai-realtime-console/blob/ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb/client/components/SessionControls.jsx
12. https://github.com/openai/openai-realtime-console/blob/ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb/client/components/ToolPanel.jsx
13. https://github.com/openai/openai-realtime-console/blob/ab8b8f5852b47ec1b9ef73bf566851d0eeafddbb/server.js

The sixth URL is reproduced exactly as supplied by the index above only if interpreted literally; the index text itself shows `https://github.com/openai/openai-realtime-agents/.../Transcript.tsx` (the repository owner is `openai`, not a duplicated `openai/openai` path). The authoritative source text around R-08 is `/home/ubuntu/upload/Pasted_content_07.txt:601-604`.

## 3. Capability disposition

**Reference-informed capability:** a governed, full-duplex, low-latency voice/session surface for the HOPEFX AI Hub: microphone/audio session transport, model/provider session setup, agent instructions/tools, interim and final transcript rendering, interruption/barge-in, and explicit authorization and truth states around any tool action.

**What exists:**

- The repository has an authenticated cloud voice I/O API with `GET /api/voice/status`, `POST /api/voice/tts`, and `POST /api/voice/stt`; `api/voice.py:9-30,47,98-207` documents and implements these routes. TTS calls OpenAI `/v1/audio/speech` or ElevenLabs; STT calls OpenAI Whisper `/v1/audio/transcriptions` (`api/voice.py:54-56,126-154,157-207`).
- The voice router is optionally imported and registered by `core/router_registry.py:311-317,373-387`.
- The web client uses browser-native SpeechRecognition where available and a MediaRecorder upload fallback otherwise (`frontend/src/hooks/useVoice.ts:1-14,171-211,250-373,390-451`). The cloud fallback is short-clip push-to-talk, capped at 30 seconds and 10 MiB (`useVoice.ts:25-26,292-371`).
- AI Chat exposes microphone and read-aloud controls, previews cloud transcripts before sending, and surfaces transcribing/error states (`frontend/src/components/ai/AIChat.tsx:152-154,225-239,475-490,714-800`).
- A client-side conversation state machine supports barge-in cancellation, bounded transcript state, and cleanup (`frontend/src/hub/conversation.ts:4-37,73-157`). This is not an OpenAI Realtime transport; it injects generic speech-in/speech-out engines.
- Voice trading is explicitly superadmin-gated and requires confirmation before placing an order or activating the kill switch (`frontend/src/components/voice/VoiceTradingPanel.tsx:3-17,28-50,76-117`). It routes through existing trading APIs rather than a voice provider tool path (`VoiceTradingPanel.tsx:80-95`).

**What does not exist for R-08:**

- No local R-08 research record at `docs/ai/research/2026-10-17/deep/08-22.md`.
- No source/configuration occurrence of `OPENAI_REALTIME`, `REALTIME_API`, `EPHEMERAL`, or `WEBRTC`; the inspected environment files expose only general `OPENAI_API_KEY` and `OPENAI_MODEL` (`.env.example:514-526`; repository search found no Realtime-specific variables).
- No dedicated OpenAI Realtime session/token route. The only voice backend routes are the synchronous status/TTS/STT routes in `api/voice.py:19-30,97-207`.
- No Realtime/WebRTC audio client, SDP/session negotiation, ephemeral client-secret issuance, data-channel event handling, or OpenAI Realtime event adapter. Existing WebSocket code is for typed/live market, notification, community, or other application streams; it is not an OpenAI Realtime audio session (for example, `api/ws_live.py:1890-2006` and `ai/hub/capabilities.py:2075-2078` describe the generic typed transport).
- `requirements.txt:12-13,93` includes `websockets`, multipart handling, and the general `openai` package, but a dependency listing does not prove Realtime support or a working provider session. No Realtime-specific package or frontend client dependency appears in `frontend/package.json`.
- Existing repository research explicitly says the current web/mobile voice is authenticated STT/TTS push-to-talk, not verified real-time calling (`docs/ai/REFERENCE_RESEARCH.md:19-25,49-55`; `docs/ai/MOBILE_VOICE.md:3-25`).

## 4. Routes and UI surfaces

- **Canonical AI workspace:** `/ai-workspace`, declared in `frontend/src/App.tsx:617-621`; assistant is a tab of that workspace. Legacy AI paths redirect to `/ai-workspace?tab=...` (`App.tsx:398-403`).
- **Hub-to-assistant navigation:** `frontend/src/pages/Hub.tsx:104-112` navigates to `/ai-workspace?tab=assistant` with Hub context.
- **Voice API routes:** `/api/voice/status`, `/api/voice/tts`, `/api/voice/stt`, implemented in `api/voice.py:19-23,98-207` and registered via `core/router_registry.py:311-317,373-387`.
- **No R-08-specific route:** no `/api/realtime`, `/api/voice/session`, ephemeral-session route, SDP route, or OpenAI Realtime event WebSocket route was found.
- **Generic realtime route is not equivalent:** the repository capability registry labels `stack.realtime` as typed real-time transport at `api.ws_live` (`ai/hub/capabilities.py:2075-2078`), while R-08 requires a voice-agent session transport and provider/session lifecycle.

## 5. Tests and verification evidence

Relevant repository tests exist, but they verify adjacent browser/cloud voice behavior rather than OpenAI Realtime:

- `tests/unit/test_voice_api.py:5-16,61-146` covers provider status, mocked TTS/STT success, 503 behavior without keys, provider error mapping, auth override setup, empty upload, and size limits. It explicitly patches provider calls and makes no real network call (`test_voice_api.py:14-16`).
- `frontend/src/test/useVoice.test.ts:1-5,23-49,87-176,178-315` covers unsupported environments, browser recognition finalization, MediaRecorder/cloud STT fallback, cleanup, and cancellation. The cloud provider is mocked (`useVoice.test.ts:9-17,217-220`).
- `frontend/src/test/voice_conversation.test.ts:1-12,44-192` covers interruption/barge-in, turn taking, transcript ordering/bounds, muted captions, and cleanup using injected fake engines; it does not connect to a provider.
- `frontend/src/test/hub_voice_conversation.test.ts:1-29,114-300` covers pronunciation, push-to-talk, consent, interim/final transcript handling, and endpointing in a pure state machine.
- `frontend/src/test/ai_hub_is_superadmin_only.test.tsx:1-10,74-128` covers Hub visibility/requests and navigation reachability, not a Realtime session.
- Repository search found no test for an OpenAI Realtime session route, ephemeral credential issuance, SDP/WebRTC negotiation, Realtime event protocol, provider failover, live audio session, or R-08 canary.

**Verification level for this audit:** `static`. This report records source/test evidence from inspection; no test suite or live provider was run as part of this read-only audit. Even the existing unit tests are mocked and do not establish live provider capability.

## 6. Runtime requirements and blockers

A real R-08 implementation would require, at minimum, a provider-enabled OpenAI account/key with the Realtime capability, a server-owned authenticated session/ephemeral-token or equivalent credential flow, browser WebRTC/WebSocket media transport, model/session instructions and tool contracts, tenant/user authorization, transcript/audio privacy and retention policy, observability/correlation IDs, and a paper/read-only canary before any trading-capable action. None of these requirements is demonstrated as an end-to-end Realtime chain in this repository.

The current general provider configuration (`.env.example:514-526`) only declares `LLM_BACKEND`, `OPENAI_API_KEY`, and `OPENAI_MODEL`; it does not declare Realtime model/session/transport settings. The repository’s own design decision states that a later full-duplex project must establish platform, transport/session authentication, egress/privacy, consent/retention, operations ownership, and real-device/network benchmarks first (`docs/ai/MOBILE_VOICE.md:23-25`).

## 7. Final disposition

- **Status:** `partial`
- **Verification level:** `static`
- **Rationale:** related authenticated voice, TTS/STT, transcript, interruption, and safety UI are implemented and unit/component-tested, but the R-08 capability itself—OpenAI Realtime full-duplex session integration—is not present or runtime-verified. The missing local record and absence of Realtime-specific routes/configuration/tests are explicit evidence gaps, not reasons to upgrade the status to implemented.

## 8. Missing work / next action

1. Restore or intentionally recreate the missing local R-08 research record at `docs/ai/research/2026-10-17/deep/08-22.md`, preserving source/license notes; current branch evidence is that it does not exist.
2. Decide whether OpenAI Realtime is required product capability or reference-only architecture. If required, add a bounded adapter rather than treating existing Whisper/TTS upload routes as equivalent.
3. Define and implement an authenticated server session/ephemeral credential route and a browser WebRTC/WebSocket Realtime client with explicit event/transcript/error/cancel states.
4. Route all Realtime tools through existing authorization, risk, kill-switch, idempotency, audit, and result-verification boundaries; never allow a voice transcript to authorize a trade by itself. The existing safe pattern to preserve is the explicit confirmation in `frontend/src/components/voice/VoiceTradingPanel.tsx:36-50,76-117`.
5. Add unit/component/integration tests for session authorization, no-key/no-provider refusal, session expiry, interruption, reconnect, transcript truth, tool refusal, tenant isolation, and no-false-success behavior; add a paper/read-only provider canary with correlation and audit evidence.
6. Add Realtime-specific environment/dependency declarations only after the provider, privacy, egress, and operations decisions are approved; the present manifests/configuration do not prove this capability.

No live trades were placed, no dependencies were installed, and no runtime capability beyond the cited static/test artifacts is claimed.
