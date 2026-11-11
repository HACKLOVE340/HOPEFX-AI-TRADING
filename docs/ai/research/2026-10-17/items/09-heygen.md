# 09 — HeyGen Interactive Avatar / LiveAvatar

**Inspection date:** 2026-10-17\
**Reference:** [HeyGen Interactive Avatar](https://www.heygen.com/interactive-avatar)\
**Status note:** HeyGen’s current material presents LiveAvatar as the successor / evolved platform for Interactive Avatar. Treat current LiveAvatar documentation as evidence about the current service, not proof that every detail applies to the original beta product or that old account assets migrated unchanged.

## Relevance to HOPEFX AI Hub

Relevant as a hosted, real-time human-presenter interface for conversational agents: an avatar can provide visual presence while an AI agent handles a dialogue. Potential applications include guided onboarding, educational explanations, live support, or a controlled assistant persona. This is not evidence of a trading-specific capability, market-analysis accuracy, financial compliance, or a suitable autonomous trading interface. It is a third-party service pattern, not an embeddable open-source character renderer.

The interaction pattern is two-way: the user can speak, use text, or engage through a voice agent; avatar output speaks with synchronized facial expression/gestures and video. Current docs offer a managed full conversation stack (FULL) and an avatar/video layer for an externally supplied AI/voice stack (LITE / Avatar Only). The product page describes selecting an avatar, choosing Full or Avatar Only, then mounting the stream; the LiveAvatar docs describe an iframe embed or custom UI built with Web SDK / WebRTC integrations. [1] [2]

## Rendering classification and evidence

- **Static image:** not the session rendering method. A single image can be used as source material to create a custom avatar, but output is a live video stream. Image avatar creation is a generation/training input, not static-image rendering in the client. [3]
- **Articulated 2D/2.5D:** best practical classification of the delivered experience is a rendered, synchronized video/avatar stream, rather than a customer-side articulated 2D rig. Public materials call it real-time video and WebRTC; they do not disclose a 2D scene graph, sprite rig, or 2.5D compositing implementation. Do not claim 2D/2.5D internals as verified. [2] [4]
- **Rigged 3D:** no evidence that customers receive or render a 3D model, skeleton, or rig. Product terms such as “full-body” describe framing/performance, not proof of a 3D rig. Reject categorizing it as a verified 3D rendering technology. [1] [2]
- **Rendering vs. generation/editing/execution:** the product generates/models avatar performance from a consented video or image and streams synchronized video to the client. The client displays/plays a remote WebRTC media stream (or loads an embed iframe); it does not expose verified local avatar geometry/rendering. FULL mode additionally executes the conversation pipeline (ASR/LLM/TTS); LITE supplies the visual streaming layer while the customer provides conversation/voice components. Video/avatar creation is upstream generation, not client rendering. [2] [3] [4]

**Evidence level:** Direct official product page and official platform documentation plus official SDK package/repository docs. Rendering method verified at the media-transport / product-behavior level (WebRTC video stream and iframe/Web SDK paths), not at proprietary model or internal rendering-engine level. Official docs describe a runnable demo app in the source repository, but this inspection did not install/run it; runtime behavior and actual performance were therefore not independently measured. Product-page claims (<300 ms median first frame, 1080p, 99.99% uptime, unlimited concurrency, price down to $0.01/min at top tier) are vendor claims, not independently verified benchmarks. [1] [2] [4] [5]

## Adopt / adapt / reject

**Recommendation: ADAPT the interaction pattern; do not adopt the vendor renderer as a default core dependency.** A human-presenter video can make an explicitly opt-in educational/FAQ assistant feel more approachable. The more reusable design pattern is the separation between conversation orchestration and a live visual channel: HOPEFX can use its own agent/voice pipeline and keep any avatar as a replaceable presentation layer. Consider a hosted vendor integration only after privacy, consent, commercial terms, latency, usage costs, and user-demand are validated. For a trading product, keep decisions, orders, prices, disclosures, and risk controls in accessible native UI; the avatar must not imply authority or independently execute transactions. Avoid default microphone activation; make permissions, transcript, mute, and stop controls explicit.

**Reject** using generated avatar presence as a substitute for a verified trading explanation or transparent disclosure, and reject describing this as a reusable 3D avatar asset. The service is proprietary hosted video streaming; it is not equivalent to a downloadable rig or offline renderer.

## Licensing and attribution

There are separate licence questions:

1. **Web SDK:** npm identifies `@heygen/liveavatar-web-sdk` as MIT licensed. MIT permits use, modification, distribution, sublicensing, and sale provided the copyright and permission notice are retained in copies/substantial portions; it disclaims warranties/liability. The SDK README/package page directs users to the LICENSE file. This MIT grant applies to that SDK code only, not the LiveAvatar hosted service, its models, stock/custom avatar likenesses, generated streams, or API. Preserve the repository’s exact LICENSE text and copyright line in any redistributed copy; the extracted npm page did not expose the exact copyright-holder/year line, so do not invent it. [5] [6]
2. **Service and generated output:** HeyGen’s current Terms say paid Creator/Pro/Business users own their input/output as between the parties and may use output for their own purposes, including commercial purposes, subject to termination terms; they grant HeyGen a worldwide, royalty-free, transferable, sublicensable, irrevocable licence to use content for operating, improving, promoting, and providing services and developing products, including training/improving models. Free-plan output is licensed only for personal, non-commercial, internal evaluation; not sale, sublicensing, redistribution, monetization, advertising, client work, or revenue-generating products. Terms put responsibility for rights/permissions on the user. Review the live plan-specific service agreement before deployment; SDK MIT is not a service-use licence. [7]
3. **Avatar likeness/consent:** Official help describes a consent recording for custom video avatars; source media and likeness rights must be secured. A stock/custom avatar’s usage permission should be verified for the relevant commercial use and plan. No blanket attribution requirement for service-generated video or avatar was established in the reviewed public material; the SDK MIT notice is the exact verified attribution/notice obligation for SDK redistribution. [3] [7] [8]

## Mobile, accessibility, performance

- WebRTC delivery and iframe/Web SDK suggest a browser-based path, but the inspected first-party materials do not establish a complete supported mobile-browser/device matrix. Test mobile Safari/Chrome, network transitions, device selection, permissions and autoplay behavior in the target app. The SDK example notes microphone is unmuted by default unless configured `defaultMuted: true`; explicitly override this for privacy and mobile usability. [2] [5]
- No accessibility conformance statement or WCAG audit was found in the inspected sources. A video face is not a substitute for captions/transcript, keyboard-operable controls, screen-reader labels, visible focus, mute/stop, or a text-only alternative. Verify audio description/closed-caption behavior rather than assuming it exists.
- Product page advertises 1080p and median time-to-first-frame under 300 ms, but these are vendor marketing claims; no test conditions or independent measurements were found on the page. Live delivery is network-dependent and likely has media bandwidth, decoding, battery, and data costs; measure on representative lower-end mobile devices. [1]

## Integration cost and limitations

The quickest path is to create a short-lived embed URL via `POST /v2/embeddings` and load the returned URL in an iframe. Custom frontend work can use the official JS SDK; npm usage shows backend retrieval of a session token, then `LiveAvatarSession.start()` / `stop()`. The package handles session initiation/management/cleanup. Never expose long-lived API secrets in browser code; follow official server-side token/embed flow. [2] [5]

FULL mode offloads ASR, LLM, TTS and WebRTC to LiveAvatar. LITE gives control of those components to the integrator, increasing integration and operational burden while retaining hosted avatar streaming. The GitHub repository includes Next.js basic session and chroma-key background-removal demo apps, but the demo was not executed as part of this review. [2] [4]

Costs are session/minute/plan dependent and the product page advertises rates “down to” a tiered floor; the inspected public sources show differing plan descriptions/limits across pages, so validate current pricing, concurrent-session allowances, session length, credit burn, overage, and custom avatar add-ons directly before budgeting. Additional dependencies include network/latency, account/API credentials, consent and avatar approval, vendor availability, data handling, and service lock-in. LiveAvatar and legacy HeyGen Interactive Avatar assets are not necessarily cross-compatible; official help specifically cautions that avatars are not cross-compatible, while describing migration support—verify each account/asset rather than assume portability. [1] [3] [8]

## Sources

[1]: https://www.heygen.com/interactive-avatar "HeyGen Interactive Avatar product page"
[2]: https://docs.liveavatar.com/ "LiveAvatar official documentation"
[3]: https://help.heygen.com/en/articles/12758516-introducing-liveavatar "Introducing LiveAvatar"
[4]: https://github.com/heygen-com/liveavatar-web-sdk "Official LiveAvatar Web SDK repository and demo apps"
[5]: https://www.npmjs.com/package/@heygen/liveavatar-web-sdk "LiveAvatar Web SDK package and usage"
[6]: https://github.com/heygen-com/liveavatar-web-sdk/blob/master/LICENSE "LiveAvatar Web SDK MIT license file"
[7]: https://www.heygen.com/terms "HeyGen Terms and Conditions"
[8]: https://www.heygen.com/blog/liveavatar-by-heygen "LiveAvatar by HeyGen: features and transition from Interactive Avatar"
