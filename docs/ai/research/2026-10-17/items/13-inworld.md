# 13 — Inworld AI

**Inspection date:** 2026-10-17\
**Reference:** [Inworld AI](https://www.inworld.ai/)\
**Research scope:** Only Inworld’s own site, developer documentation, terms, and Inworld-owned GitHub repository were used. The homepage fetch exposed only testimonial content; specific current product and integration details below therefore cite Inworld product/docs pages and its official sample repository, not the homepage snippet.

## Relevance and capability

Inworld is relevant to HOPEFX AI Hub as a **realtime voice AI and agent backend**, rather than as a visual asset, avatar-rendering, or 3D character system. Its realtime speech-to-speech service combines incoming audio, transcription/turn detection, configurable LLM reasoning and tool calls, and synthesized spoken output. Inworld describes a single WebSocket or WebRTC session and compatibility with OpenAI Realtime event/config shapes. Its page documents interruption handling, session changes, browser audio, and Twilio phone audio. These are useful interaction patterns for a voice-enabled trading assistant, but the source does not establish finance-specific suitability, regulatory controls, or accuracy for trading decisions. [1] [2]

The representative interaction is a **voice conversation with barge-in and tool execution**: the official product example shows a user changing a dinner reservation, the agent calling a `move_reservation` function, speaking the returned result, and stopping playback when the user interrupts. Conversation history is truncated to what the user heard. This pattern can inform hands-free query/command workflows, but any market action should remain explicitly authorized and separately confirmed; Inworld’s terms warn that outputs/actions can be inaccurate or unintended. [1] [3]

The official `voice-agent-node` sample provides a separate working-demo path: a React chat UI accepts text or microphone input, with a Node server coordinating LLM/TTS and optional AssemblyAI STT. README instructs users to run server and client locally and supply API keys. It uses Inworld Graph Framework; the sample’s own README identifies AssemblyAI as its STT service. This is evidence of a runnable integration sample, not proof that the current public demo endpoint is live or that the sample is production-ready. [4]

## Visual category and rendering distinction

- **Static image:** No Inworld static-image generation/rendering capability verified in the inspected primary sources.
- **Articulated 2D/2.5D:** No avatar, face animation, lip-sync renderer, or 2D/2.5D character rendering capability verified.
- **Rigged 3D:** No rigged-3D asset generation or rendering capability verified.
- **Verified rendering method:** None for visual character rendering. Inworld’s verified output modality here is streaming speech/audio, with text/transcript and tool events. This is audio generation and agent execution, not visual rendering. The product page documents PCM16 24 kHz or G.711 8 kHz audio input, WebSocket/WebRTC transport, and audio playback; it does not specify a visual graphics pipeline. [1] [2]
- **Generation/editing/execution:** Speech synthesis and conversational inference are generation; session handling, tool/function calls, turn detection, and interruptions are execution/orchestration. No evidence was found here of image/video editing or 3D asset creation.

## Evidence level

**Docs + source/demo code; no independent runtime test performed.** The official product page includes a detailed recorded session timeline/example and a runnable JavaScript WebSocket snippet. The official GitHub repository README documents a local React/Node app and links to its MIT license. Documentation supports the protocol and feature claims; sample source supports the integration architecture. Neither is a separately verified production runtime test. [1] [2] [4]

## Recommendation: adapt

**Adapt the interaction and integration pattern, not the visual technology.** The single-session realtime voice model, interruptible playback, explicit tool-call interface, and OpenAI Realtime-compatible event shapes are potentially useful design references for a voice interface in HOPEFX AI Hub. Keep trading data/action logic, authorization, audit trail, and confirmations in HOPEFX-controlled services. Do not treat generated speech or model responses as authoritative market information. Reject it as a candidate for static imagery, 2D/2.5D animation, or rigged 3D rendering: no such rendering capability was verified in these sources. [1] [3]

## License and attribution

Two distinct licensing regimes apply; do not conflate them:

1. **Inworld hosted Services/APIs/models:** Inworld’s Terms of Service grant a limited, non-exclusive, non-transferable, non-sublicensable license to access and use services/models for internal business purposes subject to the terms, fees, and documentation. Inworld retains IP in its services, models, and software. The terms state that, as between customer and Inworld and to the extent allowed by law, the customer retains rights in submitted inputs and Inworld assigns its rights in outputs to the customer, subject to compliance. The customer grants Inworld a broad non-exclusive worldwide license to use Materials to operate, maintain, improve services, comply with law, and enforce terms. The terms state they will not train generally available models on non-public Materials, with stated feedback and trust/safety-review exceptions. [3]
2. **Official sample repository:** `voice-agent-node` is licensed under the **MIT License** per its README and repository `LICENSE` file. MIT requires preservation of its copyright and permission notice in copies/substantial portions. This applies to that sample code, not automatically to Inworld hosted APIs, models, voices, or outputs. Repository README gives the license but the fetched page did not expose the copyright-holder/year text; inspect the actual LICENSE file before redistributing or copying code. [4] [5]

No general requirement to attribute generated audio/output was verified in the inspected terms. Do not infer that voice cloning, third-party voices, or user-provided material are cleared for every use; applicable permissions and service-specific terms may still apply. **Attribution recommendation:** retain MIT notice if reusing sample code; otherwise no mandatory API/output attribution was located in these inspected sources. Check current service-specific terms before deployment.

## Mobile, accessibility, and performance

**Mobile:** Inworld documents phone-call audio through Twilio Media Streams using G.711 μ-law/A-law at 8 kHz, and says browser audio can connect via WebSocket or WebRTC. The sample UI documents microphone input and permission requirements. This supports potential mobile-browser/telephony use, but does not verify native iOS/Android SDK coverage, responsive layout quality, mobile battery/data use, or mobile-specific accessibility. [1] [2] [4]

**Accessibility:** No WCAG conformance, keyboard/screen-reader audit, captions/transcript display requirements, or accessible voice-control behavior was verified. The product does stream transcripts, but this alone is not evidence of accessibility compliance. HOPEFX should provide equivalent text interaction, visible transcripts/status, keyboard access, and a non-voice route rather than assume the SDK supplies them. [1] [4]

**Performance:** Inworld reports first audio as low as 204 ms after turn close in its measured sessions, a median 462 ms across 17 measured turns, and separately advertises 58 ms first audio for Realtime TTS-2 Flash. Its page also notes semantic VAD close timing; one measurement cited median 954 ms from the user's last word to turn closure at high eagerness. These are Inworld-reported measurements, not independent benchmarks or end-to-end guarantees, and results depend on model, network, turn-detection settings, and tool latency. [1]

## Integration cost and limitations

Integration requires an Inworld account/API key, network access to the hosted endpoint, session/configuration code, streaming audio capture/playback, and handling of session events, errors, transcript, tool calls, interruptions, and credentials. Its sample additionally requires Node.js 20+, and AssemblyAI credentials for its speech-to-text path. Official speech-to-speech docs show a single WebSocket example and protocol compatibility, which may lower migration effort for existing OpenAI Realtime clients; they do not eliminate provider-specific auth/config, QA, security, consent, or operational work. [1] [2] [4]

Usage is metered by the component parts rather than a separate speech-to-speech fee, according to the product page; listed pricing and plans can change and were not validated against an account quote. Terms allow usage quotas/fair-use restrictions and service suspension/throttling. API/cloud dependency means network availability and vendor pricing/service changes are material limitations. Do not place API secrets in browser code; route authenticated service calls through a backend. Inworld disclaims output/action accuracy and recommends independent confirmation, so the voice agent must not silently execute consequential trading actions. [1] [3]

## References

[1]: https://inworld.ai/speech-to-speech "Inworld Speech-to-Speech"\
[2]: https://docs.inworld.ai/ "Inworld Developer Documentation"\
[3]: https://inworld.ai/terms-of-service "Inworld AI Terms of Service"\
[4]: https://github.com/inworld-ai/voice-agent-node "Inworld voice-agent-node repository"\
[5]: https://github.com/inworld-ai/voice-agent-node/blob/main/LICENSE "voice-agent-node MIT License"
