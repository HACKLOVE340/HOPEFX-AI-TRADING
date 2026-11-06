# R-44–R-91 capability promotion decisions — 2026-10-31

## Scope and evidence boundary

This is a bounded local product-applicability review of the 48 generated
`static-only` reports, using the tracked reference register, report inventory,
repository dependencies/source, and tests. It did not call upstream providers,
install any named reference project, or execute the stopped workflow
`a4f93ea3909f`. The per-reference `audit/reference-44.md`–`reference-91.md`
reports remain generated `static-only` inventories; this decision record does
not overwrite them or claim a complete upstream, license, runtime, browser, or
production audit. The indexed research records under
`docs/ai/research/2026-10-17/` remain absent.

“Partial native” means only that bounded HOPEFX-owned code or tests exist. It
never means the named upstream reference is integrated. Do not import or copy
third-party code/assets from this review without a separate product decision
and rights check, particularly where the measured register reports
`NOASSERTION`, proprietary terms, or GPL terms.

## Per-reference dispositions

| ID | Reference | Product disposition | Basis / next gate |
|---|---|---|---|
| R-44 | AudioWorklet | Reference-only; not required for current speech | Current read-out uses browser speech or an HTML audio element; no low-latency audio-processing requirement was established. Do not add a worklet as a title-driven dependency. |
| R-45 | HTMLMediaElement playback events | Partial native capability | `useVoice` handles real media progress, end, and error events under the shared playback lease. Unit/component tests pass; real browser event/autoplay behavior remains unverified. |
| R-46 | Three.js (reference) | Partial native spatial capability | Three.js and local source use are present. This is not a browser/WebGL performance or device canary and not a claim about unrelated upstream extensions. |
| R-47 | React Three Fiber | Partial native spatial capability | `@react-three/fiber` and local use are present. Unit/source evidence only; browser, GPU, accessibility, and mobile behavior remain unverified. |
| R-48 | Babylon.js | Reference-only; not adopted | Three.js/R3F already cover the existing spatial surface; a second rendering engine has no evidenced product need. |
| R-49 | WebGPU | Roadmap / device-gated | No demonstrated product requirement or safe browser/device capability result. Do not infer support from WebGL or configuration. |
| R-50 | Theatre.js | Reference-only; not adopted | No required timeline/animation-authoring workflow was identified. |
| R-51 | WebXR Device API | Not applicable to the present trading workflow; device-gated if reconsidered | No immersive execution or review requirement; no headset/browser canary. |
| R-52 | Mozilla Hubs | Reference-only; not adopted | No multi-user immersive room requirement or deployment boundary was established. |
| R-53 | React Flow (item) | Reference-only; not adopted | No product requirement for another graph editor; native workflow/agent structures are not React Flow integration. |
| R-54 | LangGraph (reference) | Reference-only; not adopted | Native orchestration is not LangGraph. No dependency, adapter, or product decision for upstream adoption. |
| R-55 | Microsoft AutoGen | Reference-only; not adopted | Existing agent code is not AutoGen. No safe bounded adapter or adoption requirement was established. |
| R-56 | CrewAI | Reference-only; not adopted | Existing agent code is not CrewAI; no product need for a second orchestration runtime. |
| R-57 | OpenHands (assessment) | Reference-only; not adopted | Native Hub/Agent Canvas does not constitute OpenHands SDK integration. Arbitrary code execution remains outside the approved boundary. |
| R-58 | Browser Use | Blocked / no adoption | Browser automation can cross authenticated or external boundaries. No product-approved, narrowly scoped read-only browser-observation contract was established. |
| R-59 | BrowserGym | Reference-only; not adopted | No browser-agent evaluation requirement or approved test environment; no reuse is implied by the reference. |
| R-60 | SWE-agent | Reference-only; not adopted | No autonomous repository-editing runtime is required in the product. Do not treat this coding session as an application integration. |
| R-61 | Model Context Protocol specification | Partial native read-only boundary | The local `/api/ai-core/mcp` surface and `ai/tools/mcp_readonly.py` implement a bounded native JSON-RPC/MCP shape with permission filtering. This is not an upstream SDK/client integration or a live external server canary. |
| R-62 | Composio | Reference-only; not adopted | No approved external connector catalog, user grant, or provider adapter requirement. |
| R-63 | AgentOps (reference) | Reference-only; not adopted | Native tracing/audit is not AgentOps. No AgentOps dependency, export adapter, or runtime destination is configured and verified. |
| R-64 | OpenTelemetry GenAI semantic conventions | Reference-only; no GenAI convention claim | Generic OpenTelemetry instrumentation does not prove adoption of the named GenAI attributes/conventions. Keep existing telemetry claims bounded to their actual fields. |
| R-65 | D3.js | Reference-only; not adopted | No D3-specific visualization contract; existing charting choices should not be duplicated based on the reference list. |
| R-66 | Observable Plot | Reference-only; not adopted | No product requirement for a second plotting library. |
| R-67 | Apache ECharts (reference) | Reference-only; not adopted | Native chart surfaces are not ECharts. No adapter or ECharts-specific behavior is evidenced. |
| R-68 | Plotly.js | Reference-only as a frontend integration | A Python `plotly` dependency/reference is not proof of Plotly.js in the browser or a supported chart route. No frontend adapter/canary is claimed. |
| R-69 | Vega-Lite | Reference-only; not adopted | No declarative Vega-Lite specification/viewer contract was established. |
| R-70 | Cytoscape.js | Reference-only; not adopted | No product graph-analysis interaction requiring a separate Cytoscape runtime. |
| R-71 | Mermaid | Reference-only; not adopted | No approved Markdown-to-diagram surface or safe rendering contract was established. |
| R-72 | ComfyUI | Reference-only; not adopted | No image-generation workflow is required in the trading product; measured GPL terms are not an adoption grant. |
| R-73 | InvokeAI | Reference-only; not adopted | No image-generation runtime, model provenance, or artifact workflow is required. |
| R-74 | Blender | Reference-only; no code/assets reused | No 3D asset production pipeline is required; measured licensing does not authorize reuse. |
| R-75 | Manim Community (ManimCE) | Reference-only; not adopted | No deterministic math-video production/export requirement. |
| R-76 | Remotion | Reference-only; no adoption | No video-generation workflow or organizational license decision is recorded. |
| R-77 | FFmpeg | Reference-only; no adoption | No server-side audio/video transcode workflow is required; no binary/license deployment decision is made. |
| R-78 | WaveSurfer.js | Reference-only; not adopted | No waveform inspection or audio-editing user workflow is required. |
| R-79 | Audacity | Reference-only; no code/assets reused | Desktop audio-editing software is not a web product dependency; no code reuse is implied. |
| R-80 | Excalidraw | Reference-only; not adopted | No collaborative whiteboard/editing surface is required. |
| R-81 | WCAG 2.2 (item) | Partial native accessibility evidence; conformance open | The product has accessibility contracts and automated checks, but no complete WCAG conformance audit or assistive-technology sign-off is claimed. |
| R-82 | WAI-ARIA Authoring Practices Guide (item) | Partial native pattern evidence; runtime verification open | ARIA patterns/tests exist; full keyboard/focus/screen-reader checks on productive routes remain required. No upstream code integration is claimed. |
| R-83 | prefers-reduced-motion (item) | Partial native behavior; device/browser verification open | A local motion-off contract/test exists. It does not verify every animated surface or platform/browser behavior. |
| R-84 | Khronos WebGL best practices | Partial native WebGL-related surface; device gate open | Three.js/R3F code is present, but no GPU/browser/mobile performance or loss-of-context canary was run. |
| R-85 | Web Vitals (item) | Roadmap / runtime measurement open | No production-browser field measurement with route, device, and network context was collected. Do not infer Core Web Vitals from bundle output. |
| R-86 | WebKit Safari Web API support status | Blocked on Safari browser testing | No Safari runtime is available in this pass; unit tests are not compatibility proof. |
| R-87 | Apple VoiceOver on iPad | Blocked on physical iPad/VoiceOver testing | No device or assistive-technology canary was run. |
| R-88 | Apple Human Interface Guidelines | Reference-only design guidance; native/device gate open | The reference may inform mobile design review but is not a package integration or proof of iOS conformance. |
| R-89 | Rive WASM runtime | Reference-only; not adopted | No product requirement for a third animation runtime or state-machine asset pipeline. |
| R-90 | Lottie web player | Reference-only; not adopted | No product requirement for imported Lottie animation assets; existing visual surfaces do not prove Lottie integration. |
| R-91 | Voice playback ownership | Partial native capability; unit/component test-verified | One page-wide lease now arbitrates `useVoice` cloud/browser speech and `GovernedActionPanel` Web Speech. See `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`. Browser/provider/device/production gates remain open; the generated reference report stays static-only and upstream status stays reference-only. |

## Cross-reference state after this review

- **R-44–R-91:** 48 static-only generated reports remain unchanged. Local decisions above distinguish non-adoption, partial native analogues, and explicit runtime/device gates; they do not upgrade the report inventory.
- **Research inputs:** the exact indexed research records are still missing. The tracked measured register provides titles and recorded status only; it is not a substitute for those source records.
- **Workflow:** do not relaunch or duplicate `a4f93ea3909f`; no reducer output exists and no synthesis file is created.
- **Runtime/production:** no browser, Safari/iPad, screen-reader, WebGPU/WebXR, live provider, database, Redis, broker, or paper-trading canary was executed in this pass.
