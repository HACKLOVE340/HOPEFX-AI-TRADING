# Convai — AI character interaction platform

**Inspected:** 2026-10-17. **Scope:** Convai only; product and developer evidence examined on official product, documentation and GitHub sources.

## Relevance and capability

Convai is relevant as a hosted conversational-AI and character interaction backend, not as a static-asset library. Its official site positions the platform around interactive, spatially aware characters that perceive and act in environments, deployed into games, websites, mobile apps, XR and other environments. Documentation describes character creation/customization, voice, knowledge, traits, plugins, APIs, avatar studio and simulations. The Web SDK supports streaming voice/text, optional video and screen share, emotion/action signals, per-user memory, uploads, and facial blendshape data.[1][2]

The user-facing interaction pattern is a connected conversational session: user text or microphone audio goes to a hosted character, responses stream as text/audio, and optional visual inputs and action/emotion signals can feed application behavior. The official quickstart shows a React app connecting, sending a text greeting and rendering messages; the SDK can supply a ready-made widget or custom UI.[2][3]

## Visual taxonomy and rendering

- **Static image:** Not the core verified capability. Convai’s documentation allows character visual identity and customization, but the examined sources do not establish a static-image generation/rendering API. Do not treat promotional character imagery as evidence of that feature.[1]
- **Articulated 2D/2.5D:** No 2D or 2.5D rendering pipeline was verified in the inspected product/docs. Facial animation streams are data, not a renderer.[2]
- **Rigged 3D:** Supported as an integration pattern, not necessarily rendered by Convai’s browser SDK. SDK documentation describes a 60-fps blendshape stream with ARKit (61 elements) and MetaHuman (251 elements) formats, with custom rig mappings and compatibility with Three.js, Babylon.js, Unity WebGL and custom engines. Unreal plugin documentation describes lip sync and facial/body animation integration and compatibility with third-party character assets.[2][4]

**Rendering vs generation/editing/execution:** Web SDK handles connection, audio playback, chat UI option and blendshape data; a host application/rendering engine must render the 3D scene/avatar and apply facial data. Convai separately documents Avatar Studio as an editor/customizer and server-based character animation generation; neither should be confused with the Web SDK’s renderer. Convai’s site describes deploying characters into custom environments. No static/2D renderer was verified.[1][2]

The official SDK documentation links an interactive Three.js/React Three Fiber example, and its cited tutorial source includes a Three.js Canvas scene. This verifies a sample rendering method (WebGL via Three.js/React Three Fiber) for that tutorial context only, not that Convai itself renders the avatar or that the current hosted demo works. The referenced `https://interactive.convai.com/` returned HTTP 404 during this inspection; live demo availability is therefore **not verified**.[5]

## Evidence level

**Docs/source evidence:** Strong for documented Web SDK/API features and quickstart flow; source-level evidence includes the public Unreal SDK repository and example code in the Web SDK repository. **Runtime evidence:** Limited: site and documentation fetched successfully, but hosted interactive demo URL returned 404. No live conversational session or avatar render was independently exercised. Product marketing statements about perception/omnichannel breadth are vendor claims, not runtime validation.[1][2][3][4][5]

## Recommendation: adapt; do not adopt as renderer

**Adapt** Convai as an optional hosted character conversation service where HOPEFX needs voice dialogue, streaming responses, memory or an NPC’s conversational/action signals. Keep the avatar renderer, 2D/3D asset pipeline, UI, accessibility controls and fallback behavior under HOPEFX control. For 3D, map received blendshape data into the chosen rig/engine. Treat hosted usage, concurrency and vendor dependency as explicit product constraints. **Reject** using Convai as a static-art or 2D/2.5D renderer: no evidence for those roles was found. **Adopt only after** a hands-on latency, privacy, voice/mic, quota and browser-device test; this inspection did not establish runtime quality.

## License and attribution

The Convai Unreal Engine SDK repository is identified by GitHub’s repository metadata as **Apache License 2.0**. Apply Apache 2.0 notices/conditions when redistributing that SDK, preserve required notices and mark modified files as required by the license. The inspected Web SDK repository page supplied integration code and demo references but no verifiable license text/metadata in this inspection; the currently documented `@convai/web-sdk` package’s redistribution/license terms are consequently **unverified**. Do not assume the Unreal SDK license applies to the Web SDK, Convai service, characters, voice output or generated content. Review the applicable service terms and package license before shipping. No special marketing attribution requirement was verified for the hosted API; maintain vendor notices where required by SDK/service terms.[4][6]

## Mobile, accessibility and performance

Convai claims device/platform agnosticism and lists mobile apps among deployment channels, while the Unreal repository mentions iOS and Linux expansion; these are vendor statements and do not establish support for every browser/device combination. Web SDK requires a modern web app, audio/mic permissions for voice, WebRTC connection, and optional camera/screen-sharing permissions. It also offers text-only mode/custom UI and status state that can support accessible alternatives. No formal WCAG conformance, keyboard/screen-reader audit, captions requirement or mobile-browser compatibility matrix was verified; implement transcripts, keyboard-operable controls, permission explanations, mute/stop controls and text fallback in HOPEFX.[1][2][3][4]

The SDK describes a low-latency WebRTC pipeline and 60-fps blendshape stream; its documentation recommends a particular fast model setting, but these are vendor recommendations/specifications, not measured benchmarks. Audio/video, continuous speech and 60-fps facial updates can add network, CPU/GPU and battery costs. Provide reduced-motion/facial-update options and degrade gracefully on slower devices. No independent performance measurements were obtained.[2]

## Integration cost and limitations

For a React integration the official quickstart specifies React 18/19, a bundler, Convai account/API key and character ID; installation is `npm install @convai/web-sdk` (version 1.9.4 or later in the cited quickstart). Developers must manage connection lifecycle, credentials, permissions, custom UI, audio rendering, response states and rig mapping as applicable. Unity/Unreal or other 3D integration adds engine/plugin build and asset-rig work. Operational costs are subscription/usage-dependent: pricing page currently lists tiered monthly interactions, concurrency and feature quotas; e.g. Free 100 interactions/month and 1 concurrent character session, Indie Dev 3,000 interactions/month and 1 session, Professional 10,000 and 3 sessions. Limits apply to the API key’s concurrent sessions; quotas differ by model/voice and plan. Confirm prices and terms at procurement because they can change.[3][4][7]

Key limitations: service and network dependency; quotas/concurrency and plan gating; proprietary hosted character backend; limited control over service behavior/model availability; web SDK package license unverified here; no evidence this SDK supplies its own avatar renderer; demo link unavailable at inspection; runtime performance and accessibility not tested. API keys should be protected server-side or constrained as Convai recommends—do not expose unrestricted credentials in a public client without reviewing its security guidance.

## References

[1]: https://www.convai.com/ "Convai official product site"
[2]: https://docs.convai.com/api-docs/plugins-and-integrations/web-plugins/convai-web-sdk "Convai Web SDK documentation"
[3]: https://docs.convai.com/api-docs/plugins-and-integrations/web-plugins/convai-web-sdk/quickstart "Convai Web SDK quickstart"
[4]: https://github.com/Conv-AI/Convai-UnrealEngine-SDK "Convai Unreal Engine SDK repository"
[5]: https://github.com/Conv-AI/Convai-Web-SDK "Convai Web SDK repository and example references"
[6]: https://api.github.com/repos/Conv-AI/Convai-UnrealEngine-SDK "GitHub repository license metadata for Unreal SDK"
[7]: https://www.convai.com/pricing "Convai pricing"
