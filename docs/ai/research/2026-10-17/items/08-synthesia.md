# Synthesia — research note

**Inspection date:** 2026-10-17\
**Reference:** [Synthesia](https://www.synthesia.io/)\
**Category:** Hosted AI video generation and real-time avatar service; not a locally rendered avatar asset or game-engine runtime.

## Relevance and capability

Synthesia is relevant to HOPEFX AI Hub as a possible source for presenter-style explainers, scripted market briefings, multilingual/dubbed content, or a conversational human-presenter layer in a user-facing product. It offers two materially different capabilities: an asynchronous Video API that generates finished video files from scripts/templates/data, and Interactive Avatars, which streams a live, lip-synced avatar into a real-time conversation. Its API overview also lists Upload API and Billing API. [1]

The interaction pattern for Interactive Avatars is conversational and agent-driven: the application supplies its own LLM and speech-to-text, then attaches Synthesia's avatar session to a LiveKit Agent/room. Synthesia renders the avatar and can provide voice/TTS; the video appears as a LiveKit participant in the web/mobile client. The customer owns conversation logic and constructs the frontend; this is not a ready-made drop-in chat widget. A runnable vendor-authored quickstart repository includes a minimal speech-agent recipe, a knowledge-base/RAG recipe, and a tool-calling recipe that synchronizes browser UI state through LiveKit data channels. [2][3][4]

For Video API, the interaction is submit a video-generation request, then poll or receive a webhook when the asynchronous job is ready and download the resulting MP4. Translation, dubbing, templates, and upload of user assets are also supported. This is output generation/editing, not a client-side interactive rendering technology. [1][5]

## Rendering classification and evidence

| Class | Finding |
|---|---|
| Static image | Not the core demonstrated capability. Stock/custom images may be inputs/content, but no static-image runtime was verified. |
| Articulated 2D/2.5D | No evidence that the service exposes a reusable 2D/2.5D sprite, rig, or scene for local rendering. Do not classify its output this way. |
| Rigged 3D | No evidence that customer receives a rigged 3D model or controls one in a local 3D engine. Do not classify it this way. |
| Verified avatar rendering | Synthesia describes its hosted avatar as photorealistic and lip-synced. LiveKit publishes its rendered output as a real-time video participant. The underlying avatar model/rendering pipeline and internal geometry are not publicly documented in the inspected sources. This is therefore a hosted video/avatar service, not verified 3D rendering. [2][3][4] |

The evidence establishes service-level behavior and integration, not the internal renderer. Keep rendering (Synthesia-hosted avatar/video output), generation (server-side video creation, translation and dubbing), and execution (the caller's LiveKit agent, LLM/STT, and app frontend) distinct. For live avatars the room uses LiveKit/WebRTC; for generated videos, the API returns a finished MP4. [1][2][4][5]

**Evidence level:** Official product/API documentation and Synthesia legal terms were directly inspected; Synthesia-authored GitHub quickstart and LiveKit's technical integration guide provide implementation-level corroboration. No live Synthesia account/API key was available, so no authenticated session, API call, working demo, or runtime rendering performance test was performed. No public source code for Synthesia's hosted renderer was verified. [1][2][3][4][6]

## Recommendation: adapt selectively; reject as an in-app renderer dependency

**Adapt** the product pattern for an optional hosted conversational presenter or asynchronous, pre-rendered briefing pipeline. In particular, the boundary is clean: keep HOPEFX's agent/business logic and tools in its own backend, then make avatar video a presentation layer. A real-time path can be prototyped via LiveKit, and a cheaper-to-operate fallback can remain audio/text-only. The vendor quickstarts show practical knowledge retrieval and tool/UI integration patterns, not just promotional claims. [3][4]

**Do not adopt** Synthesia as a substitute for a local game-style asset, reusable rig, offline avatar runtime, or deterministic real-time renderer. The avatar worker is hosted, outputs video, requires LiveKit/WebRTC and a Synthesia plan/API key, and offers no verified export of avatar models. The service is a poor match if the requirement is deterministic, offline, low-latency local rendering, source-level control, or tight coupling to a custom 2D/3D scene. Customer terms state avatars cannot be exported. [2][6]

## Licence and attribution

The inspected Customer Terms say the customer owns “Customer Data,” defined to include Inputs and Outputs such as generated videos, while excluding Synthesia Content and service components. Synthesia retains ownership of Synthesia Content, services, and components. Synthesia grants a non-sublicensable, non-transferable, non-exclusive, limited license to access and use Synthesia Content through the service during the subscription and after it only to the extent incorporated in generated videos, subject to contract and User Terms. Output exports are plan/retention-dependent, and avatars cannot be exported. [6]

**Exact applicable licence/attribution:** No open-source licence for Synthesia's avatar assets/service or a blanket Creative Commons licence for its generated output was found in the primary sources inspected. The operative terms are the Customer Terms and any order form/plan terms; customer data ownership is not a licence to extract or redistribute Synthesia's stock avatars/models. The terms inspected do not specify a general mandatory attribution line for generated videos. Do not infer “no attribution required” beyond that; check the selected plan, avatar-specific conditions and current contract before deployment. The public quickstart repository is source code, but its repository landing-page extraction did not expose a licence file or explicit licence. Treat its code licence as **unverified**, and inspect the repository's actual LICENSE before copying/adapting. [3][6]

## Mobile, accessibility, and performance

- **Mobile:** Product pages say the avatar can join a web or mobile app as a LiveKit room participant. This is evidence of intended integration, not verified native SDK parity, browser/device compatibility, or tested mobile performance. WebRTC room integration and app UI remain the integrator's responsibility. [2]
- **Accessibility:** No explicit accessibility conformance report, WCAG statement, captions behavior for live sessions, keyboard-accessibility details, or screen-reader behavior was found in inspected sources. Generated-video API lists captions in translation description, but this does not establish accessibility compliance. Treat accessibility as unverified and implement/test transcripts, captions, controls, keyboard and screen-reader behavior in the host application. [5]
- **Performance:** Vendor acknowledges ongoing work on expressiveness, listening behaviors, interruption handling, and latency. No latency SLA or independent benchmark was verified. Interactive API is described as real-time/synchronous/streaming, while video rendering is asynchronous. Use measured fallback behavior and graceful audio-only recovery for quota/plan/session errors. [1][2][4]

## Integration cost and limitations

The product page lists Interactive Avatars pay-as-you-go at **$0.12/minute** with no commitment/minimum at the time inspected; API overview says endpoints are priced by minute and some access is enabled per key. Confirm current regional taxes, plan entitlements and pricing before committing. Video API rate limits depend on plan (the API page lists 120, 80 or 60 write requests/minute plus hourly and daily caps; excess requests return 429/reset headers). [2][5]

Interactive Avatars require a Synthesia API key with feature access, Python 3.10+ for the vendor path, a LiveKit Agent/room and frontend integration. The marketing FAQ says Python LiveKit Agents only. The LiveKit guide documents loading one to five avatar IDs per session and swapping among the preloaded IDs. It describes quota/feature-plan errors and supports an audio-only fallback. Bring/operate LLM and STT unless using an alternative speech setup; manage credentials server-side, not in browser code. The dependency on hosted service, WebRTC, separate providers and minute-based billing adds cost and operational complexity. [2][4]

The API documentation also says an Interactive Avatar API key may need feature enablement. The service is not self-hosted; Synthesia warns service/output may be unavailable or imperfect, and its contract makes exports and data retention plan-dependent. [1][5][6]

## Sources

[1]: https://docs.synthesia.io/reference/introduction "Synthesia API introduction"\
[2]: https://www.synthesia.io/features/avatars/interactive-avatars "Synthesia Interactive Avatars product page"\
[3]: https://github.com/synthesia-ai/interactive-avatar-quickstarts "Synthesia Interactive Avatar quickstarts"\
[4]: https://docs.livekit.io/agents/models/avatar/plugins/synthesia/ "LiveKit Synthesia avatar plugin documentation"\
[5]: https://www.synthesia.io/api "Synthesia API product page"\
[6]: https://www.synthesia.io/legal/customer-terms-of-service "Synthesia Customer Terms of Service"\
[7]: https://www.synthesia.io/legal/user-terms-of-service "Synthesia User Terms of Service"\
[8]: https://docs.synthesia.io/reference/interactive-avatars "Synthesia Interactive Avatars API documentation"\
[9]: https://docs.synthesia.io/reference/create-video "Synthesia Create Video API endpoint"
