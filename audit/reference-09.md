# R-09 audit — LiveKit Agents — HOPEFX AI Hub assessment

**Audit scope:** R-09 only. Read-only repository inspection on branch `arena/eeb9ce1b-hopefx-ai-trading`.

## Reference identity

- **Reference ID:** R-09
- **Title:** LiveKit Agents — HOPEFX AI Hub assessment
- **Index evidence:** `/home/ubuntu/upload/Pasted_content_07.txt:619-622`
- **Named local record:** `docs/ai/research/2026-10-17/deep/09-15-livekit-agents.md`
- **Local-record result:** **Missing in this checkout.** The path does not exist; `find docs` and `git ls-files` found no LiveKit or `09-15-livekit-agents` record. This is missing evidence, not evidence that the upstream reference was implemented.
- **Upstream sources recorded in the index:**
  1. `https://github.com/livekit/agents`
  2. `https://github.com/livekit/agents/tree/ceb3d598f07e3bb865ea04a45f44ec5d8da3f062`
- **Cross-index confirmation:** `/home/ubuntu/upload/Pasted_content_07.txt:1281` maps `livekit/agents` to R-09 and R-30.

## Capability interpretation

R-09 is an upstream reference assessment for LiveKit Agents and its potential use in the HOPEFX AI Hub. The supplied index does not include the missing local record’s detailed capability contract. Based on the reference title and repository evidence, the relevant capability boundary is **provider-backed realtime voice/agent interaction**, not generic internal task orchestration, browser speech, market-data WebSockets, or a different telephony provider.

The completion plan requires the chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state` (`/home/ubuntu/upload/Pasted_content_08.txt:11-17`). No evidence in this checkout completes that chain for LiveKit.

## Repository evidence

### Internal agent orchestration (not LiveKit)

- `ai/agent/orchestrator.py:4-46` describes HOPEFX’s own deterministic task-graph orchestration. It imports `TaskGraph` from `ai.bus.graph` at `:55`, allocates only declared read-only department actions at `:125-158`, and explicitly keeps acting behind `ai/tools/bus.py` at `:32-33`.
- `ai/agent/orchestrator.py:102-122` constructs an `OrchestrationPlan`; `:161-201` tracks task state through the internal agent bus; `:204-220` merges task results and reports missing work. This is a local planning/message-bus abstraction and contains no LiveKit import, RTC transport, room/session handling, audio pipeline, or LiveKit provider adapter.
- `tests/unit/test_agent_bus_and_task_graph.py:1-17` and `:35-70` verify internal bus safety, typed messages, and separation from the tool bus. These tests are relevant to internal orchestration safety, but they do not verify LiveKit integration.

### Voice and realtime surfaces (different providers or browser APIs)

- `api/voice.py:7-30` explicitly defines optional cloud TTS/STT endpoints, with browser-native speech as the preferred frontend path. Providers are ElevenLabs/OpenAI (`:25-27`), not LiveKit.
- `api/voice.py:47`, `:98-109`, and `:112-207` define `/api/voice/status`, `/api/voice/tts`, and `/api/voice/stt`, authenticated through JWT/quota dependencies and returning 503 when providers are not configured. These are request/response audio convenience endpoints, not a LiveKit realtime session or media transport.
- `tests/unit/test_voice_api.py:5-16` documents that the voice tests patch provider HTTP calls and make no real network calls. `:61-85` tests provider status selection; `:88-146` tests TTS/STT success and failure mapping. No test names LiveKit or establishes a LiveKit session.
- `api/ws_live.py:1890-1891` defines the generic HOPEFX `/ws/live` endpoint. `app.py:702-707` starts its broadcasters. Repository tests such as `tests/e2e/test_websocket_e2e.py:6-10`, `:81-90`, and `tests/integration/test_api_routing.py:650-682` cover this internal authenticated WebSocket, which is for HOPEFX live data/events and is not evidence of LiveKit Agents.

### AgentPhone telephony scaffolding (not LiveKit and deliberately not live)

- `ai/telephony/agentphone.py:1-17` identifies the adapter as AgentPhone, states it is flagged off, no number is bought, no outbound call is placed by routes, and inbound voice turns receive a fixed sentence rather than model output.
- `ai/telephony/agentphone.py:30-35` sets `https://api.agentphone.ai` and a fixed “not connected to phone calls yet” reply. `:150-183` contains a testable outbound call helper guarded by enablement, credentials, provisioned number, and E.164 validation; it is not LiveKit.
- `api/telephony_webhook.py:1-6`, `:21`, and `:41-71` define `/api/telephony/agentphone/webhook`, enforce the AgentPhone HMAC signature, reject disabled mode with 503, deduplicate deliveries, and return the fixed reply for voice turns. No LiveKit route or media session exists here.
- `tests/unit/test_agentphone_adapter.py:1`, `:35-88`, `:94-145`, and `:171-250` verify AgentPhone flags, signatures, event parsing, outbound gating, no-number-purchase behavior, and webhook behavior. The test transport targets `https://api.agentphone.ai/v1/calls` at `:148-168`; this is direct evidence of a different provider, not LiveKit.

### Dependency, configuration, and registration evidence

- `requirements.txt:1-230` includes `websockets`, `openai`, and `twelvedata`, but no `livekit`, `livekit-agents`, LiveKit plugin, or LiveKit RTC dependency. `requirements.lock` likewise has generic WebSocket packages but no LiveKit package (the repository search returned no LiveKit hit).
- The repository-wide search of `requirements*.txt`, `requirements.lock`, `pyproject.toml`, `.env.example`, and `.env.production.example` found no LiveKit dependency, API key, URL, room, token, webhook, or provider configuration. Existing voice keys are OpenAI/ElevenLabs (`api/voice.py:25-27`), and telephony keys are AgentPhone (`ai/telephony/agentphone.py:61-69`).
- `core/router_registry.py:221`, `:312`, and `:927` show registry references for the AgentPhone webhook, voice router, and internal WebSocket router respectively. The corresponding modules define those non-LiveKit routes; repository-wide direct-mount searches found no LiveKit router or adapter.
- `frontend/src/vite-env.d.ts:20-23` documents HOPEFX’s own `/ws/live` and nuclear WebSocket URLs, not a LiveKit URL or token flow.

## Routes

Routes found that are adjacent to the capability but are **not LiveKit routes**:

- `/api/voice/status`, `/api/voice/tts`, `/api/voice/stt` — `api/voice.py:19-23`, `:47`, `:98`, `:112`, `:157`.
- `/api/telephony/agentphone/webhook` — `api/telephony_webhook.py:21`, `:41`.
- `/ws/live` and `/ws/live/stats` — `api/ws_live.py:1890`, `:2143`.

**LiveKit route result:** No LiveKit room/token/session, webhook, realtime media, or agent dispatch route was found. This absence is a repository finding, not a claim that a deployed service cannot have one.

## Tests

- `tests/unit/test_agent_bus_and_task_graph.py` — internal typed bus, graph safety, and authorization-boundary behavior; no LiveKit.
- `tests/unit/test_voice_api.py` — mocked OpenAI/ElevenLabs TTS/STT routes; explicitly no real network calls (`:14-16`).
- `tests/unit/test_agentphone_adapter.py` — AgentPhone-only adapter and webhook tests; provider URL is `api.agentphone.ai` (`:148-168`).
- `tests/e2e/test_websocket_e2e.py` and `tests/integration/test_api_routing.py` — internal `/ws/live` connection/auth behavior; no LiveKit.
- No test file, fixture, dependency marker, or canary was found for `livekit`, `livekit-agents`, LiveKit RTC, room join/leave, audio track publication/subscription, LiveKit token minting, or LiveKit provider failure/recovery.

No tests were executed for this read-only audit. Therefore the verification level below reflects static inspection only.

## Runtime requirements and blockers

A real R-09 implementation would require, at minimum, an explicitly selected LiveKit Agents SDK/plugin dependency, provider URL and credentials, room/session/token lifecycle, audio ingress/egress integration, authorization and tenant/operator scoping, observability/correlation and failure states, and a paper/sandbox-safe canary proving the actual provider path. None of those LiveKit-specific requirements is evidenced in the repository.

The current adjacent paths have their own requirements: JWT/quota auth for `api/voice.py:98-116` and `:157-161`; OpenAI or ElevenLabs keys for cloud voice (`:77-94`); AgentPhone enablement, API key, agent ID, number ID, and webhook secret (`ai/telephony/agentphone.py:61-69`); and signed webhook headers for `api/telephony_webhook.py:47-56`. These must not be misreported as LiveKit requirements.

## Disposition

- **Status:** `reference-only`
- **Verification level:** `static`
- **Reason:** The supplied reference is present in the index, but its named local record is absent. The repository contains internal orchestration, generic WebSockets, browser/OpenAI/ElevenLabs voice, and explicitly non-live AgentPhone scaffolding. It contains no LiveKit SDK/dependency, LiveKit adapter, LiveKit route, LiveKit credentials/configuration, or LiveKit canary evidence. The evidence supports reference-only disposition rather than implemented or partial LiveKit capability.

## Missing work

1. Restore or supply the missing local record `docs/ai/research/2026-10-17/deep/09-15-livekit-agents.md`, including the exact capability decision and licensing/rights notes.
2. Decide whether LiveKit is required for HOPEFX or is informative only; do not treat the existing AgentPhone/OpenAI/ElevenLabs/WebSocket surfaces as substitutes.
3. If required, add a bounded LiveKit adapter and declared dependency through the project manifests, with provider configuration kept secret and explicit disabled behavior when unavailable.
4. Add authenticated room/session/token/media routes or service boundaries with tenant/operator isolation, approval boundaries for any trading-related action, correlation IDs, audit events, timeout/cancellation, and truthful unavailable/degraded states.
5. Add mocked unit/component tests plus an integration test against a controlled provider boundary, then a paper/sandbox canary for join, audio turn, agent response, disconnect, provider failure, and recovery. No live trade should be used as a shortcut.
6. Connect server-owned LiveKit evidence to the Presence/UI only after the provider canary exists; current presence/render tests do not prove LiveKit runtime capability.

## Conclusion

R-09 is **reference-only, statically inspected**. The repository has substantial adjacent AI, voice, telephony, and WebSocket code, but none is evidence of LiveKit Agents integration. The decisive evidence is the absence of the indexed local record, absence of LiveKit dependency/configuration/imports/routes/tests, and the explicit provider identities in the implemented adjacent modules.
