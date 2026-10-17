# Tavus CVI — HOPEFX AI Hub reference

**Inspection date:** 2026-10-17\
**Reference:** [Tavus Conversational Video Interface](https://www.tavus.io/conversational-video-interface)

## Relevance and observed interaction

Tavus CVI is a hosted, real-time conversational-video-agent platform rather than a static asset pack. It is relevant as a possible model for an interactive HOPEFX assistant that can hear a user, interpret camera/screen input, respond in speech, and appear as a face in a live call. Tavus describes selectable chat/audio/video modality, PAL agents, tools/MCP, integrations and a browser/media interface. [1] [2]

The documented interaction pattern is full conversational turn-taking: user audio/video or shared screen enters perception and speech recognition; a PAL pipeline handles turn-taking, LLM and speech synthesis; a real-time face speaks back. Tavus product page additionally claims expressive emotion controls, interruption handling, and live-generated frames. These are product claims; no independent runtime measurement was made. [1] [2]

## Visual/rendering classification

- **Static image:** An uploaded headshot/single image can be used as input to train a face, according to API overview and product page. This is a seed/input route, not evidence that the output is a static image. [1] [3]
- **Articulated 2D/2.5D:** No evidence that it uses a sprite, layered 2D or 2.5D character pipeline. Do not classify it this way.
- **Rigged 3D:** No evidence of a 3D mesh, skeleton/rig or client-side 3D engine. Do not classify it this way.
- **Verified rendering method:** Official CVI docs explicitly describe Phoenix as a real-time avatar/face engine rendering a high-quality synchronized face, and describe a photorealistic human-like face. The product page claims every frame is generated live. Thus classify as **server-side/provider-managed real-time synthesized video face**, not client-side 3D and not canned static image. Details of underlying neural rendering/model architecture are not documented in inspected material. CVI media is carried over WebRTC (powered by Daily). [1] [2]
- **Do not conflate:** CVI is live interaction/rendering and orchestration. Training/creating the face from a headshot or short video is generation/setup. Video generation APIs are a separate product flow; conversation execution is the live session. [2] [3]

## Evidence level

**Docs/source:** Strong for documented pipeline, WebRTC, components, API surfaces and demo repository. Official product marketing claims include natural expression, extensive scale, uptime/compliance and frame behavior; not independently tested here. Tavus engineering repository lists React quickstart, transparent-background, replica-recording, CVI UI and haircheck/conversation demos and states Apache-2.0. The repository was inspected, but a demo was not launched and no API key was used. [1] [2] [4]

**Runtime:** Unverified. No live Tavus session, network trace, latency test, mobile test or accessibility audit performed. Product page was readable, but its interactive examples were not independently executed.

## Recommendation

**Adapt** the interaction pattern and integration architecture as a reference, not the proprietary face renderer. A HOPEFX assistant may benefit from a clearly bounded voice/video agent with a transcript, explicit user controls, tool actions and a responsive UI. Prototype with Tavus only if a photorealistic live face is a product requirement and hosted processing/data handling is acceptable. Otherwise use the documented API/UI patterns without copying provider assets, and keep an avatar optional; for a trading/finance interface prioritize readable data and reliable controls over anthropomorphic presence. Tavus's PAL/CVI and prebuilt React UI indicate a practical route to integrate, but not a portable renderer to self-host. [1] [2] [4]

## Licence and attribution

The public `Tavus-Engineering/tavus-examples` repository is Apache License 2.0. For reuse/distribution of its code, include a copy of the license, retain applicable copyright/patent/trademark/attribution notices, mark modified files, and include NOTICE attribution if the work has a NOTICE file. The license does not grant Tavus trademark/product-name rights other than reasonable origin description. This license applies to repository code, **not** to the hosted CVI service, stock faces, Phoenix engine, generated faces or other Tavus media. [4] [5]

Tavus platform Terms grant a non-exclusive, non-transferable license during the term for internal/business use and integration of APIs into products for end users, subject to documentation and terms. Customer owns submitted content and outputs as between customer and Tavus, but customer avatars are managed in platform and not downloadable/transferrable for independent use. Customer must secure all likeness/voice/biometric/privacy consents and is responsible for use of outputs. Terms grant Tavus a broad license to use customer content/outputs to provide, maintain and improve products. There is no general attribution requirement stated in the inspected terms; separate service/supplemental terms and plan restrictions may apply, so verify contract and current terms before launch. [6]

## Mobile, accessibility and performance

- **Mobile:** WebRTC suggests browser/media-session delivery, but inspected docs did not establish supported mobile browsers, native SDKs, autoplay behavior, bandwidth floor, or compatibility matrix. Confirm on target devices. [2]
- **Accessibility:** No conformance statement or WCAG audit was found in inspected product/docs. Tavus advertises React components for video, transcript and controls, which provide potential hooks for accessible UI, but keyboard operation, captions, screen-reader labeling, contrast and reduced-motion behavior remain unverified. [1] [2]
- **Performance:** Documentation characterizes latency as real-time/optimized but provides no measured end-to-end latency figures in inspected content. WebRTC and live video imply network, camera/microphone permission and compute/bandwidth dependencies. Claims of thousands concurrent sessions and 99.9% uptime are marketing statements, not independently validated. [1] [2]

## Integration cost and limitations

Integration requires a Tavus account/API credentials, backend-safe API key handling, PAL/face configuration and conversation creation; for web apps, docs recommend a CVI App quickstart and `@tavus/cvi-ui` for provided React UI. API docs identify PAL, Face, and Conversation concepts and legacy `/v2/personas` and `/v2/replicas` aliases. Custom UI is possible because Tavus says the room API can sit beneath the developer's interface; LiveKit or a custom media pipeline is also advertised as supported. [1] [2] [3]

The service is hosted/dependent on Tavus, not an embeddable open-source rendering engine. Per-face training, service plans/minutes, quotas, concurrency, pricing, data retention and regional processing were not verified from the inspected sources; get current commercial terms before budgeting. Must protect API secrets, handle permissions/network failure and secure meaningful consent for face/voice training and biometric processing. The documentation's layers (Raven perception, Sparrow conversation flow, STT, LLM, TTS, Phoenix face) expose configuration points, but customization remains constrained to supported integrations and provider service. [2] [3] [6]

## References

[1]: https://www.tavus.io/conversational-video-interface "Tavus CVI product page"
[2]: https://docs.tavus.io/sections/conversational-video-interface/overview-cvi "CVI overview documentation"
[3]: https://docs.tavus.io/api-reference/overview "Tavus API overview"
[4]: https://github.com/Tavus-Engineering/tavus-examples "Tavus engineering examples repository"
[5]: https://raw.githubusercontent.com/Tavus-Engineering/tavus-examples/main/LICENSE "Apache License 2.0 for examples"
[6]: https://www.tavus.io/terms-of-service "Tavus Terms of Service"
