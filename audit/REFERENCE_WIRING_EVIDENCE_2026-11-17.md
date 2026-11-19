# HOPEFX — candidate capability wiring evidence

**Date:** 2026-11-17 | **Branch:** `integration/controlled-full-consolidation-2026-11-15`
**Status:** STATIC SOURCE CROSS-REFERENCE — NOT RUNTIME VERIFICATION.

> This report traces the 83 distinct candidate 233-registry capabilities selected by the 91-reference crosswalk. It records each capability's declared implementation locator and registered production-consumer path from `ai/hub/capabilities.py`. It does not execute `verify()`, `consumer_holds()`, `readiness_report()`, any API route, browser, worker, provider or runtime canary.

| Measure | Value |
|---|---:|
| Candidate capabilities | 83 |
| Candidate IDs found in `_DECLARED` | 83 |
| Candidate IDs with a registered consumer path | 83 |
| Candidate IDs missing implementation locator | 0 |
| Candidate IDs runtime-verified here | 0 |

| Capability ID | Declared title | Layer / section | Declared state | Implementation locator | Registered consumer | Reference IDs |
|---|---|---|---|---|---|---|
| a11y.captions | Captions and transcripts for voice | A / §27 | live | frontend/src/hub/PresenceCore.tsx | frontend/src/hub/PresenceAnywhere.tsx | R-13, R-39, R-82, R-87 |
| a11y.contract_enforced | The accessibility contract is enforced across the directory | D / §27 | live | frontend/src/hub/a11yRuntime.ts:installA11yContract | frontend/src/hub/PresenceCore.tsx | R-12, R-13, R-81, R-82 |
| a11y.contrast_measured | Text contrast computed, never asserted | D / §27 | live | frontend/src/hub/a11yContrast.ts:surfacePalette | frontend/src/hub/SurfaceView.tsx | R-12, R-81 |
| a11y.focus_states | Clear focus states | D / §27 | live | frontend/src/hub/a11yFocus.ts:FOCUS_RING | frontend/src/hub/PresenceAnywhere.tsx | R-12, R-13, R-81, R-82, R-88 |
| a11y.high_contrast | High contrast option | D / §27 | live | frontend/src/hub/useContrastMode.ts:useContrastMode | frontend/src/hub/SurfaceView.tsx | R-12, R-81 |
| a11y.keyboard | Keyboard navigation | D / §27 | live | frontend/src/hub/useRovingFocus.ts:useRovingFocus | frontend/src/hub/PresenceStage.tsx | R-12, R-13, R-81, R-82, R-87, R-88 |
| a11y.not_colour_alone | Never rely on colour alone for critical meaning | D / §27 | live | frontend/src/components/ai/GenerationWorkbench.tsx | frontend/src/pages/AICore.tsx | R-12, R-81 |
| a11y.reduced_motion | Reduced motion mode | A / §27 | live | frontend/src/hub/a11yMotion.ts:motionFor | frontend/src/hub/PresenceStage.tsx | R-14, R-83 |
| a11y.responsive | Responsive layouts | D / §27 | live | frontend/src/hub/a11yBreakpoints.ts:breakpointFor | frontend/src/hub/history.ts | R-86, R-88 |
| a11y.screen_reader | Screen-reader semantics | D / §27 | live | frontend/src/hub/a11yLiveRegion.ts:liveRegions | frontend/src/hub/PresenceCore.tsx | R-12, R-13, R-81, R-82, R-87 |
| agents.development | Development agent — code, debugging, architecture | C / §11 | live | ai.departments.platform_engineering | ai/awareness/watchers.py | R-01, R-57, R-60 |
| agents.orchestrator | Orchestrator — decompose, allocate, track, merge, resolve | C / §11 | live | ai.agent.orchestrator:decompose | ai/agent/sweep.py | R-01, R-02, R-54, R-55, R-56 |
| agents.vision | Vision agent | C / §11 | live | ai.departments.vision_ops | ai/awareness/watchers.py | R-77 |
| agents.voice | Voice agent — recognition, synthesis, turn management | C / §11 | live | ai.departments.voice_interface | ai/awareness/watchers.py | R-07, R-09, R-22, R-24, R-25, R-28, R-29, R-30, R-31, R-36, R-38, R-39, R-40, R-41, R-77, R-78, R-79, R-91 |
| arch.app_is_visible_to_the_ai | The application describes itself to the AI, derived from the live route table | B / §4 | live | ai.hub.app_surface:describe_app | api/ai_core.py:ai_core_app_surface | R-58 |
| arch.discovery_is_not_capability | Seeing an endpoint does not make it callable — visible and invokable are two numbers | B / §4 | live | ai.hub.app_surface:AppSurface | ai/hub/app_surface.py:describe_app | R-17, R-58, R-61 |
| arch.platform_context_reaches_the_planner | The catalogue reaches the place a decision is made, not only an endpoint | B / §4 | live | ai.agent.loop:_platform_context | ai.agent.loop:run_loop | R-17 |
| bus.lifecycle_events | Task lifecycle events | C / §12 | live | ai.bus.lifecycle:TaskLifecycle | ai/agent/orchestrator.py | R-02, R-54 |
| bus.message_envelope | Typed message — task id, correlation id, priority, status, confidence, evidence, expiry | C / §12 | live | ai.bus.agent_bus:AgentBus | ai/bus/health_failure.py | R-55, R-56, R-61 |
| bus.task_graph | Task graph rather than a sequential queue | C / §12 | live | ai.bus.graph:TaskGraph | ai/agent/orchestrator.py | R-01, R-02, R-03, R-53, R-54, R-55, R-56, R-71 |
| core.context_across_tasks | Maintain conversation context across active tasks | B / §5 | live | ai.core.context:describe | api/ai_core.py | R-02, R-54 |
| core.interruptible_speech | Permit interruption while speaking | A / §5 | live | frontend/src/hub/conversation.ts | frontend/src/components/ai/PresencePanel.tsx | R-08, R-37, R-38, R-43, R-44, R-45, R-91 |
| debate.calibration | Track agent calibration and historical reliability | C / §13 | live | ai.core.calibration:summary | api/ai_core.py | R-04, R-59, R-63 |
| improve.code_walker | An agent that walks all the code, including the AI's own | C / §S | live | ai.improve.walker:walk | ai/departments/platform_engineering.py | R-57, R-60 |
| improve.path_before_content | A protected path is refused before its content is read | C / §S | live | ai.vault.protected:review | security/ai_repair_sandbox.py | R-17, R-60 |
| improve.sandbox_target_check | The repair sandbox refuses a protected target without running anything | C / §S | live | security.ai_repair_sandbox:validate_repair_for_target | ai/improve/proposal.py | R-17, R-57, R-60 |
| legacy.price_action_visualization | Price action visualisation | D / §21 | live | frontend/src/features/chart-bot | frontend/src/pages/GeopoliticalRiskPage.tsx | R-20 |
| load.user_override | User can override AI layout decisions | D / §10 | live | frontend/src/hub/SurfaceView.tsx | frontend/src/hub/PresenceStage.tsx | R-18 |
| memory.knowledge_graph | Knowledge graph across entities, projects, tasks | B / §16 | live | ai.memory.graph:edge_count | ai/memory/governance.py | R-70 |
| parallel.streaming_progress | Streaming task progress | C / §14 | live | ai.jobs.progress:publish | api/safe_agent_platform.py | R-09, R-30, R-55, R-56 |
| perf.non_blocking | Conversation never blocks on long-running tasks | B / §26 | live | ai.jobs.runner | ai/assistant/workbench.py | R-15, R-85 |
| perf.reduce_animation_under_load | Pause or reduce animation under load | A / §26 | live | frontend/src/hub/useFrameBudget.ts:useFrameBudget | frontend/src/hub/PresenceStage.tsx | R-14, R-49, R-83, R-84 |
| presence.animation_states | Listening, thinking, working, speaking, explaining, alerting | A / §7 | live | frontend/src/hub/presence.ts | frontend/src/components/ai/PresencePanel.tsx | R-07, R-11, R-22, R-24, R-25, R-26, R-27, R-28, R-29, R-33, R-34, R-46, R-47, R-50, R-89, R-90 |
| presence.dock | The presence sits where it helps and never blocks | A / §P | live | frontend/src/hub/presenceDock.ts:dockFor | frontend/src/hub/PresenceAnywhere.tsx | R-21 |
| presence.head | Professional holographic head as the default presence | A / §7 | live | frontend/src/hub/PresenceCore.tsx | frontend/src/hub/PresenceAnywhere.tsx | R-06, R-07, R-16, R-21, R-22, R-24, R-25, R-27 |
| presence.lip_sync | Lip synchronisation where the voice pipeline supports it | A / §7 | live | frontend/src/hub/head.ts:mouthFor | frontend/src/hub/PresenceCore.tsx | R-07, R-22, R-24, R-25, R-26, R-32, R-33, R-34, R-35, R-43, R-45, R-91 |
| presence.multi_projection | Minimise, reposition, or split into multiple projections | A / §7 | live | frontend/src/hub/projection.ts:splitProjection | frontend/src/components/ai/PresencePanel.tsx | R-52 |
| presence.overlay | The presence rendered on every screen in the app | A / §P | live | frontend/src/hub/PresenceAnywhere.tsx:PresenceAnywhere | frontend/src/hub/PresenceAnywhereMount.tsx | R-21 |
| presence.page_context | The presence knows what page it is on and what is wrong with it | A / §P | live | frontend/src/hub/pageContext.ts:describePage | frontend/src/hub/PresenceAnywhere.tsx | R-06, R-16, R-21 |
| presence.reduced_motion | Reduced-motion alternative for the stage | A / §7 | live | frontend/src/hub/PresenceStage.tsx | frontend/src/components/ai/PresencePanel.tsx | R-14, R-83 |
| presence.stage | Holographic stage — orbital rings, scan-line, projection glow | A / §7 | live | frontend/src/hub/PresenceStage.tsx | frontend/src/components/ai/PresencePanel.tsx | R-06, R-11, R-16, R-21, R-46, R-47, R-48, R-50, R-89, R-90 |
| presence.transformations | Contextual transformation into scientific representations | A / §7 | live | frontend/src/hub/projection.ts:representationFor | frontend/src/components/ai/PresencePanel.tsx | R-20, R-72, R-73, R-75 |
| presence.xr_abstraction | Renderer abstraction for 3D, AR, VR and holographic output | A / §7 | live | frontend/src/hub/projection.ts:selectRenderer | frontend/src/hub/PresenceStage.tsx | R-11, R-46, R-49, R-51, R-84, R-86 |
| reason.evidence | Show key evidence | B / §15 | live | ai.debate.evidence:Evidence | ai/debate/correlation.py | R-59 |
| sec.audit_log | Audit logging | C / §25 | live | ai.gateway.audit | ai/gateway/client.py | R-17, R-61, R-62 |
| sec.execution_controls | Financial execution controls | C / §25 | live | ai.execution_shadow:shadow_place_order | ai/departments/markets_execution.py | R-19 |
| sec.least_privilege_agents | Least-privilege agent credentials | C / §25 | live | ai.sandbox.runner | brain/llm_agent.py | R-01, R-57 |
| sec.privacy_controls | Privacy controls for memory, microphone and camera | A / §25 | live | ai.privacy.consent:check | api/safe_agent_platform.py | R-42, R-58 |
| sec.rbac | Role and capability-based permissions | B / §25 | live | api.auth:require_role | api/admin.py | R-05, R-61, R-62 |
| sec.secrets | Secrets management | B / §25 | live | ai.guardrails.output:scan_output | ai/gateway/client.py | R-62 |
| sec.tool_authorization | Tool-level authorization | C / §25 | live | ai.tools.bus | ai/assistant/agentic.py | R-05, R-58, R-61, R-62 |
| spatial.panel_registry | Semantic panel registry | D / §9 | live | frontend/src/hub/resolveReference.ts:resolveReference | frontend/src/components/ai/PresencePanel.tsx | R-52 |
| spatial.scene_model | Scene model — identity, position, size, z-order, content, meaning | D / §9 | live | frontend/src/hub/sceneFrom.ts:sceneFrom | frontend/src/hub/PresenceStage.tsx | R-06, R-11, R-16, R-27, R-46, R-47, R-48, R-51, R-52, R-74 |
| spatial.speech_sync | Speech references synchronised with visual focus | A / §9 | live | frontend/src/hub/reference.ts:spokenFocus | frontend/src/components/ai/PresencePanel.tsx | R-26, R-32, R-33, R-35, R-45, R-91 |
| spatial.viewport_awareness | Coordinate and viewport awareness | D / §9 | live | frontend/src/hub/spatial.ts:positionOf | frontend/src/hub/PresenceStage.tsx | R-51 |
| stack.observability | Metrics, logs, traces and audit events | C / §24 | live | ai.gateway.audit | ai/gateway/client.py | R-04, R-15, R-59, R-63, R-64, R-85 |
| telemetry.agent_health | Agent health | C / §22 | live | ai.telemetry.agents:agent_health | ai/departments/system_ops.py | R-04, R-63 |
| telemetry.api_health | API health | C / §22 | live | ai.gateway.providers | ai/gateway/adapters.py | R-15, R-64, R-85 |
| telemetry.latency | End-to-end latency | C / §22 | live | ai.gateway.client:GatewayClient | ai/evals/runner.py | R-04, R-15, R-63, R-64, R-85 |
| telemetry.spend | Cost and spend ceilings | C / §22 | live | ai.gateway.budget | ai/evals/schedule.py | R-04, R-63, R-64 |
| trading.broker_status | Broker and execution status monitoring | C / §20 | live | execution.oms:OrderLifecycleManager | hopefx_engine.py | R-19 |
| trading.execution_permission | Permission boundaries for live execution | C / §20 | live | ai.tools.bus | ai/assistant/agentic.py | R-19 |
| trading.independent_risk | Independent risk agent | C / §20 | live | ai.departments.risk_compliance | ai/awareness/watchers.py | R-19 |
| trading.mode_awareness | Live and paper trading awareness | C / §20 | live | api.safe_agent_platform | ai/evals/runner.py | R-19 |
| ui.accessibility | Accessibility and reduced-motion support | D / §23 | live | frontend/src/hub/panelSchema.ts:PanelDescriptor | frontend/src/hub/SurfaceView.tsx:PanelDescriptor | R-12, R-81, R-88 |
| ui.animation_engine | Animation engine independent of business logic | A / §23 | live | frontend/src/hub/PresenceCore.tsx | frontend/src/hub/PresenceAnywhere.tsx | R-23, R-26, R-50, R-76, R-89, R-90 |
| ui.frame_protection | Resource-aware rendering and frame-rate protection | A / §23 | live | frontend/src/hub/frameBudget.ts | frontend/src/hub/a11yMotion.ts | R-49, R-84 |
| ui.scene_graph | Scene graph for spatial awareness | D / §23 | live | frontend/src/hub/sceneGraph.ts | frontend/src/components/ai/PresencePanel.tsx | R-03, R-06, R-11, R-16, R-46, R-47, R-53, R-71, R-74, R-80 |
| ui.schema_driven_panels | Schema-driven panel generation | D / §23 | live | frontend/src/hub/panelSchema.ts:describePanel | frontend/src/hub/PresenceStage.tsx | R-05, R-18 |
| vision.hard_disable | Hard disable and permission controls | A / §18 | live | frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx | frontend/src/pages/AIIntelligence.tsx | R-42 |
| vision.permission_gated | Permission-gated with visible capture indication | A / §18 | live | frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx | frontend/src/pages/AIIntelligence.tsx | R-42 |
| vision.source_selection | Screen and camera source selection | A / §18 | live | frontend/src/hub/visionSource.ts:selectSource | frontend/src/hub/PresenceStage.tsx | R-42 |
| viz.financial_charts | Financial charts for price/time data | D / §21 | live | frontend/src/features/chart-bot | frontend/src/pages/GeopoliticalRiskPage.tsx | R-10, R-20, R-65, R-66, R-67, R-68, R-69, R-75 |
| viz.media_panels | Video and image panels | D / §21 | live | frontend/src/hub/VizMarks.tsx:Media | frontend/src/hub/SurfaceView.tsx | R-10, R-23, R-72, R-73, R-76, R-77 |
| viz.network_graph | Network graphs for relationships | D / §21 | live | frontend/src/hub/VizMarks.tsx:NetworkGraph | frontend/src/hub/SurfaceView.tsx | R-03, R-10, R-53, R-65, R-70, R-71, R-80 |
| viz.scientific_3d | 3D and scientific models where they aid understanding | D / §21 | live | frontend/src/hub/surface3d.ts:meshFaces | frontend/src/hub/VizMarks.tsx | R-11, R-20, R-27, R-46, R-47, R-48, R-49, R-65, R-74, R-75, R-84 |
| voice.interruptible | Interruptible responses and barge-in | A / §17 | live | frontend/src/hub/conversation.ts | frontend/src/components/ai/PresencePanel.tsx | R-08, R-37, R-43, R-44, R-45, R-91 |
| voice.preferences | Adjustable speech speed and voice preference | A / §17 | live | frontend/src/hub/voicePrefs.ts:readVoicePreferences | frontend/src/hooks/useVoice.ts | R-31, R-36, R-38, R-91 |
| voice.push_to_talk | Push-to-talk and optional continuous conversation | A / §17 | live | frontend/src/hub/listening.ts:Listening | frontend/src/hub/useListeningGate.ts | R-36, R-42 |
| voice.streaming_stt | Low-latency streaming speech recognition | A / §17 | live | frontend/src/hub/listening.ts:Listening | frontend/src/hub/useListeningGate.ts | R-08, R-09, R-30, R-36, R-37, R-39, R-78, R-79, R-86 |
| voice.tts | Speech synthesis | A / §17 | live | frontend/src/hooks/useVoice.ts | frontend/src/components/Toast.tsx | R-07, R-08, R-09, R-22, R-24, R-25, R-28, R-29, R-30, R-31, R-36, R-37, R-38, R-40, R-41, R-43, R-45, R-78, R-79, R-91 |
| voice.turn_detection | Turn detection | A / §17 | live | frontend/src/hub/listening.ts:Listening | frontend/src/hub/useListeningGate.ts | R-08, R-09, R-28, R-29, R-36, R-37, R-39, R-91 |
| workspace.surface_types | Charts, images, video, documents, tables, maps, terminals, code, camera, news, research, simulations | D / §8 | live | frontend/src/hub/SurfaceView.tsx:SurfaceView | frontend/src/hub/PresenceStage.tsx | R-05, R-18, R-23, R-72, R-73, R-76, R-77, R-80 |

## Findings

- All 83 candidate IDs exist in the 233-row `_DECLARED` registry and have a registered consumer path in the source map or explicit `consumer_evidence` argument.
- All 83 are declared `live` in the registry. This is a declaration, not a runtime status.
- The 2026-11-03 historical record reports 229 static reachability passes, 4 derived roll-ups not applicable, and 0 unknown/fail across the full 233 registry. This current extraction does not rerun that AST readiness check.
- A registered consumer path is not equivalent to an active production workflow. Example: `voice.tts` points to `frontend/src/components/Toast.tsx`, while the `useVoice` implementation itself is a separate locator. Each capability needs a semantic review of whether its consumer actually exercises the intended behavior.
- Candidate mappings include adjacent native capabilities for references that were explicitly not adopted. They must not be interpreted as upstream integration.
- The next gate is to run the repository's actual `readiness_report()` and `tests/unit/test_capability_consumers.py`, then add API/department/ToolBus/frontend runtime evidence for each required workflow.

## Source

- `ai/hub/capabilities.py` — `_DECLARED`, `_DISCOVERED_CONSUMERS`, `verify_one`, `consumer_holds`, `readiness` and `readiness_report`.
- `audit/REFERENCE_233_CAPABILITY_CANDIDATES_2026-11-17.md` — candidate mapping from all 91 references.
- `docs/ai/MASTER_OUTSTANDING.md` — historical 229/233 static reachability report.

**No test suite or runtime path was executed to generate this report.**


## Semantic caller review — registered path is not a specialist agent

The 83/83 registered-consumer result is only static locator evidence. A review of important consumers found these distinctions:

- `agents.development` is associated with `ai/awareness/watchers.py`; the inspected use is a platform-engineering/broken-import watcher, not proof of an autonomous development agent.
- `agents.orchestrator` is associated with `ai/agent/sweep.py`; this is a bounded scheduled health sweep, not proof that chat multi-step orchestration is active.
- The governed chat AgentSpec is real: `hopefx.assistant.chat` is approved READ_ONLY and the chat loop passes its ID into `run_loop`, which enforces the per-agent allowlist/budget.
- The supervisor workflow is separately real: AIOperations → safe-platform task API → human plan approval → superadmin 2FA + typed execution confirmation → CentralNucleus → DivisionActionResolver → ToolBus. ASGI/UI tests are recorded.
- The supervisor path does **not** pass through AgentRegistry. It uses static `_AGENTS`, constructs CentralNucleus without a registry, generates synthetic division IDs, chooses divisions by keyword scoring, and invokes ToolBus without agent identity. ToolBus still applies general tool permissions and invariant gates, but per-AgentSpec tool allowlists/budgets/approval are absent from this path. Treat this as REF-16, a critical governance-integration gap.
- `TaskGraph` in the delegated path currently has no dependencies and assignments execute sequentially; do not call this parallel agent execution.
- `voice.tts` has a concrete frontend consumer through `Toast.tsx`/`useVoice`; actual provider/device/browser canary remains unverified.
- Evaluation is operator-triggered via `POST /api/safe-platform/evals/run` and AIOperations. Tests mock providers; no successful real provider-backed evaluation report was found.

Static import reachability, semantic adequacy, actual execution and operational proof remain separate statuses.
