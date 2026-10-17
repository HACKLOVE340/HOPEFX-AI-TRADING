# LiveKit Agents — HOPEFX AI Hub assessment

**Date:** 2026-10-17\
**Ranking:** **9**\
**Repository:** [livekit/agents](https://github.com/livekit/agents)\
**Decision:** **ADAPT**, as a transport/execution substrate for realtime voice, multimodal events, tools, and optional avatar workers. Do not make it the Hub's canonical business-agent, risk, audit, or avatar-rendering layer.

## Bottom line

LiveKit Agents is a strong fit for the part of HOPEFX that needs a realtime participant: a server-side Python or Node.js program joins a LiveKit room, receives WebRTC audio/video/data, runs an AI pipeline, and publishes results back to the room. The official documentation explicitly covers server-side agents, worker/job dispatch, frontend and mobile SDKs, multimodality, tools, telephony, observability, and load-balanced deployment. [1] [2] [3]

The right HOPEFX pattern is an adapter around LiveKit, not a replacement for the existing Hub contracts. Use LiveKit for media transport, turn handling, provider connectors, session lifecycle, and optional media workers. Convert meaningful events into the canonical `ai.hub.contracts.AgentMessage`, render UI through `SurfaceRequest`, and route any side effect through the existing permissioned tools/bus and audit/risk gates. Keep the existing browser Web Speech fallback and read-only voice policy as the first safe fallback.

The evaluation did **not** verify LiveKit Cloud SLA terms, accessibility conformance, target-device performance, regional data-residency details, or a real room/cloud call. Pricing and quotas are plan-dependent and should be treated as current documentation, not a contract. [8] [9]

## What was inspected

I cloned the repository on 2026-10-17 and inspected commit `ceb3d598f07e3bb865ea04a45f44ec5d8da3f062` (`feat(deepgram): support speed parameter in Flux TTS`, timestamped 2026-10-17). The checkout reports `livekit-agents` version `1.8.8`, Python `>=3.10,<3.15`, and a direct dependency on the LiveKit protocol/API/media packages. The package exposes a large optional-plugin surface for model providers and avatar/media integrations. [13]

Representative source inspected:

- `livekit-agents/livekit/agents/worker.py`: worker registration, dispatch, load threshold, process/thread job executors, prewarm, memory warning/limit, drain timeout, shutdown timeout, session-end timeout, health endpoint, and explicit `agent_name` dispatch.
- `livekit-agents/livekit/agents/voice/agent_session.py`: the session abstraction that starts an `Agent` in a room and coordinates audio pipeline, turn handling, interruptions, generation, tools, handoffs, metrics, and shutdown.
- `livekit-agents/livekit/agents/llm/fallback_adapter.py` and `inference/{stt,tts}.py`: model/provider fallback adapters, cooldown/restart behavior, and inference fallback configuration.
- `examples/voice_agents/basic_agent.py`: `AgentServer`, `@server.rtc_session`, `AgentSession`, STT/LLM/TTS selection, interruption policy, preemptive generation, metrics, and shutdown callbacks.
- `examples/expressive_agent/{protocol.py,agent.py}`: dispatch metadata parsing, safe defaults for malformed metadata, provider/voice selection, participant attributes returned to the frontend, and an expressive voice session.
- `examples/avatar/agent.py` and warm-transfer examples: media/avatar/plugin extension points and handoff/telephony patterns.

The repository is not just a speech wrapper. It contains a broad set of provider plugins and examples, including MCP, RAG, frontend-delegated tools, multi-agent handoff, telephony, video/transcription, and avatar integrations. That breadth is useful for HOPEFX, but it also means the integration must pin versions and choose a deliberately small supported subset.

## Source/API findings

### 1. Server-side worker and job lifecycle is a good substrate

The framework registers an agent process as a worker. LiveKit dispatches a job request; the worker starts a job process, whose entrypoint joins the room and handles the session. Workers exchange capacity information for load balancing, jobs can run in isolated processes, and deployments drain active sessions before shutdown. [3]

The source exposes controls HOPEFX can map to its own lifecycle discipline: a load threshold, configurable job executor, idle/prewarmed processes, per-job memory warning and optional hard limit, retry count, drain timeout, process shutdown timeout, and session-end timeout. This is much closer to a production execution substrate than an SDK that merely opens a microphone WebSocket.

There are two dispatch modes. Automatic dispatch is convenient for a default agent. Explicit dispatch is the safer HOPEFX default: an `agent_name` identifies the target worker, and API/token dispatch can carry job metadata such as operator, task, locale, requested capability, or deployment. The documented metadata limit is 512 KiB. Dispatch can also target a named deployment such as staging. [2]

**HOPEFX adaptation:** retain the LiveKit worker/job lifecycle, but make the Hub's lifecycle authoritative. A room/job must have an operator scope, `task_id`, correlation ID, risk tier, deadline, and cancellation state before an adapter publishes anything to `ai.bus.AgentBus`. LiveKit metadata is routing/context input, not an authorization grant.

### 2. WebRTC rooms provide the needed realtime event envelope

The official architecture uses WebRTC between frontend and agent, while the agent uses HTTP/WebSockets to reach backend services. A room contains users, agents, devices, or other programs. Participants publish and selectively subscribe to audio, video, and data tracks. LiveKit's client SDKs provide a common room/participant/track API, and its reconnection logic handles UDP, TURN/UDP, ICE/TCP, and TURN/TLS paths. [1] [4]

This is a good match for HOPEFX's requirement for a low-latency voice surface plus optional transcript, screen-share, camera, chart snapshot, tool-progress, or avatar events. It is not a reason to move the trading ledger, decision ledger, risk state, or canonical event bus into a room. A room is ephemeral transport state; HOPEFX's `AgentMessage` and audit records are durable, typed domain state.

### 3. Sessions and turn handling cover useful voice mechanics

The representative voice example configures STT, LLM, TTS, adaptive interruption handling, preemptive generation, false-interruption recovery, AEC warmup, text transforms, keyterms, metrics, and a shutdown callback. The expressive example starts an `AgentSession` against a room, chooses a provider/voice from validated dispatch metadata, and publishes participant attributes for the frontend.

These are valuable mechanics for the existing HOPEFX voice surface, whose `ai/departments/voice_interface.py` currently declares barge-in, listening-over-speaking, transcript-preserving mute, and microphone disposal rules. LiveKit can implement the media half of those rules. The adapter must still enforce the HOPEFX rule that voice is read-only unless a separately authorized Hub tool is invoked.

### 4. Tools and handoffs are powerful but must not bypass HOPEFX gates

LiveKit function tools can call external APIs, perform background work while speech continues, call the frontend via RPC, and hand off to another agent. Provider-side tools can run inside supported model providers. [6]

For HOPEFX, a LiveKit function tool must be a thin, typed façade over the existing tools/bus boundary, never an alternate path to a broker, order endpoint, wallet, or risk mutation. `ai/hub/app_surface.py` deliberately separates what is visible from what is invokable and currently marks writes non-invokable until an explicit tool is registered. LiveKit's tool list must preserve that distinction.

A safe tool flow is:

1. LiveKit receives a user utterance and creates a candidate tool call.
2. The adapter resolves capability against the versioned Hub surface and operator scope.
3. The existing tool/bus gate checks identity, role, risk tier, budget, confirmation, and current system state.
4. The canonical `AgentMessage` records requested, running, partial, succeeded, failed, cancelled, or timed-out status and evidence references.
5. Only an approved result is spoken or rendered back into the room.

LiveKit handoffs can be used for conversational sub-agents such as market research, news, portfolio explanation, or support. They should not replace `AgentBus` publication: the Hub needs explicit sender/recipient/correlation/evidence/expiry semantics and cross-worker operator scoping.

### 5. Multimodality and avatar support should be adapted, not owned

The documentation advertises speech/audio, text/transcriptions, vision, screen share, video, and optional virtual-avatar model integrations. The source/examples show avatar and video-oriented workers, while the room itself carries tracks and data. [1]

Use this as an event/transport substrate for HOPEFX's `SurfaceRequest` kinds (`chart`, `video`, `camera`, `news`, `research`, `agent_activity`, and so on). Do not adopt a LiveKit avatar renderer as the canonical Hub UI. Avatar workers may publish an audio/video track or structured activity data; the existing HOPEFX workspace/layout engine decides whether and where a panel appears. This preserves the contract that AI requests meaning and priority, while the layout engine owns geometry.

### 6. Provider choice and fallback are explicit integration decisions

The repository supports direct provider plugins and LiveKit Inference. STT/TTS inference adapters support ordered fallback models; realtime fallback can restart a child session while retaining chat context and switching models after failure. The expressive demo also demonstrates a product-level fallback: malformed dispatch metadata logs a warning and falls back to a known default voice rather than failing to start.

This supports the requested HOPEFX lifecycle/fallback model, but the policy must be owned by HOPEFX. A trading explanation should prefer a deterministic text/transcript response if audio or a model fails; it must never silently retry a side-effecting tool. Fallback changes must be observable in the canonical audit stream and must preserve correlation IDs.

## Tie to existing canonical HOPEFX systems

The integration should be a new adapter module, not edits that make LiveKit the source of truth:

- **Canonical contracts:** `ai/hub/contracts.py` remains authoritative for `AgentMessage`, `SurfaceRequest`, `Scene`, and `ScenePanel`. LiveKit room events are translated into those types; raw room metadata is not treated as a second envelope.
- **Canonical bus:** `ai/bus/agent_bus.py` remains the inter-agent transport. It requires typed messages and operator-scoped subscriptions and already distinguishes local delivery from cross-worker fan-out. A LiveKit adapter publishes into it and subscribes to it; it does not use a room broadcast as a substitute for Redis/event-bus fan-out.
- **Canonical capability catalogue:** `ai/hub/app_surface.py` remains the map of platform capabilities. LiveKit tools may only be generated from explicitly registered, invokable capabilities; visible routes must not become callable merely because an LLM can name them.
- **Canonical voice policy:** `ai/departments/voice_interface.py` remains the safe voice status/turn-policy surface. Keep its Web Speech browser fallback when a provider or LiveKit connection is unavailable, and preserve its read-only boundary.
- **Canonical execution/risk/audit:** broker, risk, budget, guardrail, ledger, and audit modules remain authoritative. LiveKit is not permitted to hold an order lifecycle or approve an action.
- **Canonical jobs and memory:** use `ai/jobs` identifiers and lineage in LiveKit metadata, and write durable transcripts/evidence through HOPEFX stores rather than relying only on room lifetime or LiveKit Cloud retention.

Suggested adapter responsibilities: `LiveKitSessionBridge` (room/session lifecycle), `LiveKitEventCodec` (room events to canonical contracts), `LiveKitToolGateway` (typed call into existing gates), `LiveKitSurfacePublisher` (data/video/audio publication), and `LiveKitFallbackController` (browser text, transcript-only, or alternate provider fallback). Each should be replaceable so HOPEFX can self-host or change realtime transports later.

## Mobile, accessibility, and performance concerns

### Mobile/access

LiveKit lists browser, Swift, Android/Compose, Flutter, React Native, Expo, C++, Unity, and other SDKs. [5] The connection guide documents microphone/camera permission declarations and reconnection across Wi-Fi/cellular changes. [4] This makes mobile transport plausible, but it does not prove that the HOPEFX experience is accessible or fast on target devices.

Unverified and must be tested in HOPEFX:

- Screen-reader semantics, focus order, keyboard/switch control, captions/transcript navigation, reduced-motion behavior, and accessible mute/interrupt/error states.
- Mobile background/lock-screen behavior, Bluetooth route changes, permission denial, audio focus, phone-call interruption, battery/thermal impact, and poor cellular conditions.
- Low-end Android and older iOS latency, WebRTC CPU/memory use with video or avatar tracks, camera/screen-share contention, and recovery after app suspension.
- Whether the selected LiveKit UI components expose the semantic controls HOPEFX needs; use the lower-level SDK and build an accessible HOPEFX shell if not.

The HOPEFX fallback should remain usable without voice: every voice action needs a visible transcript/text equivalent, explicit status, and a non-audio error path. Captions must not be treated as an optional debug view because the Hub may be used in a noisy environment or by an operator who cannot hear.

### Performance and reliability

The transport design is favorable for realtime workloads: WebRTC uses ICE/TURN fallbacks and tries to resume connections after network changes. The worker design provides load information, isolated jobs, draining, and configurable process/memory limits. [3] [4]

Do not infer target latency from marketing language. Benchmark HOPEFX's actual path: microphone capture → WebRTC → agent → STT/LLM/TTS → room publish → browser render, including tool approval and chart updates. Measure time-to-first-audio, interruption stop time, transcript finalization, reconnect pause, cold start, CPU/RAM, data usage, and battery.

The dispatch docs claim typical dispatch under 150 ms and very high new-connection throughput, but that is dispatch—not end-to-end model response or device performance. [2] The current Build-plan quotas include five concurrent agent sessions, five concurrent LiveKit Inference STT connections, five TTS connections, 100 API requests/minute for inference LLM requests, and a 10–20 second agent cold-start possibility. [9] These figures are not sufficient for a production HOPEFX fleet without a paid/self-hosted capacity plan and load testing.

## Licence, attribution, and supply-chain notes

The framework repository and package declare **Apache License 2.0**. The licence permits use, modification, distribution, and patent rights subject to the licence conditions. If HOPEFX distributes modified source or binaries, retain the licence and attribution notices, include notices for changed files, and include any repository `NOTICE` material if present. The licence does not grant LiveKit trademark rights beyond reasonable descriptive use. [12] [13]

Recommended attribution in the HOPEFX third-party notices: `LiveKit Agents — Apache License 2.0 — https://github.com/livekit/agents`. Pin the `livekit-agents`, LiveKit protocol/API/media packages, and every selected plugin; generate a transitive SBOM and review each provider plugin's own licence and terms. Model providers, avatar vendors, TURN/SIP services, and LiveKit Cloud are separate commercial/terms surfaces even when the framework code is Apache-licensed.

## Pricing, quotas, SLA, and data controls

The pricing page currently lists Build at `$0/month`, Ship at `$50/month`, Scale at `$500/month`, and Enterprise as custom. It includes a 1,000-agent-session-minute monthly Build allowance, but model inference, telephony, participant minutes, downstream data, and other resources have their own metering/allowances. The page gives illustrative per-minute model rates, such as STT/TTS/LLM prices, which change by provider, plan, and model. [8]

The quotas page says Build is capped rather than overage-billed, Build permits up to five concurrent Cloud agent sessions, agent build context is capped at 1 GB, observability is limited to 30-day retention, and Cloud API is rate-limited to 1,000 requests/minute. It also describes 100 media subscriptions per participant per track type and separate ingress/egress constraints. [9]

For HOPEFX cost planning, assume three layers: LiveKit transport/Cloud plan, model/provider usage, and HOPEFX engineering/operations. A proof of concept using a single agent, text fallback, and one provider can be built in roughly **3–5 engineer-days**. A production adapter with typed contracts, auth/risk tool bridge, durable transcript/audit integration, observability, reconnect behavior, and CI generally merits **2–4 engineer-weeks**. Adding mobile parity, accessibility verification, target-device benchmarks, telephony, private deployment, and avatar workers raises the realistic range to **4–8 engineer-weeks**, excluding provider/compliance review.

Treat these as planning estimates, not vendor quotes. No SLA, service-credit, target-device performance guarantee, or guaranteed model availability was verified in this review. Before production, obtain the applicable Cloud/Enterprise SLA, DPA, data-residency options, retention/deletion controls, support response commitments, and incident history. The observability documentation says Cloud insights are available for Cloud projects or self-hosted agents connected to Cloud, but not for an entirely self-hosted media-and-agent deployment; self-hosted deployments therefore need HOPEFX-owned logs, traces, recordings policy, and alerting. [7]

## Telephony and optional access path

LiveKit telephony can bridge inbound/outbound SIP, phone numbers, dispatch rules, DTMF, transfers, and supported connectors such as Twilio/WhatsApp. [10] This could support an optional HOPEFX support or notification channel, but it should be a separate risk tier from the Hub's authenticated in-app operator session. Caller identity, consent, recording, regional telephony rules, escalation, and tool permissions need their own controls. Do not allow an unauthenticated phone caller to inherit an in-app operator's authority.

## Runtime observation

Actual checks performed in the sandbox:

- `git clone` succeeded and the repository was inspected at commit `ceb3d598f07e3bb865ea04a45f44ec5d8da3f062`.
- Python `compileall` over the checked-out `livekit-agents/livekit` source and the representative expressive example **passed**.
- The pure `examples/expressive_agent/protocol.py` behavior **ran**: empty metadata defaults to expressive mode with no selected voice; valid `{"expressive": false, "tts": "xai"}` parsed correctly; malformed metadata logged a warning and fell back to defaults.
- A direct `import livekit.agents` was attempted with the checkout on `PYTHONPATH` but **did not complete** because this sandbox does not have the repository's installed dependency set (`ImportError: cannot import name 'api' from 'livekit'`). The repository's pytest suite was not run because `pytest` is not installed in the sandbox.
- No LiveKit Cloud/self-hosted server, WebRTC room, mobile device, audio round trip, model call, dispatch request, telephony call, or production deployment was run. Therefore there is **no actual end-to-end runtime observation** of latency, reconnect behavior, agent dispatch, audio quality, device performance, or accessibility.

## Recommendation and acceptance gates

**Recommendation: ADAPT (Rank 9).** Adopt LiveKit Agents behind a narrow HOPEFX adapter if the Hub needs streaming voice, multimodal room events, frontend/mobile clients, tool calls, dispatch, or optional media/avatar workers. Adapt its lifecycle, explicit dispatch, session/fallback behavior, and provider abstraction. Do not adopt its room metadata as the Hub's domain protocol, its tool list as authorization, Cloud observability as the only audit store, or an avatar renderer as the canonical UI.

Before promotion beyond a spike, require:

1. A text-only and transcript-only fallback that works when WebRTC, STT, TTS, or a provider is unavailable.
2. Contract tests proving all side effects go through existing HOPEFX tool/risk/audit gates and that operator scope cannot cross rooms/workers.
3. An event codec test matrix for all canonical statuses, deadlines, cancellations, evidence references, and partial results.
4. Mobile and web accessibility review with captions, keyboard/screen-reader controls, focus order, reduced motion, and non-audio error paths.
5. Benchmarks on target browsers/devices and cellular/network impairment tests, including interruption and reconnect SLOs.
6. Load tests against the chosen Cloud/self-hosted topology, explicit cold-start budget, concurrent sessions, provider limits, and backpressure behavior.
7. Licence/SBOM/provider review, Cloud SLA/DPA/data-residency confirmation, retention/deletion design, and an exit plan that leaves canonical Hub state independent of LiveKit.

## References

[1]: https://docs.livekit.io/agents/ "LiveKit Agents introduction and framework overview"
[2]: https://docs.livekit.io/agents/server/agent-dispatch/ "LiveKit Agents dispatch"
[3]: https://docs.livekit.io/agents/worker/ "LiveKit Agents worker lifecycle"
[4]: https://docs.livekit.io/home/client/connect/ "LiveKit room connection, tracks, permissions, and reconnection"
[5]: https://docs.livekit.io/transport/sdk-platforms/ "LiveKit SDK platforms"
[6]: https://docs.livekit.io/agents/build/tools/ "LiveKit Agents tools and handoffs"
[7]: https://docs.livekit.io/agents/ops/observability/ "LiveKit Agents observability"
[8]: https://livekit.com/pricing "LiveKit Cloud pricing"
[9]: https://docs.livekit.io/home/cloud/quotas-and-limits/ "LiveKit Cloud quotas and limits"
[10]: https://docs.livekit.io/agents/telephony/ "LiveKit Agents telephony"
[11]: https://docs.livekit.io/agents/build/testing/ "LiveKit Agents testing"
[12]: https://raw.githubusercontent.com/livekit/agents/main/LICENSE "LiveKit Agents Apache License 2.0 text"
[13]: https://github.com/livekit/agents/tree/ceb3d598f07e3bb865ea04a45f44ec5d8da3f062 "LiveKit Agents inspected source commit"
