# D-ID Agents — research notes

**Inspection date:** 2026-10-17\
**Reference:** [D-ID Agents](https://www.d-id.com/agents/)\
**Assessment:** Relevant as a hosted conversational talking-avatar/visual-agent product and an integration reference. It is not an open avatar-rendering engine. D-ID provides the agent runtime, conversation orchestration and generated/streamed avatar video; the customer embeds the stream and supplies product-specific integration.

## Relevance and interaction pattern

The product combines a conversational agent with a visible, voiced avatar. A user can type a question or use a microphone; the agent returns a spoken, facially expressive video response. Agents can be given a role/personality and a knowledge base, and configured to call webhooks or perform workflows. The public product page describes sharing a hosted agent link or embedding it in a site, while SDK docs describe a browser-side `AgentManager` with `connect()`, `chat()`, `speak()`, optional microphone publication, reconnect/disconnect, and callbacks. In chat mode the agent generates an answer; `speak()` instead streams provided text or audio. This is an interaction/runtime capability, not merely an image-generation feature. [1] [2] [3]

**Rendering classification (verified vs not):**

- **Static image:** a source photo/image may be used as a presenter input for Talks V2, but the delivered interaction is not a static-image viewer: the SDK explicitly describes a photo-based presenter that streams video over WebRTC. [2] [3]
- **Articulated 2D/2.5D:** closest defensible bucket is *streamed talking-head video/avatar*. The official SDK verifies photo-based Talks (V2), pre-built presenter Clips (V3), and V4 Expressives, with V2/V3 using WebRTC and V4 using LiveKit. It renders the received media stream into a caller-provided HTML `<video>` element. Official materials describe facial expressions/animation and real-time video. They do **not** disclose enough implementation detail to verify whether any generation stage is 2D, 2.5D, mesh-based, or another neural video method. Do not label it technically as 2.5D. [1] [2] [3]
- **Rigged 3D:** no evidence found that this is a rigged 3D avatar product; neither the product page nor reviewed SDK materials establish 3D models, skeletal rigs, or a client-side 3D renderer. Treat as **not verified / do not claim**. [1] [2] [3]

Keep the pipeline distinction clear: D-ID's generative platform creates/streams the talking-avatar media; the SDK executes the browser session and attaches the received stream to a video element. `chat()` invokes agent/LLM answering; `speak()` streams supplied text/audio. The SDK is front-end only; agent and knowledge-base creation happens in D-ID Studio or via API. [2] [3]

## Evidence level

**Docs + source + demo-code evidence; no live authenticated runtime test.** The official product page was inspected directly. The official SDK overview documents three avatar families, transports, API methods, callbacks and a required video-element binding. The official GitHub SDK README corroborates WebRTC/LiveKit delivery and browser requirements; its linked Vite/vanilla-JS demo README describes a functional sample with chat/speak, streaming, interruption for eligible accounts, and Web Speech API speech-to-text. I did not provision credentials or run an authenticated D-ID agent, so live latency, visual fidelity, availability, and actual mobile behavior were not independently measured. Marketing statements such as “over 90% accuracy in under two seconds” and “ultra-low latency” remain vendor claims, not independently tested results. [1] [2] [3] [4]

## Recommendation for HOPEFX AI Hub

**Adapt selectively; do not adopt as a core rendering dependency.** Use the integration pattern as a reference for a conversational avatar option: explicit connect/chat/speak/disconnect lifecycle, streaming video element, user-controlled text/mic modes, interruption, and browser callbacks. A hosted D-ID agent could be evaluated as an optional managed component if the product needs a lifelike spoken guide and accepts per-use vendor costs, external processing, and account/domain configuration. For the Hub's own reusable visual system, keep avatar assets and interaction/rendering vendor-neutral; do not infer that D-ID supplies a downloadable rig or locally renderable 3D asset. Avoid sending trading account credentials, private portfolio data, or execution authority into a conversational agent unless security, data handling, and action permissions are separately reviewed. D-ID marketing mentions task/webhook integration, but that alone is not evidence of safe trading execution. [1] [2]

## License and attribution

The **SDK source repository** carries an MIT License, copyright **© 2026 D-ID**. Its exact operative conditions are: permission to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies, provided the copyright notice and permission notice are included in all copies or substantial portions; software is provided “AS IS,” without warranty or liability. [5]

This MIT grant applies to the SDK source code, **not automatically** to D-ID-hosted services, generated videos, stock avatars, voices, voice clones, or user likenesses. The demo repository also states MIT; no separate asset/media license was established in this inspection. D-ID's Terms of Use page did not yield readable text in the research fetch, so rights to generated output, avatar/voice usage, commercial use, attribution, retention, and other service restrictions remain **unverified here**. Obtain current service/asset terms before production use. No attribution requirement for the hosted output was verified. [4] [5] [6]

## Mobile, accessibility, and performance

D-ID's public FAQ says users can type or use a microphone and describes microphone support in Chrome/Safari or most mobile devices. SDK docs require a modern browser and WebRTC; V4 uses LiveKit and has microphone-stream support. The sample demo claims responsive design and uses the open-source Web Speech API for speech-to-text. These sources establish an intended browser/mobile path, but do not document a tested device/browser matrix, native iOS/Android SDK, keyboard/screen-reader conformance, captions/transcripts, reduced-motion mode, audio descriptions, or WCAG compliance. Accessibility should therefore be independently implemented and tested rather than assumed from the marketing accessibility mention. [1] [2] [3] [4]

The vendor claims low latency and under-two-second answers, but no benchmark conditions or independent measurements were verified. Runtime video/audio streaming depends on network, browser WebRTC/LiveKit support, and D-ID service availability. For mobile, provide a non-video/text fallback, explicit microphone permission UX, and a way to stop/interruption audio/video. [1] [2] [3]

## Integration cost and limitations

The documented web path is `npm i @d-id/client-sdk`, create an agent in Studio or API, configure allowed domains, then supply `agentId` and `clientKey` to the front-end SDK and implement callbacks. The README says the SDK is front-end only, requires a modern browser, and is not a Node runtime target for session execution; server-side frameworks can import it, but browser operations must occur in-browser. The client key is intentionally used in the embed workflow and domain allowlisting is presented as an additional security measure; do not confuse that with a general-purpose secret suitable for unrestricted server-side use. [2] [3]

An official sample uses Vite/vanilla JS and explicitly says it is a starting point, not production-ready. The main operational costs are D-ID account/plan and usage charges, streaming bandwidth/network dependence, integrating lifecycle/error states and permissions, and maintaining a fallback. The Agents product FAQ reports 0.5 credit per 15 seconds of generated video per response, with usage counted against the owner's account when the agent is shared; pricing is plan-dependent and should be checked live before budgeting. [1] [4]

The integration does not provide local rendering or offline operation. V2/V3 use WebRTC; V4 uses LiveKit. V4-specific features include microphone streaming and fluent mode; interruption is documented for Fluent V3 Pro and V4. Feature availability can vary by agent/version/plan. SDK success promises acceptance of requests rather than completion of speech, so the UI must follow callbacks/state events rather than assume a resolved method means the response finished. [2] [3]

## Direct sources

[1]: https://www.d-id.com/agents/ "D-ID Agents product page and FAQ"
[2]: https://docs.d-id.com/reference/agents-sdk-overview "D-ID Agents SDK overview"
[3]: https://github.com/de-id/agents-sdk "Official D-ID Agents SDK source repository"
[4]: https://github.com/de-id/agents-sdk-demo "Official D-ID Agents SDK demo repository"
[5]: https://raw.githubusercontent.com/de-id/agents-sdk/main/LICENSE "D-ID Agents SDK MIT License"
[6]: https://www.d-id.com/terms-of-use/ "D-ID Terms of Use"
