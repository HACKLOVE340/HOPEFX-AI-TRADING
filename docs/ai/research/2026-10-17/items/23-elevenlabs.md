# 23 — ElevenLabs real-time speech

**Inspection date:** 2026-10-17\
**Reference:** [ElevenLabs documentation](https://elevenlabs.io/docs)

## Relevance to HOPEFX AI Hub

ElevenLabs is relevant as a **voice I/O and speech-generation service**, not a visual trading-chart, avatar, or scene-rendering engine. Its official docs describe text-to-speech, speech-to-text, conversational agents, voice cloning, and generative audio. For a trading hub, plausible bounded uses are spoken market summaries, voice-driven navigation or queries, and an optional conversational agent; generated speech itself does not render charts or execute trades. Keep any action/execution path separate, authenticated, and explicitly confirmed by the product.

## Capability and interaction pattern

The inspected docs establish two distinct real-time flows. TTS uses a long-lived WebSocket at `/v1/text-to-speech/{voice_id}/stream-input`: a client initializes voice settings, streams partial text, receives audio chunks, then saves or plays them. Buffering and `chunk_length_schedule` trade latency against quality; `flush: true` requests buffered output promptly at turn end. The documented example saves MP3, but the exact browser playback pipeline is application-side and not prescribed by this page. Standard TTS WebSocket does **not** support `eleven_v3`; v3 dialogue uses a separate Text to Dialogue route. [1]

Realtime STT uses WSS `/v1/speech-to-text/realtime`: client sends audio chunks and receives partial and committed transcripts, with manual or VAD-based segmentation. Audio encoding, language hints, timestamps, keyterms and other options are documented. A client may authenticate with an API key header or a single-use token; docs explicitly recommend tokens for client-side transcription. [2]

## Rendering classification (strictly separated)

- **Static image:** No static-image rendering capability verified in the inspected real-time speech documentation.
- **Articulated 2D/2.5D:** No visual puppet, lip-sync renderer, or 2D/2.5D animation capability verified.
- **Rigged 3D:** No 3D avatar/rig rendering capability verified.
- **What is verified:** Audio synthesis output streamed as audio chunks, and transcription text events. This is speech generation / recognition, not visual rendering. No claim that audio-to-animation generation, video editing, or trade execution occurs in these APIs.

## Evidence level

**Docs-level evidence only.** Official overview, API reference, websocket guide, help-center licensing note, and API terms were opened and read. No live API call, browser demo, generated audio test, or runtime integration was performed. Examples and capabilities described here are verified as documentation, not independently observed runtime behavior. [1] [2] [3]

## Recommendation

**ADAPT** as an optional speech layer if voice interaction materially improves the Hub. Use server-mediated TTS for spoken summaries and short-lived client tokens for browser STT; stream audio incrementally and expose transcript/voice controls. Do not adopt it as a visual avatar or execution mechanism: the reviewed material offers no evidence for those capabilities. Keep synthesized speech informational unless a separate, user-authorized workflow handles consequential actions.

## Licensing and attribution

The official publishing help page states that the free plan lacks a commercial license and cannot be used commercially. Content generated on a free plan or while signed out, when published non-commercially, must attribute ElevenLabs by putting “elevenlabs.io” or “11.ai” in the title. Paid plans include a commercial license except for Beta Services; commercial use remains conditional on having necessary IP rights, compliance with law, Terms and Prohibited Use Policy, and service-specific terms. Attribution is subject to the agreement with ElevenLabs. Beta-generated content cannot be used commercially or in production under the stated beta provisions. This is a summary, not legal advice; verify the current plan, model, and service-specific terms before release. [3]

No open-source license for the hosted speech service or generated voice/model was identified in the reviewed docs. The ElevenAPI Terms make applicable underlying agreements and service/model-specific terms relevant. They place responsibility on the customer to secure their application, authorize user access to resources, observe rate/concurrency limits, handle retries, and avoid undocumented behavior. [4]

## Mobile, accessibility, and performance

WebSocket streaming is suitable in principle for incremental interaction, but the docs do not establish device/browser compatibility, offline support, mobile battery impact, WCAG conformance, or accessibility behavior. Product integration should provide a visible transcript, captions for speech, mute/stop controls, keyboard-accessible controls, and a non-voice alternative; these are product recommendations, not ElevenLabs-verified features. Avoid autoplay assumptions and handle microphone permissions and network loss gracefully.

The docs describe `eleven_flash_v2_5` as targeting real-time use at approximately 75 ms latency, but that is a model-level documentation claim, not a measured end-to-end round trip. TTS buffering delays output until text thresholds are reached; reducing thresholds can lower latency at a quality cost. STT allows audio format and VAD tuning. No benchmark on HOPEFX devices or network was performed. [1] [2]

## Integration cost and limitations

Requires an ElevenLabs account/API key, network connectivity, WebSocket lifecycle and audio capture/playback code, credential/token handling, error and quota handling, and product-side privacy/security review. Keep long-lived credentials off the client; use short-lived tokens where supported. Hosted API usage consumes credits; the overview says TTS costs one credit per input character and other operations are charged per audio second, but exact current plan pricing was not independently checked. [1] The guide notes the socket closes after 20 seconds of inactivity; a space can keep it open, while an empty string closes it. TTS buffering/flush behavior and unsupported `eleven_v3` on the standard TTS WebSocket are material integration constraints. [1]

The real-time STT reference documents keyterm bias as a 20% premium and transcript editing as a 30% premium (billed for at least 10 seconds per committed transcript). It also states zero-retention mode is enterprise-only; when logging is disabled but zero retention is not applied, a warning may be returned and the session remains logged. Treat sensitive audio accordingly and validate retention terms before collecting financial or personal information. [2]

## References

[1]: https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tts "Generate audio in real-time"\
[2]: https://elevenlabs.io/docs/api-reference/speech-to-text/v-1-speech-to-text-realtime "Realtime speech-to-text API"\
[3]: https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform "Can I publish the content I generate on the platform"\
[4]: https://elevenlabs.io/elevenapi-terms "ElevenAPI Terms"\
[5]: https://elevenlabs.io/docs "ElevenLabs Documentation"