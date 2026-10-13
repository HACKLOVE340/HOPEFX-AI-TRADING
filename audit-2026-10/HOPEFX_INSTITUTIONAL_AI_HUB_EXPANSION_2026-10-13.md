# HOPEFX — Institutional AI Hub Expansion and Operational Workspace Specification

**Date:** 2026-10-13 (Africa/Lagos)  
**Repository:** HACKLOVE340/HOPEFX-AI-TRADING  
**Target branch:** `arena/ba94b376-hopefx-ai-trading`  
**Source baseline:** `390e8027df8813bf6a696d996cb3f40664332e3c`  
**Requested by:** repository owner  
**Status:** owner-requested expansion proposal and source-based assessment; not an implementation-completion report  
**Scope:** a persistent, governed intelligence and operations workstation for HOPEFX and explicitly connected external services.

## 1. Decision and intended outcome

The existing 233 Hub capability declarations are a baseline, not a ceiling and not evidence of institutional readiness. Extend the system wherever the owner's intended workflows require missing behavior. Deepen existing entries where their implementation is shallow. Add distinct capabilities where no suitable existing contract exists. Do not optimize for a large count.

The product must let an operator perceive, investigate, understand, reason, plan, simulate, act within authority, verify outcomes, and retain useful history across internal and connected external systems. It must support rich visual explanation while agents and durable jobs do actual work. A polished website, a static dashboard, a list of routes, and decorative agent animation do not fulfill this brief.

The output of this specification is an expanded implementation mandate with:
- All 233 existing declarations retained in the source inventory in Appendix A.
- The 18 current display kinds examined for actual depth and missing connections.
- 120 numbered extension requirements in Appendices B and D, including both deeper existing behavior and candidate new capability families.
- Shared contracts, representative flows, acceptance criteria, verification requirements, dependencies, and phased delivery.
- No assertion that 120 requirements are 120 net-new registry capabilities. Reconciliation against existing IDs is mandatory before any total changes.

A capability is useful when its user-facing outcome works. Observing, subscribing, inspecting, comparing, explaining, scheduling, creating, and invoking are different operations. Presentation, accessibility, architecture, and policy entries need verifiable behavior; they do not need artificial Run buttons.

## 2. Authority, integration, and preservation

This document is an owner-requested proposal below the repository constitution. It does not amend authority tiers, grant credentials, enable live trading, promote a model, or authorize deployment. Follow `AGENTS.md`, `docs/ai/specs/GROUP4_CONSTITUTION.md`, the applicable Group 1/2/3 specifications, and repository skills.

Reuse and extend:
- `audit-2026-10/IMPLEMENTATION-BACKLOG.md`: landed packages, open findings, dependencies, and work-package ownership.
- `audit-2026-10/spec/DISPLAY-PLAN.md`: existing page-content plan and its panel citations.
- `audit-2026-10/spec/INSTITUTIONAL-PAGE-SPEC.md`: page-level operating requirements.
- `audit-2026-10/HOPEFX_100_Platform_Research_Findings_2026-10-12.md`: complementary product patterns and their evidence limitations.
- `docs/ai/MASTER_OUTSTANDING.md`: authoritative outstanding work and owner decisions.
- `docs/REGISTRY.toml`: authority and document ownership; this dated audit proposal does not replace the living backlog.

Do not restart the completed audit or reconstruct a second workspace, second permission system, second job runner, second event bus, or second source-of-truth ledger. Preserve existing public, community, education, support, billing, identity, and trading flows. Completed Arena repairs remain completed unless new evidence establishes a regression.

The owner approved only the exact Library gold head replacement for the earlier visual task. Preserve its reference artwork and color when that work is integrated; do not silently reinterpret that approval as permission to change the entire Presence layout. Its earlier head/voice push remains unconfirmed in this assessment. Check the branch before assuming those changes landed. A static PNG is not lip-synchronized or animated merely because the previous procedural representation was.

Major workspace redesigns must have a reviewable flow prototype under the repository workflow before production implementation. Prepare concrete proposals and testable flows; do not ask for a vague design approval.

## 3. Evidence boundary and verified source inventory

This assessment read source at the pinned commit through the repository connector. It did not launch the full application, verify 233 runtime workflows, call external brokers, test microphones on physical devices, execute the full test suite, or measure production availability.

| Observation | Evidence | What it establishes | What it does not establish |
|---|---|---|---|
| 233 capability declarations | AST extraction of literal `_c(...)` calls in `ai/hub/capabilities.py` | Exact source inventory | 233 operational actions or working features |
| Seven explicit consumer locators | Same AST extraction, keyword `consumer_evidence` | Seven rows explicitly name an additional consumer locator | Only seven capabilities work; all seven execute correctly |
| 18 display kinds | `frontend/src/hub/contracts.shared.ts`, `ai/hub/contracts.py` | Accepted type vocabulary | Media, maps, simulation, or all data sources are connected |
| Existing renderer registry | `frontend/src/hub/SurfaceView.tsx` | Renderers and stated gaps | Deployed behavior under realistic data |
| Selected store bindings | `frontend/src/hub/surfaceData.ts` | Prices, positions, risk, news, movement, relationships, chronology have resolver branches | Source integrity, ownership, freshness, or correct accounting for every feed |
| Job push path | `ai/jobs/progress.py`, `frontend/src/hooks/useWebSocket.ts`, `GenerationWorkbench.tsx` | Private `ai_jobs` channel and frontend push/poll merge code | Runtime installation, uninterrupted delivery, or deployment recovery |
| Parallel read-only orchestration | `ai/agent/runtime.py` | Bounded execution, graph tracking, deadlines and failure handling | Permission to convert read-only plans into writes |
| Governed execution | `ai/tools/bus.py`, `ai/capabilities/broker.py` | Permission/scoping gates, reviewed adapters and audit-related boundaries | Every advertised operation has a handler or is authorized |
| Fixed job console | `api/ai_core_jobs.py`, `GovernedActionPanel.tsx` | Submit/status/cancel API surface and frontend fixed-catalog job selection | Deployed runner availability, isolation, or cross-operator access correctness |

The 233 declarations span layers A=42, B=38, C=83, D=70. These counts include four architectural roll-ups. Their published state is derived in the module; raw default declaration states in Appendix A must not be interpreted as final runtime layer states.

The registry's `verify_one` resolves imports/files/symbols. Its `readiness` separates implementation from production reachability, using a consumer locator where present. Both are valuable, but locator resolution alone is insufficient to prove a running handler-to-result-to-display path. Never publish a completion percentage based on file existence.

## 4. Combined institutional benchmark

This is a curated engineering target drawn from several product families, not a claim of vendor parity, a mandatory purchase list, a certification, or a legal-compliance determination.

| Reference family | Relevant strength | HOPEFX adaptation |
|---|---|---|
| Bloomberg execution, portfolio analytics and TCA | Connected order/execution workflows, positions/risk/performance, execution-quality analysis | Order lineage, risk at the decision point, account-consistent P&L, and inspectable execution results |
| LSEG Workspace and developer portfolio APIs | Market intelligence, financial workflows, programmable analytics | Source-linked market/research context, structured analysis, exports and connected external data |
| BlackRock Aladdin | Whole-portfolio exposure, performance, scenarios and stress testing | Coherent account/portfolio views and contributor-level scenario analysis appropriate to supported instruments |
| Palantir Foundry/AIP | Data-connected applications, actions, agent/resource observability | Typed entity relationships, governed workflow controls and evidence-linked agent supervision |
| Grafana | Data-linked operational canvases, telemetry investigation and alerting | Measurement-to-log-to-event investigation with scope and time preserved |
| TradingView | Synchronized charts, indicators/drawings and persistent layouts | Rich market analysis with shared symbol/time selection and saved workspaces |
| Plotly | Scientific plots, 3D surfaces, interactive data inspection | Analytical distributions, sensitivities and scenario surfaces where they improve comprehension |
| BIS operational resilience principles | Critical-operation dependency mapping, disruption testing, incident management and recovery | Explicit critical-path tolerances and tested recovery; not a claim banking obligations apply automatically |

Do not copy every feature from every product. Select capabilities that serve measurable owner workflows. A gold-focused platform does not gain quality by claiming unsupported multi-asset valuations, exchange-level market depth, or unrestricted external automation. Unknown coverage remains visible and missing behavior remains in the backlog.

## 5. Current display depth and required expansion

| Kind | Current code finding | Required target |
|---|---|---|
| chart | Simple SVG line from numeric points; gold history supports resolver-side zoom | Candlesticks, multiple series, volume, indicators, marks for orders/fills, synchronized time ranges, drawing tools, replay and accessible data |
| image | Image renderer exists; generic resolver does not forward `media` | Validated asset connection, zoom, metadata, annotations, side-by-side comparison, versioned generation results |
| video | Native controlled video renderer exists; generic media forwarding absent | Working media path, playback/seek, captions, frame inspection, annotations, event-aligned playback and failure states |
| document | Scrollable plain paragraphs | Structured reports, supported document viewers, sections/search, citations, annotations and export; formats advertised only when actually supported |
| table | Two-column rows; long lists virtualized | Typed multi-column grids, filtering, sorting, grouping, saved views, selection, export and contextual actions |
| map | Explicitly lacks renderer and tile source | Appropriate licensed/source-approved geography, entity layers, time filters and event drill-down |
| terminal | Preformatted text; not a shell | Structured live job logs, search, severities and correlation; execution remains on governed tools |
| code | Unhighlighted monospace text; not an editor/runtime | Syntax-aware viewing, diffs, diagnostics, tests, versioning and supported isolated previews |
| camera | Surface shows consent explanation, not stream | Actual capture status and preview where consent permits; frame inspection and grounded vision overlays |
| news | Headline strings from store | Source-linked article/event views, clustering, instrument relevance and histories |
| research | Supplied prose, items or two-column rows | Evidence dossiers, competing hypotheses, source comparison, reproducible calculation and report artifacts |
| simulation | Explicitly lacks renderer | Controlled input parameters, job status, reproducible outputs, scenario comparison and replay |
| heatmap | Labelled intensity cells, selection callback and table alternative | Multi-dimensional views, meaningful scales, brushing and contextual drill-down; gold movement alone is not a universal risk heatmap |
| network | Stable circular graph, category legend, explanations and table alternative | Explicit relation semantics, dependency navigation, filters and expandable entity evidence; predefined edges are not measured causal effects |
| timeline | Timestamped news markers and text alternative | Aligned market/trade/agent/system events, investigation filters and replay with clear source clocks |
| distribution | Bars exist; generic resolver does not forward `values`; risk-dist binding absent | Validated bins/values, units, samples, quantiles/tails, assumptions, comparison and selection |
| agent_activity | Uses row renderer; agents key lacks resolver binding | Live task graph, assignments, lifecycle events, communication summaries, artifacts and permitted controls |
| text | Paragraph body or intent fallback | Structured explanations with source references, next-step controls and panel highlighting |

An additional `surface3d` renderer exists but the kind is not in the accepted vocabulary and the resolver does not forward `grid`. Reconcile vocabulary, schema, resolver and renderer before claiming 3D is operational. Validate grids and missing values; interactive camera controls and scientific semantics need explicit implementation.

Music/audio is not an accepted standalone surface kind. Introduce a distinct audio contract if needed. Animation creation and construction are tool/job workflows, not consequences of rendering video or code. An animated task diagram must derive transitions from actual events; decorative movement must never imply progress.

## 6. Expanded capability architecture

Retain the current registry, ToolBus, adapter broker, job runner, event transport, workspace engine and panel registry. Extend their shared contracts in dependency order.

### 6.1 Capability descriptor

Every capability descriptor needs a stable ID, version, purpose, domain owner, declaration state, implementation locator, production consumer, prerequisites, observation operations, supported actions, input schema, result schema, display bindings, event subscriptions, permissions, impact class, current health, failure behavior, recovery behavior and evidence references.

Separate:
- `declared`: named in a specification or registry.
- `implemented`: behavior exists and passes relevant tests.
- `reachable`: actual production caller reaches it.
- `available`: current dependencies are usable.
- `authorized`: this operator/context may invoke this operation now.
- `running`: a tracked invocation is active.
- `verified`: stated evidence class supports the claimed outcome.

Do not overload `live` to mean all seven. Read-only visibility and action authority remain separate. A failure to probe health is unknown/unavailable, not healthy. A permission grant is not completed work.

### 6.2 Invocation and result envelope

An invocation binds capability ID/version, operation, validated arguments, requester, scope, correlation ID, idempotency key, deadline, approval reference where required and budget/capacity limits. The trusted server supplies identity and authority; model text cannot supply them.

Results bind invocation/job ID, lifecycle revision, status, source observation time, retrieval time, units/currency, provenance, measurement class, quality/freshness, outputs, artifact references, supported display descriptors and audit references. Large artifacts travel by scoped references, not oversized event bodies. External text remains untrusted data.

Use distinct refusal, validation-error, failed, timed-out, cancelled, interrupted, partial and succeeded states. A cancellation request does not prove a remote side effect stopped. An ambiguous outcome requires reconciliation before retry. Show which parts completed and which did not.

### 6.3 Live observation contract

Each stream supplies subscription scope, source clock, event ID, revision/sequence, replay cursor, heartbeat/freshness policy, reconnect behavior and snapshot reconciliation. Consumers distinguish duplicate, late, missing, out-of-order and replaced events. A panel that lost data must say so even if its connection remains open.

Only capability-owned APIs/handlers determine domain truth. Financial quantities use canonical accounting and precision rules. The Hub may render and explain these values, not recompute conflicting account balances in browser code.

### 6.4 Panel and interaction contract

A panel declares type/version, capability/result reference, semantic entity keys, measurement unit, time scope, data transformations, accessibility alternative, supported selection, interaction controls and explicit loading/empty/degraded/denied/error states. Validate before opening and preserve a readable error if a valid request cannot render.

Controls declare the operation they invoke and conditions for availability. Disable or refuse unsupported actions with a reason. Do not expose arbitrary command strings as a shortcut around reviewed adapters.

### 6.5 Cross-panel context

Shared symbol/entity selection, time window, account scope and investigation ID link views. Selecting a trade can align signal, risk check, order, fill, positions and P&L. Selecting an agent job can align its graph, logs, dependencies and artifacts. Keep live and historical/replay contexts visibly distinct. Prevent a historical panel from accidentally sending an action against a current live entity.

## 7. Large workspace and premium interaction

Use the existing workspace store, scene graph, panel schemas and layout engine. Preserve identity and density terminology. Extend layouts through reviewed flows instead of replacing page functionality.

The operator needs:
- A capability navigator and command palette grouped by purpose, with search and current availability.
- Resizable and dockable panels, tabs, pinned evidence, focus/compare/war-room modes, layout lock and undo of arrangement changes.
- Persistent named workspaces and investigations, restoring entity/time context without automatically resuming consequential jobs.
- Shared crosshair/time/selection where appropriate, plus an explicit option to unlink a panel.
- Record-level navigation and in-place inspectors that preserve the analysis context.
- Live vs replay labeling, measurement freshness, and source drill-down at the point of use.
- Progress and result views for long-running work while conversation remains responsive.
- Keyboard operation, touch-accessible marks, focus continuity, readable light/dark themes and reduced motion.
- A mobile/iPad presentation that offers the same meaningful actions through suitable drawers/sheets rather than shrinking a desktop grid.
- Clear transition between live data, cached snapshots, stale data and unavailable dependencies.

Do not promise arbitrary 20+ panel performance because the registry names it. Current workspace default capacity is 12. Measure realistic combinations at 1, 5, 10, 20 and beyond on available devices; use measured safe capacity, virtualization, batching, backpressure and graceful degradation. Display count, worker count and agent count are separate limits.

Hide or pause non-critical rendering under load, not critical risk observations. Do not announce completion before artifacts exist. A source-linked explanation may show its evidence and reasoning summary, not hidden chain-of-thought.

## 8. Internal, external, monitoring and tracking workflows

### 8.1 Internal platform operations

Connect service health, model readiness, data quality, queue depth, job state, broker/account state, incident history and current permission state. Provide inspection and real supported operations through existing handlers. Dependencies and owners must be visible so a panel failure can be investigated without guessing.

Model readiness includes provenance, age, data compatibility, validation and current serving status. Do not promote a candidate simply because its report renders well. Execution views must reveal order lineage and ambiguous submission status; any reconciliation gap remains visible.

### 8.2 External connectors

External capability records specify provider, data rights, credential location, allowed domains/resources, permitted operations, rate/budget constraints, current reachability, source quality and result ownership. A catalogue entry is not an installed adapter. Configure, health-check, authorize and test each integration before reporting it usable.

Supported external actions may include retrieval, tracking a permitted entity, subscribing to a feed, report generation or a reviewed write operation. No universal arbitrary HTTP/shell/browser capability is implied by this proposal. Use the existing adapter broker and scoped action system rather than bypasses.

### 8.3 Durable watches and alerts

A watch binds operator, target, rule, evaluation interval/event trigger, freshness requirements, expiry, severity, notification channel and evidence retention. Evaluation runs on durable backend infrastructure with ownership, restart recovery and capacity limits. Browser closure must not silently end the watch.

Track alert condition changes separately from delivery, acknowledgement and resolution. Deduplicate without suppressing escalation. Report stale/unavailable observations rather than asserting an unchanged healthy condition. Explain why an alert interrupted the operator and link to evidence, history and an appropriate runbook.

External tracking means changes in authorized data sources or consented objects, not covert location or personal surveillance. Scope and retention apply equally to internal and external data.

## 9. Creation, music, animation and construction

Playback, creation, analysis and execution are different capability families:
- Audio playback: assets, seek/volume, playlists where supported, mute/stop, metadata and coordination with speech.
- Audio generation: approved provider/tool, job progress, result provenance, cost and export.
- Animation: authored timelines/keyframes or tool-generated motion, preview, pause/replay, revisions and export.
- Agent animation: an explanatory visual driven by measured lifecycle events; it never substitutes for task state.
- Construction: structured specifications and supported tools producing diagrams, code, scenes, dashboards or other agreed artifacts, with preview and verification.

Construction does not mean unrestricted production modification. Code outputs require diffs, isolated validation and the repository's review process. Tool support, resource limits, export formats and provider prerequisites must be declared before a Run control appears.

Coordinate media and speech: AI narration should not fight music/video audio; operator interruption wins; an action that stops narration need not stop a monitored backend job. Show the distinction.

## 10. Representative complete flows

### F1 — Investigate and monitor gold

Entry: operator requests an XAUUSD watch or investigation. Resolve instrument/source semantics, current account scope and a shared time range. Open price, positions, risk, relevant news and feed-health views. A measured change produces an evidence-linked alert. Operator selects a contributor, asks for analysis and receives a tracked result. Any proposed action uses the existing permission path.

Proof: mismatched/stale quote does not appear as live; missing risk is not zero; panel timestamps retain source age; lost subscription shows degradation; restored events reconcile; operator A cannot read operator B's account data.

### F2 — Supervise a multi-agent research mission

Entry: a reviewed research plan with explicit deliverables. Show dependencies, assigned departments, permitted tools, concurrency limits, deadlines and costs where measured. Stream partial findings and lifecycle events. Open source-linked research and artifacts; retain failures and incomplete work.

Proof: unassignable steps are refused; deadlines do not create unlimited physical workers; dependent steps do not run on failed prerequisites; cancellation semantics are accurate; completion requires expected outputs; event-loss recovery preserves final state.

### F3 — Alert to incident to recovery

Entry: an actual rule fires. Preserve scope and time from measurement to incident, logs, traces and related changes. Acknowledge, investigate and resolve through implemented controls. History store failure is unavailable, not zero incidents.

Reuse WP-12's backend and approval artifact. Do not reconstruct another incident store. Proof includes unavailable Redis/history, wrong operator, duplicate alert delivery, missing acknowledgement and partial recovery.

### F4 — Compare a portfolio scenario

Entry: operator defines a historical/hypothetical shock or paper scenario. Pin inputs, model/data versions, units and assumptions. Execute the supported simulation as a tracked job. Compare baseline and scenario, contributors, loss distribution and uncertainties; export a reproducible artifact.

Proof: no live execution; unknown factors stay unknown; conflicting units are refused; reruns preserve input lineage; missing data does not create a confident probability.

### F5 — External research and tracking

Entry: operator chooses an available reviewed connector and scope. Retrieve or subscribe, preserve source and time, show evidence and changes, and apply an authorized watch. Errors identify credential, permission, quota, provider outage or missing adapter without leaking secrets.

Proof: denied scope makes no external call; provider text cannot change authority; duplicate polling does not double-deliver alerts; unavailable source does not appear unchanged; retained data obeys ownership and expiry.

### F6 — Media and construction job

Entry: operator requests a supported artifact with inputs and outputs declared. Select tool/adapter, estimate cost where available, submit, track progress, preview and revise. Save a versioned result with provenance and export. Animation controls reflect actual artifact timing.

Proof: unsupported format is named; failed job has no success artifact; cancellation after provider submission reports ambiguity; previews do not run arbitrary unsandboxed code; versions preserve the original.

### F7 — Resume after browser close or service restart

Entry: reopened workspace after jobs or watches continued or were interrupted. Restore layout and investigation context, fetch authoritative snapshots and reconcile event cursors. Show completed/partial/interrupted outputs. Do not auto-replay an ambiguous write.

Proof: no cross-operator restoration; lost worker state is interrupted rather than succeeded; watch ownership retained; stale cached measurements are labeled; retry is idempotent or explicitly requires reconciliation.

## 11. Coverage matrix and completion model

Each of the 233 baseline entries and every admitted extension needs a row in the implementation evidence ledger. Appendix A is the baseline inventory, not that completed ledger.

Required columns:
`id, canonical_owner, requirement_refs, existing_or_new, declared_state, implementation_evidence, caller_evidence, current_availability, observation_binding, action_binding, input_schema, result_schema, event_binding, renderer, authority, persistence, failure_recovery, unit_proof, negative_proof, integration_proof, browser_proof, deployment_proof, limitations, work_package, commit`.

Allowed delivery states: `PROPOSED`, `EXISTING-UNVERIFIED`, `PARTIAL`, `BROKEN`, `BLOCKED-DEPENDENCY`, `BLOCKED-OWNER`, `READY-FOR-IMPLEMENTATION`, `IMPLEMENTED-LOCAL`, `VERIFIED-INTEGRATED`. They do not replace the registry's existing vocabulary; they add delivery evidence.

Do not add draft extension IDs to the production registry as live. Resolve overlap with existing IDs first. Retain provenance when an extension is merged or renamed. If a requirement deepens several existing capabilities, link it to all of them without multiplying the count.

## 12. Delivery sequence and work-package integration

| Phase | Deliverable | Dependencies and exit evidence |
|---|---|---|
| E0 — Reconciliation | Baseline IDs + extension requirements mapped to authoritative owners/backlog | Source inventory exact; no existing entry omitted; conflicts and owner decisions named |
| E1 — Contracts and data path | Unified result/panel schemas; media/values/grid forwarding; accepted kinds aligned | Fail-first malformed/absent payload tests; source/units/ownership preserved; existing renderers regressions checked |
| E2 — Golden workflows | F1/F2/F3 in a reviewable prototype and then verified implementation | Reuse WP-08 provenance, WP-10 tables, WP-11 workspace, WP-12 incident flow; retain landed work |
| E3 — Rich analytics | Market charts, grids, distributions, scenarios, document/evidence views | Actual sources and handlers; comparable time/units; usable keyboard/touch; no fabricated financial claims |
| E4 — External and creative workflows | F5/F6 using declared connectors and tools | Available adapter, authorization, scoped data, job status, artifact preview/export and cost policy |
| E5 — Persistence and scale | F7 plus large-workspace, subscription and job load verification | Restart/reconnect evidence, no duplicate side effects, ownership isolation, measured capacity |
| E6 — Operational acceptance | Coverage ledger and release-readiness review | Real workflow proof, failure injections, traceable outcomes and all unresolved limitations published |

Implement small coherent slices, not a whole-system replacement. Merge each extension into the existing work package where appropriate. The current source contains fixes beyond the research-document commit; preserve them. Do not revert old files to recreate earlier failures in the working branch. Negative controls use disposable copies.

## 13. Verification and measurable quality

### 13.1 Minimum proof per operational capability
1. Valid input reaches the real registered caller and returns the expected result.
2. Invalid input is rejected before side effects.
3. Wrong operator/scope cannot observe or act on the resource.
4. Missing dependency, stale source and provider failure produce distinguishable states.
5. UI renders actual result values, units and source timestamps.
6. Supported cancellation, retry and recovery behave as advertised.
7. Audit and artifact lineage can reconstruct consequential outcomes.
8. Existing neighboring workflows remain usable.

### 13.2 Failure-injection catalogue
Malformed media/grid/graph data; wrong units/symbol; missing provenance; source timestamp older than retrieval; invalid scope; denied permission; expired approval; changed invocation parameters; duplicate events; reordered events; dropped socket; stale snapshot; unavailable queue/history; worker crash; timeout with still-running work; cancel-after-completion; ambiguous external result; artifact missing after reported success; oversized payload; quota exhaustion; memory pressure; disabled animation; inaccessible focus/contrast.

Each control must fail for its intended injected defect and pass a valid positive control. A test that cannot detect the old bug is not sufficient proof.

### 13.3 Measurements
Record device/browser, environment, commit, dataset size, panel mix, active subscriptions, workers, warm/cold state and observation period. Measure p50/p95/p99 input-to-feedback, source-to-display, request-to-first-result and job completion separately; dropped frames, long tasks, memory growth, reconnect recovery, lost/duplicate events and operator task completion.

Set numerical service objectives using measured baselines and agreed critical-path needs. Do not invent universal latency or uptime promises. Critical risk state must remain visible when non-critical animation/media is degraded.

### 13.4 Claim boundaries
Static source review, unit proof, integration proof, browser proof, deployment proof, physical-device proof and external-provider proof are distinct. A passed local suite is not a production availability claim. A diagram of an agent is not an agent run. A report is not model promotion. A rendered trade is not accounting reconciliation. Institutional-grade is a target until evidence supports the relevant operating scope.

## 14. Risks, constraints and decisions to expose

- Source licensing and external data entitlements: distinguish tool capability from rights to retrieve, retain and redistribute data.
- Provider credentials, rate limits and costs: use existing vault/configuration paths and budget controls.
- Ambiguous execution: no automatic retry of consequential work without a known safe/idempotent outcome.
- Ownership: scope subscriptions, artifacts, investigations, logs and workspace restoration to the authorized operator.
- Historical vs live: separate replay/scenario state from live action context.
- Model readiness: preserve staleness, drift and promotion controls; visual improvement cannot unblock an unapproved model.
- Media and preview execution: isolate supplied/generated code and prevent artifacts from gaining host authority.
- Recovery: declare durable vs transient state and demonstrate restart behavior.
- UX scope: preserve the exact head-only decision; new workspace interaction approval is a separate reviewed flow.
- Integration: external operation is connector-specific, not a universal unrestricted automation promise.

Decisions needing concrete owner review include visual interaction prototypes, paid connector/provider selection, retention/delivery policy, actual service objectives, and any live-trading or production-release proposal. Preparing this document does not take those decisions.

## 15. Instructions for the continuing Arena agent

Continue the existing repair work. Read this proposal together with the combined backlog, display plan, research findings, authoritative specifications and current branch. Reconcile extension requirements into the existing backlog; do not create a competing implementation programme.

For each chosen slice, inspect current truth, prove the gap, establish the contract, create the required prototype when applicable, implement the real data/action/result path, and verify adjacent workflows. Update documents made stale by the change. Commit verified checkpoints on the same branch; do not create a new branch or commit to main.

Do not stop at a new plan when the implementation slice is authorized and dependencies are available. Do not mark a capability complete because its file or symbol exists. Report blocked and unfinished work with its precise dependency. Preserve safeguards and owner decisions. Use the installed repository skills.

## 16. Sources and provenance

### Repository sources
Pinned source files are at baseline `390e8027df8813bf6a696d996cb3f40664332e3c`.
- `ai/hub/capabilities.py`: inventory, verification and readiness.
- `ai/hub/app_surface.py`: discovery versus invokable actions.
- `ai/departments/__init__.py`, `ai/tools/bus.py`: declared/implemented actions and governance.
- `ai/capabilities/{catalog,contracts,broker}.py`: reviewed adapters and invocation/result boundary.
- `ai/agent/runtime.py`, `ai/jobs/{progress,triggered}.py`: orchestration and event/job paths.
- `api/ai_core_actions.py`, `api/ai_core_jobs.py`: supported action/job API surfaces.
- `frontend/src/hub/{contracts.shared,panelSchema,surfaceData,workspace}.ts`.
- `frontend/src/hub/{SurfaceView,VizMarks}.tsx`, `surface3d.ts`.
- `frontend/src/components/ai/{PresencePanel,GenerationWorkbench,GovernedActionPanel}.tsx`.
- `frontend/src/hooks/useWebSocket.ts`.
- Existing backlog, display plan, constitution and outstanding-work documents named in section 2.

### External primary references
Accessed 2026-10-13. Provider descriptions establish advertised patterns, not independent comparative performance.
- Bloomberg portfolio/risk: https://professional.bloomberg.com/products/bloomberg-terminal/portfolio-analytics/
- Bloomberg execution: https://professional.bloomberg.com/products/trading/execution-management-system/
- Bloomberg TCA: https://professional.bloomberg.com/products/trading/trade-analytics/btca/
- LSEG portfolio APIs: https://developers.lseg.com/en/article-catalog/article/portfolio-visualization
- LSEG FX Workspace: https://www.lseg.com/en/data-analytics/products/workspace/sales-traders/workspace-fx-trading
- Aladdin whole portfolio: https://www.blackrock.com/aladdin/platforms/products/whole-portfolio
- Aladdin risk: https://www.blackrock.com/aladdin/platforms/products/aladdin-risk
- Palantir application building: https://www.palantir.com/docs/foundry/app-building/overview
- Palantir observability: https://www.palantir.com/docs/foundry/observability/overview
- Grafana Canvas: https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/canvas/
- Grafana correlations: https://grafana.com/docs/grafana/latest/administration/correlations/
- Grafana alert conditions: https://grafana.com/docs/grafana/latest/alerting/fundamentals/alert-rules/queries-conditions/
- TradingView multi-chart layouts: https://tradingview.com/charting-library-docs/latest/trading_terminal/multiple-chart-layout/
- TradingView saving/loading: https://tradingview.com/charting-library-docs/latest/saving_loading/
- Plotly surface reference: https://plotly.com/python/reference/surface/
- BIS operational resilience: https://www.bis.org/committees/bcbs/basel-consolidated-guidelines/module/orr/20

## Appendix A — Complete baseline capability inventory

Generated from AST-parsed literal declarations. The declaration state is reported verbatim; layer roll-up states are computed by source code, not evaluated here. Implementation and consumer locators are source references, not executed proof. All rows require the delivery evidence ledger described in section 11.

| # | Existing ID | Section/layer | Title | Declared state | Implementation locator | Explicit consumer locator | Workflow proof in this assessment |
|---|---|---|---|---|---|---|---|
| 1 | arch.layer_a.presence | 4/A | Presence layer — identity, voice, animation, spatial state | derived roll-up; raw declaration: planned | none | not explicitly supplied | not executed |
| 2 | arch.layer_b.intelligence | 4/B | Intelligence layer — conversation, planning, reasoning, memory | derived roll-up; raw declaration: live | ai.agent.loop | not explicitly supplied | not executed |
| 3 | arch.layer_c.workforce | 4/C | Workforce layer — concurrent specialist agents | derived roll-up; raw declaration: live | ai.departments | not explicitly supplied | not executed |
| 4 | arch.layer_d.environment | 4/D | Environment layer — the dynamic workspace | derived roll-up; raw declaration: planned | none | not explicitly supplied | not executed |
| 5 | arch.app_is_visible_to_the_ai | 4/B | The application describes itself to the AI, derived from the live route table | live | ai.hub.app_surface:describe_app | not explicitly supplied | not executed |
| 6 | arch.discovery_is_not_capability | 4/B | Seeing an endpoint does not make it callable — visible and invokable are two numbers | live | ai.hub.app_surface:AppSurface | not explicitly supplied | not executed |
| 7 | arch.platform_context_reaches_the_planner | 4/B | The catalogue reaches the place a decision is made, not only an endpoint | live | ai.agent.loop:_platform_context | not explicitly supplied | not executed |
| 8 | core.context_across_tasks | 5/B | Maintain conversation context across active tasks | live | ai.core.context:describe | not explicitly supplied | not executed |
| 9 | core.interruptible_speech | 5/A | Permit interruption while speaking | live | frontend/src/hub/conversation.ts | not explicitly supplied | not executed |
| 10 | core.adaptive_depth | 5/B | Adapt explanation depth without changing the intelligence | live | ai.core.depth:explain | not explicitly supplied | not executed |
| 11 | core.states_uncertainty | 5/B | State uncertainty honestly | live | ai.core.calibration:assess | not explicitly supplied | not executed |
| 12 | core.challenges_assumptions | 5/B | Challenge weak assumptions and present counterarguments | live | ai.core.challenger:challenge | not explicitly supplied | not executed |
| 13 | core.no_false_completion | 5/B | Never claim work is complete that is not | live | ai.jobs.runner:TERMINAL_STATES | not explicitly supplied | not executed |
| 14 | modes.registry | 6/D | Presentation mode registry | live | frontend/src/hub/modes.ts:MODES | not explicitly supplied | not executed |
| 15 | modes.professional_core | 6/D | Default professional core mode | live | frontend/src/hub/modes.ts:professional_core | not explicitly supplied | not executed |
| 16 | modes.market_analyst | 6/D | Market analyst mode | live | frontend/src/hub/modes.ts:market_analyst | not explicitly supplied | not executed |
| 17 | modes.research_scientist | 6/D | Research scientist mode | live | frontend/src/hub/modes.ts:research_scientist | not explicitly supplied | not executed |
| 18 | modes.engineering | 6/D | Engineering / developer mode | live | frontend/src/hub/modes.ts:engineering | not explicitly supplied | not executed |
| 19 | modes.teaching | 6/D | Teaching mode | live | frontend/src/hub/modes.ts:teaching | not explicitly supplied | not executed |
| 20 | modes.executive_briefing | 6/D | Executive briefing mode | live | frontend/src/hub/modes.ts:executive_briefing | not explicitly supplied | not executed |
| 21 | modes.mission_control | 6/D | High-density mission control mode | live | frontend/src/hub/modes.ts:mission_control | not explicitly supplied | not executed |
| 22 | modes.minimal_focus | 6/D | Minimal focus mode | live | frontend/src/hub/modes.ts:minimal_focus | not explicitly supplied | not executed |
| 23 | modes.emergency | 6/D | Emergency / critical alert mode | live | frontend/src/hub/modes.ts:emergency | not explicitly supplied | not executed |
| 24 | modes.child_simple | 6/D | Child-simple explanation mode | live | frontend/src/hub/modes.ts:child_simple | not explicitly supplied | not executed |
| 25 | presence.head | 7/A | Professional holographic head as the default presence | live | frontend/src/hub/PresenceCore.tsx | not explicitly supplied | not executed |
| 26 | presence.stage | 7/A | Holographic stage — orbital rings, scan-line, projection glow | live | frontend/src/index.css | not explicitly supplied | not executed |
| 27 | presence.reduced_motion | 7/A | Reduced-motion alternative for the stage | live | frontend/src/index.css | not explicitly supplied | not executed |
| 28 | presence.idle_attention | 7/A | Natural idle movement and attention states | live | frontend/src/hub/attention.ts:idleMotion | not explicitly supplied | not executed |
| 29 | presence.animation_states | 7/A | Listening, thinking, working, speaking, explaining, alerting | live | frontend/src/hub/presence.ts | not explicitly supplied | not executed |
| 30 | presence.lip_sync | 7/A | Lip synchronisation where the voice pipeline supports it | live | frontend/src/hub/head.ts:mouthFor | not explicitly supplied | not executed |
| 31 | presence.particle_field | 7/A | Particle field, used with restraint | live | frontend/src/hub/head.ts:particleField | not explicitly supplied | not executed |
| 32 | presence.spatial_movement | 7/A | Move toward the panel being discussed | live | frontend/src/hub/head.ts:headOffset | not explicitly supplied | not executed |
| 33 | presence.gestures | 7/A | Pointing, highlighting and gesture overlays | live | frontend/src/hub/head.ts:gazeToward | not explicitly supplied | not executed |
| 34 | presence.multi_projection | 7/A | Minimise, reposition, or split into multiple projections | live | frontend/src/hub/projection.ts:splitProjection | not explicitly supplied | not executed |
| 35 | presence.transformations | 7/A | Contextual transformation into scientific representations | live | frontend/src/hub/projection.ts:representationFor | not explicitly supplied | not executed |
| 36 | presence.xr_abstraction | 7/A | Renderer abstraction for 3D, AR, VR and holographic output | live | frontend/src/hub/projection.ts:selectRenderer | not explicitly supplied | not executed |
| 37 | workspace.engine | 8/D | Generate, update, rearrange and remove surfaces from intent | live | frontend/src/hub/workspace.ts | not explicitly supplied | not executed |
| 38 | workspace.surface_types | 8/D | Charts, images, video, documents, tables, maps, terminals, code, camera, news, research, simulations | live | frontend/src/hub/SurfaceView.tsx:RENDERED_KINDS | not explicitly supplied | not executed |
| 39 | workspace.concurrent_surfaces | 8/D | 1-20+ concurrent surfaces subject to device capacity | live | frontend/src/hub/workspace.ts | not explicitly supplied | not executed |
| 40 | workspace.priority_tiers | 8/D | Critical, primary, secondary, background, on-demand tiers | live | frontend/src/hub/layout.ts:SPAN_BY_PRIORITY | not explicitly supplied | not executed |
| 41 | workspace.auto_layout | 8/D | Choose layout from task, viewport, object count and attention | live | frontend/src/hub/layout.ts | not explicitly supplied | not executed |
| 42 | workspace.pinning | 8/D | Pin a surface so it stays visible | live | frontend/src/hub/workspace.ts | not explicitly supplied | not executed |
| 43 | workspace.layouts | 8/D | Focus, compare, split, timeline, war-room, presentation layouts | live | frontend/src/hub/layout.ts:LAYOUTS | not explicitly supplied | not executed |
| 44 | workspace.nl_commands | 8/D | Natural-language workspace commands | live | frontend/src/hub/intent.ts | frontend/src/components/ai/PresencePanel.tsx:readIntent | not executed |
| 45 | workspace.history_snapshots | 8/D | Workspace history and named snapshots | live | frontend/src/hub/history.ts:SnapshotStore | not explicitly supplied | not executed |
| 46 | workspace.graceful_degrade | 8/D | Degrade on small devices rather than failing | live | frontend/src/hub/history.ts:capacityFor | not explicitly supplied | not executed |
| 47 | spatial.scene_model | 9/D | Scene model — identity, position, size, z-order, content, meaning | live | frontend/src/hub/sceneFrom.ts:sceneFrom | not explicitly supplied | not executed |
| 48 | spatial.panel_registry | 9/D | Semantic panel registry | live | frontend/src/hub/resolveReference.ts:resolveReference | not explicitly supplied | not executed |
| 49 | spatial.viewport_awareness | 9/D | Coordinate and viewport awareness | live | frontend/src/hub/spatial.ts:positionOf | not explicitly supplied | not executed |
| 50 | spatial.target_highlight | 9/D | Target highlighting | live | frontend/src/hub/reference.ts:referencesIn | not explicitly supplied | not executed |
| 51 | spatial.focus_transitions | 9/D | Animated focus transitions | live | frontend/src/hub/spatial.ts:focusTransition | not explicitly supplied | not executed |
| 52 | spatial.zoom_regions | 9/D | Zoom into data regions | live | frontend/src/hub/spatial.ts:readZoom | not explicitly supplied | not executed |
| 53 | spatial.layer_navigation | 9/D | Layer navigation and breadcrumbs | live | frontend/src/hub/spatial.ts:LayerStack | not explicitly supplied | not executed |
| 54 | spatial.speech_sync | 9/A | Speech references synchronised with visual focus | live | frontend/src/hub/reference.ts:spokenFocus | not explicitly supplied | not executed |
| 55 | load.dominant_placement | 10/D | Critical information receives dominant placement | live | frontend/src/hub/workspace.ts | not explicitly supplied | not executed |
| 56 | load.explained_focus | 10/D | What is being explained receives visual focus | live | frontend/src/hub/reference.ts:spokenFocus | not explicitly supplied | not executed |
| 57 | load.background_collapse | 10/D | Background information collapses into stacks or summaries | live | frontend/src/hub/layout.ts:COLLAPSE_ABOVE | not explicitly supplied | not executed |
| 58 | load.cross_surface_summary | 10/B | Summarise across surfaces and name relationships | live | frontend/src/hub/summary.ts:RELATIONS | not explicitly supplied | not executed |
| 59 | load.user_override | 10/D | User can override AI layout decisions | live | frontend/src/hub/SurfaceView.tsx | not explicitly supplied | not executed |
| 60 | agents.orchestrator | 11/C | Orchestrator — decompose, allocate, track, merge, resolve | live | ai.agent.orchestrator:decompose | ai.agent.sweep:run_orchestrated_health_sweep | not executed |
| 61 | agents.trading | 11/C | Trading agent | live | ai.departments.markets_execution | not explicitly supplied | not executed |
| 62 | agents.risk | 11/C | Risk agent with an independent challenge function | live | ai.departments.risk_compliance | not explicitly supplied | not executed |
| 63 | agents.research | 11/C | Research agent | live | ai.departments.research | not explicitly supplied | not executed |
| 64 | agents.system | 11/C | System agent — infrastructure, services, resources, failures | live | ai.departments.system_ops | not explicitly supplied | not executed |
| 65 | agents.news | 11/C | News intelligence agent | live | ai.departments.news_intelligence | not explicitly supplied | not executed |
| 66 | agents.vision | 11/C | Vision agent | live | ai.departments.vision_ops | not explicitly supplied | not executed |
| 67 | agents.voice | 11/C | Voice agent — recognition, synthesis, turn management | live | ai.departments.voice_interface | not explicitly supplied | not executed |
| 68 | agents.memory | 11/C | Memory agent — retrieval, consolidation, governance | live | ai.departments.memory_ops | not explicitly supplied | not executed |
| 69 | agents.notification | 11/C | Notification agent — severity, escalation, interruption | live | ai.departments.notification_ops | not explicitly supplied | not executed |
| 70 | agents.data | 11/C | Data agent — acquisition, validation, freshness | live | ai.departments.data_ops | not explicitly supplied | not executed |
| 71 | agents.development | 11/C | Development agent — code, debugging, architecture | live | ai.departments.platform_engineering | not explicitly supplied | not executed |
| 72 | bus.message_envelope | 12/C | Typed message — task id, correlation id, priority, status, confidence, evidence, expiry | live | ai.bus.agent_bus:AgentBus | not explicitly supplied | not executed |
| 73 | bus.pubsub | 12/C | Publish/subscribe event bus | live | ai.bus.agent_bus:AgentBus | not explicitly supplied | not executed |
| 74 | bus.lifecycle_events | 12/C | Task lifecycle events | live | ai.bus.lifecycle:TaskLifecycle | not explicitly supplied | not executed |
| 75 | bus.streaming_partials | 12/C | Streaming partial results | live | ai.bus.lifecycle:TaskLifecycle | not explicitly supplied | not executed |
| 76 | bus.cancellation | 12/C | Cancellation and timeout handling | live | ai.jobs.runner:JobRunner | not explicitly supplied | not executed |
| 77 | bus.task_graph | 12/C | Task graph rather than a sequential queue | live | ai.bus.graph:TaskGraph | not explicitly supplied | not executed |
| 78 | debate.opposing_perspectives | 13/C | Invoke opposing perspectives for high-value decisions | live | ai.debate.session:debate | not explicitly supplied | not executed |
| 79 | debate.no_forced_consensus | 13/C | Do not force artificial consensus | live | ai.debate.session:DECISIVE_RATIO | not explicitly supplied | not executed |
| 80 | debate.record_claims | 13/C | Record competing claims and evidence | live | ai.debate.session:DebateResult | not explicitly supplied | not executed |
| 81 | debate.evidence_weighting | 13/C | Weight evidence by quality and freshness | live | ai.debate.evidence:weigh | not explicitly supplied | not executed |
| 82 | debate.calibration | 13/C | Track agent calibration and historical reliability | live | ai.core.calibration:summary | not explicitly supplied | not executed |
| 83 | debate.neutral_synthesis | 13/B | Neutral synthesis step for consequential recommendations | live | ai.agent.synthesis | not explicitly supplied | not executed |
| 84 | parallel.foreground | 14/C | Foreground interactive tasks | live | ai.jobs.runner:JobRunner | not explicitly supplied | not executed |
| 85 | parallel.background | 14/C | Background monitoring tasks | live | ai.awareness.watchers | not explicitly supplied | not executed |
| 86 | parallel.scheduled | 14/C | Scheduled tasks | live | ai.evals.schedule:run_forever | not explicitly supplied | not executed |
| 87 | parallel.event_triggered | 14/C | Event-triggered tasks | live | ai.jobs.triggered:TriggeredTaskDispatcher | not explicitly supplied | not executed |
| 88 | parallel.long_running | 14/C | Long-running research jobs | live | ai.jobs.store:RedisJobStore | not explicitly supplied | not executed |
| 89 | parallel.streaming_progress | 14/C | Streaming task progress | live | ai.jobs.progress:publish | not explicitly supplied | not executed |
| 90 | parallel.budgets | 14/C | Cancellation and resource budgets | live | ai.gateway.budget:check | not explicitly supplied | not executed |
| 91 | parallel.priority_queues | 14/C | Concurrency limits and priority queues | live | ai.jobs.priority:AgeingPriorityQueue | not explicitly supplied | not executed |
| 92 | parallel.failure_isolation | 14/C | Graceful failure isolation | live | ai.jobs.runner:JobRunner | not explicitly supplied | not executed |
| 93 | reason.thesis | 15/B | State the thesis | live | ai.debate.reasoning:Reasoning | not explicitly supplied | not executed |
| 94 | reason.counter_thesis | 15/B | State the counter-thesis | live | ai.debate.reasoning:ReasoningIncomplete | not explicitly supplied | not executed |
| 95 | reason.evidence | 15/B | Show key evidence | live | ai.debate.evidence:Evidence | not explicitly supplied | not executed |
| 96 | reason.assumptions | 15/B | Identify assumptions | live | ai.debate.reasoning:Reasoning | not explicitly supplied | not executed |
| 97 | reason.missing_information | 15/B | Identify missing information | live | ai.agent.synthesis:Recommendation | not explicitly supplied | not executed |
| 98 | reason.confidence | 15/B | Calibrated confidence where possible | live | ai.debate.reasoning:Reasoning | not explicitly supplied | not executed |
| 99 | reason.what_would_change_it | 15/B | Explain what would change the conclusion | live | ai.debate.reasoning:ReasoningIncomplete | not explicitly supplied | not executed |
| 100 | reason.risk_alternatives | 15/B | Provide risk and alternative actions | live | ai.debate.reasoning:Reasoning | not explicitly supplied | not executed |
| 101 | memory.working | 16/B | Working memory for the current turn | live | ai.memory.conversation:try_remember_user_message | not explicitly supplied | not executed |
| 102 | memory.session | 16/B | Session memory | live | ai.memory.conversation:try_remember_assistant_reply | not explicitly supplied | not executed |
| 103 | memory.project | 16/B | Project memory for long-running work | live | ai.memory.store | not explicitly supplied | not executed |
| 104 | memory.long_term | 16/B | Long-term memory for approved persistent facts | live | ai.memory.governance:approve_long_term | not explicitly supplied | not executed |
| 105 | memory.episodic | 16/B | Episodic memory for significant events | live | ai.notify.service:_remember_if_significant | not explicitly supplied | not executed |
| 106 | memory.knowledge_graph | 16/B | Knowledge graph across entities, projects, tasks | live | ai.memory.graph:RELATIONS | not explicitly supplied | not executed |
| 107 | memory.provenance | 16/B | Memory provenance and timestamps | live | ai.memory.tiers:remember | not explicitly supplied | not executed |
| 108 | memory.user_controls | 16/B | User review, correction and deletion | live | ai.memory.governance:ForgetResult | not explicitly supplied | not executed |
| 109 | voice.streaming_stt | 17/A | Low-latency streaming speech recognition | live | frontend/src/hub/listening.ts:Listening | not explicitly supplied | not executed |
| 110 | voice.tts | 17/A | Speech synthesis | live | frontend/src/hooks/useVoice.ts | not explicitly supplied | not executed |
| 111 | voice.interruptible | 17/A | Interruptible responses and barge-in | live | frontend/src/hub/conversation.ts | not explicitly supplied | not executed |
| 112 | voice.push_to_talk | 17/A | Push-to-talk and optional continuous conversation | live | frontend/src/hub/listening.ts:Listening | not explicitly supplied | not executed |
| 113 | voice.wake_word | 17/A | Wake word where privacy-appropriate | live | frontend/src/hub/listening.ts:Listening | not explicitly supplied | not executed |
| 114 | voice.pronunciation | 17/A | Pronunciation dictionary for names and financial terms | live | frontend/src/hub/pronunciation.ts:PRONUNCIATIONS | not explicitly supplied | not executed |
| 115 | voice.turn_detection | 17/A | Turn detection | live | frontend/src/hub/listening.ts:Listening | not explicitly supplied | not executed |
| 116 | voice.preferences | 17/A | Adjustable speech speed and voice preference | live | frontend/src/hub/voicePrefs.ts:clampPreferences | not explicitly supplied | not executed |
| 117 | vision.scene_understanding | 18/C | Image and scene understanding | live | ai.vision.detect:interpret | not explicitly supplied | not executed |
| 118 | vision.permission_gated | 18/A | Permission-gated with visible capture indication | live | frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx | not explicitly supplied | not executed |
| 119 | vision.no_retention | 18/C | Frames are not persisted | live | api.safe_agent_platform:vision_interpret | not explicitly supplied | not executed |
| 120 | vision.gesture | 18/A | Gesture recognition | live | frontend/src/hub/handDetector.ts:HandDetector | not explicitly supplied | not executed |
| 121 | vision.pointing | 18/A | Pointing and object reference | live | frontend/src/hub/landmarks.ts:pointingPoint | not explicitly supplied | not executed |
| 122 | input.landmark_adapter | 18/A | Hand landmarks feed the gesture pipeline, or say honestly why they do not | live | frontend/src/test/hub_landmarks.test.ts | not explicitly supplied | not executed |
| 123 | input.pointer_gestures | 18/A | Pointer gestures move the plane | live | frontend/src/test/hub_pointer_input.test.tsx | not explicitly supplied | not executed |
| 124 | input.pointing_resolves | 18/A | What the operator is pointing at, against the real scene | live | frontend/src/hub/PresenceStage.tsx:pointingAt | not explicitly supplied | not executed |
| 125 | vision.attention_aware | 18/A | Optional attention-aware interaction | live | frontend/src/hub/attention.ts:attentionFrom | not explicitly supplied | not executed |
| 126 | vision.source_selection | 18/A | Screen and camera source selection | live | frontend/src/hub/visionSource.ts:selectSource | frontend/src/hub/PresenceStage.tsx:selectSource | not executed |
| 127 | vision.local_processing | 18/C | Local processing where feasible | live | frontend/src/hub/frameTriage.ts:FrameTriage | not explicitly supplied | not executed |
| 128 | vision.hard_disable | 18/A | Hard disable and permission controls | live | frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx | not explicitly supplied | not executed |
| 129 | monitor.user_watches | 19/C | User-defined watches and thresholds | live | ai.notify.policy:Watch | not explicitly supplied | not executed |
| 130 | monitor.health_watchers | 19/C | Market, system, data and agent health monitoring | live | ai.awareness.watchers | not explicitly supplied | not executed |
| 131 | monitor.severity | 19/C | Four notification severities | live | ai.notify.policy:Severity | not explicitly supplied | not executed |
| 132 | monitor.quiet_hours | 19/C | Quiet hours and sleep mode | live | ai.notify.policy:QuietHours | not explicitly supplied | not executed |
| 133 | monitor.escalation | 19/C | Escalation rules | live | ai.notify.router:Router | not explicitly supplied | not executed |
| 134 | monitor.alarm_scheduling | 19/C | Alarm scheduling | live | ai.notify.policy:Alarm | not explicitly supplied | not executed |
| 135 | monitor.wake_conditions | 19/C | User-configured wake-up conditions | live | ai.notify.policy:decide | not explicitly supplied | not executed |
| 136 | monitor.dedup | 19/C | Notification deduplication and anti-spam | live | ai.notify.router:Router | not explicitly supplied | not executed |
| 137 | monitor.explain_interruption | 19/C | Explain why an interruption occurred | live | ai.notify.policy:Decision | not explicitly supplied | not executed |
| 138 | trading.mode_awareness | 20/C | Live and paper trading awareness | live | api.safe_agent_platform | not explicitly supplied | not executed |
| 139 | trading.independent_risk | 20/C | Independent risk agent | live | ai.departments.risk_compliance | not explicitly supplied | not executed |
| 140 | trading.war_room | 20/D | Market war room generated on demand | live | frontend/src/hub/warRoom.ts:warRoomSurfaces | not explicitly supplied | not executed |
| 141 | trading.thesis_counter | 20/B | Trade thesis and counter-thesis | live | ai.debate.trade:analyse_trade | not explicitly supplied | not executed |
| 142 | trading.correlation | 20/B | News, macro, technical and microstructure correlation | live | ai.debate.correlation:correlate | not explicitly supplied | not executed |
| 143 | trading.kill_switch_awareness | 20/C | Risk limits and kill-switch awareness | live | risk.manager | not explicitly supplied | not executed |
| 144 | trading.explainability | 20/B | Explainability for AI-generated trade analysis | live | ai.debate.trade:TradeAnalysis | not explicitly supplied | not executed |
| 145 | trading.execution_permission | 20/C | Permission boundaries for live execution | live | ai.tools.bus | not explicitly supplied | not executed |
| 146 | trading.broker_status | 20/C | Broker and execution status monitoring | live | execution.oms | not explicitly supplied | not executed |
| 147 | viz.financial_charts | 21/D | Financial charts for price/time data | live | frontend/src/features/chart-bot | not explicitly supplied | not executed |
| 148 | viz.heatmap | 21/D | Heatmaps for intensity | live | frontend/src/hub/VizMarks.tsx:Heatmap | not explicitly supplied | not executed |
| 149 | viz.network_graph | 21/D | Network graphs for relationships | live | frontend/src/hub/VizMarks.tsx:NetworkGraph | not explicitly supplied | not executed |
| 150 | viz.timeline | 21/D | Timelines for chronology | live | frontend/src/hub/VizMarks.tsx:Timeline | not explicitly supplied | not executed |
| 151 | viz.distributions | 21/D | Probability distributions for uncertainty | live | frontend/src/hub/SurfaceView.tsx | not explicitly supplied | not executed |
| 152 | viz.tables | 21/D | Tables for precise comparison | live | frontend/src/hub/SurfaceView.tsx | not explicitly supplied | not executed |
| 153 | viz.scientific_3d | 21/D | 3D and scientific models where they aid understanding | live | frontend/src/hub/surface3d.ts:meshFaces | not explicitly supplied | not executed |
| 154 | viz.media_panels | 21/D | Video and image panels | live | frontend/src/hub/VizMarks.tsx:Media | not explicitly supplied | not executed |
| 155 | viz.drill_down | 21/D | Interactive drill-down | live | frontend/src/hub/SurfaceView.tsx | not explicitly supplied | not executed |
| 156 | viz.selection_intelligence | 21/D | Choose the representation that suits the information | live | frontend/src/hub/representation.ts:representationFor | not explicitly supplied | not executed |
| 157 | telemetry.host | 22/C | GPU, CPU and memory telemetry | live | ai.telemetry.host:snapshot | not explicitly supplied | not executed |
| 158 | telemetry.latency | 22/C | End-to-end latency | live | ai.gateway.client:GatewayClient | not explicitly supplied | not executed |
| 159 | telemetry.api_health | 22/C | API health | live | ai.gateway.providers | not explicitly supplied | not executed |
| 160 | telemetry.database_health | 22/C | Database health | live | core.startup_factories | not explicitly supplied | not executed |
| 161 | telemetry.queue_depth | 22/C | Queue depth | live | ai.jobs.runner:JobRunner | not explicitly supplied | not executed |
| 162 | telemetry.agent_health | 22/C | Agent health | live | ai.telemetry.agents:agent_health | not explicitly supplied | not executed |
| 163 | telemetry.model_availability | 22/C | Model availability | live | ai.gateway.breakers | not explicitly supplied | not executed |
| 164 | telemetry.data_freshness | 22/C | Data freshness | live | data_layer.orchestrator | not explicitly supplied | not executed |
| 165 | telemetry.security_events | 22/C | Security events | live | ai.telemetry.security:security_events | not explicitly supplied | not executed |
| 166 | telemetry.spend | 22/C | Cost and spend ceilings | live | ai.gateway.budget | not explicitly supplied | not executed |
| 167 | telemetry.no_decorative_values | 22/C | No fake live values in production | live | ai.telemetry.reading:Reading | not explicitly supplied | not executed |
| 168 | ui.component_registry | 23/D | Component registry for renderable surface types | live | frontend/src/hub/SurfaceView.tsx | not explicitly supplied | not executed |
| 169 | ui.schema_driven_panels | 23/D | Schema-driven panel generation | live | frontend/src/hub/panelSchema.ts:describePanel | frontend/src/hub/PresenceStage.tsx:describePanel | not executed |
| 170 | ui.layout_engine | 23/D | Layout engine independent of content | live | frontend/src/hub/layoutStrategy.ts:geometryFor | frontend/src/hub/PresenceStage.tsx:geometryFor | not executed |
| 171 | ui.animation_engine | 23/A | Animation engine independent of business logic | live | frontend/src/hub/PresenceCore.tsx | not explicitly supplied | not executed |
| 172 | ui.scene_graph | 23/D | Scene graph for spatial awareness | live | frontend/src/hub/sceneGraph.ts | not explicitly supplied | not executed |
| 173 | ui.workspace_store | 23/D | State store for workspace sessions | live | frontend/src/hub/workspaceStore.ts | not explicitly supplied | not executed |
| 174 | ui.event_streaming | 23/D | WebSocket event streaming for live updates | live | api.ws_live | not explicitly supplied | not executed |
| 175 | ui.virtualization | 23/D | Virtualisation for high-density displays | live | frontend/src/hub/virtualization.ts | not explicitly supplied | not executed |
| 176 | ui.frame_protection | 23/A | Resource-aware rendering and frame-rate protection | live | frontend/src/hub/frameBudget.ts | not explicitly supplied | not executed |
| 177 | ui.accessibility | 23/D | Accessibility and reduced-motion support | live | frontend/src/hub/panelSchema.ts:PanelA11y | frontend/src/hub/SurfaceView.tsx:PanelDescriptor | not executed |
| 178 | stack.frontend | 24/D | React/TypeScript preserved and improved | live | frontend/src/App.tsx | not explicitly supplied | not executed |
| 179 | stack.backend | 24/B | Existing FastAPI service architecture preserved | live | app.py | not explicitly supplied | not executed |
| 180 | stack.realtime | 24/D | Typed real-time transport | live | api.ws_live | not explicitly supplied | not executed |
| 181 | stack.agent_runtime | 24/C | Isolated agent workers with task contracts | live | ai.jobs.isolation:run_isolated | not explicitly supplied | not executed |
| 182 | stack.event_bus | 24/C | Event bus — Redis streams or equivalent | live | core.event_bus:EventBus | not explicitly supplied | not executed |
| 183 | stack.persistence | 24/B | Relational durable state and cache for transient | live | ai.gateway.budget_store | not explicitly supplied | not executed |
| 184 | stack.observability | 24/C | Metrics, logs, traces and audit events | live | ai.gateway.audit | not explicitly supplied | not executed |
| 185 | stack.feature_flags | 24/D | Feature flags for staged rollout | live | core.startup_factories | not explicitly supplied | not executed |
| 186 | sec.identity | 25/B | Identity and session management | live | api.auth | not explicitly supplied | not executed |
| 187 | sec.rbac | 25/B | Role and capability-based permissions | live | api.auth:require_role | not explicitly supplied | not executed |
| 188 | sec.tool_authorization | 25/C | Tool-level authorization | live | ai.tools.bus | not explicitly supplied | not executed |
| 189 | sec.confirmation_policy | 25/C | Sensitive action confirmation | live | ai.policy.roles | not explicitly supplied | not executed |
| 190 | sec.execution_controls | 25/C | Financial execution controls | live | ai.execution_shadow | not explicitly supplied | not executed |
| 191 | sec.audit_log | 25/C | Audit logging | live | ai.gateway.audit | not explicitly supplied | not executed |
| 192 | sec.secrets | 25/B | Secrets management | live | ai.guardrails.output:register_known_secret | not explicitly supplied | not executed |
| 193 | sec.rate_limiting | 25/B | Rate limiting and abuse protection | live | rate_limiting.advanced:is_allowed | not explicitly supplied | not executed |
| 194 | sec.kill_switches | 25/C | Kill switches | live | risk.manager | not explicitly supplied | not executed |
| 195 | sec.privacy_controls | 25/A | Privacy controls for memory, microphone and camera | live | ai.privacy.consent:check | not explicitly supplied | not executed |
| 196 | sec.least_privilege_agents | 25/C | Least-privilege agent credentials | live | ai.sandbox.runner | not explicitly supplied | not executed |
| 197 | perf.non_blocking | 26/B | Conversation never blocks on long-running tasks | live | ai.jobs.runner | not explicitly supplied | not executed |
| 198 | perf.stream_partials | 26/B | Stream partial results | live | ai.gateway.client:GatewayClient | not explicitly supplied | not executed |
| 199 | perf.large_workspaces | 26/D | Render large workspaces efficiently | live | frontend/src/hub/VirtualList.tsx:VirtualList | not explicitly supplied | not executed |
| 200 | perf.reduce_animation_under_load | 26/A | Pause or reduce animation under load | live | frontend/src/hub/useFrameBudget.ts:useFrameBudget | not explicitly supplied | not executed |
| 201 | perf.degraded_states | 26/D | Graceful offline and degraded states | live | frontend/src/hooks/useWebSocket.ts | not explicitly supplied | not executed |
| 202 | perf.stale_detection | 26/D | Detect stale data and say so | live | frontend/src/hooks/useWebSocket.ts | not explicitly supplied | not executed |
| 203 | perf.bounded_concurrency | 26/C | Bound agent concurrency | live | ai.jobs.runner:DEFAULT_MAX_CONCURRENT | not explicitly supplied | not executed |
| 204 | perf.no_runaway_delegation | 26/C | Prevent runaway recursive delegation | live | ai.jobs.lineage:DelegationLedger | not explicitly supplied | not executed |
| 205 | perf.latency_measurement | 26/C | Measure end-to-end latency | live | ai.gateway.audit:record_call | not explicitly supplied | not executed |
| 206 | a11y.keyboard | 27/D | Keyboard navigation | live | frontend/src/hub/useRovingFocus.ts:useRovingFocus | not explicitly supplied | not executed |
| 207 | a11y.screen_reader | 27/D | Screen-reader semantics | live | frontend/src/hub/a11yLiveRegion.ts:LiveRegionRegistry | not explicitly supplied | not executed |
| 208 | a11y.captions | 27/A | Captions and transcripts for voice | live | frontend/src/hub/PresenceCore.tsx | not explicitly supplied | not executed |
| 209 | a11y.reduced_motion | 27/A | Reduced motion mode | live | frontend/src/hub/a11yMotion.ts:motionFor | not explicitly supplied | not executed |
| 210 | a11y.high_contrast | 27/D | High contrast option | live | frontend/src/hub/useContrastMode.ts:useContrastMode | not explicitly supplied | not executed |
| 211 | a11y.responsive | 27/D | Responsive layouts | live | frontend/src/hub/a11yBreakpoints.ts:breakpointFor | not explicitly supplied | not executed |
| 212 | a11y.touch_and_mouse | 27/D | Touch and mouse support | live | frontend/src/hub/SurfaceView.tsx:affordanceVisibility | not explicitly supplied | not executed |
| 213 | a11y.focus_states | 27/D | Clear focus states | live | frontend/src/hub/a11yFocus.ts:FOCUS_RING | not explicitly supplied | not executed |
| 214 | a11y.contrast_measured | 27/D | Text contrast computed, never asserted | live | frontend/src/hub/a11yContrast.ts:contrastRatio | not explicitly supplied | not executed |
| 215 | a11y.contract_enforced | 27/D | The accessibility contract is enforced across the directory | live | frontend/src/test/hub_a11y_guard.test.ts | not explicitly supplied | not executed |
| 216 | a11y.not_colour_alone | 27/D | Never rely on colour alone for critical meaning | live | frontend/src/components/ai/GenerationWorkbench.tsx | not explicitly supplied | not executed |
| 217 | legacy.cognitive_stream | 23/D | Cognitive stream — user-facing explanation distinct from internal trace | live | frontend/src/hub/cognitiveStream.ts:CognitiveStream | frontend/src/hub/PresenceStage.tsx:CognitiveStream | not executed |
| 218 | legacy.neural_engine | 22/C | Neural engine indicator bound to real model state | live | ai.telemetry.neural:neural_engine | not explicitly supplied | not executed |
| 219 | legacy.sleep_monitor | 19/C | Sleep monitor bound to the notification policy | live | ai.notify.service:release_deferred | not explicitly supplied | not executed |
| 220 | legacy.multi_display_console | 10/D | Multi-display console | live | frontend/src/hub/displays.ts:readDisplays | not explicitly supplied | not executed |
| 221 | legacy.price_action_visualization | 21/D | Price action visualisation | live | frontend/src/features/chart-bot | not explicitly supplied | not executed |
| 222 | improve.vault | S/C | Paths no AI-originated change may modify, whatever the approval | live | ai.vault.protected:FLOOR | not explicitly supplied | not executed |
| 223 | improve.path_before_content | S/C | A protected path is refused before its content is read | live | ai.vault.protected:review | not explicitly supplied | not executed |
| 224 | improve.sandbox_target_check | S/C | The repair sandbox refuses a protected target without running anything | live | security.ai_repair_sandbox:validate_repair_for_target | not explicitly supplied | not executed |
| 225 | improve.code_walker | S/C | An agent that walks all the code, including the AI's own | live | ai.improve.walker:walk | not explicitly supplied | not executed |
| 226 | improve.finding_to_proposal | S/C | A finding becomes a proposal that two humans must approve | live | ai.improve.proposal:prepare | not explicitly supplied | not executed |
| 227 | improve.always_awake | S/C | A continuous improvement cycle with a budget, a rate limit and a kill switch | live | ai.improve.cycle:run_forever | not explicitly supplied | not executed |
| 228 | improve.honest_cycle_report | S/C | A cycle that proposed nothing says so, with the reason | live | ai.improve.cycle:CycleReport | not explicitly supplied | not executed |
| 229 | presence.page_context | P/A | The presence knows what page it is on and what is wrong with it | live | frontend/src/hub/pageContext.ts:describePage | not explicitly supplied | not executed |
| 230 | presence.dock | P/A | The presence sits where it helps and never blocks | live | frontend/src/hub/presenceDock.ts:dockFor | not explicitly supplied | not executed |
| 231 | presence.page_capabilities | P/A | What the AI may read here, and what it may request here, never merged | live | frontend/src/hub/pageCapabilities.ts:pageCapabilities | not explicitly supplied | not executed |
| 232 | presence.overlay | P/A | The presence rendered on every screen in the app | live | frontend/src/hub/PresenceAnywhere.tsx:PresenceAnywhere | not explicitly supplied | not executed |
| 233 | improve.patch_generator | S/C | A model authoring candidate patches, behind its own switch | live | ai.improve.patcher:GatewayPatcher | not explicitly supplied | not executed |

## Appendix B — Expanded requirement catalogue

These 80 requirements extend beyond the baseline assessment. Their IDs identify proposal requirements, not installed capabilities. Each must be reconciled with Appendix A and the existing backlog; deepen existing IDs where appropriate and add a new canonical capability only for a distinct missing behavior. No net-new capability total or completion percentage is asserted. Every row is PROPOSED; its current missing/partial/existing status must be established at implementation entry.

### Capability discovery and coverage

**Dependencies:** existing/upgraded registry. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-001 — Complete capability navigator | Search by domain, entity, goal, current availability and supported operation. | Every baseline ID is discoverable; denied/unavailable entries explain why; no entry falsely becomes invokable. |
| EXT-002 — Per-operation readiness | Show implementation, caller, availability, authority and proof as separate dimensions. | Unregistered handler or unavailable dependency cannot render Ready; unknown probe is explicit. |
| EXT-003 — Cross-registry reconciliation | Reconcile Hub rows, department actions, API discovery, adapters and panel bindings. | Conflicting identities are named; one canonical owner is selected; no aggregate total mixes different inventories. |
| EXT-004 — Capability lifecycle/version history | Track additions, changes, deprecation and migration of saved invocations. | A changed schema invalidates or migrates saved inputs explicitly; old result provenance remains reconstructable. |
| EXT-005 — Capability acceptance ledger | Publish workflow evidence and limitations per entry. | Evidence links include commit/environment/class; stale proof cannot silently certify changed behavior. |
### Market visualization and investigation

**Dependencies:** existing chart/data pipeline. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-006 — Multi-series market charts | Candles, volume, indicators, fills and signals share a typed time axis. | Independent payload-to-render checks preserve prices, units and timestamps; gaps do not become fabricated candles. |
| EXT-007 — Synchronized chart contexts | Link symbol, timeframe, cursor and selected interval across panels. | Link/unlink is explicit; changing one panel preserves ownership and instrument/source identity in others. |
| EXT-008 — Order-flow and liquidity displays | Show supported depth/order-flow measurements with source quality. | Missing L2 or venue coverage displays unavailable; levels and measures are not synthesized from top-of-book prices. |
| EXT-009 — Annotations and market replay | Persist annotations and replay ordered market/trade events. | Replay remains visibly historical; no replay interaction invokes a live order; saved marks restore correctly. |
| EXT-010 — Explainable chart selection | Select a candle, fill or interval to open its records and evidence. | Selected mark resolves to stable entity/time IDs; drill-down shows actual contributors or a stated gap. |
### Portfolio, accounting and execution

**Dependencies:** canonical accounting/execution owners. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-011 — Unified account/position/P&L projection | Align portfolio, positions, balances, realized/unrealized P&L and currencies. | Independent ledger/fill comparison agrees with shown values; unavailable is not zero; conversion time/source is visible. |
| EXT-012 — Order lifecycle and lineage workspace | Show parent/child orders, intents, partial fills, rejects and reconciliation. | Every status cites the authoritative order record; ambiguous submissions remain unresolved until reconciled. |
| EXT-013 — Execution-quality analysis | Show cost/slippage benchmarks, fills, latency and per-venue comparisons. | Benchmarks name their basis; insufficient sample is explicit; execution sample drill-down matches records. |
| EXT-014 — Portfolio attribution | Expose supported contributors by strategy, symbol, account and relevant factor. | Contributions reconcile to the chosen total within declared precision; unknown coverage is listed. |
| EXT-015 — Advanced order controls with capability checks | Expose only supported order types/modification actions through current handlers. | Unsupported broker/type combinations refuse; paper/live contexts remain distinct; exact authority gates remain enforced. |
### Risk, scenarios and scientific analysis

**Dependencies:** risk/model owners and governed jobs. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-016 — Risk contribution and limit utilization | Display contributors, current limits, warning/breach states and history. | Contribution and thresholds cite model/data/configuration; absent readings never imply unused risk. |
| EXT-017 — Scenario comparison workspace | Compare baseline, historical and hypothetical shocks with tracked jobs. | Inputs, versions and assumptions are pinned; comparisons align currency/time; no scenario sends an order. |
| EXT-018 — Distribution analysis | Add bins, quantiles, tail markers, samples and comparison overlays. | Resolver forwards validated distribution data; sums/units are checked; sparse or missing samples are visible. |
| EXT-019 — Interactive scientific surfaces | Connect accepted 3D types, validated grids, hover and camera controls. | Vocabulary/schema/resolver/renderer agree; grid holes remain holes; 2D/table alternative carries the same values. |
| EXT-020 — Model and inference evidence view | Show serving state, lineage, drift, validation and uncertainty. | Unapproved or stale model stays blocked; training artifact existence is not serving readiness; results cite versions. |
### Research, documents and knowledge

**Dependencies:** research/memory/artifact owners. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-021 — Evidence dossiers | Organize claims, sources, support, counterevidence and limitations. | Every material claim has provenance or an explicit inference label; generated prose is not promoted to observation. |
| EXT-022 — Structured document inspection | Support declared document formats with search, sections and annotations. | Unsupported formats are named; content extraction errors visible; original artifact remains available. |
| EXT-023 — Reproducible calculation and study view | Show inputs, methods, versions and outputs of research jobs. | Rerun uses recorded inputs or explains changed dependencies; failures retain partial evidence. |
| EXT-024 — Cross-source comparison | Compare observations with source time, coverage and disagreement. | Missing source does not count as agreement; stale/new observations are not averaged into false consensus. |
| EXT-025 — Knowledge retrieval and retention controls | Expose scoped memory/search results and expiry policy. | Operator/scope isolation proven; deletion/retention semantics visible; retrieval citations resolve to owned evidence. |
### Agents and mission supervision

**Dependencies:** existing orchestrator/AgentBus/ToolBus. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-026 — Live task dependency graph | Show actual task assignments, prerequisites and lifecycle transitions. | Failed dependency blocks dependent work; graph updates derive from tracked events; animation implies no additional work. |
| EXT-027 — Agent communication inspection | Show scoped message metadata and allowed summaries with correlation. | Cross-operator messages are inaccessible; summaries link to records; no hidden model reasoning or secrets are exposed. |
| EXT-028 — Mission deliverables and completeness | Declare expected outputs, owners and partial completion. | Succeeded requires required deliverables; missing artifact or task cannot produce a fully-complete badge. |
| EXT-029 — Intervention and cancellation semantics | Expose supported cancel/pause/resume/retry at task/mission scope. | Control capability is checked; stop request is distinct from stopped work; late outputs do not overwrite cancelled state. |
| EXT-030 — Agent capacity and spend supervision | Show measured concurrency, queued work, budget and provider delays. | Physical calls remain bounded after timeout; unknown spend remains unknown; exceeded ceilings prevent new authorized spend. |
### Observability and incident operations

**Dependencies:** existing telemetry/incident history. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-031 — Metrics/logs/traces correlation | Link measured symptom, request/job trace and relevant logs by scope/time. | Correlation preserves identifiers and time window; missing trace is visible; no unrelated records are implied causal. |
| EXT-032 — Service and dependency topology | Expose service relationships and critical dependencies. | Topology references observed/configured relationships explicitly; unavailable probe does not mark a service healthy. |
| EXT-033 — Incident investigation and response | Reuse alert-to-incident history, acknowledgement and implemented runbooks. | History-store outage differs from no incidents; actions cite handlers/authority; false resolution cannot hide ongoing failure. |
| EXT-034 — Operational event replay | Reconstruct incidents from ordered source events. | Source clock/skew and gaps visible; replay cannot mutate live state; export preserves event lineage. |
| EXT-035 — Recovery evidence dashboard | Show durable state, restore checkpoints and recovery-test results. | Actual tested environment/time retained; untested target remains unverified; a backup file is not proof of a successful restore. |
### Durable monitoring and tracking

**Dependencies:** existing watchers/triggered tasks. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-036 — Persistent watch registry | Store scoped targets, rules, lifecycle and ownership. | Watch survives supported restart or reports interruption; browser closure does not silently remove it. |
| EXT-037 — Freshness-aware watch evaluation | Evaluate only sufficient current observations and record unavailable states. | Stale/missing source cannot silently produce Normal; each evaluation cites its inputs and time. |
| EXT-038 — Alert delivery and escalation ledger | Separate condition, delivery attempts, acknowledgement and resolution. | Dedup prevents duplicates without suppressing escalation; failed delivery remains visible; operator isolation retained. |
| EXT-039 — Temporal change tracking | Show authorized entity changes, diffs and significant events. | Diff compares identified versions; missing collection is unavailable, not deletion; retained data follows scope/expiry. |
| EXT-040 — Quiet-hours and wake-condition controls | Use explicit notification policy for background attention. | Test alert shows actual configured channel behavior; urgent floors remain governed; physical wake-up claims require device evidence. |
### External integrations and operations

**Dependencies:** reviewed capability adapters/broker. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-041 — Connector availability workspace | Show installed version, credentials configured, health and authorization without exposing credentials. | Reference-only entries cannot invoke; expired/unavailable dependency is explicit; health requests remain scoped. |
| EXT-042 — Scoped external retrieval and subscriptions | Retrieve or subscribe through reviewed operations. | Denied domain/resource produces no provider call; output preserves provider/source and observation time. |
| EXT-043 — Governed external writes | Offer only individually implemented, authorized operations with clear outcomes. | Invocation parameters/requester/scope bind approval; ambiguous outcome cannot auto-retry; audit acknowledgement retained. |
| EXT-044 — Provider quota, cost and fallback controls | Track measured consumption, limits and approved fallback policies. | Fallback preserves permissions and semantics; quota unavailable is not zero; unauthorized paid work never starts. |
| EXT-045 — External artifact/data provenance | Retain data rights, origin, transformations and export constraints. | Exports honor connector policy; source is visible; hostile provider content cannot alter execution authority. |
### Images, video and visual media

**Dependencies:** new bindings on existing media renderers. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-046 — Validated media data path | Forward scoped media descriptors into image/video renderers. | Valid media reaches renderer; malformed URL/type/source is refused; empty/error/loading states are distinct. |
| EXT-047 — Image inspection and comparison | Zoom, annotate, compare versions and inspect metadata. | Annotations stay bound to correct version/coordinates; original is unchanged; metadata missing is explicit. |
| EXT-048 — Video playback and frame investigation | Seek, captions, frame timestamps and event-aligned annotations. | Displayed frame time aligns with selection; broken asset reports failure; captions do not claim transcription without evidence. |
| EXT-049 — Media generation job view | Connect actually supported image/video creation providers. | Provider job status and cost policy enforced; success requires accessible artifact; cancellation uncertainty disclosed. |
| EXT-050 — Media version/export lifecycle | Save outputs and revisions with provenance and accessible exports. | Source/result hashes and ownership preserved; failed export visible; revised output does not overwrite original silently. |
### Audio, music and conversation

**Dependencies:** candidate audio surface and supported tools. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-051 — Audio/music playback surface | Add typed assets, seek, volume, stop and metadata. | Accepted surface/resolver/player align; unsupported codec/source named; controls operate on actual playback. |
| EXT-052 — Speech/media coordination | Coordinate narration, music and video audio with operator interruption. | Stop/mute/duck behavior is explicit and testable; job execution state is not confused with playback state. |
| EXT-053 — Audio generation workflow | Expose supported synthesis/music tools as governed jobs. | No tool means unavailable; result has provider/version/provenance; budget/authority checks precede submission. |
| EXT-054 — Audio analysis and captions | Show supported transcript, timing and waveform observations. | Words/times are measured or labeled generated; noise/fidelity claims require evidence; source audio retained under policy. |
| EXT-055 — Voice interaction observability | Show listening/transcribing/submitting/responding states and mic settings where measured. | Final input submits once; abandoned capture cannot submit late; permission denial and unsupported filtering remain honest. |
### Animation and artifact construction

**Dependencies:** candidate tools/jobs, existing artifact owners. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-056 — Animation authoring contract | Describe supported scenes, objects, keyframes, duration and output format. | Inputs validate; no fabricated engine support; timeline changes produce versioned output. |
| EXT-057 — Animation preview/replay/export | Preview real rendered motion with timing and controls. | Preview matches artifact duration; failed render cannot claim completed animation; exports resolve. |
| EXT-058 — Event-driven explanatory animation | Visualize agent/job transitions from measured events. | Replay reproduces recorded transitions; reduced motion retains meaning; decorative motion never changes status. |
| EXT-059 — Structured construction workspace | Build supported diagrams, scenes, code or analytical artifacts from typed specifications. | Tool and scope are declared; outputs satisfy specification checks; unsupported construction remains a proposal. |
| EXT-060 — Sandboxed artifact validation | Inspect generated code/interactive outputs in supported isolated environments. | Preview cannot gain host authority; failed checks visible; reviewable diff precedes any production application. |
### Workspace composition and collaboration

**Dependencies:** existing workspace/store/layout. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-061 — Dock/resize and layout lock | Extend existing engine with resizable composition and explicit arrangement control. | Pinned/locked panels preserve position across updates; layout undo restores previous arrangement. |
| EXT-062 — Shared time/entity context | Link panels by selected account/entity/time while permitting unlink. | Scope changes propagate consistently; historical contexts never trigger current live actions by accident. |
| EXT-063 — Workspace/session persistence | Restore named layouts, investigations and safe references. | Restore respects schema/ownership; stale data labeled; consequential jobs are not silently replayed. |
| EXT-064 — Multi-display coordination | Coordinate supported extra displays and fallback layouts. | Unsupported API visible; display disconnect preserves work; no physical-screen claim from mocked API alone. |
| EXT-065 — Scoped collaboration and handoff | Share permitted investigations, comments and evidence without sharing private authority. | Recipients/scopes enforced; action permission is not inherited from shared layout; changes attributable. |
### Interaction, accessibility and explanation

**Dependencies:** existing UI/accessibility/presence. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-066 — Semantic command palette | Resolve supported goals into operations and panels with a preview when appropriate. | Unrecognized request does not fabricate an action; permitted tool resolution and arguments are inspectable. |
| EXT-067 — Evidence-synchronized narration | Highlight the actual panel/entity being explained. | Highlights map to real scene/entity IDs; unsupported claims remain text with limits; interrupted speech stops cleanly. |
| EXT-068 — Keyboard/touch parity | Make selection, filters, controls and drill-down usable without hover. | Focus/order stable; touch reveals mark values; traps and obscured critical controls are absent. |
| EXT-069 — Contrast and reduced-motion verification | Keep meaningful differences readable in all supported themes/motion settings. | Measured contrast checks pass; no status depends solely on color or movement; critical alerts remain legible. |
| EXT-070 — Adaptive depth with facts preserved | Offer executive, detailed, technical and teaching explanations. | Numbers, sources, uncertainty and counterevidence survive depth changes; simple phrasing does not change conclusions. |
### Performance, persistence and resilience

**Dependencies:** existing frame budgets/jobs/storage. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-071 — Measured large-workspace capacity | Benchmark panel mixes, subscriptions and rendering workload. | Report environment and p95/p99 where measured; safe limit derives from data, not declared panel count. |
| EXT-072 — Event recovery and reconciliation | Use snapshots, sequence/cursors, duplicate handling and reconnect. | Dropped/reordered/duplicate events do not corrupt final state; gaps remain visible until reconciled. |
| EXT-073 — Durable job restart semantics | Recover queued/running/partial jobs with explicit interruption rules. | Restart never changes interrupted work to success; ambiguous writes require reconciliation before retry. |
| EXT-074 — Resource-aware degradation | Reduce non-critical rendering/media/animation under pressure. | Critical risk/system state remains visible; reduced visual work does not silently terminate watches. |
| EXT-075 — Disruption and restore exercises | Test dependency outage, worker crash, storage failure and restore. | Critical-operation impact and recovery measured; fake storage cannot count as a durable successful restore. |
### Governance, quality and extensibility

**Dependencies:** existing constitution/policy/evidence. **Owner routing:** existing domain maintainer and repository owner; do not create a competing service.

| Requirement ID | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-076 — Per-operation scope and approval binding | Preserve exact requester/resource/parameters authorization. | Wrong/expired/changed/consumed approval is refused before dispatch; model cannot self-grant scope. |
| EXT-077 — Idempotency and ambiguous-outcome handling | Bind duplicate protection and reconciliation to every consequential operation. | Retry does not duplicate side effects; unknown remote outcome stays unresolved rather than failed-and-retried. |
| EXT-078 — Decision and artifact lineage | Connect observations, proposals, participants, authority and outputs. | A reviewer reconstructs the path from source to outcome; audit outage cannot masquerade as success. |
| EXT-079 — Capability admission and deprecation process | Admit extensions with owner, contracts, evidence and migration plans. | Duplicate requirements merge by provenance; proposed rows cannot become live without caller/result/display proof. |
| EXT-080 — Outcome-based quality evaluation | Evaluate accuracy, task success, latency, cost, safety and usability by workflow. | Claims name metric/sample/environment; failed or unmeasured dimensions remain visible; no aggregate completion percentage hides critical gaps. |

## Appendix C — Document verification and handoff

Source inventory: 233 unique IDs, extracted without importing/executing the capability module. Explicit consumer locators: 7. Extension requirements: 120 unique EXT IDs: 80 broad requirements in 16 families and 40 focused subrequirements in Appendix D. Current display kinds: 18. All extension rows remain proposals.

Validation for this document checks inventory equality and uniqueness, extension numbering, required sections, baseline revision, preservation of evidence boundaries, and formatting. It is a documentation check, not an application test or deployment.

Before implementation, rerun current backlog/readiness reports in the full repository environment, inspect changes since the pinned baseline, reconcile extensions into the living backlog, and follow flow-prototype review for major interaction changes. Preserve all existing completed work.

## 17. Focused depth review — added 2026-10-13

This revision retains all earlier content and adds concrete subrequirements following the owner's request for broader institutional capability and public CCTV access. It does not change the 233-entry baseline or register new production capabilities.

### 17.1 What the additional source trace establishes

| Domain | Additional inspected source | Finding and required correction to the gap description |
|---|---|---|
| Job durability | `ai/jobs/store.py`, `ai/jobs/runner.py` | Storage and restart recovery already exist; `require_durable` controls refusal when persistence is unavailable. Expand caller integration, acknowledged-state displays and recovery proof rather than claiming no durability implementation. |
| Restart semantics | Same job modules | Recovered running/queued work is represented as interrupted. Interruption reporting is not automatic resumable execution; checkpoint/replan semantics must be individually implemented. |
| Evaluation | `ai/evals/runner.py`, `ai/evals/gate.py` | Suites, publication and promotion refusal logic already exist. Missing report, stale report, critical failed cases and threshold failure are distinct gate conditions. Expand workflow evaluation and UI evidence, preserving those controls. |
| Result provenance | `ai/capabilities/results.py` | Typed provider observation/result envelopes exist. Integrate these with panel content rather than introducing a second provenance contract. |
| Sensor consent | `ai/privacy/consent.py` | Consent is separate from action authorization; missing/unreadable/revoked/expired records are refused. A third-party public stream is not local device capture and must not cause unnecessary local camera/mic prompts. |
| Public streaming | MDN streaming/WebRTC documentation | Web playback depends on protocol, codec and player path. A public page/IP is not necessarily a compatible live stream. Supported public feeds should open directly without inventing an account requirement. |
| CCTV/recorders | ONVIF Profile T and G descriptions | Streaming/events and recording/retrieval are distinct capabilities; device/client support must be checked. These references do not prove HOPEFX has an ONVIF adapter. |

No new runtime tests or external camera connections were performed. None of these readings proves deployment conformance or institutional readiness.

### 17.2 Public CCTV access policy and user flow

The owner wants the Hub to display legitimately public CCTV feeds directly. Support provider-published public feeds or embeds with no login where the provider actually offers that access. Do not require a local webcam permission for a third-party public stream. User selection of a feed still determines which content opens; it does not grant device control, recording, redistribution, or unrelated background collection.

A public camera source descriptor includes:
`camera_id, provider_id, publication_page, stream_or_embed_reference, source_class, access_class, supported_transport, codec_if_measured, is_live, source_time, measured_delay_or_unknown, health, available_operations, playback_policy, recording_policy, retention_policy`.

Proposed opening flow:
1. Resolve the chosen published feed and its source identity through an approved connector.
2. Determine public vs authenticated access and which operations are offered.
3. Select direct browser playback, provider embed, or an approved protocol gateway.
4. Show connecting, live/delayed/snapshot/historical, degraded, blocked or unavailable states with camera identity.
5. Permit stop, compatible playback controls and supported observation commands.
6. Offer recording, camera control or detection only when separately implemented and permitted.
7. Preserve source timestamps and explain reconnect gaps. A frozen last frame must not masquerade as a healthy live feed.

For owned/authorized cameras or recorders, credentials remain server-side references. ONVIF/vendor support is negotiated for each device rather than assumed from its name. Do not assume viewing implies PTZ or recording access. Source discovery is restricted to registered/provider-published sources and scoped authorized networks; this proposal does not require scanning arbitrary exposed cameras.

Streams may need a gateway. Native browser playback, HLS/DASH player support, WebRTC session setup, provider embedding and device/recorder protocols are distinct integration paths. Test the selected browser/device/protocol combination before claiming support. Graceful fallback reports what changed, including latency or snapshot-only mode.

### 17.3 Capability count and the “500-plus” question

There is no 500-capability admission criterion established by the institutional/AI frameworks inspected for this assessment. NIST AI RMF addresses governance, context mapping, measurement and management; BIS operational resilience addresses critical operations, dependencies, disruption and recovery. These are outcome disciplines, not certification by feature count.

This revision adds 40 focused subrequirements to the original 80 broad extensions, for 120 proposal requirements. It does not assert 353 unique capabilities (233+120), because requirements can deepen or compose existing entries. The final net-new capability count must come from reconciliation, ownership and admission.

Each added requirement in Appendix D names its parent broad extensions and related baseline families. A requirement is NEW only when a distinct missing user outcome needs a new canonical contract. Otherwise mark DEEPEN, CONNECT, VERIFY or COMPOSE. Unverified source coverage cannot be turned into “missing everywhere.”

### 17.4 Additional primary references

Accessed 2026-10-13:
- NIST AI RMF Core: https://airc.nist.gov/airmf-resources/airmf/5-sec-core/
- NIST AI RMF Playbook: https://www.nist.gov/itl/ai-risk-management-framework/nist-ai-rmf-playbook
- MDN streaming: https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Streaming
- MDN WebRTC: https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API
- MDN media delivery: https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Audio_and_video_delivery
- ONVIF Profile T: https://www.onvif.org/profiles/profile-t/
- ONVIF Profile G: https://www.onvif.org/profiles/profile-g/

## Appendix D — Focused additional requirements EXT-081–EXT-120

All rows are PROPOSED. NEW/DEEPEN/CONNECT/VERIFY/COMPOSE classification remains to be established from the implementation trace. References below link related requirements; they are not proof that an adapter or workflow is implemented.

### Public camera feeds

**Related requirements and baseline families:** EXT-041, EXT-046; viz.media_panels, vision.source_selection.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-081 — Public feed catalogue | Record provider-published feed/page/embed, camera identity, location metadata where published, source terms and supported access path. | Source identifies the actual provider and publication context; public viewing and recording rights are distinct. |
| EXT-082 — Direct public playback | Open compatible public streams without requesting an account or local camera permission. | A supported public stream plays from its verified source; no fabricated feed and no unnecessary getUserMedia prompt. |
| EXT-083 — Provider embed integration | Use a supported provider embed/player where a raw feed is not offered. | Embedding restriction is surfaced; provider identity retained; iframe/redirect handling does not widen application authority. |
| EXT-084 — Live versus snapshot classification | Identify live stream, periodically updated image, delayed stream, archive or unavailable feed. | Displayed freshness/delay measured where possible; unknown delay explicit; snapshot is never labeled continuous live video. |
| EXT-085 — Public feed transport adaptation | Select native/adaptive/WebRTC playback or a reviewed gateway based on actual format. | Codec/protocol incompatibility is named; fallback is tested; visible IP/page does not imply playable stream. |

### CCTV device and recorder integration

**Related requirements and baseline families:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-086 — Camera/recorder adapter lifecycle | Register approved camera/NVR/VMS adapters with declared operations, versions and credential references. | Unavailable adapter is not discovered-and-ready; secrets do not appear in URLs, panels or logs. |
| EXT-087 — Device capability negotiation | Probe actual supported stream, recording, event and control operations. | ONVIF/profile/vendor support is checked per device/version; unsupported optional function stays unavailable. |
| EXT-088 — Multi-camera live workspace | Select cameras, arrange live tiles and show per-camera identity/health. | Per-feed limits measured; failed tile explicit; selecting one stream cannot accidentally open another camera. |
| EXT-089 — PTZ and device controls | Offer pan/tilt/zoom or presets only for supported cameras and authorized operators. | View permission does not grant control; commands bind camera/operation/scope; conflicting control attempts have defined behavior. |
| EXT-090 — Recording search and playback | Search supported recorder timelines and play identified intervals. | Missing recordings distinguished from unreadable store; timezone/source-clock alignment measured; playback visibly historical. |

### Video events, retention and recovery

**Related requirements and baseline families:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-091 — Camera health and reconnect | Track connection, frame freshness, throughput and stream restarts. | Disconnected/frozen feed cannot read healthy; retries bounded; restored playback does not invent missing frames. |
| EXT-092 — Motion/tamper event ingestion | Show supported device events or separately versioned detection results. | Device observation and model inference labeled separately; duplicate event does not double-alert. |
| EXT-093 — Object/event tracking sessions | Track permitted non-identifying objects/events with temporal IDs and explicit limits. | Dropped tracks and uncertainty visible; no inferred identity or unsupported persistent cross-camera identity claim. |
| EXT-094 — Clip export and recording policy | Export permitted intervals with retention, ownership, provenance and recording permission. | Public playback does not automatically enable recording; deletion/expiry semantics tested; source interval preserved. |
| EXT-095 — Video clock and evidence alignment | Align feed events, frames, clips and alerts to source clocks. | Clock skew and unknown timing explicit; export retains original and normalized time; replay cannot mutate live event history. |

### Durable missions and workflows

**Related requirements and baseline families:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-096 — Checkpoint/restart policy | Declare whether a mission resumes from checkpoints or returns interrupted. | Use existing store/recover semantics; no queued/running record is blindly replayed into duplicate side effects. |
| EXT-097 — Durability acknowledgement view | Show configured persistence, last acknowledged revision and failure reason. | Store failure visible; in-memory substitute cannot count as restart durability; failed persistence does not claim success. |
| EXT-098 — Resource leases and worker ownership | Bind running work to worker/lease and recover orphaned work safely. | Expired lease is not completed work; concurrent recoverers cannot dispatch the same consequential step twice. |
| EXT-099 — Partial-output checkpoint lineage | Retain partial artifacts and task provenance across supported recovery. | Partial output cannot substitute for final deliverable; resumed result names checkpoint/version and lost work. |
| EXT-100 — Long-running mission intervention | Offer actually supported deadline/budget/cancel/replan operations. | Stop-request/worker-stop/remote-stop distinguished; replanning preserves completed evidence and original authority. |

### Model and agent quality evaluation

**Related requirements and baseline families:** EXT-020, EXT-080; existing ai/evals and serving owners.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-101 — Workflow-specific evaluation suites | Evaluate retrieval, reasoning summaries, tool choices, arguments and task outcomes separately. | Use existing eval runner/gate; each suite has versioned cases and actual caller rather than only a score file. |
| EXT-102 — Mandatory-case and subgroup reporting | Expose critical failures and performance across meaningful task/data groups. | Critical failure cannot be averaged away; insufficient group samples marked unmeasured; model/prompts/tool versions linked. |
| EXT-103 — Baseline/candidate comparison | Compare candidates against the same pinned inputs and evaluation conditions. | Candidate remains unpromoted; changed data/provider conditions are disclosed; comparison reproducible. |
| EXT-104 — Drift and quality-change investigation | Relate output/data drift to evidence, affected workflows and evaluation reruns. | Threshold/model/data version explicit; diagnostic inference is not proven cause; approval controls remain intact. |
| EXT-105 — Evaluation incident and rollback evidence | Show failed evaluation, serving impact, approval history and supported rollback outcomes. | Existing stale/missing-report gates preserved; rollback availability tested; a selected version is not proof serving changed. |

### Enterprise scope and collaboration

**Related requirements and baseline families:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-106 — Resource-level entitlements | Scope views, actions, streams, jobs, artifacts and exports to resources and operators. | Wrong resource/account denied at server and subscriptions; client filtering is not the authority boundary. |
| EXT-107 — Delegation and approval expiry | Delegate exact operations for bounded scope/time without self-escalation. | Expiry/revocation stops future dispatch; changed parameters/requester/resource invalidate approval; existing policy owns decision. |
| EXT-108 — Investigation handoff | Share an evidence workspace with recipient-visible scope and provenance. | Shared layout does not share credentials or action authority; recipient cannot resolve private referenced artifacts. |
| EXT-109 — Session/device access inventory | Show active authorized sessions/devices and supported revocation. | Revoked session cannot keep receiving private streams; metadata bounded and no sensitive tokens rendered. |
| EXT-110 — Audit review and export ownership | Search decisions/invocations by actor, resource, time and outcome. | Attempt, authorization, dispatch and actual outcome distinct; audit retrieval/export honors role and retention. |

### External tracking and connector lifecycle

**Related requirements and baseline families:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-111 — Declarative tracking targets | Define permitted entities, data sources, change fields, cadence and expiry. | Unsupported target/operation rejected before polling; target owner and connector scope explicit. |
| EXT-112 — Connector schema/version migration | Handle provider schema changes without silently misreading data. | Breaking shape produces visible degradation; parser version retained; stored results preserve original schema/provenance. |
| EXT-113 — Source outage and resumption | Recover subscriptions with cursor/snapshot consistency and bounded polling. | Gap/duplicate/out-of-order behavior tested; missed interval remains visible; quota limits maintained. |
| EXT-114 — Cross-source agreement policy | Compare compatible observations with freshness and coverage rules. | Incompatible symbols/units/time windows cannot become consensus; missing source is not a agreeing vote. |
| EXT-115 — Connector removal and data expiry | Stop observations and dispose of scoped retained state according to policy. | Removal stops subscriptions/jobs; shared artifacts handled explicitly; expiry/failed deletion is reported. |

### Data rights, analytical integrity and boundaries

**Related requirements and baseline families:** EXT-041..045, EXT-077..080; capability results, source/accounting owners.

| ID and proposed outcome | Required behavior | Acceptance evidence |
|---|---|---|
| EXT-116 — Data entitlement and usage metadata | Carry provider rights for viewing, retention, analysis and redistribution. | Playback/export/recording policies are distinct; public URL alone does not grant all uses. |
| EXT-117 — Result lineage and transformation trace | Link original observation, normalization, model/tool transformations and displayed result. | Model commentary cannot overwrite original measured data; unit/source/time conversion reproducible. |
| EXT-118 — Coverage/sample disclosure | Show supported universe, instruments, time coverage and sample size. | Narrow gold data cannot read universal multi-asset analytics; absent coverage and extrapolation identified. |
| EXT-119 — Critical dependency concentration view | Expose reliance on providers, services, storage and worker pools. | Configured and observed topology labeled separately; outage tests show actual affected workflows and recovery limits. |
| EXT-120 — Capability count reconciliation report | Count canonical capabilities, requirement extensions, operations and workflow proof separately. | All 233 preserved; overlapping requirements reference existing IDs; no 500-minimum or invented completed-total assertion. |

### Revision validation

All 233 baseline IDs and EXT-001–EXT-080 are retained. EXT-081–EXT-120 add detail with parent references and acceptance evidence. No feature is marked completed by this document revision. Added source checks are static and no runtime/external camera access was performed.
