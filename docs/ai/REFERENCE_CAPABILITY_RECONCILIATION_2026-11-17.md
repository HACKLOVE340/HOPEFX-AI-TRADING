# HOPEFX reference-to-capability reconciliation

**Date:** 2026-11-17  
**Status:** WORKING BASELINE — NOT COMPLETE; runtime verification outstanding  
**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`  
**Reviewed branch:** `integration/controlled-full-consolidation-2026-11-15`  
**Scope:** 91-reference register, 233-row AI Hub capability registry, 60-domain register, 320-capability crosswalk, AI Core routes, agent/framework adapters, ToolBus and related frontend/backend surfaces.

> This is an additive reconciliation record. It does not replace or regenerate `docs/ai/research/REFERENCE_REGISTER_91.md`, `ai/hub/capabilities.py`, `docs/ai/specs/AI_60_DOMAINS.toml`, or `docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml`. Preserve every source ID and historical finding. Do not mark a capability complete merely because a path, import, adapter, test, or registry row exists.

## 1. Executive result

The four inventories measure different things and must remain separate:

| Inventory | Current source evidence | What it proves | What it does not prove |
|---|---|---|---|
| 91 references | `docs/ai/research/REFERENCE_REGISTER_91.md`: 91 rows; 84 reference-only, 6 partial, 1 blocked | Upstream package/endpoint declaration, source mentions and licence metadata as measured by the generator | Native equivalent coverage, runtime operation, accessibility, performance, security or product necessity |
| 233 AI Hub capabilities | `ai/hub/capabilities.py`; historical 2026-11-03 report: 229 static reachability pass, 4 derived roll-ups N/A, 0 unknown/fail | Evidence locator and registered production-consumer import/use checks | Actual route invocation, rendered UI, provider operation, durable execution or successful user workflow |
| 60 AI domains | `docs/ai/specs/AI_60_DOMAINS.toml`: 57 PARTIALLY_IMPLEMENTED, 3 EXPERIMENTAL, 0 VERIFIED_EXISTING as of 2026-11-08 | Explicitly recorded implementation evidence and gaps | Runtime-verified production capability |
| 320 capability crosswalk | `docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml`: 320 PARTIALLY_IMPLEMENTED, 0 VERIFIED_EXISTING as of 2026-11-08 | Preservation and mapping of the original 16 × 20 capability requirements to the 60-domain taxonomy | Operational integration or runtime proof |

The 91-reference audit explicitly says it never emits `implemented`; it does not collect runtime evidence. The 60-domain and 320-capability validators likewise require a verifiable `runtime_evidence` reference before a row can be `VERIFIED_EXISTING`. Their zero verified counts are therefore deliberate evidence gaps, not proof that no code exists.

The historical 233-row result is static production reachability, not runtime serving. The implementation in `ai/hub/capabilities.py` intentionally reports static reference separately from `served`; static evidence must never be represented as runtime serving.

## 2. Branch and source baseline

Comparison of `main` with `integration/controlled-full-consolidation-2026-11-15` returned **204 commits ahead and 3 behind**. The compare endpoint returned 300 changed-file entries, so the file list is truncated and must not be described as exhaustive. Main base SHA returned by the comparison: `e71fa09e3e0523dd13c6e5ef9bab2f6b64465bb3`; merge base: `10be56abdb1bbd844e5c8cfa05cd5d73f3ee6ecd`.

The branch contains substantial work not reflected in the earlier 91-reference-only discussion, including:

- `ai/frameworks/`: adapter registry and bridges for LangGraph, AutoGen, CrewAI, OpenAI Agents, LangChain, LlamaIndex, Haystack, DSPy and other frameworks.
- `ai/agent/registry.py` and `ai/agent/credentials.py`: immutable agent specifications, tier/tool validation, approval lifecycle and signed scoped credentials.
- `ai/jobs/durable.py`: SQLite-backed checkpoints, idempotency, retries, cancellation, budgets and history.
- `ai/creative/`: deterministic procedural text, SVG and MIDI generation; this is not evidence of image/video generation.
- `ai/video/`: temporal frame sampling and scene segmentation; no real decoder or guaranteed semantic video understanding.
- `ai/gateway/genai_semconv.py`: OpenTelemetry GenAI semantic-convention span mapping.
- `ai/capabilities/`: capability catalog and read-only reference adapters.
- Additional AI Core, evaluation, agent, data, graph, department and governance modules.

These files improve implementation coverage, but their existence does not close the runtime gaps. The branch is behind main by three commits; before integration or further branch mutation, review those commits and establish the designated working branch/HEAD. This report does not authorize a merge, force-push, deployment, or live financial action.

## 3. First-pass reference-family reconciliation

The table below maps all 91 reference IDs into their requirement families. It is a first-pass disposition, not a final per-row runtime certification. Duplicate references remain separate historical IDs; canonical technology identity should be normalised without deleting those IDs.

| Reference IDs | Requirement family | HOPEFX evidence found | First-pass disposition | Remaining proof / action |
|---|---|---|---|---|
| R-01, R-57 | OpenHands / software-agent workspace and coding execution | Native agent loop, orchestrator, agent registry, ToolBus and sandbox-related code | Native foundations exist; OpenHands upstream is not integrated | Prove sandboxed task execution, repo/workspace isolation, patch review, rollback and approval. Do not treat owner-authorised superadmin terminal design as an agent-operated terminal; directive 14 forbids Presence/agents driving it |
| R-02, R-54 | LangGraph workflow orchestration | `ai/frameworks/langgraph_bridge.py`; framework adapter contract | Adapter source exists; upstream package execution is unverified | Install only in an isolated test environment, run real package contract tests, prove checkpoints/interrupts/resume and ToolBus governance |
| R-03, R-53 | React Flow visual workflow editor | Backend graph and workflow-related modules exist; no verified React Flow UI integration identified | Upstream integration absent; native visual-editor equivalence unproven | Trace actual AI Core workflow graph UI; if absent, record product gap and prototype before production UI |
| R-04, R-63 | AgentOps agent observability | Gateway audit, evals, telemetry and GenAI semantic-convention code | Native observability foundations; AgentOps SDK not integrated | Prove per-agent traces, task lineage, tool spans, error/cost/latency aggregation and durable retention |
| R-05, R-18 | OpenTerminal | Owner directive 14 allows a separate-VM sandbox terminal, but ADR 0060 says no host exists and terminal is design-only | Not implemented operationally; explicit infrastructure blocker | Keep off. Do not substitute a host shell or agent-operated terminal. Require separate VM, isolation, egress allow-list, resource caps, recording, persisted kill switch and 2FA |
| R-06, R-16 | APEX-UI spatial command-centre reference | AI Core Presence panel/stage, PresenceCore and command-centre design record | Native UI analogue exists; no upstream adoption | Browser-render, navigation, responsive and operator-flow acceptance; confirm approved art/model licensing |
| R-07, R-22 | D-ID avatar provider | Native Presence and voice surfaces | No D-ID adapter evidenced; optional provider gap | Decide whether external avatar video is a product requirement; if adopted, review API terms, consent, retention, latency and cost |
| R-08, R-37 | OpenAI Realtime | Voice routes and gateway exist | Realtime Agents SDK integration not evidenced | Prove bidirectional streaming, turn detection, interruption, session lifecycle, audio transport and provider fallback |
| R-09, R-30 | LiveKit Agents | Voice interface and browser listening gate exist | LiveKit integration not evidenced | Decide whether WebRTC transport is needed; if yes, adapter and real browser/device tests |
| R-10, R-67 | Apache ECharts | Charts exist elsewhere in the platform; no ECharts dependency/source call in the reference register | Direct integration absent; native chart equivalence needs page-by-page mapping | Identify every chart surface and renderer; prove streaming, large-series performance, annotations, accessibility and resize behavior |
| R-11, R-46 | Three.js | `three` dependency and Presence 3D implementation | Native upstream dependency present; reference audit labels partial | Verify version pin, license notice, browser render, context-loss recovery, performance and device fallback |
| R-47 | React Three Fiber | `@react-three/fiber` dependency and React-based 3D stage | Native dependency present; partial | Prove production renderer path, lazy loading, scene lifecycle and browser runtime |
| R-12, R-81 | WCAG 2.2 | Native accessibility contracts, contrast, keyboard, live-region and motion modules | Native partial implementation; no conformance certification | Run WCAG 2.2 AA audit against real AI Core flows, keyboard and assistive technology |
| R-13, R-82 | WAI-ARIA APG | Native ARIA/live-region/accessibility implementation | Native equivalent patterns exist; APG conformance unverified | Test semantics, roles, focus management and screen-reader announcements; preserve W3C attribution if text is reused |
| R-14, R-83 | prefers-reduced-motion | `a11yMotion.ts` and PresenceStage integration documented | Native implementation recorded; runtime/device proof pending | Verify OS/browser preference and operator override across all animations and 3D scenes |
| R-15, R-85 | Web Vitals | Host/gateway telemetry exists; direct web-vitals integration not evidenced | Direct integration absent; performance instrumentation incomplete | Capture real LCP, INP, CLS and route-level samples; define budgets and alerting |
| R-17 | REA evidence-driven inspection | Native audit, code inspection and verification infrastructure | No REA upstream integration; native analogue partial | Map the specific required inspection workflow; no adoption unless it materially improves evidence quality |
| R-19 | NautilusTrader | HOPEFX-native OMS, brokers, backtesting and execution architecture | No upstream integration; reference-only is intentional pending LGPL review | Keep pattern-only unless a separately approved legal/architecture assessment justifies adoption; never bypass canonical risk/OMS |
| R-20, R-75 | ManimGX / ManimCE explanatory media | Native deterministic SVG/MIDI and other UI visualisation code | No Manim integration; limited native creative generation | Decide if evidence-linked programmatic explanatory video is required; otherwise record not required |
| R-21 | BOPS | Workflow/governance patterns only | No code integration; FSL non-compete means patterns-only while restrictions apply | Preserve legal restriction; do not copy code, assets, screenshots, branding or text |
| R-23 | Synthesia | Presence/voice architecture | No provider integration evidenced | Optional product decision; legal/privacy/provider assessment required |
| R-24 | HeyGen / LiveAvatar | Presence architecture | No integration; register says no licence grant established | Block code/model reuse until rights and current terms are verified |
| R-25 | Tavus CVI | Presence/voice architecture | No integration evidenced | Optional provider decision and runtime/contract assessment |
| R-26 | NVIDIA ACE / Audio2Face | Presence and animation architecture | No integration; no licence grant established in source register | Block reuse pending rights review; compare against native animation/lip-sync needs |
| R-27 | Unreal MetaHuman / OpenRigLogic | 3D Presence | No integration evidenced | Check model, asset and engine licensing; not a required runtime dependency by default |
| R-28 | Inworld | Presence/voice architecture | No integration; proprietary terms recorded | Reference-only unless owner approves commercial integration and data terms |
| R-29 | Convai | Presence/voice architecture | **Blocked** in 91-reference register | Do not adopt until source repository/artifact provenance and licence are reconciled and owner chooses adoption |
| R-31 | OpenVoice | Voice generation | No integration evidenced | Optional local voice model; assess licence, model weights, hardware, quality and consent |
| R-32 | Wav2Lip | Lip synchronization | No integration; register says no grant established | No reuse/copy until rights are resolved |
| R-33 | MuseTalk | Lip synchronization | No integration; code licence and model-weight licence differ | Read weight licence separately before any use |
| R-34 | SadTalker | Talking-head generation | No integration | Third-party component licence review before any reuse |
| R-35 | Rhubarb Lip Sync | Lip-sync timing | No integration evidenced | Optional deterministic phoneme/timing adapter; compare with browser-native animation needs |
| R-36 | Web Speech API | Browser speech recognition/synthesis | Voice routes exist; direct browser API use not confirmed | Inspect actual browser adapter and test supported browsers; avoid claiming browser support without runtime |
| R-38 | ElevenLabs real-time speech | `api/voice.py` direct HTTP endpoint evidence | Partial provider integration | Verify authenticated real API call in controlled non-production test, streaming, interruption, error, quota, consent and playback ownership |
| R-39 | Whisper | Hosted `whisper-1` transcription endpoint | Partial hosted STT integration; local Whisper not evidenced | Verify upload limits, MIME validation, retention, transcription accuracy, timeouts and failure handling; no claim of local Whisper |
| R-40 | Piper TTS | No direct integration evidenced | Not integrated; GPL-3.0 requires review | Do not add without explicit licence/architecture review |
| R-41 | Coqui TTS | No direct integration evidenced | Not integrated | Review MPL-2.0 and model terms if selected |
| R-42 | MediaDevices.getUserMedia | Presence microphone/listening gate | Native browser capture likely/partly wired; exact device lifecycle not certified | Verify permission, revoke, device change, tab-hidden/focus loss, track stop and mobile Safari |
| R-43 | Web Audio API | Voice playback architecture | Direct integration not established by current evidence | Trace actual playback path, audio context lifecycle, autoplay policy, buffering and interruption |
| R-44 | AudioWorklet | Voice/audio architecture | No direct integration evidenced | Only needed if low-latency custom processing is required; test CPU, latency and browser support |
| R-45 | HTMLMediaElement playback events | `useVoice` media playback handles progress, ended and error events under the shared voice playback lease | Partial native capability; browser autoplay/event behavior unverified | Preserve the shared lease; verify real browser media events, autoplay policy, interruption and device behavior |
| R-48 | Babylon.js | 3D Presence | No integration; Three.js is already used | Do not add a second 3D engine without measured need |
| R-49 | WebGPU | 3D/compute acceleration | No WebGPU implementation evidenced | Optional; browser feature detection and fallback required before adoption |
| R-50 | Theatre.js | 3D animation authoring | No integration evidenced | Native animation may suffice; prove timeline authoring requirement before adopting |
| R-51 | WebXR | Spatial/immersive Presence | 2026-10-31 product decision: not applicable to the present trading workflow; device-gated if reconsidered | No XR requirement or headset/browser canary; WebGL is not WebXR |
| R-52 | Mozilla Hubs | Multi-user spatial world | No integration evidenced | Not required for single-operator Presence; define collaboration need first |
| R-55 | AutoGen | Multi-agent framework | A bridge file exists in the later 320-capability adapter layer, but there is no production caller; real package execution is unverified. 2026-10-31 decision: reference-only, not adopted | Do not describe as active AutoGen integration; require explicit product need and real-package governance tests before adoption |
| R-56 | CrewAI | Multi-agent framework | A bridge file exists in the later 320-capability adapter layer, but there is no production caller; real package execution is unverified. 2026-10-31 decision: reference-only, not adopted | Do not describe as active CrewAI integration; require explicit product need and real-package governance tests before adoption |
| R-58 | Browser Use | Browser automation | Native application discovery and browser-facing UI exist | No upstream integration evidenced; owner-approved automation scope and browser security boundary required |
| R-59 | BrowserGym | Browser agent evaluation | Evaluation cases exist | No BrowserGym integration evidenced; consider only if browser task benchmark is required; licence must be read |
| R-60 | SWE-agent | Software engineering agent | Native coding/agent infrastructure exists | No SWE-agent integration evidenced; verify isolated repo execution, patch validation and human approval before adoption |
| R-61 | MCP specification | `ai/tools/mcp_readonly.py`, `api/ai_core.py` `POST /api/ai-core/mcp` | Partial native JSON-RPC MCP shape; no SDK | Validate protocol conformance, auth, payload limits, read-only allowlist, error envelopes and client interoperability |
| R-62 | Composio | External tool connector framework | Native ToolBus and capability adapters exist | No Composio integration evidenced; compare connector lifecycle, secrets, OAuth, scopes and revocation before adoption |
| R-64 | OpenTelemetry GenAI semantic conventions | `ai/gateway/genai_semconv.py` exists on this branch, but the 2026-10-31 product decision explicitly says reference-only and no GenAI convention claim | File presence is not adoption; no production caller or semantic-conformance/runtime evidence is established | Preserve the no-claim disposition until the mapper is reviewed, wired, tested and approved |
| R-65 | D3.js | Data visualisation | Native chart/graph code exists; no D3 integration evidenced | Map specific graph needs; avoid duplicate renderer unless native implementation fails requirements |
| R-66 | Observable Plot | Statistical charts | No direct integration evidenced | Optional; map against current chart requirements |
| R-68 | Plotly.js | Charting | A Python `plotly` dependency/reference is recorded; this does not prove Plotly.js in the browser or a supported chart route | No frontend Plotly.js adapter/canary is claimed | Do not claim browser integration; keep the existing chart renderer unless a requirement justifies Plotly.js |
| R-69 | Vega-Lite | Declarative charts | No direct integration evidenced | Optional; define chart schema requirement before adoption |
| R-70 | Cytoscape.js | Network/knowledge graph visualisation | Native graph backend exists; no Cytoscape UI integration evidenced | Verify whether AI Core has a usable graph visualisation; backend graph code alone is not a visual graph UI |
| R-71 | Mermaid | Diagrams | No direct integration evidenced | Optional; use only if authored diagrams are a supported product surface |
| R-72 | ComfyUI | Image-generation workflows | `ai/creative/` produces procedural text/SVG/MIDI only | No image-generation pipeline or ComfyUI integration established |
| R-73 | InvokeAI | Image-generation workflows | Same native creative limitations | No integration; decide whether image generation is in scope |
| R-74 | Blender | 3D asset production | Presence uses 3D assets; no Blender integration | Patterns-only in register; preserve asset provenance and licensing |
| R-76 | Remotion | Programmatic video generation | No Remotion integration | Register records commercial licence constraint; no code reuse until reviewed |
| R-77 | FFmpeg | Media decoding/transcoding | `ai/video/` consumes numpy frames and has no real video decoder | No FFmpeg integration; video ingestion remains incomplete |
| R-78 | WaveSurfer.js | Audio waveform UI | No integration evidenced | Optional if audio inspection/editing is a product requirement |
| R-79 | Audacity | Audio editing | No integration; GPL patterns-only restriction | Not a platform runtime requirement by default |
| R-80 | Excalidraw | Whiteboard/diagram editing | No integration evidenced | Optional; define collaborative diagram workflow first |
| R-84 | Khronos WebGL best practices | WebGL Presence | WebGL renderer is documented as implemented | Best-practice reference not a runtime integration; test device matrix, context loss, GPU limits and fallback |
| R-86 | WebKit Safari support | Browser compatibility | No real Safari evidence in inspected record | Must test on actual Safari/iOS devices; static browser feature detection is insufficient |
| R-87 | VoiceOver on iPad | Assistive technology | Native accessibility code exists | No VoiceOver device certification; perform real operator-flow testing |
| R-88 | Apple Human Interface Guidelines | iOS interaction design | Design reference only | Apply to native iPad interaction decisions; no upstream dependency |
| R-89 | Rive WASM | Interactive animation | No integration evidenced | Optional; compare with existing Three.js/CSS animation and bundle/performance cost |
| R-90 | Lottie web player | Vector animation | No integration evidenced | Optional; avoid duplicate animation runtimes without a measured requirement |
| R-91 | Voice playback ownership | `frontend/src/hub/voicePlayback.ts`, `useVoice.ts`, `GovernedActionPanel.tsx` and `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md` | Partial native capability; focused unit/component tests recorded as 38/38, with frontend suite 257 files / 3,507 tests, typecheck, build and changed-file ESLint reported passing on 2026-10-31 | No real browser/device/provider canary; generated `audit/reference-91.md` remains static-only/reference-only for upstream status; do not call this production-ready |

### 3.1 Duplicate identity handling

Keep all historical IDs. Canonical technology identities include at least:

- OpenHands: R-01 and R-57 (different upstream repository paths/assessments; do not merge the records without checking whether the SDK and product repository are equivalent).
- LangGraph: R-02 and R-54.
- React Flow: R-03 and R-53.
- AgentOps: R-04 and R-63.
- OpenTerminal: R-05 and R-18.
- APEX-UI: R-06 and R-16.
- D-ID: R-07 and R-22.
- OpenAI Realtime: R-08 and R-37.
- LiveKit: R-09 and R-30.
- ECharts: R-10 and R-67.
- Three.js: R-11 and R-46.
- WCAG: R-12 and R-81.
- ARIA: R-13 and R-82.
- Reduced motion: R-14 and R-83.

The generated 91-row count is a historical row count, not a count of 91 unique products. Report both measures in future dashboards.

## 4. Framework bridge status: source implementation is not package validation

The branch's `ai/frameworks/_core.py` declares a registry of optional framework adapters. Missing packages raise typed `FrameworkUnavailable`; bridges are lazy-loaded. The design intent is to keep external frameworks behind HOPEFX governance.

Observed bridge files include:

- `ai/frameworks/langgraph_bridge.py`
- `ai/frameworks/autogen_bridge.py`
- `ai/frameworks/crewai_bridge.py`
- `ai/frameworks/openai_agents_bridge.py`
- Additional LangChain, LlamaIndex, Haystack, Semantic Kernel, DSPy, Ray, vLLM, ONNX Runtime, TensorRT, Transformers, W&B and related bridges.

The crosswalk's own header says all 3.16 framework rows have adapters, but only ONNX Runtime had run against its real package in the recorded baseline; other bridges were still partial and unexecuted against their real packages. This is the correct classification until new test evidence supersedes it.

Required test matrix for every adapter:

1. Missing optional package returns typed refusal and does not import at module load.
2. Supported package version is pinned and licence recorded.
3. Adapter constructs successfully against the real installed package.
4. Every tool invocation is routed through ToolBus and an approved AgentSpec.
5. No framework can introduce an unregistered tool or elevate permission.
6. Timeout, cancellation, exception and malformed result are handled.
7. State/checkpoint behavior is durable where the framework promises it.
8. No provider/network call occurs in unit tests unless explicitly mocked or isolated.
9. Integration test is reproducible in the local CI evidence system.
10. AI Core exposes status accurately without saying an unavailable adapter is active.

## 5. Crosswalk: 60 domains with the strongest explicit gaps

The 60-domain TOML itself is the source of truth for every row. The following are high-impact gaps explicitly stated by that register, not a replacement list:

| Domain | Current evidence | Explicit gap from register | Priority |
|---|---|---|---|
| 15 NLP | Rule-based entity/event extraction and unit tests | Not wired to caller/trading; English-only; uncalibrated confidence; no measured real-headline precision/recall | High |
| 16 Speech | Voice API and department | Browser end-to-end pass outstanding | High |
| 19 Causal AI | DAG, adjustment checks, estimators and synthetic tests | No production caller; synthetic-only validation | Medium; do not connect to trading without separate validation |
| 20 Neuro-symbolic | Rule veto and proof trees; synthetic tests | No production caller; deliberately not wired to trading | Medium; maintain separation from trading until approved |
| 21 Vision | Typed contract, image stats, chart checks, gateway description provider | OCR/object detection/classification not installed; sighted gateway route not verified | High if Presence perception is required |
| 22 Video | Frame sampling, scene detection and numeric summaries | Synthetic frames only; no real decoder; semantic model refuses without sighted gateway | Medium |
| 26 Graph ML | Heuristic link prediction and label propagation | No production memory data or caller outside tests | Medium |
| 28 RAG | Source registry and SQL registry | No production caller, connectors, indexing, reranking or RAG eval set | High |
| 29 Memory/context | Context assembler and provenance | No production caller; workspace scoping not present on memory API routes | High |
| 30 Personalisation | Synthetic offline recommendation evaluation | No real event feed, production caller or online A/B test | Low/medium |
| 31 Agentic AI | Agent registry, credentials, durable task code | Durable jobs have no production caller; relevant agent registration and credential presentation gaps | Critical for autonomous-work claims |
| 32 Multi-agent | Agent bus, council, debate, handoff | Chat orchestration behind disabled flag; no live chat route declares steps | High |
| 37 Human-robot interaction | Safety contracts and synthetic tests | No caller/device; hardware safety untested | Experimental; no physical actuation |
| 39 Digital twin | Platform twin model and tests | No live sync caller or committed dependency map; no physical device dispatch | Medium |
| 40 Human-AI collaboration | Approval tiers and candidate code | No review queue UI/API/production caller for stated workflows | High |
| 43 Data governance | SQL knowledge registry and migration | No production caller/API; no retention enforcement; in-memory object can bypass controlled flag update | High |
| 46 Foundation training | Training plan contract | No training code; execute refuses; GPU cluster and justified case absent | Experimental |
| 47 Fine-tuning | LoRA pipeline contract | torch/transformers/peft unavailable in recorded environment; no fine-tuned model | Experimental/blocked by environment |
| 49 Distributed training | Parallelism plan contract | launch refuses; no multi-GPU cluster/scheduler | Experimental |
| 55 MLOps/LLMOps | Experiment tracker and improvement lifecycle | No training script writes tracker; improvement ledger in memory; no production caller/deployment stage | High |
| 57 AI security | Guardrails, credentials and supply-chain scanners | Credential caller absent; heuristic poisoning detection; SBOM/pickle scan not wired at load/CI; model loader still trusts checksums manifest | Critical |
| 58 Evaluation | Committed retrieval/agent cases and synthetic/hand-recorded baselines | No real-model trajectories, generation faithfulness scoring or CI execution | Critical |
| 60 Reliability/observability | Breakers, health and durable-job code | CI evidence blocked in dated baseline; durable job runner not replayed by worker/admin jobs | Critical |

The remaining domain rows must still be retained and reconciled, including foundations, mathematics, algorithms, symbolic reasoning, probabilistic methods, planning, ML, deep learning, RL, transfer learning, foundation models, LLMs/SLMs, generative AI, cognitive architectures, logic, multimodal, spatial, agent swarms, autonomous decisions, robotics, data engineering, data science, synthetic data, feature stores, model compression, AutoML, AI systems, GPU, distributed infrastructure, serving, safety, privacy and governance.

## 6. AI Core and permission boundary

Source evidence:

- `api/ai_core.py` defines the `/api/ai-core` router and capability, readiness, departments, MCP, Presence, telemetry, eval, model and defensive-intelligence endpoints.
- `ai/tools/bus.py` routes actions through `ToolPermissionRegistry`, invariant checks and approval binding/consumption.
- `ai/agent/registry.py` defines immutable AgentSpecs and approval lifecycle.
- `ai/hub/capabilities.py` distinguishes static consumer reachability from runtime `served`.
- `api/ai_presence_signals.py` is superadmin-gated.
- Owner directives require AI Core to be the sole AI hub; Presence is superadmin-only; non-financial Presence mutations go through ToolBus and an approved AgentSpec with plan-bound approval and outcome audit. Financial actions remain outside Presence authority.

Do not convert the reference reconciliation into a permission expansion. The 2,234 app-surface entries / 88 areas and 968 write routes noted in the registry are discovery data, not authority to invoke them. Preserve read-only default and all financial restrictions.

## 7. Runtime proof plan

A row becomes runtime-verified only when there is fresh, reproducible evidence. Minimum evidence classes:

- **Unit:** deterministic contract and refusal behavior.
- **Integration:** real local service/package/provider adapter with controlled credentials or mocks, explicit test environment and captured output.
- **Browser:** actual AI Core route, user role, rendered UI and interaction states.
- **Device:** physical browser/device/assistive technology where the requirement depends on it.
- **Operational:** persistence across restart, multiworker behavior, queue replay, outage recovery, observability and retention.
- **Security:** injected unauthorized, malformed, replayed, stale, cross-tenant and approval-mismatch cases.
- **Licence:** exact package/version, upstream commit, package metadata, licence text, model/weight terms, attribution and deployment obligations.

For each test record: commit SHA, exact command, environment, test identifier, outcome, artifact digest, timestamp, and whether it is local, hosted or deployed. Missing evidence is `UNVERIFIED`, never pass or zero.

### 7.1 Required vertical slices, in order

1. **Agent execution and ToolBus:** one read-only agent task from AI Core request to AgentSpec resolution, tool execution, audit, result and cancellation; negative test for unapproved agent and tool.
2. **Durable work:** connect durable task runner to a real worker/admin caller; crash after a committed step, restart, prove completed steps do not repeat and pending work resumes.
3. **Voice lifecycle:** browser microphone -> STT -> AI Core -> TTS -> single playback owner -> Presence animation; test interruption, revoke, hidden tab, provider outage and concurrent playback.
4. **Framework adapters:** run each adapter against its actual optional package, not only mocks; test governance boundary and unavailable behavior.
5. **Knowledge/RAG/memory:** connect SQL source registry and context assembler to real production callers with workspace isolation, deletion/forget semantics and source lineage.
6. **Evaluation/observability:** execute eval suite on real recorded model trajectories; connect gateway spans and durable traces; prove no prompt/content leakage.
7. **Vision/video/creative:** decode a real permitted media sample, use configured vision provider or refuse honestly; distinguish procedural SVG from image generation and temporal segmentation from semantic video understanding.
8. **Accessibility/performance:** browser and iPad Safari/VoiceOver test of real Presence/AI Core flows, reduced motion, contrast, keyboard, Web Vitals and WebGL fallback.
9. **Creative/media provider adoption:** only after requirements, rights and operational cost are approved.

## 8. Work items to add to the canonical outstanding register

| ID | Work item | Closure evidence |
|---|---|---|
| REF-01 | Recover missing 91 per-reference research records from Library/authoritative source; preserve source IDs | 91/91 records restored or explicit irrecoverable provenance record; intended use and decision populated |
| REF-02 | Normalise duplicate technology identities without deleting historical IDs | Generator emits row count and unique-technology count with stable crosswalk |
| REF-03 | Add reference-to-60-domain and reference-to-320-capability mapping | Every applicable reference maps to one or more capability IDs; justified N/A where no requirement |
| REF-04 | Add reference-to-233-capability mapping where applicable | Every native equivalent has explicit evidence locator and owner department |
| REF-05 | Add explicit native-equivalent and adoption dispositions | Each of 91 rows has owner-approved adopt/native/defer/reject/block decision |
| REF-06 | Complete framework adapter real-package matrix | Each bridge is PASS/FAIL/UNVERIFIED with exact package/version and local-ci runtime evidence |
| REF-07 | Wire durable task execution into an approved production worker | Crash/resume, idempotency, cancellation and audit evidence |
| REF-08 | Register/approve actual production AgentSpecs | Approved, least-privilege specs; denied unapproved/over-tier tools; no self-approval outside owner rule |
| REF-09 | Complete voice playback ownership and browser E2E | One authoritative playback lifecycle and real browser proof |
| REF-10 | Complete Presence browser/device/accessibility/performance proof | Browser matrix, VoiceOver/iPad, keyboard, reduced-motion, WebGL fallback and Web Vitals evidence |
| REF-11 | Wire knowledge registry/context assembler/RAG to real callers | Workspace-scoped production flow, retention, deletion and evaluation evidence |
| REF-12 | Wire evaluation suite and GenAI observability | Real trajectory evaluations, span emission, durable trace and content privacy tests |
| REF-13 | Complete vision/video decoder/provider contract | Real media decoding and configured vision path; absent model/provider refuses |
| REF-14 | Resolve media/avatar licence and data terms | Exact licence/model-weight terms, consent/retention and owner decision |
| REF-15 | Reconcile canonical register location | Verify whether `HOPEFX_MASTER_PROJECT_REGISTER.md` exists on the designated branch; current inspected branch instead exposes `docs/ai/MASTER_OUTSTANDING.md` as the canonical outstanding register |

## 9. Completion criteria

The reference programme is complete only when:

1. All 91 historical rows have preserved identity and a recorded intended use or documented reason it cannot be recovered.
2. Duplicate technology identities are normalised without deleting historical entries.
3. Every required reference is mapped to its relevant 60-domain and 320-capability requirement(s), or has a reasoned N/A.
4. Every required capability is mapped to a native implementation or a licensed, pinned upstream adapter.
5. Every implementation is connected to its real AI Core/department/API/ToolBus/frontend path.
6. Each required production flow has unit, integration, browser/device and operational evidence appropriate to its risk.
7. All failures, permissions and missing providers fail closed and are visible as unmeasured/refused.
8. No direct external reference bypasses ToolBus, approval, audit, tenancy or financial controls.
9. All licence, model-weight and data terms are resolved before adoption.
10. Canonical outstanding register and generated reference register agree on status and evidence.

## 10. Current honest status

- **91-reference catalogue:** source-level inventory complete; capability reconciliation in progress; runtime completion unverified.
- **233 AI Hub registry:** historical static reachability result is strong; runtime serving not certified by that result.
- **60-domain register:** 57 partial, 3 experimental, 0 runtime-verified in the 2026-11-08 baseline.
- **320-capability crosswalk:** 320 partial, 0 runtime-verified in the 2026-11-08 baseline.
- **Framework bridges:** source adapters exist; only ONNX Runtime was reported as exercised against its real package in the crosswalk baseline; others remain unverified against real packages.
- **AI Core wiring:** substantial API, Presence, ToolBus and capability registry foundations exist; several domain capabilities have explicit no-production-caller gaps.
- **Production release:** this reconciliation does not change any trading release gate. Live trading remains NO-GO until independent financial, risk, model-edge and release evidence gates pass and the owner separately activates it.

## 11. Review limitations

This baseline is based on GitHub source and project-document inspection on the named branch. No local checkout, unit test, integration test, browser session, physical device, hosted CI job, external provider call, production deployment or live broker action was executed as part of this record. Any runtime claim above is explicitly attributed to the repository's dated evidence rather than represented as a newly reproduced test result.


## 12. Evidence corrections after cross-checking the current implementation (2026-11-17)

Two domain-register gaps were stale and have been corrected in `docs/ai/specs/AI_60_DOMAINS.toml` without changing either domain's PARTIALLY_IMPLEMENTED status or the overall 57-partial / 3-experimental / 0-verified counts.

### Domain 21 — Computer Vision

The earlier gap described OCR and object detection as unavailable. That was incomplete because a separate optional CPU perception stack was added after the original register snapshot:

- `ai/perception/providers.py` implements RapidOCR, YOLOX ONNX object detection, MediaPipe hand landmarks/gesture rules, MediaPipe face landmarks/expression heuristics, and a TF-IDF toxicity provider.
- `app.py` calls `register_available()` during FastAPI lifespan startup. Registration is optional and records missing providers in `SKIPPED`; it does not make absent models available.
- `ai/perception/weights.py` pins external YOLOX and Davidson data artifacts by SHA-256 and records source/licence metadata; wheel-bundled OCR/MediaPipe weights are separately recorded.
- `docs/audit/evidence/perception-providers-2026-11-09.json` records the measured limitations: OCR 73% exact / 100% character recall on 30 synthetic strings; YOLOX checked on two public sample images and ten noise frames without mAP; hand/face accuracy unmeasured; toxicity/hate results carry a third-party data licensing concern and weak hate F1.

This does not make domain 21 complete. The `ai/vision` gateway description route and `ai/perception` local CPU providers are different paths. Optional packages/weights must be present, startup registration must be observed, and actual production caller/device evidence is still required. No facial identity inference is permitted; face-expression requests require explicit consent and a consent reference.

### Domain 31 — Agentic AI

The earlier statement that no agent is registered was stale. Current source shows:

- `app.py` calls `ensure_chat_agent()` at startup.
- `ai/agent/specs/chat.py` registers and approves `hopefx.assistant.chat` with READ_ONLY tools.
- `ai/assistant/agentic.py` passes that agent ID to `run_loop`; the registry resolves approval and authorizes every tool.

The accurate gap is: one governed read-only chat agent exists, but no specialist/domain-agent roster is registered. Multi-step chat handoff remains behind `CHAT_ORCHESTRATOR_ENABLED` (default off) and the domain-32 register says no live route declares steps. `ai/jobs/durable.py::DurableTaskRunner` still has no production worker/admin caller, and the signed credential/delegation layer has no production credential presenter. The domain remains PARTIALLY_IMPLEMENTED.

### Evidence hierarchy reminder

The 60-domain register and 320 crosswalk were created on 2026-11-08, while later code/evidence exists on the reviewed branch. Their counts remain the declared snapshot until validators are run in a checkout. This correction is source-based; it does not add runtime evidence or mark any row VERIFIED_EXISTING.


## 13. Recovered per-reference audit trail and local promotion decisions (2026-11-17)

The earlier baseline incorrectly treated the absence of `docs/ai/research/2026-10-17/...` source records as the absence of all per-reference research. The source branch `claude/hopefx-60-domain-register` contains `audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md`, `audit/reference_evidence_matrix.json`, `audit/REFERENCE_EVIDENCE_MATRIX.md`, and per-reference reports. Its 2026-10-31 inventory records **43 substantive per-reference reports, 48 generated static-only reports, and 0 missing report files**. This is distinct from the exact indexed research-note files: those were still absent in that checkout, so original upstream-specific research and licence notes remain unrecovered.

The generated report population is R-01–R-43 substantive and R-44–R-91 static-only. `audit/reference-44.md` through `audit/reference-91.md` explicitly say they are deterministic checkout inventories, not upstream/runtime/licence proof. Do not conflate this audit-population metric with the separate generated `REFERENCE_REGISTER_91.md` classifications (84 reference-only, 6 partial, 1 blocked), which are measured dependency/source/endpoint statuses.

The integration branch also contains `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`. This is the product-applicability decision layer for R-44–R-91. It records explicit non-adoption decisions for AudioWorklet, Babylon.js, Theatre.js, React Flow, LangGraph, AutoGen, CrewAI, OpenHands, BrowserGym, SWE-agent, Composio, AgentOps, ECharts, D3, Observable Plot, Vega-Lite, Cytoscape, Mermaid, ComfyUI, InvokeAI, Blender, Manim, Remotion, FFmpeg, WaveSurfer, Audacity, Excalidraw, Rive and Lottie; roadmap/device gates for WebGPU, Web Vitals, Safari and VoiceOver; WebXR as not applicable to the present trading workflow; partial native capability for HTMLMediaElement playback, Three.js/R3F, MCP and accessibility; and R-91 voice ownership as partial native capability. The full decision table remains authoritative for exact per-ID rationale.

### R-91 correction

`audit/R91_VOICE_PLAYBACK_OWNERSHIP.md` records a page-wide playback lease in `frontend/src/hub/voicePlayback.ts`, claimed by `useVoice.ts` before asynchronous cloud/browser speech and shared by `GovernedActionPanel.tsx` Web Speech. The lease cancels the prior owner, prevents stale owners from releasing a newer lease, and scopes stop operations. The report records 38/38 focused tests and a frontend suite of 257 files / 3,507 tests, plus typecheck/build and changed-file ESLint. These are branch-recorded test results, not tests rerun in this review. Browser autoplay/media events, Safari/iPad/VoiceOver, device permissions, provider availability/fallback and production behavior remain unverified. The generated R-91 upstream report remains static-only/reference-only; native capability completion is a separate status.

### Framework bridge reconciliation

The later `ai/frameworks/` adapter layer must not silently overturn the 2026-10-31 product decisions that LangGraph, AutoGen and CrewAI were reference-only/not adopted. The 60-domain/320-capability crosswalk records optional bridge source, but `CLAUDE.md` says these adapters have no production caller, optional packages are outside normal requirements/lock/Docker images, only ONNX Runtime was installed, and other adapters were tested with injected fake modules. They remain adapter contracts/research until real-package execution, governed ToolBus tests, a production caller and an explicit adoption decision exist.

### R-64 correction

A file named `ai/gateway/genai_semconv.py` exists on the integration branch. The 2026-10-31 promotion decision nevertheless says R-64 is reference-only and explicitly rejects claiming GenAI semantic-convention adoption from generic OpenTelemetry. No source/runtime proof in this review demonstrates production use or standards conformance. Keep the owner disposition until the implementation is inspected, wired and approved.

These corrections do not alter the 91-reference generator's measured status counts or promote any row to runtime-verified.


## 14. Promotion-decision corrections — authoritative product applicability (2026-11-17)

**This section supersedes conflicting first-pass adoption recommendations in §§3–4.** The earlier table was a source-presence screening pass. It must not be interpreted as a mandate to install every named upstream project. The authoritative product decisions are `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`, `docs/ai/REFERENCE_UTILIZATION.md`, the owner directives and the relevant ADRs. A reference can be correctly classified as reference-only because the owner decided not to adopt it, even when a native implementation exists.

### 14.1 R-44 through R-91 — authoritative decisions

| ID | Current product disposition | Required action / constraint |
|---|---|---|
| R-44 AudioWorklet | Reference-only; not required for current speech | Do not add unless low-latency custom audio processing becomes a proven requirement |
| R-45 HTMLMediaElement playback events | Partial native capability | `useVoice` handles media progress/end/error under the shared lease; browser autoplay/event behavior remains open |
| R-46 Three.js | Partial native spatial capability | Keep current Three.js surface; device/GPU/browser proof remains open |
| R-47 React Three Fiber | Partial native spatial capability | Keep current R3F surface; browser/GPU/accessibility/mobile proof remains open |
| R-48 Babylon.js | Reference-only; not adopted | Three.js/R3F already cover the current spatial requirement; do not add a second engine |
| R-49 WebGPU | Roadmap / device-gated | No adoption until product need and supported-device canary are demonstrated |
| R-50 Theatre.js | Reference-only; not adopted | No required timeline-authoring workflow |
| R-51 WebXR | Not applicable to current trading workflow; reconsider only with a device-gated requirement | WebGL is not WebXR; no XR claim |
| R-52 Mozilla Hubs | Reference-only; not adopted | No multi-user immersive-room requirement |
| R-53 React Flow | Reference-only; not adopted | Native graph/workflow structures are not React Flow; no additional graph-editor requirement |
| R-54 LangGraph | Reference-only; not adopted | Native orchestration and a bridge file do not mean LangGraph adoption |
| R-55 AutoGen | Reference-only; not adopted | Native agent code/adapter is not AutoGen adoption |
| R-56 CrewAI | Reference-only; not adopted | Native agent code/adapter is not CrewAI adoption |
| R-57 OpenHands | Reference-only; not adopted | Native agent canvas is not OpenHands SDK integration; arbitrary code execution remains outside approved boundary |
| R-58 Browser Use | Blocked / no adoption | Authenticated/external browser automation needs a separate approved read-only contract and security boundary |
| R-59 BrowserGym | Reference-only; not adopted | No approved browser-agent benchmark environment |
| R-60 SWE-agent | Reference-only; not adopted | No autonomous repository-editing runtime required in product; this engineering session is not product integration |
| R-61 MCP specification | Partial native read-only boundary | Local bounded JSON-RPC/MCP shape exists; not upstream SDK/client integration or external server canary |
| R-62 Composio | Reference-only; not adopted | No approved external connector catalog, user grant or provider adapter requirement |
| R-63 AgentOps | Reference-only; not adopted | Native tracing/audit is not AgentOps; no AgentOps destination/export verified |
| R-64 OpenTelemetry GenAI semantic conventions | Reference-only; no GenAI-convention claim | Generic OTel and a local mapper file do not prove standards adoption; no production-conformance claim |
| R-65 D3.js | Reference-only; not adopted | No D3-specific visualization contract |
| R-66 Observable Plot | Reference-only; not adopted | No second plotting library requirement |
| R-67 Apache ECharts | Reference-only; not adopted | Native chart surfaces are not ECharts |
| R-68 Plotly.js | Reference-only as a frontend integration | Python Plotly dependency is not browser Plotly.js integration |
| R-69 Vega-Lite | Reference-only; not adopted | No declarative Vega-Lite contract/viewer |
| R-70 Cytoscape.js | Reference-only; not adopted | No separate graph-analysis UI requirement |
| R-71 Mermaid | Reference-only; not adopted | No approved Markdown-to-diagram rendering contract |
| R-72 ComfyUI | Reference-only; not adopted | No image-generation workflow requirement; GPL does not grant adoption approval |
| R-73 InvokeAI | Reference-only; not adopted | No image-generation runtime/model provenance workflow |
| R-74 Blender | Reference-only; no code/assets reused | No 3D asset production pipeline requirement |
| R-75 ManimCE | Reference-only; not adopted | No math-video production/export requirement |
| R-76 Remotion | Reference-only; no adoption | No video workflow or organizational licence decision |
| R-77 FFmpeg | Reference-only; no adoption | No server-side media transcode requirement or binary/licence deployment decision |
| R-78 WaveSurfer.js | Reference-only; not adopted | No waveform inspection/editing workflow |
| R-79 Audacity | Reference-only; no code/assets reused | Desktop audio editor is not a web dependency |
| R-80 Excalidraw | Reference-only; not adopted | No collaborative whiteboard requirement |
| R-81 WCAG 2.2 | Partial native accessibility evidence; conformance open | Automated contracts do not equal full WCAG conformance audit |
| R-82 WAI-ARIA APG | Partial native pattern evidence; runtime verification open | Test keyboard/focus/screen-reader behavior on productive routes |
| R-83 prefers-reduced-motion | Partial native behavior; device/browser verification open | Verify all animated surfaces and OS/browser behavior |
| R-84 Khronos WebGL guidance | Partial native WebGL-related surface; device gate open | Run GPU/browser/mobile performance and context-loss canaries |
| R-85 Web Vitals | Roadmap / runtime measurement open | Capture field metrics with route/device/network context |
| R-86 Safari support | Blocked on Safari browser testing | No Safari compatibility claim without real runtime |
| R-87 VoiceOver on iPad | Blocked on physical iPad/VoiceOver testing | No assistive-technology sign-off without device test |
| R-88 Apple HIG | Reference-only design guidance; native/device gate open | Design reference, not package integration or conformance proof |
| R-89 Rive WASM | Reference-only; not adopted | No third animation runtime/state-machine pipeline requirement |
| R-90 Lottie | Reference-only; not adopted | No imported Lottie asset workflow requirement |
| R-91 Voice playback ownership | Partial native capability; focused unit/component tests recorded | Shared page-wide lease exists; browser/provider/device/production proof remains open; generated upstream report remains static-only |

### 14.2 R-01 through R-43 — source use is not adoption

The branch's `docs/ai/REFERENCE_UTILIZATION.md` is the source-use map for AI-relevant references. It identifies, among other things:

- LangGraph (R-02/R-54), AutoGen (R-55) and CrewAI (R-56): thin optional bridges, no production caller, not adopted by decision.
- OpenHands (R-01/R-57) and SWE-agent (R-60): native draft-only code-improvement patterns; no sandboxed autonomous patch execution by decision.
- Browser Use/BrowserGym (R-58/R-59): action-plan contracts only; no browser handler. R-58 is separately blocked from adoption.
- MCP (R-61): local bounded read-only implementation, not upstream SDK integration.
- Composio (R-62): no connector integration; owner/vendor decision required.
- AgentOps (R-04/R-63): no AgentOps integration; local audit is not equivalent to AgentOps.
- OpenTelemetry GenAI (R-64): inference spans are recorded in the gateway, but agent/tool spans are absent and the product promotion decision still rejects a GenAI-convention adoption claim.
- OpenAI Realtime (R-08/R-37): no realtime speech-to-speech integration.
- ElevenLabs (R-38): TTS endpoint exists; provider runtime remains to be verified.
- Whisper (R-39): hosted `whisper-1` transcription exists; local Whisper is not used.
- Piper/Coqui (R-40/R-41): no local TTS adoption; licensing constraints apply.
- Lip-sync models (R-31–R-35): no provider integration evidenced.
- Three.js/R3F (R-11/R-46/R-47): native Presence integration exists; browser/device proof remains open.
- LiveKit Agents (R-09/R-30): no WebRTC voice-agent integration.
- BOPS (R-21): patterns only under the recorded FSL restriction; no code/asset copying.
- REA (R-17): capability evidence locators exist; evidence-cited explanations remain open.
- NautilusTrader (R-19): event-bus patterns only; no adoption decision to replace canonical OMS/execution.

The source-use inventory itself is dated 2026-11-08 and should be refreshed before changing any disposition. Preserve its caveat that its checks are code-oriented, not runtime proof.

### 14.3 Owner-authority and terminal boundary

The owner directives and ADRs supersede generic framework adoption recommendations:

- AI Core remains the sole AI hub; the retired standalone AI Hub must not be revived.
- Presence is superadmin-only. Its permitted non-financial mutations go through ToolBus, an approved AgentSpec and plan-digest-bound approval with audit.
- The sandbox terminal is a human-operated superadmin facility only, isolated from the app host, with 2FA, complete recording, resource/network limits and owner-visible controls. The AI Presence and agents may not drive it. It remains design-only until the owner supplies a separate host.
- Financial actions, risk controls, kill switches, model promotion and live trading remain outside Presence authority.
- Owner self-approval is limited to the owner role with fresh 2FA and does not apply to financial/live-trading approvals; two-person controls remain for the specified security/production decisions.

No reference integration can widen these boundaries. The first-pass §3 table is not an adoption authorization.

### 14.4 Reconciliation corrections to the first-pass report

1. R-45 and R-91 have partial native playback ownership; they are not simply absent.
2. R-46/R-47 have native Three.js/R3F usage; only runtime/device assurance remains open.
3. R-51 WebXR is currently not applicable to the trading workflow, not an automatic implementation backlog.
4. R-54/R-55/R-56 adapter source exists, but product decisions say upstream frameworks are not adopted and no production caller exists.
5. R-57/OpenHands and R-60/SWE-agent must not be framed as missing features to build; autonomous code execution is outside the approved product scope.
6. R-58 Browser Use remains blocked; do not implement browser automation without a new explicit owner decision and bounded security contract.
7. R-61 is a partial native read-only MCP surface; it is not an upstream SDK integration.
8. R-64 must remain reference-only under the current product decision even though a local semantic-convention mapper exists.
9. R-68's Python package declaration does not establish Plotly.js frontend integration.
10. R-81–R-87 are conformance/device/runtime gates, not instructions to add dependencies.
11. R-72–R-80 and R-89–R-90 are mostly deliberate non-adoption decisions, not missing runtime features.
12. R-05/R-18 terminal reference cannot be used to justify an AI-operated terminal; owner directive 14 explicitly prohibits Presence/agents from driving it.

### 14.5 Work priority adjustment

The next implementation work must follow approved product scope, not reference popularity:

- **P0 evidence:** verify AI Core read-only chat AgentSpec, ToolBus denial/approval behavior, and the registered chat path from API request to tool result.
- **P1 operational integration:** connect DurableTaskRunner to an approved worker only after the task execution contract, durable idempotency, leases, crash recovery, cancellation and human escalation are reviewed and tested.
- **P1 voice:** browser E2E for the existing playback lease, including interruption, route changes, hidden tab, permission revocation and provider failure.
- **P1 knowledge/context:** production callers for SQL knowledge registry and context assembler with workspace isolation, retention/deletion and source provenance.
- **P1 evaluation/observability:** real-model trajectories, CI-executed evaluation suite, agent/tool spans, durable audit and content privacy tests.
- **P2 UI/device:** accessibility and performance canaries; no adoption of extra chart, graph, animation or 3D libraries without a measured requirement.
- **Defer/blocked:** WebGPU/WebXR, Browser Use, terminal host, third-party avatar/video/image tools, training clusters and framework adoption remain gated by product need, owner approval, licence or infrastructure.

The detailed source decisions remain in the cited decision and utilisation documents. This correction does not change generated reference status counts, domain/crosswalk statuses or release gates.


## 14. Complete 91-row evidence inventory snapshot

Created `audit/REFERENCE_CAPABILITY_MATRIX_2026-11-17.md` with all **91 unique reference IDs**, joining the current 91-register status, the historical 43-substantive/48-static-only audit population, the earlier parser status, R-44–R-91 product decisions, provisional 60-domain family mappings, and runtime-proof state. The matrix deliberately leaves exact 233 capability IDs and 320 crosswalk IDs unmapped until the per-reference intent and capability contracts are checked. Its domain IDs are provisional family mappings, not owner-approved traceability. The file is a static snapshot; no tests or runtime canaries were run to generate it.


## 15. Agent → ToolBus production-path source verification (2026-11-17)

A focused source trace was completed after the reference decisions were reconciled:

```text
POST /api/chat (authenticated + per-user quota)
  -> ai.assistant.agentic.converse_with_tools
  -> ensure_chat_agent()
  -> ai.agent.loop.run_loop(agent_id="hopefx.assistant.chat")
  -> AgentRegistry.resolve_for_execution (must be APPROVED before planner)
  -> department allowlist
  -> AgentRegistry.authorize_tool (per-tool AgentSpec scope)
  -> ToolBus.invoke
  -> ToolPermissionRegistry.review
  -> invariants.enforcement.enforce_agent_action
  -> atomic approval consumption when the action requires approval
  -> registered handler
  -> ToolResult / audit
```

Source locators and tests inspected:

- `api/chat.py`: authenticated chat endpoint; per-user quota is part of the route dependency.
- `ai/assistant/agentic.py`: both live loop paths pass `agent_id=_chat_agent_id()`; the helper calls `ensure_chat_agent()`.
- `ai/agent/specs/chat.py`: registers `hopefx.assistant.chat`, owner `platform:assistant`, approver `platform:agent-governance`, READ_ONLY tier and exact chat-tool allowlist.
- `app.py`: application startup calls `ensure_chat_agent()`.
- `ai/agent/loop.py`: resolves approval before asking the planner; caps timeout and tool-call budget to the stricter of caller and AgentSpec; checks the selected tool against the agent spec before bus dispatch.
- `ai/tools/bus.py`: applies the permission registry, invariant enforcement and required atomic approval consumption before dispatch; handler failures are recorded.
- Tests present: `tests/unit/test_chat_agent_is_governed.py`, `tests/unit/test_agent_loop_consults_registry.py`, `tests/unit/test_agent_registry.py`, plus ToolBus and invariant tests.

This is stronger than a static-import-only reference: the source establishes a connected production chat call path and targeted tests encode important positive and negative cases. However, this review fetched source and test definitions only. It did not execute them or drive an authenticated browser/API request. Therefore the flow is **source-wired; runtime-unverified in this review**.

### Remaining governance limitation

`AgentRegistry` is process-local and the chat AgentSpec is deterministically registered/approved at startup. This is a bounded READ_ONLY assistant agent, not evidence of a durable enterprise agent control plane. Specialist-agent registrations, approval history persistence, credential presentation, cross-worker revocation consistency and durable task-worker execution remain open. Do not generalise this one read-only chat path to all 233 capabilities or all departments.

### Documentation corrections made

The source trace found two stale module docstrings that still claimed the governance controls had no production caller / no seeded agent. They were corrected in this branch:

- `ai/agent/registry.py`: documents the startup-registered and approved READ_ONLY chat AgentSpec, while preserving the process-local/specialist-agent limitations.
- `ai/tools/bus.py`: documents the actual assistant chat production caller and the ordered permission/invariant/approval/handler boundary without claiming every department is wired.

These are documentation-only changes. No runtime code, permissions, dependencies, financial routes, trading settings or deployment controls were changed. Tests were not run in this GitHub-only review environment.


## 16. AI Core UI → registry/readiness integration check (2026-11-17)

A targeted frontend source trace checked `frontend/src/pages/AICore.tsx`, `frontend/src/hooks/useApi.ts`, the `api/ai_core.py` endpoints and the registry tests.

### What is wired

- The AI Core page is the actual Presence host: it imports and renders `PresencePanel` from `frontend/src/components/ai/PresencePanel.tsx`.
- The AI Core page fetches and refreshes summary, Presence snapshot, model chain, budget, call history, cache, evaluation report, caller-specific permissions and defensive-intelligence evidence.
- The API client defines `aiCoreApi.capabilityRegistry()` and `aiCoreApi.capabilityReadiness()`.
- The backend implements `GET /api/ai-core/capabilities/registry` and `GET /api/ai-core/capabilities/readiness`.
- `tests/unit/test_hub_capability_registry.py` tests the registry endpoint, 233 rows, readiness vectors, the static reachability distinction and the no-unknown/invalid-vector conditions recorded in that test baseline.
- `tests/unit/test_ai_core_surface.py` tests the caller permission surface and the superadmin-only app-surface route.

### What is not wired in the inspected UI

The inspected `AICore.tsx` imports `aiCoreApi` and defines queries for `summary`, `presence`, `chain`, `budget`, `calls`, `cache`, `evals`, `capabilities` and `defensiveIntelligence`. Its Governance tab renders cache, evaluation and **"What your role may do"** (the caller-specific permission list). It does not call `capabilityRegistry()` or `capabilityReadiness()`.

A directory listing of `frontend/src/components/ai` showed `AgentThreadView.tsx`, `BoundedAgentTrace.tsx`, and `PresencePanel.tsx`, but no dedicated capability-registry/readiness panel. The `frontend/src/hub` directory contains Presence and page-capability files, but no reference-catalogue browser.

Therefore the current architecture is:

- 233 capability registry: **backend registry + API + tests exist**.
- 233 readiness vectors: **backend API + tests exist; the inspected AI Core page does not fetch/display them**.
- 91 reference catalogue: **generated documentation inventory and promotion-decision documents exist; no in-hub reference browser was found in the inspected frontend surface**.
- Per-user role/action permissions: **shown in AI Core Governance**, but this is not the 233-row product capability registry.

The 233 readiness test's 229 static reachability passes plus 4 roll-up not-applicable results must not be confused with the 60-domain/320-capability register's zero runtime-verified rows. Nor do they prove that the AI Core frontend displays the complete registry.

### Required next UI flow — approval gate

A coherent AI Core Governance capability view would need to show, from server responses:

1. Capability ID/title/spec section and domain mapping.
2. Declared state separately from evidence resolution and production-consumer reachability.
3. Runtime-served status as a distinct dimension; never infer it from a static import.
4. Owner, permission tier, dependencies, feature flags and known blockers where the API contract supplies them.
5. Reference IDs and their disposition (native equivalent / adopted upstream / deliberate non-adoption / blocked / device-gated).
6. Evidence source, timestamp, test commit and explicit `unverified` states.
7. Filters by domain, state, reference ID and gap; drill-down to evidence without exposing secrets or untrusted content as instructions.

This is a material Governance UI change. Per `flow-by-flow` v2.0.1 and owner directive 5, do not change production UI until a read-only flow prototype is reviewed and explicitly approved by the owner. No prototype or production UI was created in this source review. Backend registry routes and existing permission boundaries remain unchanged.

**Result:** the hub is connected to the capability backend at the API layer, but the complete registry/readiness/reference catalogue is not yet proven as a navigable frontend capability inside AI Core.


## 15. Candidate mappings to the 233-row and 320-row capability inventories

Created two additional additive matrices:

- `audit/REFERENCE_233_CAPABILITY_CANDIDATES_2026-11-17.md`: all 91 references have candidate IDs validated against the 233-row `ai/hub/capabilities.py` registry; 83 unique candidate capability IDs. It includes source-level consumer paths where the static consumer map has an entry. These are related/native capability candidates, not proof of equivalence or runtime serving.
- `audit/REFERENCE_320_CAPABILITY_CANDIDATES_2026-11-17.md`: all 91 references have candidate IDs validated against the 320-row original 16-domain crosswalk; 78 unique candidate 320 IDs. Each candidate's `maps_to` 60-domain IDs are derived from the crosswalk. R-19 is intentionally outside the AI crosswalk; R-44 and R-50 are not required; R-51 WebXR is not applicable to the current trading workflow.

**Important:** 91/91 candidate-mapped does not mean 91/91 owner-approved or implemented. Exact owner-approved mapping remains 0/91, and runtime proof remains 0/91. Original intended-use notes are still absent from the inspected checkout, so candidates require human/research validation. The next phase is to inspect each candidate capability's declared implementation locator and production consumer, then verify API/department/ToolBus/frontend wiring and runtime behavior.


## 16. Supervisor, multi-agent, human-review and evaluation wiring corrections (2026-11-17)

Source inspection found that the 60-domain register understated existing UI/API work while overstating the completeness of agent governance. Domains 31, 32, 40 and 58 were corrected in `docs/ai/specs/AI_60_DOMAINS.toml`; all remain PARTIALLY_IMPLEMENTED and the overall 57/3/0 status totals are unchanged.

### 16.1 What is genuinely wired

- `frontend/src/pages/AIOperations.tsx` is a real operator UI for the supervisor and change-control workflows. It loads tasks/proposals, plans, approves, delegates, executes, cancels, reviews, and runs evaluation. It separates approved from executed state and requires the exact confirmation phrase for execution.
- `api/safe_agent_platform.py` provides the task lifecycle. Plan requires human approval; execution requires a current approved plan, superadmin 2FA and `EXECUTE APPROVED PLAN`; task ownership is enforced. `tests/unit/test_ai_operations_surface_api.py` exercises create → plan → approve → execute, refusal without approval, confirmation phrase, privilege separation, ownership and cancellation. `frontend/src/test/ai_operations_separates_approval_from_execution.test.tsx` covers the UI distinction.
- The delegated supervisor path uses `CentralNucleus`, builds a `TaskGraph`, resolves division actions through `DivisionActionResolver`, invokes the real ToolBus and collects structured outcomes. ToolBus applies `ToolPermissionRegistry`, invariant enforcement, approval binding/consumption for consequential tools, refusal audit and fail-closed missing-handler behavior.
- The regular chat path is separately governed: `hopefx.assistant.chat` is an approved READ_ONLY `AgentSpec`, and `ai/agent/loop.py::run_loop(agent_id=...)` resolves approval, authorizes each tool against the spec, and caps budget/time.
- The bounded department loop and scheduled health sweep are read-only. This is real agent-loop execution, but it is not a complete specialist-agent workforce.
- Evaluation has a real operator-triggered path: `POST /api/safe-platform/evals/run` calls `ai/evals/runner.py::run_and_publish` through the model gateway, binds the report to the serving candidate/artifact digest, rate-limits paid calls, files failing reports, and returns the canary-gate result. `AIOperations.tsx` calls it. ASGI tests cover refusal when the suite cannot run and filing a failing report; provider calls are mocked in those tests.

### 16.2 Material governance/wiring gap — supervisor AgentSpec identity is not unified

The supervisor route uses a static `_AGENTS` roster, not `AgentRegistry`. It constructs `CentralNucleus(workspace=ws)` without a registry. `select_agents()` therefore creates synthetic `agent-{division}` IDs when no registry is supplied and selects divisions by keyword scoring of the prompt. The selected static specialist ID/mission is embedded in a prompt, but is not resolved to an approved AgentSpec or guaranteed to match the division actually selected. `CentralNucleus._run_agent_task()` calls `ToolBus.invoke(action, operator=...)` without an agent ID; `ToolBus.invoke` has no `agent_id` parameter. Therefore generic ToolPermissionRegistry and invariant gates still apply, but the per-AgentSpec allowlist, per-agent budget/timeout and AgentRegistry audit are not applied to this delegated path.

This is not evidence of a bypass of the ToolBus risk gate; it is a governance inconsistency between two execution paths. The correct fix is to unify the supervisor's static roster with approved AgentSpecs, bind each selected specialist to an exact division and tool allowlist, pass a trusted server-side agent context through the loop, and test that an unregistered, suspended, revoked or mismatched agent cannot execute. Do not weaken ToolBus or the human approval/2FA gates.

`TaskGraph` currently creates tasks with empty dependencies and executes the assignments in a sequential loop. It should not be described as parallel multi-agent execution. The durable job runner/checkpoint store remains disconnected from the supervisor workflow.

### 16.3 Domain 40 correction — review queue exists

The earlier domain-40 statement that no review queue UI/API existed is stale. AIOperations and safe-platform APIs provide supervisor task review and proposal approval, including ownership, two-person approval for change proposals, checkpoint/validation and superadmin execution controls. Remaining gaps are the absence of a unified AgentRegistry approval UI/state workflow and the fact that skills-learning candidates and durable-task budget escalations are not routed through this same review queue.

### 16.4 Domain 58 correction — evaluation route exists, real provider evidence does not

The earlier domain-58 statement omitted the manual real-model evaluation route. The route and UI are wired, and the runner is designed to call paid models through the gateway. However, the test suite mocks the provider, and no actual successful provider-backed report/trajectory was found in the inspected evidence. Real-model trajectory capture, generation-quality/faithfulness scoring, CI execution and fresh promotion evidence remain open. Domain 58 stays PARTIALLY_IMPLEMENTED.

### 16.5 Wiring evidence update

`audit/REFERENCE_WIRING_EVIDENCE_2026-11-17.md` shows 83/83 candidate capability IDs have registered static consumer locators. This must not be interpreted as 83 real agent/workflow implementations. For example, `agents.development` is statically associated with `ai/awareness/watchers.py`, whose use is a module-health/broken-import watcher; that does not prove a production autonomous development agent. `agents.orchestrator` is associated with the scheduled health sweep; the supervisor workflow is a separate path. `voice.tts` has a concrete `Toast.tsx` → `useVoice` consumer, but actual provider/device/browser behavior remains unverified. Static consumer correctness and semantic adequacy are separate gates.

### New critical work item REF-16

Unify supervisor specialist identity with AgentRegistry: replace or derive the static `_AGENTS` roster from approved AgentSpecs; bind selected ID to one exact division and allowlisted ToolBus actions; pass trusted agent identity to authorization; enforce per-agent budget/timeout; persist registry approval/revocation/audit; reject synthetic/unregistered IDs; test mismatched division, revoked agent, unapproved tool and prompt-injected agent selection. Preserve superadmin 2FA, explicit confirmation, task ownership and ToolBus permission/invariant checks.
