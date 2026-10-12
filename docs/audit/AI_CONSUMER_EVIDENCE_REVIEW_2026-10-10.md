# AI Hub consumer evidence review — 2026-10-10

Source: `ai/hub/capabilities.py` at feature branch base `e04b3102`, with the verified `workspace.nl_commands` consumer added in this change.

## Measured source facts

- 233 declared rows, all currently labeled `live` in this branch.
- 7 rows now name a consumer locator; 226 have no consumer locator.
- A locator resolving checks a path or symbol. It does not prove that production invoked it.
- The earlier 225 live / 2 planned description came from another branch snapshot. It is not the state of this requested branch.
- The complete repository and runtime dependencies are unavailable in this workspace, so the caller sweep and a live provider call were not run. Every unlisted caller below remains **unknown**, not failed or certified.

## Model access paths inspected

| Surface | Call path | Existing permission boundary | Result of this change |
| --- | --- | --- | --- |
| AI Assistant and support widget | `AIChat` → `/api/chat` | Authenticated user, shared chat quota | Already wired; no role broadening |
| AI Core head | `PresencePanel` → `/api/chat` for unknown questions | Same authenticated chat quota; AI Core page remains admin scoped | Fixed local-only dead end, marks model/offline/denied |
| Command Center | New `Ask AI` workspace → `AIChat` → `/api/chat` | Same authenticated chat quota | Direct access and measured route badge |
| AI Strategy Generator | `/api/brain/generate-strategy` | Professional plan and shared chat quota; deployment separately needs admin | Existing generation path; no plan bypass |
| AI Chart Dashboard | Chart analysis → `/api/trading/ai-analysis` | Authenticated user and route rate limit | Existing path; no change |
| AI Core generation workbench | `/api/safe-platform/generate` | Admin scoped job route, gateway budget | Separate from conversational chat; capacity change retains guard |

These are source-to-route mappings, not proof that any deployment has credentials,
a reachable provider, or every page finishes its intended workflow. Denials from
a plan, quota, or role boundary should remain explicit; granting every route to
every account would weaken those controls. A full authenticated browser walk and
real provider/broker tests remain required before claiming whole-app readiness.

## Consumer locators currently named

| ID | Consumer locator |
| --- | --- |
| `workspace.nl_commands` | `frontend/src/components/ai/PresencePanel.tsx:readIntent` |
| `agents.orchestrator` | `ai.agent.sweep:run_orchestrated_health_sweep` |
| `vision.source_selection` | `frontend/src/hub/PresenceStage.tsx:selectSource` |
| `ui.schema_driven_panels` | `frontend/src/hub/PresenceStage.tsx:describePanel` |
| `ui.layout_engine` | `frontend/src/hub/PresenceStage.tsx:geometryFor` |
| `ui.accessibility` | `frontend/src/hub/SurfaceView.tsx:PanelDescriptor` |
| `legacy.cognitive_stream` | `frontend/src/hub/PresenceStage.tsx:CognitiveStream` |

The new `workspace.nl_commands` locator names the actual `readIntent(phrase)` call in `PresencePanel.tsx`. The local-command frontend test checks the route without a model call. Other six locators were already declared; their runtime reachability remains unproven here.

## Unknown consumer inventory

These 226 rows need a traced production call site and a failing test before any further `consumer_evidence` field is populated. Prioritize user-facing model and safety controls. Do not replace missing measurements with green status.

| Section | Unknown rows |
| --- | ---: |
| §4 | 7 |
| §5 | 6 |
| §6 | 11 |
| §7 | 12 |
| §8 | 9 |
| §9 | 8 |
| §10 | 6 |
| §11 | 11 |
| §12 | 6 |
| §13 | 6 |
| §14 | 9 |
| §15 | 8 |
| §16 | 8 |
| §17 | 8 |
| §18 | 11 |
| §19 | 10 |
| §20 | 9 |
| §21 | 11 |
| §22 | 12 |
| §23 | 7 |
| §24 | 8 |
| §25 | 11 |
| §26 | 9 |
| §27 | 11 |
| §P | 4 |
| §S | 8 |

| ID | State | Implementation locator |
| --- | --- | --- |
| `arch.layer_a.presence` | live | `ai.hub.capabilities:layer_state` |
| `arch.layer_b.intelligence` | live | `ai.hub.capabilities:layer_state` |
| `arch.layer_c.workforce` | live | `ai.hub.capabilities:layer_state` |
| `arch.layer_d.environment` | live | `ai.hub.capabilities:layer_state` |
| `arch.app_is_visible_to_the_ai` | live | `ai.hub.app_surface:describe_app` |
| `arch.discovery_is_not_capability` | live | `ai.hub.app_surface:AppSurface` |
| `arch.platform_context_reaches_the_planner` | live | `ai.agent.loop:_platform_context` |
| `core.context_across_tasks` | live | `ai.core.context:describe` |
| `core.interruptible_speech` | live | `frontend/src/hub/conversation.ts` |
| `core.adaptive_depth` | live | `ai.core.depth:explain` |
| `core.states_uncertainty` | live | `ai.core.calibration:assess` |
| `core.challenges_assumptions` | live | `ai.core.challenger:challenge` |
| `core.no_false_completion` | live | `ai.jobs.runner:TERMINAL_STATES` |
| `modes.registry` | live | `frontend/src/hub/modes.ts:MODES` |
| `modes.professional_core` | live | `frontend/src/hub/modes.ts:professional_core` |
| `modes.market_analyst` | live | `frontend/src/hub/modes.ts:market_analyst` |
| `modes.research_scientist` | live | `frontend/src/hub/modes.ts:research_scientist` |
| `modes.engineering` | live | `frontend/src/hub/modes.ts:engineering` |
| `modes.teaching` | live | `frontend/src/hub/modes.ts:teaching` |
| `modes.executive_briefing` | live | `frontend/src/hub/modes.ts:executive_briefing` |
| `modes.mission_control` | live | `frontend/src/hub/modes.ts:mission_control` |
| `modes.minimal_focus` | live | `frontend/src/hub/modes.ts:minimal_focus` |
| `modes.emergency` | live | `frontend/src/hub/modes.ts:emergency` |
| `modes.child_simple` | live | `frontend/src/hub/modes.ts:child_simple` |
| `presence.head` | live | `frontend/src/hub/PresenceCore.tsx` |
| `presence.stage` | live | `frontend/src/index.css` |
| `presence.reduced_motion` | live | `frontend/src/index.css` |
| `presence.idle_attention` | live | `frontend/src/hub/attention.ts:idleMotion` |
| `presence.animation_states` | live | `frontend/src/hub/presence.ts` |
| `presence.lip_sync` | live | `frontend/src/hub/head.ts:mouthFor` |
| `presence.particle_field` | live | `frontend/src/hub/head.ts:particleField` |
| `presence.spatial_movement` | live | `frontend/src/hub/head.ts:headOffset` |
| `presence.gestures` | live | `frontend/src/hub/head.ts:gazeToward` |
| `presence.multi_projection` | live | `frontend/src/hub/projection.ts:splitProjection` |
| `presence.transformations` | live | `frontend/src/hub/projection.ts:representationFor` |
| `presence.xr_abstraction` | live | `frontend/src/hub/projection.ts:selectRenderer` |
| `workspace.engine` | live | `frontend/src/hub/workspace.ts` |
| `workspace.surface_types` | live | `frontend/src/hub/SurfaceView.tsx:RENDERED_KINDS` |
| `workspace.concurrent_surfaces` | live | `frontend/src/hub/workspace.ts` |
| `workspace.priority_tiers` | live | `frontend/src/hub/layout.ts:SPAN_BY_PRIORITY` |
| `workspace.auto_layout` | live | `frontend/src/hub/layout.ts` |
| `workspace.pinning` | live | `frontend/src/hub/workspace.ts` |
| `workspace.layouts` | live | `frontend/src/hub/layout.ts:LAYOUTS` |
| `workspace.history_snapshots` | live | `frontend/src/hub/history.ts:SnapshotStore` |
| `workspace.graceful_degrade` | live | `frontend/src/hub/history.ts:capacityFor` |
| `spatial.scene_model` | live | `frontend/src/hub/sceneFrom.ts:sceneFrom` |
| `spatial.panel_registry` | live | `frontend/src/hub/resolveReference.ts:resolveReference` |
| `spatial.viewport_awareness` | live | `frontend/src/hub/spatial.ts:positionOf` |
| `spatial.target_highlight` | live | `frontend/src/hub/reference.ts:referencesIn` |
| `spatial.focus_transitions` | live | `frontend/src/hub/spatial.ts:focusTransition` |
| `spatial.zoom_regions` | live | `frontend/src/hub/spatial.ts:readZoom` |
| `spatial.layer_navigation` | live | `frontend/src/hub/spatial.ts:LayerStack` |
| `spatial.speech_sync` | live | `frontend/src/hub/reference.ts:spokenFocus` |
| `load.dominant_placement` | live | `frontend/src/hub/workspace.ts` |
| `load.explained_focus` | live | `frontend/src/hub/reference.ts:spokenFocus` |
| `load.background_collapse` | live | `frontend/src/hub/layout.ts:COLLAPSE_ABOVE` |
| `load.cross_surface_summary` | live | `frontend/src/hub/summary.ts:RELATIONS` |
| `load.user_override` | live | `frontend/src/hub/SurfaceView.tsx` |
| `agents.trading` | live | `ai.departments.markets_execution` |
| `agents.risk` | live | `ai.departments.risk_compliance` |
| `agents.research` | live | `ai.departments.research` |
| `agents.system` | live | `ai.departments.system_ops` |
| `agents.news` | live | `ai.departments.news_intelligence` |
| `agents.vision` | live | `ai.departments.vision_ops` |
| `agents.voice` | live | `ai.departments.voice_interface` |
| `agents.memory` | live | `ai.departments.memory_ops` |
| `agents.notification` | live | `ai.departments.notification_ops` |
| `agents.data` | live | `ai.departments.data_ops` |
| `agents.development` | live | `ai.departments.platform_engineering` |
| `bus.message_envelope` | live | `ai.bus.agent_bus:AgentBus` |
| `bus.pubsub` | live | `ai.bus.agent_bus:AgentBus` |
| `bus.lifecycle_events` | live | `ai.bus.lifecycle:TaskLifecycle` |
| `bus.streaming_partials` | live | `ai.bus.lifecycle:TaskLifecycle` |
| `bus.cancellation` | live | `ai.jobs.runner:JobRunner` |
| `bus.task_graph` | live | `ai.bus.graph:TaskGraph` |
| `debate.opposing_perspectives` | live | `ai.debate.session:debate` |
| `debate.no_forced_consensus` | live | `ai.debate.session:DECISIVE_RATIO` |
| `debate.record_claims` | live | `ai.debate.session:DebateResult` |
| `debate.evidence_weighting` | live | `ai.debate.evidence:weigh` |
| `debate.calibration` | live | `ai.core.calibration:summary` |
| `debate.neutral_synthesis` | live | `ai.agent.synthesis` |
| `parallel.foreground` | live | `ai.jobs.runner:JobRunner` |
| `parallel.background` | live | `ai.awareness.watchers` |
| `parallel.scheduled` | live | `ai.evals.schedule:run_forever` |
| `parallel.event_triggered` | live | `ai.jobs.triggered:TriggeredTaskDispatcher` |
| `parallel.long_running` | live | `ai.jobs.store:RedisJobStore` |
| `parallel.streaming_progress` | live | `ai.jobs.progress:publish` |
| `parallel.budgets` | live | `ai.gateway.budget:check` |
| `parallel.priority_queues` | live | `ai.jobs.priority:AgeingPriorityQueue` |
| `parallel.failure_isolation` | live | `ai.jobs.runner:JobRunner` |
| `reason.thesis` | live | `ai.debate.reasoning:Reasoning` |
| `reason.counter_thesis` | live | `ai.debate.reasoning:ReasoningIncomplete` |
| `reason.evidence` | live | `ai.debate.evidence:Evidence` |
| `reason.assumptions` | live | `ai.debate.reasoning:Reasoning` |
| `reason.missing_information` | live | `ai.agent.synthesis:Recommendation` |
| `reason.confidence` | live | `ai.debate.reasoning:Reasoning` |
| `reason.what_would_change_it` | live | `ai.debate.reasoning:ReasoningIncomplete` |
| `reason.risk_alternatives` | live | `ai.debate.reasoning:Reasoning` |
| `memory.working` | live | `ai.memory.conversation:try_remember_user_message` |
| `memory.session` | live | `ai.memory.conversation:try_remember_assistant_reply` |
| `memory.project` | live | `ai.memory.store` |
| `memory.long_term` | live | `ai.memory.governance:approve_long_term` |
| `memory.episodic` | live | `ai.notify.service:_remember_if_significant` |
| `memory.knowledge_graph` | live | `ai.memory.graph:RELATIONS` |
| `memory.provenance` | live | `ai.memory.tiers:remember` |
| `memory.user_controls` | live | `ai.memory.governance:ForgetResult` |
| `voice.streaming_stt` | live | `frontend/src/hub/listening.ts:Listening` |
| `voice.tts` | live | `frontend/src/hooks/useVoice.ts` |
| `voice.interruptible` | live | `frontend/src/hub/conversation.ts` |
| `voice.push_to_talk` | live | `frontend/src/hub/listening.ts:Listening` |
| `voice.wake_word` | live | `frontend/src/hub/listening.ts:Listening` |
| `voice.pronunciation` | live | `frontend/src/hub/pronunciation.ts:PRONUNCIATIONS` |
| `voice.turn_detection` | live | `frontend/src/hub/listening.ts:Listening` |
| `voice.preferences` | live | `frontend/src/hub/voicePrefs.ts:clampPreferences` |
| `vision.scene_understanding` | live | `ai.vision.detect:interpret` |
| `vision.permission_gated` | live | `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx` |
| `vision.no_retention` | live | `api.safe_agent_platform:vision_interpret` |
| `vision.gesture` | live | `frontend/src/hub/handDetector.ts:HandDetector` |
| `vision.pointing` | live | `frontend/src/hub/landmarks.ts:pointingPoint` |
| `input.landmark_adapter` | live | `frontend/src/test/hub_landmarks.test.ts` |
| `input.pointer_gestures` | live | `frontend/src/test/hub_pointer_input.test.tsx` |
| `input.pointing_resolves` | live | `frontend/src/hub/PresenceStage.tsx:pointingAt` |
| `vision.attention_aware` | live | `frontend/src/hub/attention.ts:attentionFrom` |
| `vision.local_processing` | live | `frontend/src/hub/frameTriage.ts:FrameTriage` |
| `vision.hard_disable` | live | `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx` |
| `monitor.user_watches` | live | `ai.notify.policy:Watch` |
| `monitor.health_watchers` | live | `ai.awareness.watchers` |
| `monitor.severity` | live | `ai.notify.policy:Severity` |
| `monitor.quiet_hours` | live | `ai.notify.policy:QuietHours` |
| `monitor.escalation` | live | `ai.notify.router:Router` |
| `monitor.alarm_scheduling` | live | `ai.notify.policy:Alarm` |
| `monitor.wake_conditions` | live | `ai.notify.policy:decide` |
| `monitor.dedup` | live | `ai.notify.router:Router` |
| `monitor.explain_interruption` | live | `ai.notify.policy:Decision` |
| `trading.mode_awareness` | live | `api.safe_agent_platform` |
| `trading.independent_risk` | live | `ai.departments.risk_compliance` |
| `trading.war_room` | live | `frontend/src/hub/warRoom.ts:warRoomSurfaces` |
| `trading.thesis_counter` | live | `ai.debate.trade:analyse_trade` |
| `trading.correlation` | live | `ai.debate.correlation:correlate` |
| `trading.kill_switch_awareness` | live | `risk.manager` |
| `trading.explainability` | live | `ai.debate.trade:TradeAnalysis` |
| `trading.execution_permission` | live | `ai.tools.bus` |
| `trading.broker_status` | live | `execution.oms` |
| `viz.financial_charts` | live | `frontend/src/features/chart-bot` |
| `viz.heatmap` | live | `frontend/src/hub/VizMarks.tsx:Heatmap` |
| `viz.network_graph` | live | `frontend/src/hub/VizMarks.tsx:NetworkGraph` |
| `viz.timeline` | live | `frontend/src/hub/VizMarks.tsx:Timeline` |
| `viz.distributions` | live | `frontend/src/hub/SurfaceView.tsx` |
| `viz.tables` | live | `frontend/src/hub/SurfaceView.tsx` |
| `viz.scientific_3d` | live | `frontend/src/hub/surface3d.ts:meshFaces` |
| `viz.media_panels` | live | `frontend/src/hub/VizMarks.tsx:Media` |
| `viz.drill_down` | live | `frontend/src/hub/SurfaceView.tsx` |
| `viz.selection_intelligence` | live | `frontend/src/hub/representation.ts:representationFor` |
| `telemetry.host` | live | `ai.telemetry.host:snapshot` |
| `telemetry.latency` | live | `ai.gateway.client:GatewayClient` |
| `telemetry.api_health` | live | `ai.gateway.providers` |
| `telemetry.database_health` | live | `core.startup_factories` |
| `telemetry.queue_depth` | live | `ai.jobs.runner:JobRunner` |
| `telemetry.agent_health` | live | `ai.telemetry.agents:agent_health` |
| `telemetry.model_availability` | live | `ai.gateway.breakers` |
| `telemetry.data_freshness` | live | `data_layer.orchestrator` |
| `telemetry.security_events` | live | `ai.telemetry.security:security_events` |
| `telemetry.spend` | live | `ai.gateway.budget` |
| `telemetry.no_decorative_values` | live | `ai.telemetry.reading:Reading` |
| `ui.component_registry` | live | `frontend/src/hub/SurfaceView.tsx` |
| `ui.animation_engine` | live | `frontend/src/hub/PresenceCore.tsx` |
| `ui.scene_graph` | live | `frontend/src/hub/sceneGraph.ts` |
| `ui.workspace_store` | live | `frontend/src/hub/workspaceStore.ts` |
| `ui.event_streaming` | live | `api.ws_live` |
| `ui.virtualization` | live | `frontend/src/hub/virtualization.ts` |
| `ui.frame_protection` | live | `frontend/src/hub/frameBudget.ts` |
| `stack.frontend` | live | `frontend/src/App.tsx` |
| `stack.backend` | live | `app.py` |
| `stack.realtime` | live | `api.ws_live` |
| `stack.agent_runtime` | live | `ai.jobs.isolation:run_isolated` |
| `stack.event_bus` | live | `core.event_bus:EventBus` |
| `stack.persistence` | live | `ai.gateway.budget_store` |
| `stack.observability` | live | `ai.gateway.audit` |
| `stack.feature_flags` | live | `core.startup_factories` |
| `sec.identity` | live | `api.auth` |
| `sec.rbac` | live | `api.auth:require_role` |
| `sec.tool_authorization` | live | `ai.tools.bus` |
| `sec.confirmation_policy` | live | `ai.policy.roles` |
| `sec.execution_controls` | live | `ai.execution_shadow` |
| `sec.audit_log` | live | `ai.gateway.audit` |
| `sec.secrets` | live | `ai.guardrails.output:register_known_secret` |
| `sec.rate_limiting` | live | `rate_limiting.advanced:is_allowed` |
| `sec.kill_switches` | live | `risk.manager` |
| `sec.privacy_controls` | live | `ai.privacy.consent:check` |
| `sec.least_privilege_agents` | live | `ai.sandbox.runner` |
| `perf.non_blocking` | live | `ai.jobs.runner` |
| `perf.stream_partials` | live | `ai.gateway.client:GatewayClient` |
| `perf.large_workspaces` | live | `frontend/src/hub/VirtualList.tsx:VirtualList` |
| `perf.reduce_animation_under_load` | live | `frontend/src/hub/useFrameBudget.ts:useFrameBudget` |
| `perf.degraded_states` | live | `frontend/src/hooks/useWebSocket.ts` |
| `perf.stale_detection` | live | `frontend/src/hooks/useWebSocket.ts` |
| `perf.bounded_concurrency` | live | `ai.jobs.runner:DEFAULT_MAX_CONCURRENT` |
| `perf.no_runaway_delegation` | live | `ai.jobs.lineage:DelegationLedger` |
| `perf.latency_measurement` | live | `ai.gateway.audit:record_call` |
| `a11y.keyboard` | live | `frontend/src/hub/useRovingFocus.ts:useRovingFocus` |
| `a11y.screen_reader` | live | `frontend/src/hub/a11yLiveRegion.ts:LiveRegionRegistry` |
| `a11y.captions` | live | `frontend/src/hub/PresenceCore.tsx` |
| `a11y.reduced_motion` | live | `frontend/src/hub/a11yMotion.ts:motionFor` |
| `a11y.high_contrast` | live | `frontend/src/hub/useContrastMode.ts:useContrastMode` |
| `a11y.responsive` | live | `frontend/src/hub/a11yBreakpoints.ts:breakpointFor` |
| `a11y.touch_and_mouse` | live | `frontend/src/hub/SurfaceView.tsx:affordanceVisibility` |
| `a11y.focus_states` | live | `frontend/src/hub/a11yFocus.ts:FOCUS_RING` |
| `a11y.contrast_measured` | live | `frontend/src/hub/a11yContrast.ts:contrastRatio` |
| `a11y.contract_enforced` | live | `frontend/src/test/hub_a11y_guard.test.ts` |
| `a11y.not_colour_alone` | live | `frontend/src/components/ai/GenerationWorkbench.tsx` |
| `legacy.neural_engine` | live | `ai.telemetry.neural:neural_engine` |
| `legacy.sleep_monitor` | live | `ai.notify.service:release_deferred` |
| `legacy.multi_display_console` | live | `frontend/src/hub/displays.ts:readDisplays` |
| `legacy.price_action_visualization` | live | `frontend/src/features/chart-bot` |
| `improve.vault` | live | `ai.vault.protected:FLOOR` |
| `improve.path_before_content` | live | `ai.vault.protected:review` |
| `improve.sandbox_target_check` | live | `security.ai_repair_sandbox:validate_repair_for_target` |
| `improve.code_walker` | live | `ai.improve.walker:walk` |
| `improve.finding_to_proposal` | live | `ai.improve.proposal:prepare` |
| `improve.always_awake` | live | `ai.improve.cycle:run_forever` |
| `improve.honest_cycle_report` | live | `ai.improve.cycle:CycleReport` |
| `presence.page_context` | live | `frontend/src/hub/pageContext.ts:describePage` |
| `presence.dock` | live | `frontend/src/hub/presenceDock.ts:dockFor` |
| `presence.page_capabilities` | live | `frontend/src/hub/pageCapabilities.ts:pageCapabilities` |
| `presence.overlay` | live | `frontend/src/hub/PresenceAnywhere.tsx:PresenceAnywhere` |
| `improve.patch_generator` | live | `ai.improve.patcher:GatewayPatcher` |

## Next verification

In a full checkout, run `python scripts/capability_callers.py` and inspect flagged callers with the full import graph; then run `python scripts/backlog_report.py` and the related failing-first tests. A passing static locator never substitutes for a real consumer call or a configured model response.
