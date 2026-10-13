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
- 160 numbered extension requirements in Appendices B, D and H, including both deeper existing behavior and candidate new capability families.
- Shared contracts, representative flows, acceptance criteria, verification requirements, dependencies, phased delivery, and per-capability MUST contracts in Appendices E/F/H.
- No assertion that 160 requirements are 160 net-new registry capabilities. Reconciliation against existing IDs is mandatory before any total changes.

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

## 18. Mandatory per-capability implementation contracts — owner direction

The owner requires capabilities the AI can actually use, not aspirational labels. Every baseline entry and extension therefore has a normative contract below. MUST denotes the implementation obligation; it does not certify that the current code fulfills it.

### 18.1 Shared contract obligations

Each contract MUST be reachable through its real production flow. Operational capabilities MUST have implemented tool/job/connector handlers where execution is required. Supporting capabilities (layout, privacy, accessibility, policies, architecture) MUST produce observable behavior and inspectable state the AI can use; they are not permissions for the AI to disable protections.

For every contract the implementation MUST provide:
- A validated input boundary with actual field types, constraints, defaults and owner/resource binding.
- Current availability and authority, independent from advertised/declaration status.
- Real result/state through the shared envelope, with provenance, time, revision and output references.
- Appropriate display and interaction through the existing Hub/workspace.
- Distinct validation/refusal/unavailable/partial/failed/interrupted/cancelled/succeeded states as applicable.
- Actual caller, unit/integration/browser evidence, negative controls and truthful limits.
- Version, domain owner, lifecycle and recovery semantics; no duplicate registry/runner/policy owner.

The context/output fields named in each contract below are required semantic inputs/outputs, not a claim that today's endpoint already accepts those exact fields. Bind them to reviewed actual schemas before implementation. Do not invent endpoint URLs or tool names and pretend they are registered.

An operator goal or system event can trigger the domain behavior; an AI capability inspection MUST expose status/results/evidence without granting execution. An operation may be denied or unavailable at runtime; the capability MUST communicate that result instead of faking success. Invocation eligibility does not mean successful execution.

Completeness is tested through the actual caller-to-handler-to-result-to-display path. File/symbol resolution alone cannot satisfy a contract. In the evidence ledger these contracts begin UNVERIFIED; subsequent commits attach real proof. Existing working behavior must be retained while gaps are completed.

### 18.2 Per-entry ownership and proof

Use the existing domain owner identified by source/constitution. The continuing agent MUST assign a named responsible implementation maintainer in the living backlog before work, without fabricating a current owner. Requirement references and aliases MUST survive consolidation.

For each acceptance check below: a valid positive control MUST succeed; inject the named failure/unsupported case in a disposable environment and prove the control detects it; drive the relevant actual user/system flow; attach environment, commit, observations and limitations. No completed feature count may include an unverified proposed contract.

### 18.3 Input/output profiles

Every baseline contract references a required semantic profile below. Its title and source context specialize that profile; the actual implementation MUST publish its exact validated schema and result fields. Profiles do not invent current endpoint signatures.

| Profile (specification section) | Required inputs | Required outputs |
|---|---|---|
| 4 | actor, scope, capability/domain, current route/task, dependency observations | derived layer/discovery/readiness state and reasons |
| 5 | operator/session/task, question, explanation register, interrupt event | context-grounded reply/state, evidence, uncertainty and interruption outcome |
| 6 | requested mode, current alert state, viewport and density preference | actual selected mode/layout/depth and preserved facts |
| 7 | presence state, approved artwork/representation, measured speech/scene, motion preference | rendered presence/state/caption with measurement flags |
| 8 | surface requests with meaning/priority/data, viewport, existing workspace, capacity | opened/updated/focused/pinned/restored surfaces and arrangement outcome |
| 9 | scene panels, measured geometry, entity/reference selection, layer trail | resolved panel/entity, position, selected layer and navigation state |
| 10 | task/alert importance, current narration, panels, measured display support | placement/focus/collapse/split/merge result and fallback reason |
| 11 | goal, reviewed tools, tasks/dependencies, assigned department, operator, budget/deadline | tracked plan, assignments, actual tool observations, partial/final deliverables |
| 12 | typed message/event, sender/recipient/operator, correlation, priority, confidence, expiry | delivery/lifecycle state, bounded partial observations and accountable failure |
| 13 | question, competing claims, evidence references, confidence and resource budget | supported thesis/counter-thesis, disagreements, synthesis and limits |
| 14 | task request/trigger/schedule, scope, priority, deadline, worker/store status | queued/running/partial/terminal state, outputs, durability and recovery |
| 15 | claim/question, actual observations, supporting and opposing evidence, explanation register | structured explanation with evidence, uncertainty, counterargument and next step |
| 16 | operator/project/session/dept, memory tier, key/query, retention/consent | scoped memory write/read/expiry/deletion outcome and durability status |
| 17 | speech/text/media event, microphone consent, language/provider state, stop/mute | listening/transcript/response/audio/caption state with measured settings |
| 18 | consented supplied frame/source, gesture landmarks, viewport, source permissions | grounded scene/gesture/source result, preview/capture state and quality |
| 19 | scoped watch/target, fresh observation, threshold, severity, delivery/quiet policy | evaluation, alert/delivery/acknowledgement/escalation and recovery state |
| 20 | paper/live context, account/instrument, order/proposal, market/risk observations | awareness/risk/proposal/shadow/decision result with authoritative lineage |
| 21 | typed series/rows/media/grid/entities/events with sources, units and time | accurate visualization, text alternative, selection and source drill-down |
| 22 | actual host/service/queue/agent/model/data/security/cost observation and time | measurement with units, source, freshness, missing state and history |
| 23 | validated surface descriptors, layout/scene/context, events and frame constraints | generated panels/geometry/store/stream state and accessible transitions |
| 24 | current stack/service/worker/storage/event setup, task contract and operator scope | usable integration path, actual readiness, persistence/isolation evidence and limits |
| 25 | authenticated identity, resource, operation/arguments, approval/scope/consent | permission/refusal/audit/retention/isolation outcome from authoritative gate |
| 26 | measured device/server load, panel/job mix, source age, concurrency and deadline | latency/partial/backpressure/degraded/stale/capacity outcome with observations |
| 27 | keyboard/touch/screen-reader interaction, contrast/motion settings, content/state | usable controls, focus, labels/captions/text alternatives and feedback |
| S | finding/path/evidence, reviewed candidate, protected-path/approval/budget state | inspection/proposal/validation/cycle report and explicit permitted next step |
| P | authenticated page route, actual landmarks, measured scene, scoped app catalogue | page awareness, nonblocking presence placement and allowed read/action availability |

## Appendix E — Mandatory baseline contracts (233 entries)

Each heading retains its existing registry ID and title. Source notes preserve implementation context verbatim in substance and are not independent proof. Contract field profiles follow specification sections. Every entry begins with workflow completion UNVERIFIED for this assessment, irrespective of its registry declaration.

### CAP — arch.layer_a.presence — Presence layer — identity, voice, animation, spatial state

- **MUST deliver:** Presence layer — identity, voice, animation, spatial state. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** derived architectural layer; inspect layer_state and constituent entries; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — arch.layer_b.intelligence — Intelligence layer — conversation, planning, reasoning, memory

- **MUST deliver:** Intelligence layer — conversation, planning, reasoning, memory. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.agent.loop; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Agentic loop and synthesis stage are built and tested, and now called: ai/agent/sweep.py runs it as a scheduled read-only health sweep, registered as init_ai_agent_sweep. Until that existed the loop had no caller outside its own tests — which this row could not show, because verify() asks whether the evidence resolves, not whether it runs.

### CAP — arch.layer_c.workforce — Workforce layer — concurrent specialist agents

- **MUST deliver:** Workforce layer — concurrent specialist agents. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Four of twelve agents exist as departments.

### CAP — arch.layer_d.environment — Environment layer — the dynamic workspace

- **MUST deliver:** Environment layer — the dynamic workspace. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** derived architectural layer; inspect layer_state and constituent entries; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — arch.app_is_visible_to_the_ai — The application describes itself to the AI, derived from the live route table

- **MUST deliver:** The application describes itself to the AI, derived from the live route table. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.hub.app_surface:describe_app; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** 2,234 capabilities across 88 areas, walked with iter_api_routes. A hand-kept list would be wrong within a day and wrong in the direction nobody notices.

### CAP — arch.discovery_is_not_capability — Seeing an endpoint does not make it callable — visible and invokable are two numbers

- **MUST deliver:** Seeing an endpoint does not make it callable — visible and invokable are two numbers. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.hub.app_surface:AppSurface; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** All 968 writes are visible and unreachable; the bus carries 17 tools, none of them an HTTP route. Merging the two counts is how a map becomes a menu.

### CAP — arch.platform_context_reaches_the_planner — The catalogue reaches the place a decision is made, not only an endpoint

- **MUST deliver:** The catalogue reaches the place a decision is made, not only an endpoint. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 4 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** a changed or missing constituent changes the roll-up; visibility never grants invocation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.agent.loop:_platform_context; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** LoopContext.platform_context, bounded to 12 rows and kept a separate field from `permitted` so a planner that confuses them is refused.

### CAP — core.context_across_tasks — Maintain conversation context across active tasks

- **MUST deliver:** Maintain conversation context across active tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.core.context:describe; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Written by the job runner itself, so the conversation knows what is running without anybody remembering to tell it. Finished work stays referable — "how did it go?" arrives after the job ends. Per operator, and bounded so a week-long session does not bury the question in old tasks.

### CAP — core.interruptible_speech — Permit interruption while speaking

- **MUST deliver:** Permit interruption while speaking. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/conversation.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Barge-in cancels synthesis immediately.

### CAP — core.adaptive_depth — Adapt explanation depth without changing the intelligence

- **MUST deliver:** Adapt explanation depth without changing the intelligence. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.core.depth:explain; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Five registers. Every number, the counter-thesis and what would change the conclusion survive all of them, asserted by rendering each and looking for all three: a shorter version missing one is a different argument, and the reader who asked for shorter cannot tell.

### CAP — core.states_uncertainty — State uncertainty honestly

- **MUST deliver:** State uncertainty honestly. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.core.calibration:assess; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A confidence nobody has checked is reported as unchecked, with the sample size — not as a rate. Twenty resolved predictions in a band before any figure is claimed. Calibration annotates a stated confidence and never rewrites one: the author put their name to it.

### CAP — core.challenges_assumptions — Challenge weak assumptions and present counterarguments

- **MUST deliver:** Challenge weak assumptions and present counterarguments. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.core.challenger:challenge; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** States the counterargument, not the flaw — a Challenge whose text is under thirty characters fails at construction. Allowed to find nothing: a challenger that always fires is one nobody reads. Surfaced in the proposal body a human reads, not behind a link.

### CAP — core.no_false_completion — Never claim work is complete that is not

- **MUST deliver:** Never claim work is complete that is not. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 5 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong context, missing evidence and interrupted turns cannot yield confident completion. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:TERMINAL_STATES; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Job state is derived from the work, never asserted ahead of it.

### CAP — modes.registry — Presentation mode registry

- **MUST deliver:** Presentation mode registry. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:MODES; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Ten modes, each with a greeting, layout, depth, density and accent. A mode nobody can ask for is a mode that does not exist — every one is reachable by phrase, asserted.

### CAP — modes.professional_core — Default professional core mode

- **MUST deliver:** Default professional core mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:professional_core; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.market_analyst — Market analyst mode

- **MUST deliver:** Market analyst mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:market_analyst; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.research_scientist — Research scientist mode

- **MUST deliver:** Research scientist mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:research_scientist; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.engineering — Engineering / developer mode

- **MUST deliver:** Engineering / developer mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:engineering; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.teaching — Teaching mode

- **MUST deliver:** Teaching mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:teaching; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.executive_briefing — Executive briefing mode

- **MUST deliver:** Executive briefing mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:executive_briefing; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.mission_control — High-density mission control mode

- **MUST deliver:** High-density mission control mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:mission_control; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.minimal_focus — Minimal focus mode

- **MUST deliver:** Minimal focus mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:minimal_focus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — modes.emergency — Emergency / critical alert mode

- **MUST deliver:** Emergency / critical alert mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:emergency; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Promoted over any chosen mode whenever the presence is alerting. A mode is a preference; an alert is a fact.

### CAP — modes.child_simple — Child-simple explanation mode

- **MUST deliver:** Child-simple explanation mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 6 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every declared mode is reachable; critical alerts override presentation preferences; facts remain unchanged. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/modes.ts:child_simple; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Same digits, ordinary words. Asserted across all ten registers: a mode that rounded a drawdown to suit its register would be a mode that lies.

### CAP — presence.head — Professional holographic head as the default presence

- **MUST deliver:** Professional holographic head as the default presence. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/PresenceCore.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Drawn inside the rings, not instead of them — the rings carry measurements and a face replacing them would be decoration replacing data. Abstract rather than rendered: a human face here reads as a mascot.

### CAP — presence.stage — Holographic stage — orbital rings, scan-line, projection glow

- **MUST deliver:** Holographic stage — orbital rings, scan-line, projection glow. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/index.css; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Two counter-rotating rings, scan-line and 3D perspective exist.

### CAP — presence.reduced_motion — Reduced-motion alternative for the stage

- **MUST deliver:** Reduced-motion alternative for the stage. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/index.css; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** prefers-reduced-motion guard is present.

### CAP — presence.idle_attention — Natural idle movement and attention states

- **MUST deliver:** Natural idle movement and attention states. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/attention.ts:idleMotion; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The attention tracking this row was waiting for. Still when the operator is genuinely away — animating to an empty room is wasted frames — breathing when they are present, and breathing when attention is UNKNOWN, because a presence that goes still on unknown looks broken rather than tactful on every browser that does not report visibility. Reduced motion stops it entirely, as a floor rather than a weight.

### CAP — presence.animation_states — Listening, thinking, working, speaking, explaining, alerting

- **MUST deliver:** Listening, thinking, working, speaking, explaining, alerting. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/presence.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Eight states, derived from real inputs, each with a reason.

### CAP — presence.lip_sync — Lip synchronisation where the voice pipeline supports it

- **MUST deliver:** Lip synchronisation where the voice pipeline supports it. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/head.ts:mouthFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Driven by the character actually being spoken, from a real engine index. Unmeasured holds a steady shape and reports measured=false; a sine wave would play identically for a word and a briefing, and keep playing after synthesis died.

### CAP — presence.particle_field — Particle field, used with restraint

- **MUST deliver:** Particle field, used with restraint. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/head.ts:particleField; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Restraint enforced in code, not left to the drawing: none under reduced motion, none when offline, and the count tracks measured intensity so a quiet system looks quiet.

### CAP — presence.spatial_movement — Move toward the panel being discussed

- **MUST deliver:** Move toward the panel being discussed. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/head.ts:headOffset; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A small lean, capped at 6% of the core — a presence that slides across the screen takes the eye off the panel it is pointing at. Zero under reduced motion.

### CAP — presence.gestures — Pointing, highlighting and gesture overlays

- **MUST deliver:** Pointing, highlighting and gesture overlays. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/head.ts:gazeToward; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Eyes track the panel and a dashed ray points to it — only from a measured rect. An unmeasured one yields null and no gesture at all, rather than a confident point at the origin.

### CAP — presence.multi_projection — Minimise, reposition, or split into multiple projections

- **MUST deliver:** Minimise, reposition, or split into multiple projections. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/projection.ts:splitProjection; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Split capped at three — six talking heads is a worse screen than one presence that turns. Minimised is small, never gone: the presence is where the alert state is shown.

### CAP — presence.transformations — Contextual transformation into scientific representations

- **MUST deliver:** Contextual transformation into scientific representations. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/projection.ts:representationFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Only when the representation IS the subject. Schematic, not plotted: a half-size unlabelled copy of the distribution beside the real one is two charts disagreeing about which is authoritative.

### CAP — presence.xr_abstraction — Renderer abstraction for 3D, AR, VR and holographic output

- **MUST deliver:** Renderer abstraction for 3D, AR, VR and holographic output. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 7 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** each state reflects real input; unmeasured lips/gaze do not claim measured animation; exact-head decision retained. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/projection.ts:selectRenderer; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The abstraction is the deliverable; only canvas2d is implemented and availableRenderers() says so. Asking for webxr returns canvas2d with fellBack=true and a reason — never a silent fall-back that would let a deployment believe it was in VR.

### CAP — workspace.engine — Generate, update, rearrange and remove surfaces from intent

- **MUST deliver:** Generate, update, rearrange and remove surfaces from intent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/workspace.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Opens, updates, reorders and removes surfaces from intent.

### CAP — workspace.surface_types — Charts, images, video, documents, tables, maps, terminals, code, camera, news, research, simulations

- **MUST deliver:** Charts, images, video, documents, tables, maps, terminals, code, camera, news, research, simulations. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx:RENDERED_KINDS; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Ten of §8's twelve render. The blocker was not a missing renderer: surfaceData's default branch DISCARDED caller-supplied data, so an AI opening a document surface with the document in it got 'nothing is connected to a document surface yet'. Content is now passed through with every shape checked, because data reaches there from a model and a string where rows belong crashes a panel and takes the plane with it. camera draws its consent state rather than 'cannot draw a camera' — §25 already knew the answer. map and simulation stay unrendered and UNRENDERED_KINDS asserts it: there is no tile source and no simulator, and a map drawn from nothing is read as a map.

### CAP — workspace.concurrent_surfaces — 1-20+ concurrent surfaces subject to device capacity

- **MUST deliver:** 1-20+ concurrent surfaces subject to device capacity. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/workspace.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Bounded, with least-important eviction.

### CAP — workspace.priority_tiers — Critical, primary, secondary, background, on-demand tiers

- **MUST deliver:** Critical, primary, secondary, background, on-demand tiers. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/layout.ts:SPAN_BY_PRIORITY; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** place() sizes every panel from its tier and collapses only the background and on-demand ones, and PresenceStage calls it on every render. Proven by execution rather than by reading: hub_a11y_reaches_the_plane.test.tsx renders eight surfaces and drives the collapsed stack the tiers produce. The previous note said nothing ranks by them, and pointed at the Python constant — the half of the contract with no ranker behind it.

### CAP — workspace.auto_layout — Choose layout from task, viewport, object count and attention

- **MUST deliver:** Choose layout from task, viewport, object count and attention. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/layout.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** suggestLayout reads focus and object count; place() collapses to one column below 640px and floors spans at half width below 1024px.

### CAP — workspace.pinning — Pin a surface so it stays visible

- **MUST deliver:** Pin a surface so it stays visible. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/workspace.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Pinned surfaces survive clear and are never evicted.

### CAP — workspace.layouts — Focus, compare, split, timeline, war-room, presentation layouts

- **MUST deliver:** Focus, compare, split, timeline, war-room, presentation layouts. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/layout.ts:LAYOUTS; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** All six plus auto. Named by voice or text through readLayout; the rendered grid column is asserted, not just the placement function.

### CAP — workspace.nl_commands — Natural-language workspace commands

- **MUST deliver:** Natural-language workspace commands. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/intent.ts; consumer: frontend/src/components/ai/PresencePanel.tsx:readIntent. Workflow proof here: UNVERIFIED.
- **Existing source context:** Local, instant, deterministic; unrecognised falls through.

### CAP — workspace.history_snapshots — Workspace history and named snapshots

- **MUST deliver:** Workspace history and named snapshots. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/history.ts:SnapshotStore; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** §8's own example command. "Yesterday" resolves to a snapshot taken yesterday, or nothing — never the newest one instead. Automatic capture once a minute so the command has something to find.

### CAP — workspace.graceful_degrade — Degrade on small devices rather than failing

- **MUST deliver:** Degrade on small devices rather than failing. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 8 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** accepted content renders; invalid kind/data rejected; duplicates update; capacity and restore failures explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/history.ts:capacityFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Four surfaces below 640px, eight below 1024px, twelve above. Applied on rotation, not only at mount.

### CAP — spatial.scene_model — Scene model — identity, position, size, z-order, content, meaning

- **MUST deliver:** Scene model — identity, position, size, z-order, content, meaning. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/sceneFrom.ts:sceneFrom; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** PresenceStage populates it from the same measurement pass that produces the spoken positions. It was already reading every rectangle and discarding it, so sceneGraph.ts — built in Phase D1 — was constructed in zero production modules and answered every question with a throw. z comes from paint order; a rectangle with no area is dropped rather than placed at the origin, where it would win 'the panel on the far left' while not being on screen.

### CAP — spatial.panel_registry — Semantic panel registry

- **MUST deliver:** Semantic panel registry. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/resolveReference.ts:resolveReference; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Meaning first, then the scene. It fixed a real defect: workspace.resolve returns null for 'the one on the right' and that null went into workspace.focus(null), so asking for a panel by its position unfocused everything and said nothing. Four refusals, each with its own reason, because the operator's next move differs; and a direction with nothing in it never wraps round.

### CAP — spatial.viewport_awareness — Coordinate and viewport awareness

- **MUST deliver:** Coordinate and viewport awareness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/spatial.ts:positionOf; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Measured from a real DOMRect, never derived from the grid the layout asked for. A zero or unmeasured rect yields null and no position is claimed — a wrong corner points the operator at the wrong screen.

### CAP — spatial.target_highlight — Target highlighting

- **MUST deliver:** Target highlighting. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/reference.ts:referencesIn; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The panel the AI is describing takes a distinct border, an aria-current and the words "speaking about" — colour is never the only indicator. Whole-word matching only.

### CAP — spatial.focus_transitions — Animated focus transitions

- **MUST deliver:** Animated focus transitions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/spatial.ts:focusTransition; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Transform and opacity only, 200ms, and removed outright rather than shortened under prefers-reduced-motion. Asserted by test, both.

### CAP — spatial.zoom_regions — Zoom into data regions

- **MUST deliver:** Zoom into data regions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/spatial.ts:readZoom; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Applied to the series, not just the drawing, and dropped when you navigate out of the layer — a chart still showing a sliced range after you left that view is lying about its range.

### CAP — spatial.layer_navigation — Layer navigation and breadcrumbs

- **MUST deliver:** Layer navigation and breadcrumbs. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/spatial.ts:LayerStack; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Shown only when there is somewhere to go back to. Breadcrumbs for closed surfaces are pruned rather than left navigating nowhere.

### CAP — spatial.speech_sync — Speech references synchronised with visual focus

- **MUST deliver:** Speech references synchronised with visual focus. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 9 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** ambiguous/unmeasured references do not point confidently at wrong objects; return preserves prior context. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/reference.ts:spokenFocus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Driven by a measurement — an audio element's playback position or a Web Speech boundary charIndex. Unmeasured is null, and null highlights the whole utterance rather than stepping from a timer that would drift.

### CAP — load.dominant_placement — Critical information receives dominant placement

- **MUST deliver:** Critical information receives dominant placement. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/workspace.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Critical spans 12 of 12; background spans 3.

### CAP — load.explained_focus — What is being explained receives visual focus

- **MUST deliver:** What is being explained receives visual focus. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/reference.ts:spokenFocus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** AI attention is a separate signal from operator focus; merging them would make the AI mentioning a panel read as the operator selecting it.

### CAP — load.background_collapse — Background information collapses into stacks or summaries

- **MUST deliver:** Background information collapses into stacks or summaries. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/layout.ts:COLLAPSE_ABOVE; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Past five surfaces the background tier folds into a named, clickable stack. Collapsed is not hidden — a panel whose name you cannot see is one you cannot get back. Never a pinned or focused surface.

### CAP — load.cross_surface_summary — Summarise across surfaces and name relationships

- **MUST deliver:** Summarise across surfaces and name relationships. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/summary.ts:RELATIONS; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Relationships are declared and tested, not inferred: an unlisted pair produces silence rather than a plausible sentence. Describes the screen, never the account — asserted by a forbidden-phrase test.

### CAP — load.user_override — User can override AI layout decisions

- **MUST deliver:** User can override AI layout decisions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Close and pin on every surface.

### CAP — agents.orchestrator — Orchestrator — decompose, allocate, track, merge, resolve

- **MUST deliver:** Orchestrator — decompose, allocate, track, merge, resolve. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.agent.orchestrator:decompose; consumer: ai.agent.sweep:run_orchestrated_health_sweep. Workflow proof here: UNVERIFIED.
- **Existing source context:** Executes a TaskGraph rather than re-implementing ordering — a second scheduler beside the graph is how the graph stops being the thing that decides, and a test parses this module for any sorting of its own. Decomposition is DECLARED: turning a question into steps is a planner's paid model call, and keeping it out makes the graph deterministic. Allocation NAMES what it could not place — an unknown department, an unimplemented action, or one that is not read-only — because a step dropped from the plan reads exactly like a step that ran and returned nothing. merge() reports which tasks answered nothing separately from what the others answered. A conflict goes to ai/debate/session.py and is never averaged: averaging two opposite conclusions produces a number nobody argued for, and cannot express UNRESOLVED. Production execution is now ai.agent.runtime, reached by the scheduled health sweep; graph-ready read-only tasks cross ToolBus and publish lifecycle states over AgentBus.

### CAP — agents.trading — Trading agent

- **MUST deliver:** Trading agent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.markets_execution; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — agents.risk — Risk agent with an independent challenge function

- **MUST deliver:** Risk agent with an independent challenge function. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.risk_compliance; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — agents.research — Research agent

- **MUST deliver:** Research agent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.research; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — agents.system — System agent — infrastructure, services, resources, failures

- **MUST deliver:** System agent — infrastructure, services, resources, failures. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.system_ops; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Three READ_ONLY actions over measurements §22 already produced and no agent could reach. Readings pass through with their measured flag intact rather than flattened into bare numbers — flattening is how an unset gauge reads back 0.0 and the machine reports itself idle. There is no restart, scale or kill: a struggling machine is exactly when an agent acting on its own initiative does the most damage.

### CAP — agents.news — News intelligence agent

- **MUST deliver:** News intelligence agent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.news_intelligence; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Headlines and geopolitical severity, both delegated. A handler that scored a headline itself would be a sentiment number no feed produced.

### CAP — agents.vision — Vision agent

- **MUST deliver:** Vision agent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.vision_ops; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** It can be SHOWN a picture and cannot go and take one. describe_image takes images as an argument, checks §25 camera consent BEFORE the pixels are read, and has no path to a capture API — asserted by parsing the module, not promised in a docstring. A camera opened mid-loop on a trading desk is a different act from interpreting a frame somebody handed over.

### CAP — agents.voice — Voice agent — recognition, synthesis, turn management

- **MUST deliver:** Voice agent — recognition, synthesis, turn management. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.voice_interface; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Reports whether a provider key is set, never its value — an agent result lands in memory and is fenced back into a model. Read-only: it cannot speak, because a system that can talk to somebody who did not ask it to is a different risk tier.

### CAP — agents.memory — Memory agent — retrieval, consolidation, governance

- **MUST deliver:** Memory agent — retrieval, consolidation, governance. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.memory_ops; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** It reads and it may not forget. §16's right to be forgotten is the operator's, and an agent holding it is a memory hole with a permission tier — a model deciding mid-loop that some history is no longer relevant, erasing it, and leaving the person whose history it was with no way to know. describe_retention names the route to erasure and does not take it; the module calls nothing that erases or edits, asserted by parsing it. Recall is keyed by operator, not filtered — the P0 in ai/jobs/runner.py with a longer memory.

### CAP — agents.notification — Notification agent — severity, escalation, interruption

- **MUST deliver:** Notification agent — severity, escalation, interruption. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.notification_ops; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The dry run calls decide(), never route() or submit() — so asking "what would happen to this?" cannot deliver it, spend the rate budget, or write the deduplication record that would silence the real one.

### CAP — agents.data — Data agent — acquisition, validation, freshness

- **MUST deliver:** Data agent — acquisition, validation, freshness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.data_ops; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** An unavailable reading carries no reading at all. Of the four agents added here this is the one where inventing an answer does concrete harm: a freshness figure nobody measured reports a dead feed as live.

### CAP — agents.development — Development agent — code, debugging, architecture

- **MUST deliver:** Development agent — code, debugging, architecture. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 11 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unassignable work refuses; permissions apply per tool; missing deliverable prevents complete. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.platform_engineering; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** scan_secrets, run_tests, check_broken_imports and propose_fix — code, debugging and architecture. This row and agents.system both pointed at this one module; the System agent's own remit (infrastructure, services, resources, failures) has no agent, and is planned again.

### CAP — bus.message_envelope — Typed message — task id, correlation id, priority, status, confidence, evidence, expiry

- **MUST deliver:** Typed message — task id, correlation id, priority, status, confidence, evidence, expiry. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.bus.agent_bus:AgentBus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The bus carries THIS type and refuses a dict, so a second untyped envelope cannot grow beside the typed one.

### CAP — bus.pubsub — Publish/subscribe event bus

- **MUST deliver:** Publish/subscribe event bus. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.bus.agent_bus:AgentBus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Operator-scoped by dictionary key rather than by filter, so a lookup that forgets the scope finds nothing rather than everything. It cannot invoke a tool: ai/bus imports nothing from ai/tools, asserted by AST rather than by grep, so publishing is not a second execution path around the permission registry and the invariants.

### CAP — bus.lifecycle_events — Task lifecycle events

- **MUST deliver:** Task lifecycle events. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.bus.lifecycle:TaskLifecycle; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Terminal is terminal, and an illegal transition raises rather than logging: two contradictory reports would leave the displayed state decided by delivery order. A queued task cannot report succeeded — an outcome for work that never ran is invented, not observed.

### CAP — bus.streaming_partials — Streaming partial results

- **MUST deliver:** Streaming partial results. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.bus.lifecycle:TaskLifecycle; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** TaskLifecycle.partial. Numbered from 1, so a consumer can see 1, 2, 4 and say so instead of concatenating text that is missing a piece and looking complete.

### CAP — bus.cancellation — Cancellation and timeout handling

- **MUST deliver:** Cancellation and timeout handling. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:JobRunner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Deadlines, cancellation and reaping are built.

### CAP — bus.task_graph — Task graph rather than a sequential queue

- **MUST deliver:** Task graph rather than a sequential queue. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 12 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** wrong scope/expired/malformed messages refused; duplicate and missing deliveries are handled. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.bus.graph:TaskGraph; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A cycle is refused by add(), which is the last moment at which nothing has run yet; detecting one at schedule time means the first task in it already executed. A failed dependency blocks its dependents and names what blocked them, rather than dropping them from the report where they would read as succeeded.

### CAP — debate.opposing_perspectives — Invoke opposing perspectives for high-value decisions

- **MUST deliver:** Invoke opposing perspectives for high-value decisions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.session:debate; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A single stance is refused as a debate: dressing one position as a debate implies an opposing view was sought and found wanting.

### CAP — debate.no_forced_consensus — Do not force artificial consensus

- **MUST deliver:** Do not force artificial consensus. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.session:DECISIVE_RATIO; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** UNRESOLVED is a distinct outcome, not a weaker verdict. Sides within 1.5x have not been separated by the evidence, and calling that a resolution is artificial consensus wearing a decimal point.

### CAP — debate.record_claims — Record competing claims and evidence

- **MUST deliver:** Record competing claims and evidence. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.session:DebateResult; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Every position keeps its evidence, its weight, and whether that evidence was stale. An unsupported dissent is recorded, not dropped.

### CAP — debate.evidence_weighting — Weight evidence by quality and freshness

- **MUST deliver:** Weight evidence by quality and freshness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.evidence:weigh; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Measured outranks recalled by 8x, so repetition is no substitute for sourcing. Stale is downweighted and marked, never dropped; an absent timestamp is unmeasured, never treated as fresh.

### CAP — debate.calibration — Track agent calibration and historical reliability

- **MUST deliver:** Track agent calibration and historical reliability. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.core.calibration:summary; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Per agent and per confidence band — accuracy at 90% says nothing about accuracy at 55%, and pooling them hides both. A prediction resolves once, so a retry cannot double an agent's apparent accuracy.

### CAP — debate.neutral_synthesis — Neutral synthesis step for consequential recommendations

- **MUST deliver:** Neutral synthesis step for consequential recommendations. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 13 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** absence of support cannot become agreement; debate uses real distinct results rather than fabricated agents. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.agent.synthesis; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — parallel.foreground — Foreground interactive tasks

- **MUST deliver:** Foreground interactive tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:JobRunner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — parallel.background — Background monitoring tasks

- **MUST deliver:** Background monitoring tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.awareness.watchers; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — parallel.scheduled — Scheduled tasks

- **MUST deliver:** Scheduled tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.evals.schedule:run_forever; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Opt-in scheduling exists for the eval suite.

### CAP — parallel.event_triggered — Event-triggered tasks

- **MUST deliver:** Event-triggered tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.triggered:TriggeredTaskDispatcher; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A trigger ENQUEUES and never executes: running the task inside the subscriber callback would make the message bus an execution path, which is the one thing §12 was built not to be. ai/bus/triggers.py cannot import ai.tools, asserted by parsing. Every triggered item carries a depth one higher than the message that caused it and a trigger refuses to fire past its ceiling, because a task that publishes the event that triggers it is a loop that eats the queue. A predicate that raises, and a queue that is full, are recorded on the registry rather than returned to the publisher as a broken subscriber — the message was delivered correctly and the trigger is what failed.

### CAP — parallel.long_running — Long-running research jobs

- **MUST deliver:** Long-running research jobs. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.store:RedisJobStore; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The scheduling half landed in Phase B; this is the durability half its own note said was missing. Same shape and same lesson as ai/gateway/budget_store.py, where spend lived in a module global and every restart reset the month to zero. A job that was RUNNING when the process died comes back INTERRUPTED, not running: its thread is gone, and a job that says running for ever is one nobody can act on. Memory wins over the store for a live job — the store is written after each transition and is behind by design. The operator is part of the KEY, not a filter applied after the read, because ai/jobs/runner.py is where that exact P0 was found. Without Redis the runner reports durable=False with the reason rather than losing work quietly.

### CAP — parallel.streaming_progress — Streaming task progress

- **MUST deliver:** Streaming task progress. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.progress:publish; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — parallel.budgets — Cancellation and resource budgets

- **MUST deliver:** Cancellation and resource budgets. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.budget:check; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — parallel.priority_queues — Concurrency limits and priority queues

- **MUST deliver:** Concurrency limits and priority queues. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.priority:AgeingPriorityQueue; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Rank is priority MINUS how long an item has waited, so the bottom tier cannot be starved: a background item overtakes a just-arrived critical one after exactly the tier gap in ageing periods. A plain priority queue answers 'critical' for ever under sustained load, and the starved job shows `queued` on the operator's screen — indistinguishable from one about to start. Wired into JobRunner ADMISSION and consulted only when the pool is saturated: ThreadPoolExecutor is the live path for every AI Core panel, and priority can only decide anything under contention, so uncontended submission is unchanged. The snapshot reports the longest wait as well as the depth, because depth alone hides starvation.

### CAP — parallel.failure_isolation — Graceful failure isolation

- **MUST deliver:** Graceful failure isolation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 14 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** invalid trigger/queue saturation/store outage/timeout report truth; restart cannot invent success. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:JobRunner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** One job's failure is that job's outcome.

### CAP — reason.thesis — State the thesis

- **MUST deliver:** State the thesis. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:Reasoning; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — reason.counter_thesis — State the counter-thesis

- **MUST deliver:** State the counter-thesis. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:ReasoningIncomplete; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Required at construction. It is one of the two parts dropped first under pressure, because it is one of the two that make the author less persuasive.

### CAP — reason.evidence — Show key evidence

- **MUST deliver:** Show key evidence. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.evidence:Evidence; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Evidence for and against are separate fields, so the balance is readable without re-reading every item.

### CAP — reason.assumptions — Identify assumptions

- **MUST deliver:** Identify assumptions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:Reasoning; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — reason.missing_information — Identify missing information

- **MUST deliver:** Identify missing information. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.agent.synthesis:Recommendation; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A department with no reading becomes stated missing information; silence about a blind spot reads as an all-clear.

### CAP — reason.confidence — Calibrated confidence where possible

- **MUST deliver:** Calibrated confidence where possible. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:Reasoning; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Absent is allowed; unfounded is refused. A confidence requires a basis — a bare number is a mood, and somebody may size a position against it. Absence is stated in words, not omitted.

### CAP — reason.what_would_change_it — Explain what would change the conclusion

- **MUST deliver:** Explain what would change the conclusion. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:ReasoningIncomplete; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Required at construction. An argument with no stated way to be wrong is an assertion.

### CAP — reason.risk_alternatives — Provide risk and alternative actions

- **MUST deliver:** Provide risk and alternative actions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 15 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** observed/inferred/hypothesized claims distinct; no secret/internal trace leak or fabricated rationale. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.reasoning:Reasoning; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Doing nothing is always among the alternatives offered.

### CAP — memory.working — Working memory for the current turn

- **MUST deliver:** Working memory for the current turn. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.conversation:try_remember_user_message; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Both authenticated chat routes write the current user turn into session-scoped working memory before answering and clear that working tier when the request ends, including offline and provider-failure paths. Memory storage failure is non-fatal to chat and is logged by safe exception class only.

### CAP — memory.session — Session memory

- **MUST deliver:** Session memory. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.conversation:try_remember_assistant_reply; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Both authenticated chat routes write user and assistant turns into operator/session-scoped session memory. /api/chat/history and /api/brain/chat/history each end only the authenticated conversation they name, leaving other tabs, operators and longer-lived tiers untouched.

### CAP — memory.project — Project memory for long-running work

- **MUST deliver:** Project memory for long-running work. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.store; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — memory.long_term — Long-term memory for approved persistent facts

- **MUST deliver:** Long-term memory for approved persistent facts. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.governance:approve_long_term; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A fact reaches long-term when somebody approves it and not before, and the approver's name is stored with it. Without that, "long-term" was a synonym for "everything, for ever".

### CAP — memory.episodic — Episodic memory for significant events

- **MUST deliver:** Episodic memory for significant events. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.service:_remember_if_significant; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** "Significant" is defined rather than felt: an interrupting severity or an escalation. An episodic memory of every informational notice is a log with a grander name.

### CAP — memory.knowledge_graph — Knowledge graph across entities, projects, tasks

- **MUST deliver:** Knowledge graph across entities, projects, tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.graph:RELATIONS; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Eight declared relations; an invented edge is refused. Per operator and cleared by a deletion — a graph left behind keeps the shape of what was deleted, which is most of what it recorded.

### CAP — memory.provenance — Memory provenance and timestamps

- **MUST deliver:** Memory provenance and timestamps. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.tiers:remember; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** `source` is required at construction. An unattributable memory is one nobody can check, and it will be handed back to a model later as though somebody had.

### CAP — memory.user_controls — User review, correction and deletion

- **MUST deliver:** User review, correction and deletion. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 16 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** cross-scope retrieval refused; missing durable storage visible; session boundaries and removal enforced. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.memory.governance:ForgetResult; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Deletion reports what it could NOT reach, and `complete` is derived from that rather than stored, so the two cannot disagree. The durable department store is keyed by department with no operator column, so it is named as out of reach rather than silently skipped.

### CAP — voice.streaming_stt — Low-latency streaming speech recognition

- **MUST deliver:** Low-latency streaming speech recognition. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/listening.ts:Listening; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Listening.heard. An interim result is a GUESS, and guesses do not go in the transcript. Recognition revises as it hears more — 'sell', 'sell gold', 'sell gold now' — and appending those builds a transcript of half-heard phrases attributed to the operator. An interim REPLACES the previous interim, only a final result commits, and an interim still pending when the microphone closes is DROPPED, because a half-heard phrase left on screen reads as something that was said. Anything heard while the microphone is shut is ignored outright.

### CAP — voice.tts — Speech synthesis

- **MUST deliver:** Speech synthesis. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hooks/useVoice.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Browser synthesis with a cloud fallback.

### CAP — voice.interruptible — Interruptible responses and barge-in

- **MUST deliver:** Interruptible responses and barge-in. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/conversation.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Speech stops the instant the user speaks.

### CAP — voice.push_to_talk — Push-to-talk and optional continuous conversation

- **MUST deliver:** Push-to-talk and optional continuous conversation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/listening.ts:Listening; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Open while held, shut the instant it is not. Every way of losing the key closes it — release, a hidden tab, a blur, dispose — because the one path that does not is the one that leaves a trading desk being recorded. dispose() is FINAL: nothing reopens the microphone afterwards, so a navigation cannot race a keypress. Key repeat is ignored rather than restarting it. Continuous mode is off by default and needs microphone consent, since it holds the mic open, and it stops the instant consent is withdrawn — a revocation that waits for the next mode change is not a revocation.

### CAP — voice.wake_word — Wake word where privacy-appropriate

- **MUST deliver:** Wake word where privacy-appropriate. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/listening.ts:Listening; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** 'Where privacy-appropriate' is the whole clause: a wake word holds the microphone open, so it needs microphone consent, is off by default, and disarms the instant consent is withdrawn. Arming OPENS the microphone — a wake word that does not listen can never fire, which would be a control that exists, reads correctly and never runs, and the snapshot reports the open mic from the moment it is armed rather than from the moment somebody speaks. Matched on word boundaries, so 'hopefxtrading' does not wake it, and a phrase under four characters is refused: 'hi' fires on half of ordinary speech, which is an always-on microphone with extra steps.

### CAP — voice.pronunciation — Pronunciation dictionary for names and financial terms

- **MUST deliver:** Pronunciation dictionary for names and financial terms. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/pronunciation.ts:PRONUNCIATIONS; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Not cosmetic. The presence speaks unprompted in exactly one situation — an alert — and XAUUSD read letter by letter is unintelligible precisely when the operator needs to hear it without looking. A spoken alert they have to read anyway is not a spoken alert. Whole tokens only, because a naive replace turns PIPELINE into point-in-percentageELINE. It never returns an empty utterance: a dictionary that could silence an alert is a worse failure than one that mispronounces it.

### CAP — voice.turn_detection — Turn detection

- **MUST deliver:** Turn detection. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/listening.ts:Listening; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Listening.endpointed. The state machine existed and automatic endpointing did not. Silence ALONE is not the end of a turn: an open microphone in a quiet room would fire one every second, so it endpoints only after something was heard and then stopped. The pending interim is committed when it endpoints, rather than being lost with the turn it belonged to.

### CAP — voice.preferences — Adjustable speech speed and voice preference

- **MUST deliver:** Adjustable speech speed and voice preference. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 17 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** final speech submits once; cancellation blocks late input; unavailable provider/filtering stays explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/voicePrefs.ts:clampPreferences; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The adjustment is trivial; the BOUNDS are the point. Both ends of the range lose the one message that had to arrive: a rate of 10 turns an alert into noise, and 0.05 turns it into something the operator mutes. A non-number falls back to the DEFAULT rather than to a bound, because NaN through a comparison yields whichever branch operator precedence reaches first — a behaviour nobody chose. Every adjustment is named, so a corrected setting is not a silent one.

### CAP — vision.scene_understanding — Image and scene understanding

- **MUST deliver:** Image and scene understanding. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.vision.detect:interpret; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — vision.permission_gated — Permission-gated with visible capture indication

- **MUST deliver:** Permission-gated with visible capture indication. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** No hidden activation; explicit stop clears the frame.

### CAP — vision.no_retention — Frames are not persisted

- **MUST deliver:** Frames are not persisted. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.safe_agent_platform:vision_interpret; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — vision.gesture — Gesture recognition

- **MUST deliver:** Gesture recognition. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/handDetector.ts:HandDetector; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** LIVE 2026-09-09, and the road here is worth keeping. It was staged for two phases on "there is no camera in the environment this was built in" — sound reasoning on a premise nobody re-checked. Chromium serves a video file as a webcam. `npm run prove:hands` runs the real MediaPipe detector in real Chromium against MediaPipe's own photograph of a hand, model served from THIS ORIGIN, and reads 21 landmarks; phase 2 drives getUserMedia → HandDetector → HandGestureSource → recogniseGesture off a fake camera and gets a mirrored swipe_left. The operator-visible control is the "Hands" toggle in PresenceStage, OFF by default on the owner's decision — a console that opened a webcam because a page loaded would be watching somebody who never asked. The loop is Worker-driven (hub/backgroundTicker.ts), never requestAnimationFrame, because rAF stops firing in a hidden tab and the camera light would have stayed on while nothing was read.

### CAP — vision.pointing — Pointing and object reference

- **MUST deliver:** Pointing and object reference. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/landmarks.ts:pointingPoint; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** LIVE 2026-09-09 alongside vision.gesture. `npm run prove:hands` phase 1 takes the index fingertip through pointingPoint into pointingAt against a measured scene and gets a named panel back. pointingPoint stays MIRRORED because a front camera shows a reflection and a console following the raw coordinate would move focus the opposite way from the gesture — phase 2 checks exactly that by expecting swipe_left from a hand travelling left to right. The object-reference half was already wired: see input.pointing_resolves.

### CAP — input.landmark_adapter — Hand landmarks feed the gesture pipeline, or say honestly why they do not

- **MUST deliver:** Hand landmarks feed the gesture pipeline, or say honestly why they do not. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/test/hub_landmarks.test.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Everything around the missing model, so installing one is configuration rather than code. FOUR states, because three of them are not 'off': unconfigured (no model deployed), unsupported (deployed, browser cannot run it), unpermitted (could run, no consent), measured. Undefined consent is REFUSAL — §25's rule, and the first version of that test passed under an injection that granted consent to everybody, because the next check returned the same state. A model is loaded from THIS ORIGIN or not at all: the vendor's documented storage.googleapis.com URL is refused, because a trading console does not fetch a model from a third party on an operator's behalf. Seven injections; the CDN refusal, the mirroring, the fingertip-not-wrist choice and the dropped-frame rule each fail their own tests.

### CAP — input.pointer_gestures — Pointer gestures move the plane

- **MUST deliver:** Pointer gestures move the plane. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/test/hub_pointer_input.test.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The caller recogniseGesture never had. Written in Phase E2 and imported by nothing outside its own tests until now — hopefx-dead-controls, in my own work. A swipe on the plane moves FOCUS to the measured neighbour and a long press PINS: both reversible, both already reachable by other means. Nothing destructive is bound, and a source-scanning test holds that so a later edit cannot add one quietly. Proven by four injections, each grepped to confirm it applied before the run was trusted: unwiring the handler fails all three behavioural tests; making the swipe wrap fails exactly the no-wrap one; removing the track bound fails the cap test; and dropping the OLDEST point instead of the newest breaks recognition outright, which is why the ring buffer a reviewer would reach for first is wrong here.

### CAP — input.pointing_resolves — What the operator is pointing at, against the real scene

- **MUST deliver:** What the operator is pointing at, against the real scene. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/PresenceStage.tsx:pointingAt; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** pointingAt could not have been wired when it was written — the scene graph had no producer until sceneFrom landed in PresenceStage in Phase H1. It has one now, so a long press resolves to the panel under the finger rather than the element the event bubbled to. The measure effect had to change to make this true: it returned early unless a positions or scene callback was supplied, so sceneRef was null on every standalone mount.

### CAP — vision.attention_aware — Optional attention-aware interaction

- **MUST deliver:** Optional attention-aware interaction. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/attention.ts:attentionFrom; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Built from document visibility, window focus and time since input — no camera, no consent conversation, nothing leaving the machine. The cheapest way to respect somebody's privacy is not to need their permission, so this half was built before the gaze-tracking half. UNKNOWN IS NOT AWAY: a state derived from inputs nobody supplied means 'nobody looked', and reporting it as 'the operator has left' would have the presence go quiet on somebody sitting right in front of it. A visible but unfocused window reads as away, because attention is on whatever is on top of it.

### CAP — vision.source_selection — Screen and camera source selection

- **MUST deliver:** Screen and camera source selection. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/visionSource.ts:selectSource; consumer: frontend/src/hub/PresenceStage.tsx:selectSource. Workflow proof here: UNVERIFIED.
- **Existing source context:** The half worth getting right is that a SCREEN SHARE AND A WEBCAM ARE DIFFERENT CONSENTS. A webcam shows a face; a screen share shows the whole desktop, every other application and whatever was open behind the browser. A system treating them as one permission has quietly widened what it may see. Unknown capability reports as 'not checked' rather than 'no camera' — only one of those is a fact. `none` is always allowed, because a control that can be refused is not an off switch.

### CAP — vision.local_processing — Local processing where feasible

- **MUST deliver:** Local processing where feasible. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/frameTriage.ts:FrameTriage; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** This is a PRIVACY row, not a performance one. The feasible local processing on a video stream is not running a model in the browser; it is noticing that most frames are not worth sending anywhere. A frame identical to the last carries nothing new, a blank frame is a lens cap, and forty a second is thirty-nine more than anyone can act on — each dropped ON THE MACHINE THAT CAPTURED IT, never travelling. Every drop is counted with a reason, because 'the AI saw nothing' and 'we sent nothing' are different facts; `keptLocal` is the number worth reading.

### CAP — vision.hard_disable — Hard disable and permission controls

- **MUST deliver:** Hard disable and permission controls. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 18 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** revoked/unreadable consent stops capture; no fabricated landmarks or unseen image interpretation. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — monitor.user_watches — User-defined watches and thresholds

- **MUST deliver:** User-defined watches and thresholds. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:Watch; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Owned by one operator, taken from the token and never from the request body. An unmeasured reading fires nothing: None is "nobody measured it", not zero, and a drawdown watch firing on a dead feed would send the operator looking for a loss that did not happen.

### CAP — monitor.health_watchers — Market, system, data and agent health monitoring

- **MUST deliver:** Market, system, data and agent health monitoring. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.awareness.watchers; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Watchers raise a proposal and never act.

### CAP — monitor.severity — Four notification severities

- **MUST deliver:** Four notification severities. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:Severity; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Identical to AlertSeverity in hub/presence.ts, and only high and critical interrupt — two definitions of "worth interrupting for" is one too many.

### CAP — monitor.quiet_hours — Quiet hours and sleep mode

- **MUST deliver:** Quiet hours and sleep mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:QuietHours; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Defers, never discards, and says when it will arrive. Handles a window crossing midnight, which a naive start<end check gets wrong in both directions. Never applies to a critical.

### CAP — monitor.escalation — Escalation rules

- **MUST deliver:** Escalation rules. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.router:Router; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** An unacknowledged interrupting notice rises one step, not straight to critical: escalation must not be a route by which an informational notice becomes an alarm at three in the morning.

### CAP — monitor.alarm_scheduling — Alarm scheduling

- **MUST deliver:** Alarm scheduling. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:Alarm; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Fires once, through the same policy as everything else.

### CAP — monitor.wake_conditions — User-configured wake-up conditions

- **MUST deliver:** User-configured wake-up conditions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:decide; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Pierces sleep mode and quiet hours, but only for the subject the operator named and only when its threshold is actually crossed.

### CAP — monitor.dedup — Notification deduplication and anti-spam

- **MUST deliver:** Notification deduplication and anti-spam. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.router:Router; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Suppression expires, because suppression that never expires is permanent blindness. A severity increase is news and is never deduplicated. Rate state is per operator. Never applies to a critical.

### CAP — monitor.explain_interruption — Explain why an interruption occurred

- **MUST deliver:** Explain why an interruption occurred. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.policy:Decision; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Every decision carries a reason naming the mechanism that made it — "suppressed" is not an explanation, "you have already been told about this in the last hour" is. Asserted for deliver, defer and suppress.

### CAP — trading.mode_awareness — Live and paper trading awareness

- **MUST deliver:** Live and paper trading awareness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.safe_agent_platform; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — trading.independent_risk — Independent risk agent

- **MUST deliver:** Independent risk agent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.departments.risk_compliance; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — trading.war_room — Market war room generated on demand

- **MUST deliver:** Market war room generated on demand. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/warRoom.ts:warRoomSurfaces; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** war_room was already a LAYOUT — readLayout returned it and suggestLayout reached for it at eight surfaces — so the phrase rearranged whatever happened to be on the plane and, on an empty one, rearranged nothing. It now ASSEMBLES the panels, and only those whose feed has something: a war room of six 'nothing is connected yet' panels looks like a dead platform. What was left out is named aloud, because an operator who expected a news panel cannot otherwise tell whether the feed is silent or the war room forgot. Risk is declared critical so the crowded-plane collapse cannot fold it into a chip at the moment it matters most.

### CAP — trading.thesis_counter — Trade thesis and counter-thesis

- **MUST deliver:** Trade thesis and counter-thesis. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.trade:analyse_trade; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A trade thesis without a counter-thesis is a pitch, and fails to construct. The analysis carries no side, size or price: a structure an order router could read is one refactor from an AI trading on its own argument.

### CAP — trading.correlation — News, macro, technical and microstructure correlation

- **MUST deliver:** News, macro, technical and microstructure correlation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.correlation:correlate; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The caveat that co-occurrence is not causation is part of the rendered output, not a footnote, and correlation never produces MEASURED evidence — what was measured is the price and the signal, not the link. A domain with no signal is named as a blind spot.

### CAP — trading.kill_switch_awareness — Risk limits and kill-switch awareness

- **MUST deliver:** Risk limits and kill-switch awareness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** risk.manager; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — trading.explainability — Explainability for AI-generated trade analysis

- **MUST deliver:** Explainability for AI-generated trade analysis. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.debate.trade:TradeAnalysis; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** explain() carries the argument and the scored debate behind it. A conclusion with no working is not explainable.

### CAP — trading.execution_permission — Permission boundaries for live execution

- **MUST deliver:** Permission boundaries for live execution. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.tools.bus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Fail-closed permission gate with a reserved-key guard.

### CAP — trading.broker_status — Broker and execution status monitoring

- **MUST deliver:** Broker and execution status monitoring. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 20 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** paper cannot fall into live; wrong scope/stale input/ambiguous submission refuses or reconciles. Verify the specific titled behavior above, not merely an import.
- **Trace:** execution.oms; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — viz.financial_charts — Financial charts for price/time data

- **MUST deliver:** Financial charts for price/time data. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/features/chart-bot; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — viz.heatmap — Heatmaps for intensity

- **MUST deliver:** Heatmaps for intensity. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/VizMarks.tsx:Heatmap; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Five-step sequential ramp, validated on the real composited surface: seven steps put adjacent cells ΔL 0.047 apart, below the 0.06 floor. An unmeasured cell draws as the grid, not as step zero — quietest and unmeasured must not look the same.

### CAP — viz.network_graph — Network graphs for relationships

- **MUST deliver:** Network graphs for relationships. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/VizMarks.tsx:NetworkGraph; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Three categorical hues is the measured ceiling on this surface; every candidate fourth fell below the normal-vision ΔE 15 floor, which labelling does not excuse. Beyond three folds to a neutral. Circular layout, not force-directed: a graph that settles differently each render makes "the one on the left" meaningless.

### CAP — viz.timeline — Timelines for chronology

- **MUST deliver:** Timelines for chronology. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/VizMarks.tsx:Timeline; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Only timestamped events are placed. Headlines that carry no timestamp are counted and named rather than pinned to now, which would put yesterday's news at the right-hand edge.

### CAP — viz.distributions — Probability distributions for uncertainty

- **MUST deliver:** Probability distributions for uncertainty. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — viz.tables — Tables for precise comparison

- **MUST deliver:** Tables for precise comparison. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — viz.scientific_3d — 3D and scientific models where they aid understanding

- **MUST deliver:** 3D and scientific models where they aid understanding. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/surface3d.ts:meshFaces; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The previous note said 'only canvas2d is implemented', which describes what exists rather than naming a blocker, and it confused two things. 3D IS NOT WEBGL: the dimension is in the data and the projection, not in the API that rasterises the triangles, so a mesh painted back-to-front onto SVG polygons is real 3D with no GPU and no dependency. WebGL stays honestly unavailable in projection.ts as an ACCELERATION path, and no longer holds the capability hostage. 'Where they aid understanding' is enforced, not quoted: warrants3D REFUSES a grid varying in one direction, one under 75% populated, and any malformed one — because occlusion hides the value somebody needed, foreshortening makes equal magnitudes read as different, and a receding plane removes the shared baseline. The projection is ORTHOGRAPHIC so equal heights project equal; perspective on a z axis that is a price is a chart misstating its own numbers. A HOLE IS NEVER DRAWN ACROSS: every face touching a missing sample is omitted, because a mesh spanning an unquoted strike renders a price a reader could act on that nobody ever made. NaN is refused separately from null so a broken pricer cannot read as an absent quote. Nine injections. The ramp floor is MEASURED: at its first value the darkest faces sat at 1.65:1 against the panel, so a trough would have been indistinguishable from a hole.

### CAP — viz.media_panels — Video and image panels

- **MUST deliver:** Video and image panels. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/VizMarks.tsx:Media; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** `alt` is a required field on the data rather than an optional prop, so a media panel nobody can describe cannot be constructed. Video ships with controls and never autoplays.

### CAP — viz.drill_down — Interactive drill-down

- **MUST deliver:** Interactive drill-down. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Clicking a cell, node or event enters a §9 layer named after the mark rather than after the panel, so a trail of three reads as three things. Every mark is keyboard-reachable with a 24px hit target.

### CAP — viz.selection_intelligence — Choose the representation that suits the information

- **MUST deliver:** Choose the representation that suits the information. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/representation.ts:representationFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The earlier note said 'a model does not choose it yet', which framed this as waiting for a model call — that framing was wrong. A series is a chart, pairs are a table, timestamped events are a timeline: decidable from the shape of what arrived, instantly and while every vendor is unreachable, which is the argument intent.ts already makes for resolving the obvious commands locally. The model remains the fallback for what this cannot decide, which is what null means. It refuses a one-point series rather than undoing surfaceData's existing refusal to chart a single price, and prefers the richer shape when two are present.

### CAP — telemetry.host — GPU, CPU and memory telemetry

- **MUST deliver:** GPU, CPU and memory telemetry. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.telemetry.host:snapshot; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** §3 listed this as existing and it was not in this repository. Every probe returns a real reading or an absence WITH A REASON — psutil missing, the call raising, /proc unreadable. The GPU report separates 'cannot look' from 'looked and found none': a dashboard showing 0 GPUs because pynvml is absent tells an operator their inference is on CPU when it may not be. The probes are fetched through a function rather than imported at module scope, so a host without psutil gets a reason instead of an ImportError — infrastructure/health.py imports it at module level and is unimportable there.

### CAP — telemetry.latency — End-to-end latency

- **MUST deliver:** End-to-end latency. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.client:GatewayClient; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Per-call latency is recorded in the audit trail.

### CAP — telemetry.api_health — API health

- **MUST deliver:** API health. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.providers; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.database_health — Database health

- **MUST deliver:** Database health. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** core.startup_factories; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.queue_depth — Queue depth

- **MUST deliver:** Queue depth. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:JobRunner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.agent_health — Agent health

- **MUST deliver:** Agent health. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.telemetry.agents:agent_health; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A department that exists and has no implemented action is a name in a directory, and `status` says which of the two each one is. Sources are INJECTED rather than reached for, so a job pool reported as running: 0 when no runner was passed cannot happen — that is the zero-gauge defect in a different costume, reading as an idle pool rather than an unobserved one. 'The watchers have never run' is likewise distinct from 'no observations', because only one of them is a problem.

### CAP — telemetry.model_availability — Model availability

- **MUST deliver:** Model availability. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.breakers; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.data_freshness — Data freshness

- **MUST deliver:** Data freshness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** data_layer.orchestrator; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.security_events — Security events

- **MUST deliver:** Security events. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.telemetry.security:security_events; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Counted from the tool bus's own audit trail rather than a second tally, which would be free to drift — and the drift would be towards looking calmer than the system is. No bus attached reports ABSENT, not zero: 'nothing has been refused' and 'nothing was watching' are different facts and only one of them is reassuring.

### CAP — telemetry.spend — Cost and spend ceilings

- **MUST deliver:** Cost and spend ceilings. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.budget; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — telemetry.no_decorative_values — No fake live values in production

- **MUST deliver:** No fake live values in production. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.telemetry.reading:Reading; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The type refuses to express a fake value. `value=None` requires a reason at construction and a value forbids one — a number and an excuse are two answers to one question. A genuine 0.0 stays expressible, which is the part 'return None everywhere' would break. The defect this closes is measurable in this repository: with psutil unavailable, infrastructure/metrics.py leaves system_cpu_percent unset and the Gauge reads back 0.0, while the same registry's get_all_metrics() reports None — two readers of one gauge disagreeing about whether the machine is idle or unknown.

### CAP — ui.component_registry — Component registry for renderable surface types

- **MUST deliver:** Component registry for renderable surface types. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** RENDERERS map; a missing kind states the gap.

### CAP — ui.schema_driven_panels — Schema-driven panel generation

- **MUST deliver:** Schema-driven panel generation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/panelSchema.ts:describePanel; consumer: frontend/src/hub/PresenceStage.tsx:describePanel. Workflow proof here: UNVERIFIED.
- **Existing source context:** The request schema existed and no engine read it. Now a SurfaceRequest becomes a descriptor nobody hand-wrote — and one that CANNOT EXIST without an accessible label: describePanel throws on an empty intent rather than emitting an unlabelled panel, because a panel that renders is a panel somebody ships. It invents no fields: every field listed was found in the data, since a schema listing what a kind COULD have produces permanent blank rows. An empty table is renderable because 'no open positions' is an answer; an empty chart is not, because an empty frame is indistinguishable from a loading state that never resolves.

### CAP — ui.layout_engine — Layout engine independent of content

- **MUST deliver:** Layout engine independent of content. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/layoutStrategy.ts:geometryFor; consumer: frontend/src/hub/PresenceStage.tsx:geometryFor. Workflow proof here: UNVERIFIED.
- **Existing source context:** It was independent of content and had a single geometry: everything place() produced was a twelve-column grid. A second strategy sits on top rather than inside, because 2,231 existing tests depend on place()'s output and rewriting it to add one would put all of them at risk to gain one. `grid` expresses the engine's importance ordering as width; `stack` expresses the same ordering as sequence, for reading and for narrow screens. An unknown strategy is REFUSED — falling back to grid would render a screen nobody asked for, report success, and leave the caller never finding out their strategy name was wrong.

### CAP — ui.animation_engine — Animation engine independent of business logic

- **MUST deliver:** Animation engine independent of business logic. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/PresenceCore.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Draws a Presence and computes nothing.

### CAP — ui.scene_graph — Scene graph for spatial awareness

- **MUST deliver:** Scene graph for spatial awareness. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/sceneGraph.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** hub/spatial.ts answers where ONE rectangle is; this answers what needs more than one panel to mean anything — the chart on the left, inside the war room, the panel behind that one. Without it the AI can say where a panel is and cannot resolve 'the one under it', which is most of how people refer to things on a screen. An unknown id THROWS rather than returning null: 'no such panel' and 'nothing in that direction' are different facts and one value for both hides one of them. A containment cycle is refused when the edge is made, the same rule ai/bus/graph.py holds for tasks.

### CAP — ui.workspace_store — State store for workspace sessions

- **MUST deliver:** State store for workspace sessions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/workspaceStore.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** It never comes back one panel short without saying so. A saved session naming a surface kind this build no longer has is restored WITHOUT it and the drop is NAMED — returning three of four panels silently is the workspace losing an operator's work and reporting success. An unknown schema version is refused rather than coerced: reading a future session with today's rules produces something that looks restored and is not. A focus pointing at a surface that did not survive is dropped and named too.

### CAP — ui.event_streaming — WebSocket event streaming for live updates

- **MUST deliver:** WebSocket event streaming for live updates. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.ws_live; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** 15 typed channels with a private-channel rule.

### CAP — ui.virtualization — Virtualisation for high-density displays

- **MUST deliver:** Virtualisation for high-density displays. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/virtualization.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** §22's rule arriving in the browser: an UNKNOWN VIEWPORT MUST NEVER RENDER ZERO ITEMS. A window computed from a height nobody measured — a container not laid out yet, a hidden tab, a late ref — gives start == end, and an empty list is indistinguishable from 'there is nothing to show'. So an unmeasured viewport falls back to a STATED number of rows and says why; not to all of them either, since rendering ten thousand nodes because a ref was late is the same failure from the other side. A genuinely empty list reports as measured, because it is.

### CAP — ui.frame_protection — Resource-aware rendering and frame-rate protection

- **MUST deliver:** Resource-aware rendering and frame-rate protection. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/frameBudget.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Reads §22's telemetry and the browser's frame timing. An UNMEASURED load changes nothing: assuming idle is the 0% CPU gauge deciding to start more work, and assuming busy degrades a fast machine over a missing number — so fidelity HOLDS and the reason says the input was missing, which is a state somebody can see and act on. Degrades and recovers one step at a time, because a jump to the floor on one slow frame is a visible lurch the next measurement undoes, and a screen oscillating between two appearances is worse than one consistently reduced. Reduced motion caps fidelity outright rather than being weighed: a fast machine must not animate past somebody's accessibility setting.

### CAP — ui.accessibility — Accessibility and reduced-motion support

- **MUST deliver:** Accessibility and reduced-motion support. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/panelSchema.ts:PanelA11y; consumer: frontend/src/hub/SurfaceView.tsx:PanelDescriptor. Workflow proof here: UNVERIFIED.
- **Existing source context:** Generated panels are exactly where accessibility quietly dies: a hand-built panel gets a label because somebody typed one, and a generated one gets whatever the generator remembered — usually nothing, so a screen reader announces 'region' forty times. The only arrangement where it survives is one where the descriptor cannot be constructed without a label, a real ARIA role, and a text alternative. Reduced motion is a property of the PANEL rather than of the renderer, so a component cannot forget to ask.

### CAP — stack.frontend — React/TypeScript preserved and improved

- **MUST deliver:** React/TypeScript preserved and improved. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/App.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — stack.backend — Existing FastAPI service architecture preserved

- **MUST deliver:** Existing FastAPI service architecture preserved. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** app.py; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — stack.realtime — Typed real-time transport

- **MUST deliver:** Typed real-time transport. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.ws_live; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — stack.agent_runtime — Isolated agent workers with task contracts

- **MUST deliver:** Isolated agent workers with task contracts. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.isolation:run_isolated; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The previous note said this needed 'a process or container boundary this deployment does not have'. That was WRONG: multiprocessing with spawn and resource.setrlimit are standard library, and the boundary was code nobody had written. A contract NAMES an importable function and picklable arguments — a closure cannot cross a process boundary, so 'task contract' is what makes isolation possible rather than decoration on it. Every refusal happens at construction in the caller's process, not as a mysterious dead child. One process per task, not a pool, because a pool cannot kill a running task. spawn never fork: this process has threads, and fork copies the address space with one of them. Asserted against a real child: os._exit does not take the parent, RLIMIT_AS stops a 4GB allocation, and a CORRECTION, found while building §26: this row was marked live while run_isolated was imported by nothing outside its own tests — a dead control inside the work that closed a row about isolation. verify() could not catch it, because it resolves an evidence locator and has no opinion about whether anything imports it. JobRunner.submit_isolated is the caller, and the operator on the contract wins over the caller's. spinning task is terminated and verified gone by pid. Opt-in — every existing job still runs on the thread pool, because silently moving live trading work across a boundary to close a registry row would change the failure modes of the thing the row describes.

### CAP — stack.event_bus — Event bus — Redis streams or equivalent

- **MUST deliver:** Event bus — Redis streams or equivalent. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** core.event_bus:EventBus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** This row said planned while a Redis pub/sub bus with 49 importers was connected at startup by init_event_bus. Registry error, not a gap. One caveat that matters to anything built on it: subscribe_local handlers fire only on the DEGRADED path, so a subscription registered there works in every test (no Redis, local delivery) and never in production (Redis up, published to a channel nobody reads). ai/bus/agent_bus.py therefore delivers in-process directly and treats this as additive fan-out.

### CAP — stack.persistence — Relational durable state and cache for transient

- **MUST deliver:** Relational durable state and cache for transient. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.budget_store; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — stack.observability — Metrics, logs, traces and audit events

- **MUST deliver:** Metrics, logs, traces and audit events. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.audit; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Hash-chained audit trail.

### CAP — stack.feature_flags — Feature flags for staged rollout

- **MUST deliver:** Feature flags for staged rollout. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 24 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unsupported runtime or unavailable storage remains unverified; replaced dependency preserves contracts. Verify the specific titled behavior above, not merely an import.
- **Trace:** core.startup_factories; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.identity — Identity and session management

- **MUST deliver:** Identity and session management. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.auth; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.rbac — Role and capability-based permissions

- **MUST deliver:** Role and capability-based permissions. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** api.auth:require_role; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.tool_authorization — Tool-level authorization

- **MUST deliver:** Tool-level authorization. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.tools.bus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.confirmation_policy — Sensitive action confirmation

- **MUST deliver:** Sensitive action confirmation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.policy.roles; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.execution_controls — Financial execution controls

- **MUST deliver:** Financial execution controls. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.execution_shadow; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.audit_log — Audit logging

- **MUST deliver:** Audit logging. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.audit; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.secrets — Secrets management

- **MUST deliver:** Secrets management. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.guardrails.output:register_known_secret; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.rate_limiting — Rate limiting and abuse protection

- **MUST deliver:** Rate limiting and abuse protection. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** rate_limiting.advanced:is_allowed; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.kill_switches — Kill switches

- **MUST deliver:** Kill switches. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** risk.manager; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — sec.privacy_controls — Privacy controls for memory, microphone and camera

- **MUST deliver:** Privacy controls for memory, microphone and camera. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.privacy.consent:check; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The row said the camera was gated. What that meant was Depends(_admin) plus a rate limit — authorisation, which answers 'may this ROLE call this endpoint' and never asks whether the person in front of the camera agreed to be looked at. Those are different questions and the second had nowhere to live. Default DENIED, because 'permitted until somebody objects' means the first frame is taken before anyone was asked and there is no way to un-take it. An unreadable store REFUSES: everywhere else here an unmeasured thing is reported as absent, but the question here is 'was I permitted', and a system that cannot read its permissions and proceeds anyway has none. A session grant really expires — one that outlives the session is a permanent grant with a reassuring label. Revocation is recorded rather than erased, because 'never consented' and 'consented and withdrew it' are different facts. vision_interpret consults it BEFORE decoding the frame; refusing afterwards means the image was already in memory.

### CAP — sec.least_privilege_agents — Least-privilege agent credentials

- **MUST deliver:** Least-privilege agent credentials. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 25 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** changed/expired/wrong-scope authority refuses before side effects; AI cannot self-escalate. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.sandbox.runner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Scrubbed environment; no credential reaches sandboxed code.

### CAP — perf.non_blocking — Conversation never blocks on long-running tasks

- **MUST deliver:** Conversation never blocks on long-running tasks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — perf.stream_partials — Stream partial results

- **MUST deliver:** Stream partial results. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.client:GatewayClient; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — perf.large_workspaces — Render large workspaces efficiently

- **MUST deliver:** Render large workspaces efficiently. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/VirtualList.tsx:VirtualList; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** windowFor decided which slice to draw from Phase D1 onwards and was called by nothing, so a table of five thousand positions put five thousand nodes on the plane. Now a short list still renders whole — virtualising ten rows breaks find-in-page to save nothing — and a long one renders a window that states its real length in words and in aria-rowcount, because a window is a lie by omission and a scrollbar is not an indicator everybody has.

### CAP — perf.reduce_animation_under_load — Pause or reduce animation under load

- **MUST deliver:** Pause or reduce animation under load. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/useFrameBudget.ts:useFrameBudget; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** nextFidelity has decided since Phase D1 and was asked by nobody; hostLoad.ts is the two readings it never had. Host cpu comes from GET /api/ai-core/telemetry and is read through the §22 measured flag, not the value — an unset gauge reading back 0.0 is F176 itself. Frame time is a median over a burst, so one slow frame does not oscillate the plane between two appearances, and an interval spanning a hidden tab is dropped rather than counted. Anything below full fidelity stops the presence canvas AND names the level on screen: a plane that degrades silently teaches an operator the app is just slow.

### CAP — perf.degraded_states — Graceful offline and degraded states

- **MUST deliver:** Graceful offline and degraded states. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hooks/useWebSocket.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Three degraded states, each named in words rather than drawn as a dimmer screen: a stale feed (useWebSocket), an offline presence (PresenceCore stops the activity ring dead and says Offline), and reduced render fidelity under load (PresenceStage names the level, with the measured cause in its title).

### CAP — perf.stale_detection — Detect stale data and say so

- **MUST deliver:** Detect stale data and say so. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hooks/useWebSocket.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — perf.bounded_concurrency — Bound agent concurrency

- **MUST deliver:** Bound agent concurrency. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.runner:DEFAULT_MAX_CONCURRENT; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — perf.no_runaway_delegation — Prevent runaway recursive delegation

- **MUST deliver:** Prevent runaway recursive delegation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.jobs.lineage:DelegationLedger; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The previous note said 'recursive delegation does not exist yet to bound' — true, and circular: nothing delegated, so there was nothing to bound, so the row stayed staged. §24's worker boundary gave it somewhere to live. THREE bounds, not one, because depth catches one failure mode of three: fan-out is 500 children all at depth 1, and total descendants is depth 4 by fan-out 8 exceeding neither and still being 4,680 nodes. Each test satisfies the other two bounds comfortably, so no bound is riding behind a stricter neighbour. Enforced where the child is CREATED, on TaskGraph.add's argument: after that the model call is paid for. A refusal is local — the parent carries on, because discarding finished work wastes the spend this bound protects — and recorded, never silent. FAIL-CLOSED: an unrecognised parent is refused rather than admitted as a fresh root, which would hand it a whole new budget. Across a process boundary a GRANT travels instead of the ledger, charged to the parent in full so two siblings cannot each spend it; proven against a real child that delegates exactly its grant and no more.

### CAP — perf.latency_measurement — Measure end-to-end latency

- **MUST deliver:** Measure end-to-end latency. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 26 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** timeouts do not grow physical workers; critical state retained; absent performance proof not fabricated. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.gateway.audit:record_call; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — a11y.keyboard — Keyboard navigation

- **MUST deliver:** Keyboard navigation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/useRovingFocus.ts:useRovingFocus; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Escape exits the stage; the collapsed-surface stack is one tab stop with arrows inside. hub_a11y_reaches_the_plane.test.tsx asserts document.activeElement moves, not just tabIndex: a roving group that updates indices and never calls focus() is the ARIA pattern as decoration.

### CAP — a11y.screen_reader — Screen-reader semantics

- **MUST deliver:** Screen-reader semantics. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/a11yLiveRegion.ts:LiveRegionRegistry; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** One polite region for the whole hub, claimed by name and enforced by hub_a11y_guard. The overlay built in Phase P added a second; two polite regions interleave and the operator hears half of each sentence.

### CAP — a11y.captions — Captions and transcripts for voice

- **MUST deliver:** Captions and transcripts for voice. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/PresenceCore.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The caption is the same sentence that is spoken.

### CAP — a11y.reduced_motion — Reduced motion mode

- **MUST deliver:** Reduced motion mode. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/a11yMotion.ts:motionFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** index.css carries the media query; usePrefersReducedMotion feeds PresenceCore and VizMarks. motionFor is the one place the preference and the §23 frame budget are reconciled, and it keeps the hook's asymmetry: an unread preference means no motion, not full.

### CAP — a11y.high_contrast — High contrast option

- **MUST deliver:** High contrast option. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/useContrastMode.ts:useContrastMode; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** SurfaceView reads the preference and publishes the palette as CSS custom properties, so the mode reaches every leaf at once rather than being threaded through eleven components and forgotten at the twelfth. Measured, not asserted: the suite checks the high tokens clear 7:1 AND that the rendered panel actually carries them — pinning the palette to standard while still reporting data-contrast=high passed an earlier version of that test.

### CAP — a11y.responsive — Responsive layouts

- **MUST deliver:** Responsive layouts. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/a11yBreakpoints.ts:breakpointFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** One definition of every breakpoint. layout.ts, layoutStrategy.ts and presenceDock.ts each held their own 640; they agreed by copy-paste, so moving one would have produced a width where the grid collapsed and the presence overlay did not.

### CAP — a11y.touch_and_mouse — Touch and mouse support

- **MUST deliver:** Touch and mouse support. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/SurfaceView.tsx:affordanceVisibility; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The heatmap's mark labels were a `title` tooltip, which on a tablet never appears — a sighted touch user got the colour and nothing else, which is §27's 'never rely on colour alone' failing silently. The panel reads the pointer in use and draws the label permanently for anything that cannot hover, INCLUDING before any pointer has been seen. No single ink clears 4.5:1 across the intensity ramp, so vizPalette.inkForStep picks per step with the measurements recorded.

### CAP — a11y.focus_states — Clear focus states

- **MUST deliver:** Clear focus states. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/a11yFocus.ts:FOCUS_RING; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Declared once and enforced: hub_a11y_guard fails a second declaration, a classed button without it, and any outline-none without a replacement ring.

### CAP — a11y.contrast_measured — Text contrast computed, never asserted

- **MUST deliver:** Text contrast computed, never asserted. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/a11yContrast.ts:contrastRatio; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Every palette token is re-measured against every composited surface on each test run, and each refused colour must still measure what its stated reason says. text-slate-500 shipped on the overlay because its ratio existed only in the head of whoever chose it.

### CAP — a11y.contract_enforced — The accessibility contract is enforced across the directory

- **MUST deliver:** The accessibility contract is enforced across the directory. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/test/hub_a11y_guard.test.ts; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Source-scans hub/ for the five defect shapes found in this session's own work. Each rule was verified by reintroducing the defect and watching it fail; the hit-target rule follows a style object spread into a button, because its first version read only the tag and reported clean on exactly the files where sizes live in a shared const.

### CAP — a11y.not_colour_alone — Never rely on colour alone for critical meaning

- **MUST deliver:** Never rely on colour alone for critical meaning. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 27 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** every meaningful action reachable without hover; information not solely color/motion; device proof distinguished. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/components/ai/GenerationWorkbench.tsx; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Every job state has a word as well as a colour.

### CAP — legacy.cognitive_stream — Cognitive stream — user-facing explanation distinct from internal trace

- **MUST deliver:** Cognitive stream — user-facing explanation distinct from internal trace. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 23 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** schema/resolver/renderer agree; malformed event cannot crash plane; underlying domain truth not rewritten. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/cognitiveStream.ts:CognitiveStream; consumer: frontend/src/hub/PresenceStage.tsx:CognitiveStream. Workflow proof here: UNVERIFIED.
- **Existing source context:** §3 listed this as existing and it was not in this repository. They are TWO streams and merging them is a leak, not a tidy-up: the trace carries prompts, tool names, model identifiers and raw tool output, while the explanation is a sentence for somebody deciding whether to trust an answer. `forOperator()` returns a shape the trace is not reachable from, because returning the object and letting the caller pick fields puts the trace one property access away from a render. A step with nothing to say reports 'Working.', never the trace — showing it because it is the only text available is the leak arriving by convenience rather than by design. Both lists are bounded and the number dropped is reported.

### CAP — legacy.neural_engine — Neural engine indicator bound to real model state

- **MUST deliver:** Neural engine indicator bound to real model state. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 22 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** probe outage/unmeasured values never become zero/healthy; private measurements stay scoped. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.telemetry.neural:neural_engine; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** §3 listed this as existing and it was not. The tempting version is a light that pulses whenever the page is open, which is the zero CPU gauge wearing different clothes — it would say 'thinking' on a deployment with no credential configured. Status is derived from three facts and nothing else: which vendors are reachable, which of their circuit breakers are open, and whether any call has succeeded. `last_success_at` stays None rather than becoming 'just now'.

### CAP — legacy.sleep_monitor — Sleep monitor bound to the notification policy

- **MUST deliver:** Sleep monitor bound to the notification policy. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 19 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** stale source not healthy; duplicate alerts bounded; delivery failure and unavailable histories visible. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.notify.service:release_deferred; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Sleep mode holds non-critical notifications and keeps them; a sleep-mode deferral has no scheduled end and is released by the operator, never by a clock guessing at a time nobody set.

### CAP — legacy.multi_display_console — Multi-display console

- **MUST deliver:** Multi-display console. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 10 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** critical information remains visible; unsupported displays and ambiguous focus are explicit. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/displays.ts:readDisplays; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** The previous note said this needed 'a second physical screen this deployment does not have'. WRONG: the Window Management API is a browser API and the code plus its degradation are buildable without owning a monitor. Three states, not one boolean — unsupported (no API), unpermitted (not granted), measured (real, including one) — because collapsing them into 'no extra screens' tells an operator on a three-monitor desk they have one, and they go looking for a hardware fault. Reading is a PROBE that never prompts: a permission dialog raised by a component mounting is one people learn to dismiss. When the plane spreads, critical and primary surfaces stay on the primary screen. RUNTIME UNVERIFIED: placement across real monitors cannot be exercised in this container — the state machine and the degradation are covered by 15 tests, the hardware path is not.

### CAP — legacy.price_action_visualization — Price action visualisation

- **MUST deliver:** Price action visualisation. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile 21 in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** valid data reaches renderer; malformed/missing inputs give reasons; chart meaning and uncertainty preserved. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/features/chart-bot; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.

### CAP — improve.vault — Paths no AI-originated change may modify, whatever the approval

- **MUST deliver:** Paths no AI-originated change may modify, whatever the approval. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.vault.protected:FLOOR; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** A floor, not a default: configuration adds and can never subtract. It replaces a list that SelfHealer.apply_config replaced wholesale from a config field whose Pydantic default is empty — so the first config save from the superadmin dashboard erased all thirty protected paths on the live healer, and risk/manager.py, execution/engine.py, kill_switch.py and auth/jwt.py became auto-patchable. Reproduced by execution before the fix. The floor also covers what the AI could use to STOP BEING STOPPED: the healer that checks patch signatures, the two-approver policy, the permission registry, the invariants, the guardrails, the tests, CI, and itself.

### CAP — improve.path_before_content — A protected path is refused before its content is read

- **MUST deliver:** A protected path is refused before its content is read. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.vault.protected:review; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Verdict.inspected_content records which happened, so the ordering is asserted rather than trusted. A content check that ran first could in principle be talked into a verdict; a path check never reads the argument carrying the persuasion.

### CAP — improve.sandbox_target_check — The repair sandbox refuses a protected target without running anything

- **MUST deliver:** The repair sandbox refuses a protected target without running anything. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** security.ai_repair_sandbox:validate_repair_for_target; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Refused before the source is parsed, written to a disposable directory or executed.

### CAP — improve.code_walker — An agent that walks all the code, including the AI's own

- **MUST deliver:** An agent that walks all the code, including the AI's own. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.improve.walker:walk; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Deterministic static analysis, not a model call per file: seventeen hundred files on a loop meant to stay awake is a bill rather than a capability, and its findings would not be reproducible run to run. The five checks are this repository's own defect history — dead_control (F176/F260), unmeasured_as_zero (§22), float_money, silent_except, permissive_env_default. Reachable as platform_engineering.walk_code at READ_ONLY, which is structural: ai/improve imports nothing from ai/tools and calls nothing that writes, both asserted by parsing the package. A restricted walk DROPS dead_control and names the drop, because a caller in a directory never entered is not an absent caller.

### CAP — improve.finding_to_proposal — A finding becomes a proposal that two humans must approve

- **MUST deliver:** A finding becomes a proposal that two humans must approve. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.improve.proposal:prepare; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Five gates in order — the evidence resolves, the vault by path before any content is read, the patch changes something, it is under the 64KB ceiling, the disposable-directory sandbox accepts it — then a pending record on fixes:queue and nothing further. It cannot sign and cannot apply: no import of security.self_healer, and the names _sign_patch, _apply_patch and the applied queue appear nowhere outside this module's own prose, asserted by parsing rather than grepping. Two corrections came from running the code: SelfHealer's auto-apply path is INERT in every configuration, because nothing in the repository ever signs an entry and all three writers of the applied queue push unsigned records — so the live route is a pull request a human merges, and this phase does not turn auto-apply on. And api/security/fixes.py:approve_fix, the gate an AI-authored patch actually passes, took a SINGLE admin while ai/policy/roles.py declared that a repair needs two approvers including a superadmin. That rule now lives in one place and both callers use it.

### CAP — improve.always_awake — A continuous improvement cycle with a budget, a rate limit and a kill switch

- **MUST deliver:** A continuous improvement cycle with a budget, a rate limit and a kill switch. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.improve.cycle:run_forever; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Bounded four ways. OFF unless AI_IMPROVE_CYCLE_HOURS is a positive number — unset, empty, zero, negative, infinite and unparseable all mean off, because a typo read as 'run continuously' is the worst available reading of a mistake. A Redis kill switch stops it with no deploy, and an UNREADABLE switch also stops it: the one place in this package where unavailable means refuse rather than report, because a loop that spends money and answers 'no halt found' to a connection error has turned its kill switch into a suggestion. The shared budget ceiling is consulted first, against the cycle's own operator so the spend is attributable. Three proposals per cycle, ordered by severity — the walker finds ~1,300 things and filing them all turns a two-person review queue into noise. Wired by init_ai_improvement_cycle; the loop sleeps FIRST, so a crash-looping deployment is not a bill.

### CAP — improve.honest_cycle_report — A cycle that proposed nothing says so, with the reason

- **MUST deliver:** A cycle that proposed nothing says so, with the reason. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.improve.cycle:CycleReport; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** `reason` is populated whether or not the cycle ran, and every refusal is named with the evidence it belongs to. Silence from a self-improving system reads as 'nothing is wrong', which is the same defect as a gauge showing zero because its probe failed. A finding on a protected path is still REPORTED and never sent to the generator: paying a model to write a patch that cannot be applied is money for nothing.

### CAP — presence.page_context — The presence knows what page it is on and what is wrong with it

- **MUST deliver:** The presence knows what page it is on and what is wrong with it. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile P in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unknown page is unknown; overlay cannot grant tools, block order controls or leak data. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/pageContext.ts:describePage; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Derived from NAV_ITEMS, the app's own single source of truth for routes — a hand-written per-page table would be correct on the day it was written and wrong by the next release. An unknown route reports known: false with the path, because falling back to the nearest page would have the AI confidently describing a screen the operator is not looking at. `inspected` is separate from `problems`, so a page with no landmarks reported cannot be read as a healthy one — §22's rule applied to the page rather than to a gauge.

### CAP — presence.dock — The presence sits where it helps and never blocks

- **MUST deliver:** The presence sits where it helps and never blocks. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile P in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unknown page is unknown; overlay cannot grant tools, block order controls or leak data. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/presenceDock.ts:dockFor; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Everywhere but the AI Core page the presence is a guest on somebody else's screen, one of them the order ticket. It tries each corner and takes the first that collides with nothing the operator is using; when every corner collides it REPORTS the overlap rather than quietly sitting on a form somebody is filling in. Never a keyboard trap (trapsFocus is a field, so a test can assert it). Dismissal survives navigation — a presence that returns on the next route change was delayed, not dismissed. Narrow viewports get an edge bar, the only arrangement that cannot cover content. Transform and opacity only.

### CAP — presence.page_capabilities — What the AI may read here, and what it may request here, never merged

- **MUST deliver:** What the AI may read here, and what it may request here, never merged. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile P in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unknown page is unknown; overlay cannot grant tools, block order controls or leak data. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/pageCapabilities.ts:pageCapabilities; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Two fields and deliberately no combined one: a caller handed a single list would reasonably conclude everything on it can be done. The same discipline as ai/agent/loop.py's permitted/platform_context split and app_surface's visible/invokable pair, arriving at the page level. A write with no registered tool is listed as UNAVAILABLE with the reason, not filtered out — 'the AI cannot do this' and 'this does not exist' are different answers to an operator asking why nothing happened. The gate itself is unchanged: anything that acts still passes ai/tools/bus.py with an authenticated operator, so a presence overlay cannot become a second way to place a trade.

### CAP — presence.overlay — The presence rendered on every screen in the app

- **MUST deliver:** The presence rendered on every screen in the app. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile P in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** unknown page is unknown; overlay cannot grant tools, block order controls or leak data. Verify the specific titled behavior above, not merely an import.
- **Trace:** frontend/src/hub/PresenceAnywhere.tsx:PresenceAnywhere; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Owner approved it on 2026-09-07, after this row sat planned pending that approval — flow-by-flow requires explicit sign-off before a major UI change, and 'no post-hoc approval'. It introduces NO new visual language: PresenceCore already draws the presence, presenceDock already decides where a floating element may sit, pageContext and pageCapabilities already decide what it knows and may do. Mounted in App.tsx behind isAuth, asserted — a component nobody renders is the defect this codebase keeps finding. Absent on /ai-core, which is already a presence. Never aria-modal and never a focus trap, on a platform where the page behind it places trades. Dismissal persists across navigation, EXCEPT for an alerting presence: dismissing an assistant is not consent to be uninformed about a kill switch. One live region, not two — a second polite region here announced on every navigation and spoke over PresenceCore's.

### CAP — improve.patch_generator — A model authoring candidate patches, behind its own switch

- **MUST deliver:** A model authoring candidate patches, behind its own switch. Actual caller/result/display proof is required.
- **Inputs/outputs:** profile S in section 18.3, specialized to this capability; actual result MUST reach its appropriate Hub view.
- **Call/access/failure:** section 18.1, through the owning production flow.
- **Acceptance MUST prove:** protected target refused before read/apply as required; no unsigned/unapproved auto-application. Verify the specific titled behavior above, not merely an import.
- **Trace:** ai.improve.patcher:GatewayPatcher; consumer: not explicitly supplied in declaration; MUST identify and prove actual caller. Workflow proof here: UNVERIFIED.
- **Existing source context:** Owner decision, 2026-09-07, taken separately from turning the schedule on, because those are two decisions. AI_IMPROVE_PATCHER is its own variable and off by default; a typo fails towards DISABLED. The model gains the ability to write a suggestion and nothing else: what comes back passes the same five gates in ai/improve/proposal.py and needs the same two approvers, one a superadmin. Both directions are untrusted — the whole file and the snippet are fenced separately on the way in, and scan_output runs on the way out BEFORE the text is returned, so a model echoing a credential out of the file it read cannot put it in a queue entry. A file too large to send is REFUSED, never truncated: truncating asks a model to rewrite a file it only half saw, and the answer would look complete. Prose, unparseable code, an unchanged file, a gateway failure and a guardrail refusal are each recorded against the finding — a finding that quietly vanished looks exactly like a finding that was fixed.

## Appendix F — Mandatory extension contracts (120 proposal records)

Every EXT requirement is a mandatory implementation outcome within the owner-requested expansion. The proposal contract IDs below are stable documentation IDs, not new installed registry IDs. Before admission, reconcile each with baseline contracts and preserve aliases when merged. No requirement may be discarded because it is inconvenient; state a specific blocker when it cannot proceed.

### CAP — proposal.ext.001 — EXT-001 — Complete capability navigator

- **MUST do:** Search by domain, entity, goal, current availability and supported operation.
- **Trigger/inputs:** operator goal or scoped event for complete capability navigator; validated domain parameters, entity/time scope and dependencies named by EXT-001. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for complete capability navigator; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing/upgraded registry. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Every baseline ID is discoverable; denied/unavailable entries explain why; no entry falsely becomes invokable.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.002 — EXT-002 — Per-operation readiness

- **MUST do:** Show implementation, caller, availability, authority and proof as separate dimensions.
- **Trigger/inputs:** operator goal or scoped event for per-operation readiness; validated domain parameters, entity/time scope and dependencies named by EXT-002. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for per-operation readiness; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing/upgraded registry. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unregistered handler or unavailable dependency cannot render Ready; unknown probe is explicit.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.003 — EXT-003 — Cross-registry reconciliation

- **MUST do:** Reconcile Hub rows, department actions, API discovery, adapters and panel bindings.
- **Trigger/inputs:** operator goal or scoped event for cross-registry reconciliation; validated domain parameters, entity/time scope and dependencies named by EXT-003. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for cross-registry reconciliation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing/upgraded registry. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Conflicting identities are named; one canonical owner is selected; no aggregate total mixes different inventories.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.004 — EXT-004 — Capability lifecycle/version history

- **MUST do:** Track additions, changes, deprecation and migration of saved invocations.
- **Trigger/inputs:** operator goal or scoped event for capability lifecycle/version history; validated domain parameters, entity/time scope and dependencies named by EXT-004. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for capability lifecycle/version history; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing/upgraded registry. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** A changed schema invalidates or migrates saved inputs explicitly; old result provenance remains reconstructable.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.005 — EXT-005 — Capability acceptance ledger

- **MUST do:** Publish workflow evidence and limitations per entry.
- **Trigger/inputs:** operator goal or scoped event for capability acceptance ledger; validated domain parameters, entity/time scope and dependencies named by EXT-005. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for capability acceptance ledger; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing/upgraded registry. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Evidence links include commit/environment/class; stale proof cannot silently certify changed behavior.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.006 — EXT-006 — Multi-series market charts

- **MUST do:** Candles, volume, indicators, fills and signals share a typed time axis.
- **Trigger/inputs:** operator goal or scoped event for multi-series market charts; validated domain parameters, entity/time scope and dependencies named by EXT-006. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for multi-series market charts; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing chart/data pipeline. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Independent payload-to-render checks preserve prices, units and timestamps; gaps do not become fabricated candles.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.007 — EXT-007 — Synchronized chart contexts

- **MUST do:** Link symbol, timeframe, cursor and selected interval across panels.
- **Trigger/inputs:** operator goal or scoped event for synchronized chart contexts; validated domain parameters, entity/time scope and dependencies named by EXT-007. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for synchronized chart contexts; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing chart/data pipeline. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Link/unlink is explicit; changing one panel preserves ownership and instrument/source identity in others.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.008 — EXT-008 — Order-flow and liquidity displays

- **MUST do:** Show supported depth/order-flow measurements with source quality.
- **Trigger/inputs:** operator goal or scoped event for order-flow and liquidity displays; validated domain parameters, entity/time scope and dependencies named by EXT-008. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for order-flow and liquidity displays; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing chart/data pipeline. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Missing L2 or venue coverage displays unavailable; levels and measures are not synthesized from top-of-book prices.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.009 — EXT-009 — Annotations and market replay

- **MUST do:** Persist annotations and replay ordered market/trade events.
- **Trigger/inputs:** operator goal or scoped event for annotations and market replay; validated domain parameters, entity/time scope and dependencies named by EXT-009. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for annotations and market replay; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing chart/data pipeline. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Replay remains visibly historical; no replay interaction invokes a live order; saved marks restore correctly.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.010 — EXT-010 — Explainable chart selection

- **MUST do:** Select a candle, fill or interval to open its records and evidence.
- **Trigger/inputs:** operator goal or scoped event for explainable chart selection; validated domain parameters, entity/time scope and dependencies named by EXT-010. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for explainable chart selection; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing chart/data pipeline. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Selected mark resolves to stable entity/time IDs; drill-down shows actual contributors or a stated gap.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.011 — EXT-011 — Unified account/position/P&L projection

- **MUST do:** Align portfolio, positions, balances, realized/unrealized P&L and currencies.
- **Trigger/inputs:** operator goal or scoped event for unified account/position/p&l projection; validated domain parameters, entity/time scope and dependencies named by EXT-011. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for unified account/position/p&l projection; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** canonical accounting/execution owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Independent ledger/fill comparison agrees with shown values; unavailable is not zero; conversion time/source is visible.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.012 — EXT-012 — Order lifecycle and lineage workspace

- **MUST do:** Show parent/child orders, intents, partial fills, rejects and reconciliation.
- **Trigger/inputs:** operator goal or scoped event for order lifecycle and lineage workspace; validated domain parameters, entity/time scope and dependencies named by EXT-012. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for order lifecycle and lineage workspace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** canonical accounting/execution owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Every status cites the authoritative order record; ambiguous submissions remain unresolved until reconciled.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.013 — EXT-013 — Execution-quality analysis

- **MUST do:** Show cost/slippage benchmarks, fills, latency and per-venue comparisons.
- **Trigger/inputs:** operator goal or scoped event for execution-quality analysis; validated domain parameters, entity/time scope and dependencies named by EXT-013. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for execution-quality analysis; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** canonical accounting/execution owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Benchmarks name their basis; insufficient sample is explicit; execution sample drill-down matches records.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.014 — EXT-014 — Portfolio attribution

- **MUST do:** Expose supported contributors by strategy, symbol, account and relevant factor.
- **Trigger/inputs:** operator goal or scoped event for portfolio attribution; validated domain parameters, entity/time scope and dependencies named by EXT-014. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for portfolio attribution; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** canonical accounting/execution owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Contributions reconcile to the chosen total within declared precision; unknown coverage is listed.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.015 — EXT-015 — Advanced order controls with capability checks

- **MUST do:** Expose only supported order types/modification actions through current handlers.
- **Trigger/inputs:** operator goal or scoped event for advanced order controls with capability checks; validated domain parameters, entity/time scope and dependencies named by EXT-015. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for advanced order controls with capability checks; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** canonical accounting/execution owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unsupported broker/type combinations refuse; paper/live contexts remain distinct; exact authority gates remain enforced.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.016 — EXT-016 — Risk contribution and limit utilization

- **MUST do:** Display contributors, current limits, warning/breach states and history.
- **Trigger/inputs:** operator goal or scoped event for risk contribution and limit utilization; validated domain parameters, entity/time scope and dependencies named by EXT-016. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for risk contribution and limit utilization; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** risk/model owners and governed jobs. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Contribution and thresholds cite model/data/configuration; absent readings never imply unused risk.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.017 — EXT-017 — Scenario comparison workspace

- **MUST do:** Compare baseline, historical and hypothetical shocks with tracked jobs.
- **Trigger/inputs:** operator goal or scoped event for scenario comparison workspace; validated domain parameters, entity/time scope and dependencies named by EXT-017. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for scenario comparison workspace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** risk/model owners and governed jobs. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Inputs, versions and assumptions are pinned; comparisons align currency/time; no scenario sends an order.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.018 — EXT-018 — Distribution analysis

- **MUST do:** Add bins, quantiles, tail markers, samples and comparison overlays.
- **Trigger/inputs:** operator goal or scoped event for distribution analysis; validated domain parameters, entity/time scope and dependencies named by EXT-018. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for distribution analysis; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** risk/model owners and governed jobs. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Resolver forwards validated distribution data; sums/units are checked; sparse or missing samples are visible.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.019 — EXT-019 — Interactive scientific surfaces

- **MUST do:** Connect accepted 3D types, validated grids, hover and camera controls.
- **Trigger/inputs:** operator goal or scoped event for interactive scientific surfaces; validated domain parameters, entity/time scope and dependencies named by EXT-019. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for interactive scientific surfaces; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** risk/model owners and governed jobs. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Vocabulary/schema/resolver/renderer agree; grid holes remain holes; 2D/table alternative carries the same values.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.020 — EXT-020 — Model and inference evidence view

- **MUST do:** Show serving state, lineage, drift, validation and uncertainty.
- **Trigger/inputs:** operator goal or scoped event for model and inference evidence view; validated domain parameters, entity/time scope and dependencies named by EXT-020. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for model and inference evidence view; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** risk/model owners and governed jobs. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unapproved or stale model stays blocked; training artifact existence is not serving readiness; results cite versions.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.021 — EXT-021 — Evidence dossiers

- **MUST do:** Organize claims, sources, support, counterevidence and limitations.
- **Trigger/inputs:** operator goal or scoped event for evidence dossiers; validated domain parameters, entity/time scope and dependencies named by EXT-021. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for evidence dossiers; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** research/memory/artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Every material claim has provenance or an explicit inference label; generated prose is not promoted to observation.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.022 — EXT-022 — Structured document inspection

- **MUST do:** Support declared document formats with search, sections and annotations.
- **Trigger/inputs:** operator goal or scoped event for structured document inspection; validated domain parameters, entity/time scope and dependencies named by EXT-022. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for structured document inspection; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** research/memory/artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unsupported formats are named; content extraction errors visible; original artifact remains available.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.023 — EXT-023 — Reproducible calculation and study view

- **MUST do:** Show inputs, methods, versions and outputs of research jobs.
- **Trigger/inputs:** operator goal or scoped event for reproducible calculation and study view; validated domain parameters, entity/time scope and dependencies named by EXT-023. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for reproducible calculation and study view; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** research/memory/artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Rerun uses recorded inputs or explains changed dependencies; failures retain partial evidence.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.024 — EXT-024 — Cross-source comparison

- **MUST do:** Compare observations with source time, coverage and disagreement.
- **Trigger/inputs:** operator goal or scoped event for cross-source comparison; validated domain parameters, entity/time scope and dependencies named by EXT-024. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for cross-source comparison; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** research/memory/artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Missing source does not count as agreement; stale/new observations are not averaged into false consensus.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.025 — EXT-025 — Knowledge retrieval and retention controls

- **MUST do:** Expose scoped memory/search results and expiry policy.
- **Trigger/inputs:** operator goal or scoped event for knowledge retrieval and retention controls; validated domain parameters, entity/time scope and dependencies named by EXT-025. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for knowledge retrieval and retention controls; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** research/memory/artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Operator/scope isolation proven; deletion/retention semantics visible; retrieval citations resolve to owned evidence.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.026 — EXT-026 — Live task dependency graph

- **MUST do:** Show actual task assignments, prerequisites and lifecycle transitions.
- **Trigger/inputs:** operator goal or scoped event for live task dependency graph; validated domain parameters, entity/time scope and dependencies named by EXT-026. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for live task dependency graph; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing orchestrator/AgentBus/ToolBus. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Failed dependency blocks dependent work; graph updates derive from tracked events; animation implies no additional work.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.027 — EXT-027 — Agent communication inspection

- **MUST do:** Show scoped message metadata and allowed summaries with correlation.
- **Trigger/inputs:** operator goal or scoped event for agent communication inspection; validated domain parameters, entity/time scope and dependencies named by EXT-027. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for agent communication inspection; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing orchestrator/AgentBus/ToolBus. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Cross-operator messages are inaccessible; summaries link to records; no hidden model reasoning or secrets are exposed.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.028 — EXT-028 — Mission deliverables and completeness

- **MUST do:** Declare expected outputs, owners and partial completion.
- **Trigger/inputs:** operator goal or scoped event for mission deliverables and completeness; validated domain parameters, entity/time scope and dependencies named by EXT-028. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for mission deliverables and completeness; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing orchestrator/AgentBus/ToolBus. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Succeeded requires required deliverables; missing artifact or task cannot produce a fully-complete badge.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.029 — EXT-029 — Intervention and cancellation semantics

- **MUST do:** Expose supported cancel/pause/resume/retry at task/mission scope.
- **Trigger/inputs:** operator goal or scoped event for intervention and cancellation semantics; validated domain parameters, entity/time scope and dependencies named by EXT-029. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for intervention and cancellation semantics; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing orchestrator/AgentBus/ToolBus. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Control capability is checked; stop request is distinct from stopped work; late outputs do not overwrite cancelled state.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.030 — EXT-030 — Agent capacity and spend supervision

- **MUST do:** Show measured concurrency, queued work, budget and provider delays.
- **Trigger/inputs:** operator goal or scoped event for agent capacity and spend supervision; validated domain parameters, entity/time scope and dependencies named by EXT-030. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for agent capacity and spend supervision; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing orchestrator/AgentBus/ToolBus. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Physical calls remain bounded after timeout; unknown spend remains unknown; exceeded ceilings prevent new authorized spend.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.031 — EXT-031 — Metrics/logs/traces correlation

- **MUST do:** Link measured symptom, request/job trace and relevant logs by scope/time.
- **Trigger/inputs:** operator goal or scoped event for metrics/logs/traces correlation; validated domain parameters, entity/time scope and dependencies named by EXT-031. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for metrics/logs/traces correlation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing telemetry/incident history. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Correlation preserves identifiers and time window; missing trace is visible; no unrelated records are implied causal.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.032 — EXT-032 — Service and dependency topology

- **MUST do:** Expose service relationships and critical dependencies.
- **Trigger/inputs:** operator goal or scoped event for service and dependency topology; validated domain parameters, entity/time scope and dependencies named by EXT-032. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for service and dependency topology; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing telemetry/incident history. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Topology references observed/configured relationships explicitly; unavailable probe does not mark a service healthy.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.033 — EXT-033 — Incident investigation and response

- **MUST do:** Reuse alert-to-incident history, acknowledgement and implemented runbooks.
- **Trigger/inputs:** operator goal or scoped event for incident investigation and response; validated domain parameters, entity/time scope and dependencies named by EXT-033. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for incident investigation and response; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing telemetry/incident history. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** History-store outage differs from no incidents; actions cite handlers/authority; false resolution cannot hide ongoing failure.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.034 — EXT-034 — Operational event replay

- **MUST do:** Reconstruct incidents from ordered source events.
- **Trigger/inputs:** operator goal or scoped event for operational event replay; validated domain parameters, entity/time scope and dependencies named by EXT-034. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for operational event replay; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing telemetry/incident history. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Source clock/skew and gaps visible; replay cannot mutate live state; export preserves event lineage.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.035 — EXT-035 — Recovery evidence dashboard

- **MUST do:** Show durable state, restore checkpoints and recovery-test results.
- **Trigger/inputs:** operator goal or scoped event for recovery evidence dashboard; validated domain parameters, entity/time scope and dependencies named by EXT-035. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for recovery evidence dashboard; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing telemetry/incident history. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Actual tested environment/time retained; untested target remains unverified; a backup file is not proof of a successful restore.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.036 — EXT-036 — Persistent watch registry

- **MUST do:** Store scoped targets, rules, lifecycle and ownership.
- **Trigger/inputs:** operator goal or scoped event for persistent watch registry; validated domain parameters, entity/time scope and dependencies named by EXT-036. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for persistent watch registry; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing watchers/triggered tasks. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Watch survives supported restart or reports interruption; browser closure does not silently remove it.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.037 — EXT-037 — Freshness-aware watch evaluation

- **MUST do:** Evaluate only sufficient current observations and record unavailable states.
- **Trigger/inputs:** operator goal or scoped event for freshness-aware watch evaluation; validated domain parameters, entity/time scope and dependencies named by EXT-037. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for freshness-aware watch evaluation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing watchers/triggered tasks. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Stale/missing source cannot silently produce Normal; each evaluation cites its inputs and time.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.038 — EXT-038 — Alert delivery and escalation ledger

- **MUST do:** Separate condition, delivery attempts, acknowledgement and resolution.
- **Trigger/inputs:** operator goal or scoped event for alert delivery and escalation ledger; validated domain parameters, entity/time scope and dependencies named by EXT-038. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for alert delivery and escalation ledger; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing watchers/triggered tasks. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Dedup prevents duplicates without suppressing escalation; failed delivery remains visible; operator isolation retained.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.039 — EXT-039 — Temporal change tracking

- **MUST do:** Show authorized entity changes, diffs and significant events.
- **Trigger/inputs:** operator goal or scoped event for temporal change tracking; validated domain parameters, entity/time scope and dependencies named by EXT-039. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for temporal change tracking; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing watchers/triggered tasks. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Diff compares identified versions; missing collection is unavailable, not deletion; retained data follows scope/expiry.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.040 — EXT-040 — Quiet-hours and wake-condition controls

- **MUST do:** Use explicit notification policy for background attention.
- **Trigger/inputs:** operator goal or scoped event for quiet-hours and wake-condition controls; validated domain parameters, entity/time scope and dependencies named by EXT-040. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for quiet-hours and wake-condition controls; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing watchers/triggered tasks. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Test alert shows actual configured channel behavior; urgent floors remain governed; physical wake-up claims require device evidence.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.041 — EXT-041 — Connector availability workspace

- **MUST do:** Show installed version, credentials configured, health and authorization without exposing credentials.
- **Trigger/inputs:** operator goal or scoped event for connector availability workspace; validated domain parameters, entity/time scope and dependencies named by EXT-041. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for connector availability workspace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** reviewed capability adapters/broker. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Reference-only entries cannot invoke; expired/unavailable dependency is explicit; health requests remain scoped.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.042 — EXT-042 — Scoped external retrieval and subscriptions

- **MUST do:** Retrieve or subscribe through reviewed operations.
- **Trigger/inputs:** operator goal or scoped event for scoped external retrieval and subscriptions; validated domain parameters, entity/time scope and dependencies named by EXT-042. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for scoped external retrieval and subscriptions; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** reviewed capability adapters/broker. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Denied domain/resource produces no provider call; output preserves provider/source and observation time.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.043 — EXT-043 — Governed external writes

- **MUST do:** Offer only individually implemented, authorized operations with clear outcomes.
- **Trigger/inputs:** operator goal or scoped event for governed external writes; validated domain parameters, entity/time scope and dependencies named by EXT-043. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for governed external writes; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** reviewed capability adapters/broker. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Invocation parameters/requester/scope bind approval; ambiguous outcome cannot auto-retry; audit acknowledgement retained.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.044 — EXT-044 — Provider quota, cost and fallback controls

- **MUST do:** Track measured consumption, limits and approved fallback policies.
- **Trigger/inputs:** operator goal or scoped event for provider quota, cost and fallback controls; validated domain parameters, entity/time scope and dependencies named by EXT-044. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for provider quota, cost and fallback controls; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** reviewed capability adapters/broker. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Fallback preserves permissions and semantics; quota unavailable is not zero; unauthorized paid work never starts.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.045 — EXT-045 — External artifact/data provenance

- **MUST do:** Retain data rights, origin, transformations and export constraints.
- **Trigger/inputs:** operator goal or scoped event for external artifact/data provenance; validated domain parameters, entity/time scope and dependencies named by EXT-045. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for external artifact/data provenance; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** reviewed capability adapters/broker. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Exports honor connector policy; source is visible; hostile provider content cannot alter execution authority.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.046 — EXT-046 — Validated media data path

- **MUST do:** Forward scoped media descriptors into image/video renderers.
- **Trigger/inputs:** operator goal or scoped event for validated media data path; validated domain parameters, entity/time scope and dependencies named by EXT-046. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for validated media data path; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** new bindings on existing media renderers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Valid media reaches renderer; malformed URL/type/source is refused; empty/error/loading states are distinct.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.047 — EXT-047 — Image inspection and comparison

- **MUST do:** Zoom, annotate, compare versions and inspect metadata.
- **Trigger/inputs:** operator goal or scoped event for image inspection and comparison; validated domain parameters, entity/time scope and dependencies named by EXT-047. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for image inspection and comparison; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** new bindings on existing media renderers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Annotations stay bound to correct version/coordinates; original is unchanged; metadata missing is explicit.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.048 — EXT-048 — Video playback and frame investigation

- **MUST do:** Seek, captions, frame timestamps and event-aligned annotations.
- **Trigger/inputs:** operator goal or scoped event for video playback and frame investigation; validated domain parameters, entity/time scope and dependencies named by EXT-048. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for video playback and frame investigation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** new bindings on existing media renderers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Displayed frame time aligns with selection; broken asset reports failure; captions do not claim transcription without evidence.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.049 — EXT-049 — Media generation job view

- **MUST do:** Connect actually supported image/video creation providers.
- **Trigger/inputs:** operator goal or scoped event for media generation job view; validated domain parameters, entity/time scope and dependencies named by EXT-049. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for media generation job view; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** new bindings on existing media renderers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Provider job status and cost policy enforced; success requires accessible artifact; cancellation uncertainty disclosed.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.050 — EXT-050 — Media version/export lifecycle

- **MUST do:** Save outputs and revisions with provenance and accessible exports.
- **Trigger/inputs:** operator goal or scoped event for media version/export lifecycle; validated domain parameters, entity/time scope and dependencies named by EXT-050. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for media version/export lifecycle; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** new bindings on existing media renderers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Source/result hashes and ownership preserved; failed export visible; revised output does not overwrite original silently.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.051 — EXT-051 — Audio/music playback surface

- **MUST do:** Add typed assets, seek, volume, stop and metadata.
- **Trigger/inputs:** operator goal or scoped event for audio/music playback surface; validated domain parameters, entity/time scope and dependencies named by EXT-051. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for audio/music playback surface; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate audio surface and supported tools. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Accepted surface/resolver/player align; unsupported codec/source named; controls operate on actual playback.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.052 — EXT-052 — Speech/media coordination

- **MUST do:** Coordinate narration, music and video audio with operator interruption.
- **Trigger/inputs:** operator goal or scoped event for speech/media coordination; validated domain parameters, entity/time scope and dependencies named by EXT-052. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for speech/media coordination; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate audio surface and supported tools. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Stop/mute/duck behavior is explicit and testable; job execution state is not confused with playback state.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.053 — EXT-053 — Audio generation workflow

- **MUST do:** Expose supported synthesis/music tools as governed jobs.
- **Trigger/inputs:** operator goal or scoped event for audio generation workflow; validated domain parameters, entity/time scope and dependencies named by EXT-053. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for audio generation workflow; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate audio surface and supported tools. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** No tool means unavailable; result has provider/version/provenance; budget/authority checks precede submission.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.054 — EXT-054 — Audio analysis and captions

- **MUST do:** Show supported transcript, timing and waveform observations.
- **Trigger/inputs:** operator goal or scoped event for audio analysis and captions; validated domain parameters, entity/time scope and dependencies named by EXT-054. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for audio analysis and captions; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate audio surface and supported tools. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Words/times are measured or labeled generated; noise/fidelity claims require evidence; source audio retained under policy.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.055 — EXT-055 — Voice interaction observability

- **MUST do:** Show listening/transcribing/submitting/responding states and mic settings where measured.
- **Trigger/inputs:** operator goal or scoped event for voice interaction observability; validated domain parameters, entity/time scope and dependencies named by EXT-055. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for voice interaction observability; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate audio surface and supported tools. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Final input submits once; abandoned capture cannot submit late; permission denial and unsupported filtering remain honest.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.056 — EXT-056 — Animation authoring contract

- **MUST do:** Describe supported scenes, objects, keyframes, duration and output format.
- **Trigger/inputs:** operator goal or scoped event for animation authoring contract; validated domain parameters, entity/time scope and dependencies named by EXT-056. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for animation authoring contract; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate tools/jobs, existing artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Inputs validate; no fabricated engine support; timeline changes produce versioned output.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.057 — EXT-057 — Animation preview/replay/export

- **MUST do:** Preview real rendered motion with timing and controls.
- **Trigger/inputs:** operator goal or scoped event for animation preview/replay/export; validated domain parameters, entity/time scope and dependencies named by EXT-057. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for animation preview/replay/export; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate tools/jobs, existing artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Preview matches artifact duration; failed render cannot claim completed animation; exports resolve.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.058 — EXT-058 — Event-driven explanatory animation

- **MUST do:** Visualize agent/job transitions from measured events.
- **Trigger/inputs:** operator goal or scoped event for event-driven explanatory animation; validated domain parameters, entity/time scope and dependencies named by EXT-058. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for event-driven explanatory animation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate tools/jobs, existing artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Replay reproduces recorded transitions; reduced motion retains meaning; decorative motion never changes status.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.059 — EXT-059 — Structured construction workspace

- **MUST do:** Build supported diagrams, scenes, code or analytical artifacts from typed specifications.
- **Trigger/inputs:** operator goal or scoped event for structured construction workspace; validated domain parameters, entity/time scope and dependencies named by EXT-059. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for structured construction workspace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate tools/jobs, existing artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Tool and scope are declared; outputs satisfy specification checks; unsupported construction remains a proposal.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.060 — EXT-060 — Sandboxed artifact validation

- **MUST do:** Inspect generated code/interactive outputs in supported isolated environments.
- **Trigger/inputs:** operator goal or scoped event for sandboxed artifact validation; validated domain parameters, entity/time scope and dependencies named by EXT-060. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for sandboxed artifact validation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** candidate tools/jobs, existing artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Preview cannot gain host authority; failed checks visible; reviewable diff precedes any production application.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.061 — EXT-061 — Dock/resize and layout lock

- **MUST do:** Extend existing engine with resizable composition and explicit arrangement control.
- **Trigger/inputs:** operator goal or scoped event for dock/resize and layout lock; validated domain parameters, entity/time scope and dependencies named by EXT-061. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for dock/resize and layout lock; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing workspace/store/layout. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Pinned/locked panels preserve position across updates; layout undo restores previous arrangement.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.062 — EXT-062 — Shared time/entity context

- **MUST do:** Link panels by selected account/entity/time while permitting unlink.
- **Trigger/inputs:** operator goal or scoped event for shared time/entity context; validated domain parameters, entity/time scope and dependencies named by EXT-062. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for shared time/entity context; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing workspace/store/layout. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Scope changes propagate consistently; historical contexts never trigger current live actions by accident.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.063 — EXT-063 — Workspace/session persistence

- **MUST do:** Restore named layouts, investigations and safe references.
- **Trigger/inputs:** operator goal or scoped event for workspace/session persistence; validated domain parameters, entity/time scope and dependencies named by EXT-063. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for workspace/session persistence; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing workspace/store/layout. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Restore respects schema/ownership; stale data labeled; consequential jobs are not silently replayed.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.064 — EXT-064 — Multi-display coordination

- **MUST do:** Coordinate supported extra displays and fallback layouts.
- **Trigger/inputs:** operator goal or scoped event for multi-display coordination; validated domain parameters, entity/time scope and dependencies named by EXT-064. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for multi-display coordination; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing workspace/store/layout. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unsupported API visible; display disconnect preserves work; no physical-screen claim from mocked API alone.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.065 — EXT-065 — Scoped collaboration and handoff

- **MUST do:** Share permitted investigations, comments and evidence without sharing private authority.
- **Trigger/inputs:** operator goal or scoped event for scoped collaboration and handoff; validated domain parameters, entity/time scope and dependencies named by EXT-065. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for scoped collaboration and handoff; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing workspace/store/layout. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Recipients/scopes enforced; action permission is not inherited from shared layout; changes attributable.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.066 — EXT-066 — Semantic command palette

- **MUST do:** Resolve supported goals into operations and panels with a preview when appropriate.
- **Trigger/inputs:** operator goal or scoped event for semantic command palette; validated domain parameters, entity/time scope and dependencies named by EXT-066. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for semantic command palette; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing UI/accessibility/presence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unrecognized request does not fabricate an action; permitted tool resolution and arguments are inspectable.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.067 — EXT-067 — Evidence-synchronized narration

- **MUST do:** Highlight the actual panel/entity being explained.
- **Trigger/inputs:** operator goal or scoped event for evidence-synchronized narration; validated domain parameters, entity/time scope and dependencies named by EXT-067. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for evidence-synchronized narration; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing UI/accessibility/presence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Highlights map to real scene/entity IDs; unsupported claims remain text with limits; interrupted speech stops cleanly.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.068 — EXT-068 — Keyboard/touch parity

- **MUST do:** Make selection, filters, controls and drill-down usable without hover.
- **Trigger/inputs:** operator goal or scoped event for keyboard/touch parity; validated domain parameters, entity/time scope and dependencies named by EXT-068. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for keyboard/touch parity; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing UI/accessibility/presence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Focus/order stable; touch reveals mark values; traps and obscured critical controls are absent.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.069 — EXT-069 — Contrast and reduced-motion verification

- **MUST do:** Keep meaningful differences readable in all supported themes/motion settings.
- **Trigger/inputs:** operator goal or scoped event for contrast and reduced-motion verification; validated domain parameters, entity/time scope and dependencies named by EXT-069. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for contrast and reduced-motion verification; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing UI/accessibility/presence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Measured contrast checks pass; no status depends solely on color or movement; critical alerts remain legible.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.070 — EXT-070 — Adaptive depth with facts preserved

- **MUST do:** Offer executive, detailed, technical and teaching explanations.
- **Trigger/inputs:** operator goal or scoped event for adaptive depth with facts preserved; validated domain parameters, entity/time scope and dependencies named by EXT-070. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for adaptive depth with facts preserved; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing UI/accessibility/presence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Numbers, sources, uncertainty and counterevidence survive depth changes; simple phrasing does not change conclusions.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.071 — EXT-071 — Measured large-workspace capacity

- **MUST do:** Benchmark panel mixes, subscriptions and rendering workload.
- **Trigger/inputs:** operator goal or scoped event for measured large-workspace capacity; validated domain parameters, entity/time scope and dependencies named by EXT-071. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for measured large-workspace capacity; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing frame budgets/jobs/storage. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Report environment and p95/p99 where measured; safe limit derives from data, not declared panel count.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.072 — EXT-072 — Event recovery and reconciliation

- **MUST do:** Use snapshots, sequence/cursors, duplicate handling and reconnect.
- **Trigger/inputs:** operator goal or scoped event for event recovery and reconciliation; validated domain parameters, entity/time scope and dependencies named by EXT-072. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for event recovery and reconciliation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing frame budgets/jobs/storage. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Dropped/reordered/duplicate events do not corrupt final state; gaps remain visible until reconciled.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.073 — EXT-073 — Durable job restart semantics

- **MUST do:** Recover queued/running/partial jobs with explicit interruption rules.
- **Trigger/inputs:** operator goal or scoped event for durable job restart semantics; validated domain parameters, entity/time scope and dependencies named by EXT-073. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for durable job restart semantics; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing frame budgets/jobs/storage. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Restart never changes interrupted work to success; ambiguous writes require reconciliation before retry.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.074 — EXT-074 — Resource-aware degradation

- **MUST do:** Reduce non-critical rendering/media/animation under pressure.
- **Trigger/inputs:** operator goal or scoped event for resource-aware degradation; validated domain parameters, entity/time scope and dependencies named by EXT-074. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for resource-aware degradation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing frame budgets/jobs/storage. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Critical risk/system state remains visible; reduced visual work does not silently terminate watches.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.075 — EXT-075 — Disruption and restore exercises

- **MUST do:** Test dependency outage, worker crash, storage failure and restore.
- **Trigger/inputs:** operator goal or scoped event for disruption and restore exercises; validated domain parameters, entity/time scope and dependencies named by EXT-075. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for disruption and restore exercises; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing frame budgets/jobs/storage. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Critical-operation impact and recovery measured; fake storage cannot count as a durable successful restore.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.076 — EXT-076 — Per-operation scope and approval binding

- **MUST do:** Preserve exact requester/resource/parameters authorization.
- **Trigger/inputs:** operator goal or scoped event for per-operation scope and approval binding; validated domain parameters, entity/time scope and dependencies named by EXT-076. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for per-operation scope and approval binding; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing constitution/policy/evidence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Wrong/expired/changed/consumed approval is refused before dispatch; model cannot self-grant scope.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.077 — EXT-077 — Idempotency and ambiguous-outcome handling

- **MUST do:** Bind duplicate protection and reconciliation to every consequential operation.
- **Trigger/inputs:** operator goal or scoped event for idempotency and ambiguous-outcome handling; validated domain parameters, entity/time scope and dependencies named by EXT-077. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for idempotency and ambiguous-outcome handling; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing constitution/policy/evidence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Retry does not duplicate side effects; unknown remote outcome stays unresolved rather than failed-and-retried.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.078 — EXT-078 — Decision and artifact lineage

- **MUST do:** Connect observations, proposals, participants, authority and outputs.
- **Trigger/inputs:** operator goal or scoped event for decision and artifact lineage; validated domain parameters, entity/time scope and dependencies named by EXT-078. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for decision and artifact lineage; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing constitution/policy/evidence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** A reviewer reconstructs the path from source to outcome; audit outage cannot masquerade as success.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.079 — EXT-079 — Capability admission and deprecation process

- **MUST do:** Admit extensions with owner, contracts, evidence and migration plans.
- **Trigger/inputs:** operator goal or scoped event for capability admission and deprecation process; validated domain parameters, entity/time scope and dependencies named by EXT-079. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for capability admission and deprecation process; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing constitution/policy/evidence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Duplicate requirements merge by provenance; proposed rows cannot become live without caller/result/display proof.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.080 — EXT-080 — Outcome-based quality evaluation

- **MUST do:** Evaluate accuracy, task success, latency, cost, safety and usability by workflow.
- **Trigger/inputs:** operator goal or scoped event for outcome-based quality evaluation; validated domain parameters, entity/time scope and dependencies named by EXT-080. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for outcome-based quality evaluation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** existing constitution/policy/evidence. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Claims name metric/sample/environment; failed or unmeasured dimensions remain visible; no aggregate completion percentage hides critical gaps.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.081 — EXT-081 — Public feed catalogue

- **MUST do:** Record provider-published feed/page/embed, camera identity, location metadata where published, source terms and supported access path.
- **Trigger/inputs:** operator goal or scoped event for public feed catalogue; validated domain parameters, entity/time scope and dependencies named by EXT-081. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for public feed catalogue; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-046; viz.media_panels, vision.source_selection. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Source identifies the actual provider and publication context; public viewing and recording rights are distinct.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.082 — EXT-082 — Direct public playback

- **MUST do:** Open compatible public streams without requesting an account or local camera permission.
- **Trigger/inputs:** operator goal or scoped event for direct public playback; validated domain parameters, entity/time scope and dependencies named by EXT-082. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for direct public playback; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-046; viz.media_panels, vision.source_selection. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** A supported public stream plays from its verified source; no fabricated feed and no unnecessary getUserMedia prompt.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.083 — EXT-083 — Provider embed integration

- **MUST do:** Use a supported provider embed/player where a raw feed is not offered.
- **Trigger/inputs:** operator goal or scoped event for provider embed integration; validated domain parameters, entity/time scope and dependencies named by EXT-083. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for provider embed integration; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-046; viz.media_panels, vision.source_selection. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Embedding restriction is surfaced; provider identity retained; iframe/redirect handling does not widen application authority.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.084 — EXT-084 — Live versus snapshot classification

- **MUST do:** Identify live stream, periodically updated image, delayed stream, archive or unavailable feed.
- **Trigger/inputs:** operator goal or scoped event for live versus snapshot classification; validated domain parameters, entity/time scope and dependencies named by EXT-084. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for live versus snapshot classification; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-046; viz.media_panels, vision.source_selection. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Displayed freshness/delay measured where possible; unknown delay explicit; snapshot is never labeled continuous live video.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.085 — EXT-085 — Public feed transport adaptation

- **MUST do:** Select native/adaptive/WebRTC playback or a reviewed gateway based on actual format.
- **Trigger/inputs:** operator goal or scoped event for public feed transport adaptation; validated domain parameters, entity/time scope and dependencies named by EXT-085. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for public feed transport adaptation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-046; viz.media_panels, vision.source_selection. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Codec/protocol incompatibility is named; fallback is tested; visible IP/page does not imply playable stream.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.086 — EXT-086 — Camera/recorder adapter lifecycle

- **MUST do:** Register approved camera/NVR/VMS adapters with declared operations, versions and credential references.
- **Trigger/inputs:** operator goal or scoped event for camera/recorder adapter lifecycle; validated domain parameters, entity/time scope and dependencies named by EXT-086. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for camera/recorder adapter lifecycle; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unavailable adapter is not discovered-and-ready; secrets do not appear in URLs, panels or logs.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.087 — EXT-087 — Device capability negotiation

- **MUST do:** Probe actual supported stream, recording, event and control operations.
- **Trigger/inputs:** operator goal or scoped event for device capability negotiation; validated domain parameters, entity/time scope and dependencies named by EXT-087. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for device capability negotiation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** ONVIF/profile/vendor support is checked per device/version; unsupported optional function stays unavailable.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.088 — EXT-088 — Multi-camera live workspace

- **MUST do:** Select cameras, arrange live tiles and show per-camera identity/health.
- **Trigger/inputs:** operator goal or scoped event for multi-camera live workspace; validated domain parameters, entity/time scope and dependencies named by EXT-088. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for multi-camera live workspace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Per-feed limits measured; failed tile explicit; selecting one stream cannot accidentally open another camera.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.089 — EXT-089 — PTZ and device controls

- **MUST do:** Offer pan/tilt/zoom or presets only for supported cameras and authorized operators.
- **Trigger/inputs:** operator goal or scoped event for ptz and device controls; validated domain parameters, entity/time scope and dependencies named by EXT-089. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for ptz and device controls; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** View permission does not grant control; commands bind camera/operation/scope; conflicting control attempts have defined behavior.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.090 — EXT-090 — Recording search and playback

- **MUST do:** Search supported recorder timelines and play identified intervals.
- **Trigger/inputs:** operator goal or scoped event for recording search and playback; validated domain parameters, entity/time scope and dependencies named by EXT-090. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for recording search and playback; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041, EXT-044, EXT-045; vision.source_selection, viz.media_panels. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Missing recordings distinguished from unreadable store; timezone/source-clock alignment measured; playback visibly historical.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.091 — EXT-091 — Camera health and reconnect

- **MUST do:** Track connection, frame freshness, throughput and stream restarts.
- **Trigger/inputs:** operator goal or scoped event for camera health and reconnect; validated domain parameters, entity/time scope and dependencies named by EXT-091. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for camera health and reconnect; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Disconnected/frozen feed cannot read healthy; retries bounded; restored playback does not invent missing frames.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.092 — EXT-092 — Motion/tamper event ingestion

- **MUST do:** Show supported device events or separately versioned detection results.
- **Trigger/inputs:** operator goal or scoped event for motion/tamper event ingestion; validated domain parameters, entity/time scope and dependencies named by EXT-092. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for motion/tamper event ingestion; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Device observation and model inference labeled separately; duplicate event does not double-alert.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.093 — EXT-093 — Object/event tracking sessions

- **MUST do:** Track permitted non-identifying objects/events with temporal IDs and explicit limits.
- **Trigger/inputs:** operator goal or scoped event for object/event tracking sessions; validated domain parameters, entity/time scope and dependencies named by EXT-093. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for object/event tracking sessions; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Dropped tracks and uncertainty visible; no inferred identity or unsupported persistent cross-camera identity claim.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.094 — EXT-094 — Clip export and recording policy

- **MUST do:** Export permitted intervals with retention, ownership, provenance and recording permission.
- **Trigger/inputs:** operator goal or scoped event for clip export and recording policy; validated domain parameters, entity/time scope and dependencies named by EXT-094. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for clip export and recording policy; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Public playback does not automatically enable recording; deletion/expiry semantics tested; source interval preserved.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.095 — EXT-095 — Video clock and evidence alignment

- **MUST do:** Align feed events, frames, clips and alerts to source clocks.
- **Trigger/inputs:** operator goal or scoped event for video clock and evidence alignment; validated domain parameters, entity/time scope and dependencies named by EXT-095. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for video clock and evidence alignment; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-045, EXT-049; monitor.user_watches, monitor.health_watchers. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Clock skew and unknown timing explicit; export retains original and normalized time; replay cannot mutate live event history.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.096 — EXT-096 — Checkpoint/restart policy

- **MUST do:** Declare whether a mission resumes from checkpoints or returns interrupted.
- **Trigger/inputs:** operator goal or scoped event for checkpoint/restart policy; validated domain parameters, entity/time scope and dependencies named by EXT-096. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for checkpoint/restart policy; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Use existing store/recover semantics; no queued/running record is blindly replayed into duplicate side effects.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.097 — EXT-097 — Durability acknowledgement view

- **MUST do:** Show configured persistence, last acknowledged revision and failure reason.
- **Trigger/inputs:** operator goal or scoped event for durability acknowledgement view; validated domain parameters, entity/time scope and dependencies named by EXT-097. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for durability acknowledgement view; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Store failure visible; in-memory substitute cannot count as restart durability; failed persistence does not claim success.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.098 — EXT-098 — Resource leases and worker ownership

- **MUST do:** Bind running work to worker/lease and recover orphaned work safely.
- **Trigger/inputs:** operator goal or scoped event for resource leases and worker ownership; validated domain parameters, entity/time scope and dependencies named by EXT-098. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for resource leases and worker ownership; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Expired lease is not completed work; concurrent recoverers cannot dispatch the same consequential step twice.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.099 — EXT-099 — Partial-output checkpoint lineage

- **MUST do:** Retain partial artifacts and task provenance across supported recovery.
- **Trigger/inputs:** operator goal or scoped event for partial-output checkpoint lineage; validated domain parameters, entity/time scope and dependencies named by EXT-099. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for partial-output checkpoint lineage; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Partial output cannot substitute for final deliverable; resumed result names checkpoint/version and lost work.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.100 — EXT-100 — Long-running mission intervention

- **MUST do:** Offer actually supported deadline/budget/cancel/replan operations.
- **Trigger/inputs:** operator goal or scoped event for long-running mission intervention; validated domain parameters, entity/time scope and dependencies named by EXT-100. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for long-running mission intervention; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-026..030, EXT-071..075; parallel.event_triggered, stack.agent_runtime. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Stop-request/worker-stop/remote-stop distinguished; replanning preserves completed evidence and original authority.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.101 — EXT-101 — Workflow-specific evaluation suites

- **MUST do:** Evaluate retrieval, reasoning summaries, tool choices, arguments and task outcomes separately.
- **Trigger/inputs:** operator goal or scoped event for workflow-specific evaluation suites; validated domain parameters, entity/time scope and dependencies named by EXT-101. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for workflow-specific evaluation suites; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-020, EXT-080; existing ai/evals and serving owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Use existing eval runner/gate; each suite has versioned cases and actual caller rather than only a score file.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.102 — EXT-102 — Mandatory-case and subgroup reporting

- **MUST do:** Expose critical failures and performance across meaningful task/data groups.
- **Trigger/inputs:** operator goal or scoped event for mandatory-case and subgroup reporting; validated domain parameters, entity/time scope and dependencies named by EXT-102. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for mandatory-case and subgroup reporting; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-020, EXT-080; existing ai/evals and serving owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Critical failure cannot be averaged away; insufficient group samples marked unmeasured; model/prompts/tool versions linked.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.103 — EXT-103 — Baseline/candidate comparison

- **MUST do:** Compare candidates against the same pinned inputs and evaluation conditions.
- **Trigger/inputs:** operator goal or scoped event for baseline/candidate comparison; validated domain parameters, entity/time scope and dependencies named by EXT-103. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for baseline/candidate comparison; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-020, EXT-080; existing ai/evals and serving owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Candidate remains unpromoted; changed data/provider conditions are disclosed; comparison reproducible.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.104 — EXT-104 — Drift and quality-change investigation

- **MUST do:** Relate output/data drift to evidence, affected workflows and evaluation reruns.
- **Trigger/inputs:** operator goal or scoped event for drift and quality-change investigation; validated domain parameters, entity/time scope and dependencies named by EXT-104. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for drift and quality-change investigation; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-020, EXT-080; existing ai/evals and serving owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Threshold/model/data version explicit; diagnostic inference is not proven cause; approval controls remain intact.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.105 — EXT-105 — Evaluation incident and rollback evidence

- **MUST do:** Show failed evaluation, serving impact, approval history and supported rollback outcomes.
- **Trigger/inputs:** operator goal or scoped event for evaluation incident and rollback evidence; validated domain parameters, entity/time scope and dependencies named by EXT-105. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for evaluation incident and rollback evidence; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-020, EXT-080; existing ai/evals and serving owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Existing stale/missing-report gates preserved; rollback availability tested; a selected version is not proof serving changed.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.106 — EXT-106 — Resource-level entitlements

- **MUST do:** Scope views, actions, streams, jobs, artifacts and exports to resources and operators.
- **Trigger/inputs:** operator goal or scoped event for resource-level entitlements; validated domain parameters, entity/time scope and dependencies named by EXT-106. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for resource-level entitlements; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Wrong resource/account denied at server and subscriptions; client filtering is not the authority boundary.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.107 — EXT-107 — Delegation and approval expiry

- **MUST do:** Delegate exact operations for bounded scope/time without self-escalation.
- **Trigger/inputs:** operator goal or scoped event for delegation and approval expiry; validated domain parameters, entity/time scope and dependencies named by EXT-107. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for delegation and approval expiry; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Expiry/revocation stops future dispatch; changed parameters/requester/resource invalidate approval; existing policy owns decision.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.108 — EXT-108 — Investigation handoff

- **MUST do:** Share an evidence workspace with recipient-visible scope and provenance.
- **Trigger/inputs:** operator goal or scoped event for investigation handoff; validated domain parameters, entity/time scope and dependencies named by EXT-108. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for investigation handoff; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Shared layout does not share credentials or action authority; recipient cannot resolve private referenced artifacts.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.109 — EXT-109 — Session/device access inventory

- **MUST do:** Show active authorized sessions/devices and supported revocation.
- **Trigger/inputs:** operator goal or scoped event for session/device access inventory; validated domain parameters, entity/time scope and dependencies named by EXT-109. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for session/device access inventory; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Revoked session cannot keep receiving private streams; metadata bounded and no sensitive tokens rendered.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.110 — EXT-110 — Audit review and export ownership

- **MUST do:** Search decisions/invocations by actor, resource, time and outcome.
- **Trigger/inputs:** operator goal or scoped event for audit review and export ownership; validated domain parameters, entity/time scope and dependencies named by EXT-110. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for audit review and export ownership; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-065, EXT-076..079; ToolBus, privacy and artifact owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Attempt, authorization, dispatch and actual outcome distinct; audit retrieval/export honors role and retention.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.111 — EXT-111 — Declarative tracking targets

- **MUST do:** Define permitted entities, data sources, change fields, cadence and expiry.
- **Trigger/inputs:** operator goal or scoped event for declarative tracking targets; validated domain parameters, entity/time scope and dependencies named by EXT-111. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for declarative tracking targets; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Unsupported target/operation rejected before polling; target owner and connector scope explicit.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.112 — EXT-112 — Connector schema/version migration

- **MUST do:** Handle provider schema changes without silently misreading data.
- **Trigger/inputs:** operator goal or scoped event for connector schema/version migration; validated domain parameters, entity/time scope and dependencies named by EXT-112. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for connector schema/version migration; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Breaking shape produces visible degradation; parser version retained; stored results preserve original schema/provenance.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.113 — EXT-113 — Source outage and resumption

- **MUST do:** Recover subscriptions with cursor/snapshot consistency and bounded polling.
- **Trigger/inputs:** operator goal or scoped event for source outage and resumption; validated domain parameters, entity/time scope and dependencies named by EXT-113. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for source outage and resumption; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Gap/duplicate/out-of-order behavior tested; missed interval remains visible; quota limits maintained.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.114 — EXT-114 — Cross-source agreement policy

- **MUST do:** Compare compatible observations with freshness and coverage rules.
- **Trigger/inputs:** operator goal or scoped event for cross-source agreement policy; validated domain parameters, entity/time scope and dependencies named by EXT-114. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for cross-source agreement policy; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Incompatible symbols/units/time windows cannot become consensus; missing source is not a agreeing vote.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.115 — EXT-115 — Connector removal and data expiry

- **MUST do:** Stop observations and dispose of scoped retained state according to policy.
- **Trigger/inputs:** operator goal or scoped event for connector removal and data expiry; validated domain parameters, entity/time scope and dependencies named by EXT-115. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for connector removal and data expiry; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-036..040, EXT-041..045; monitor.user_watches, reviewed adapters. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Removal stops subscriptions/jobs; shared artifacts handled explicitly; expiry/failed deletion is reported.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.116 — EXT-116 — Data entitlement and usage metadata

- **MUST do:** Carry provider rights for viewing, retention, analysis and redistribution.
- **Trigger/inputs:** operator goal or scoped event for data entitlement and usage metadata; validated domain parameters, entity/time scope and dependencies named by EXT-116. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for data entitlement and usage metadata; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041..045, EXT-077..080; capability results, source/accounting owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Playback/export/recording policies are distinct; public URL alone does not grant all uses.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.117 — EXT-117 — Result lineage and transformation trace

- **MUST do:** Link original observation, normalization, model/tool transformations and displayed result.
- **Trigger/inputs:** operator goal or scoped event for result lineage and transformation trace; validated domain parameters, entity/time scope and dependencies named by EXT-117. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for result lineage and transformation trace; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041..045, EXT-077..080; capability results, source/accounting owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Model commentary cannot overwrite original measured data; unit/source/time conversion reproducible.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.118 — EXT-118 — Coverage/sample disclosure

- **MUST do:** Show supported universe, instruments, time coverage and sample size.
- **Trigger/inputs:** operator goal or scoped event for coverage/sample disclosure; validated domain parameters, entity/time scope and dependencies named by EXT-118. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for coverage/sample disclosure; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041..045, EXT-077..080; capability results, source/accounting owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Narrow gold data cannot read universal multi-asset analytics; absent coverage and extrapolation identified.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.119 — EXT-119 — Critical dependency concentration view

- **MUST do:** Expose reliance on providers, services, storage and worker pools.
- **Trigger/inputs:** operator goal or scoped event for critical dependency concentration view; validated domain parameters, entity/time scope and dependencies named by EXT-119. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for critical dependency concentration view; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041..045, EXT-077..080; capability results, source/accounting owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** Configured and observed topology labeled separately; outage tests show actual affected workflows and recovery limits.
- **Completion:** UNVERIFIED; caller/result/display proof required.

### CAP — proposal.ext.120 — EXT-120 — Capability count reconciliation report

- **MUST do:** Count canonical capabilities, requirement extensions, operations and workflow proof separately.
- **Trigger/inputs:** operator goal or scoped event for capability count reconciliation report; validated domain parameters, entity/time scope and dependencies named by EXT-120. Bind actual schemas before dispatch.
- **Result/display:** actual outcome, lifecycle/provenance and domain output for capability count reconciliation report; use the compatible existing renderer or implement its declared missing renderer.
- **Access/failure:** section 18.1 applies; unsupported/unavailable/denied is not success.
- **Dependencies/reconciliation:** EXT-041..045, EXT-077..080; capability results, source/accounting owners. Canonical owner/caller MUST be resolved in the existing backlog; proposal status is not deployment status.
- **Acceptance MUST prove:** All 233 preserved; overlapping requirements reference existing IDs; no 500-minimum or invented completed-total assertion.
- **Completion:** UNVERIFIED; caller/result/display proof required.

## Appendix G — Per-capability documentation acceptance

The contract register contains 233 baseline entries and 160 proposal requirement records, each with MUST behavior, semantic inputs, outputs/display, invocation/trigger, authority/failure, dependencies/trace and acceptance evidence. This is 393 contract records, not a claim of 393 distinct implemented capabilities. Reconciliation may merge proposed records into existing canonical capabilities while retaining every required outcome and its trace.



## Universal connected-device extension — owner mandate, 2026-10-13

**Scope:** any compatible, authorized device, not a Tesla-only or vehicle-only integration. Cover home appliances, lighting, fans, climate, plugs, meters, locks, cameras, vehicles of any powertrain, robots, drones, toys and industrial equipment where documented interfaces permit the requested operation. “Universal” means an extensible adapter architecture; it does not mean every wireless device is controllable. Connection, telemetry, commands and autonomy are separate capabilities.

**Status:** implementation obligations; no device adapter or physical-device control is claimed delivered by commit 178f46df. This annex does not inflate the baseline 233 or treat the earlier 120 extension requirements as completed capabilities. Reconcile overlap with external connectors, missions, governance and live surfaces before assigning canonical registry IDs.

### Connector coverage and deployment

Maintain an open connector catalog with transport, application protocol, vendor/model/firmware, readable signals, writable operations, authority, region, prerequisites and tested limitations. Evaluate Wi-Fi/IP and Ethernet, Bluetooth/BLE, Matter over Wi-Fi/Thread, Zigbee, Z-Wave, authenticated cellular/internet vendor services, MQTT, HTTP, WebSocket, CoAP and vendor SDKs. Radio/infrared, LoRaWAN, satellite and proprietary control links require a verified gateway and explicit operation support; do not infer continuous motion control from a telemetry link. Robotics middleware and vehicle interfaces require their own adapters and safety owners.

Local browser support must be probed, not assumed. A paired, authenticated edge gateway can bridge local radios to the Hub over an encrypted outbound connection. Long-distance access depends on the device/gateway being reachable, authorized and operational; there is no blanket distance or availability guarantee. A cloud Hub cannot directly reach a home's Bluetooth radio without an appropriate local bridge. No internet exposure of unauthenticated device ports.

### Per-capability MUST contracts

Each row inherits existing input validation, permission, provenance, audit, cancellation and failure contracts. Caller: the Hub's authenticated action dispatcher, through a typed adapter. Inputs include device ID, operation schema, authority and deadline; outputs include actual device observations and separate admission/acknowledgement/execution states.

| Requirement ID | Required agent outcome and inputs/outputs | Failure behavior and acceptance evidence |
|---|---|---|
| DEV-001 Catalog and discovery | MUST enumerate compatible adapters; discover devices only within authorized scope; return stable identity and source. | Unsupported devices remain unsupported. Test duplicate names, spoofed identity and discovery denial. |
| DEV-002 Pairing and ownership | MUST enroll the selected device/account with scoped credentials or pairing, showing the owner and access grant. | Denied, expired or revoked authority blocks access. Test cross-account/device denial and revocation. |
| DEV-003 Adapter operation manifest | MUST expose supported reads and commands by model, firmware and region with typed schemas. | Missing support cannot become an invented operation. Test a connected read-only device rejects writes. |
| DEV-004 Local gateway | MUST route supported local protocols through an authenticated gateway and expose gateway health. | Offline/replaced gateways cannot receive commands using a stale identity. Test disconnect, reconnect and identity rotation. |
| DEV-005 Remote access | MUST use an authorized internet/vendor or gateway path for supported remote operations. | No blind retries of physical actions after timeout. Test distant-network latency, outage and uncertain outcomes. |
| DEV-006 Live telemetry | MUST show timestamp, units, source, freshness and measured battery/connection/sensor values where available. | Missing readings are unmeasured, never zero. Test stale, reordered, duplicated and absent observations. |
| DEV-007 Live device workspace | MUST render appropriate controls, maps, charts, cameras, logs and state together, tied to device identity. | Displayed capability cannot imply an unavailable action. Test switching devices never targets the previous device. |
| DEV-008 Typed command dispatch | MUST resolve the requested device and exact allowed action; validate parameters and permissions before dispatch. | Ambiguous identity, forbidden action or invalid range refuses. Test voice ambiguity and wrong-device addressing. |
| DEV-009 Result verification | MUST distinguish proposed, authorized, sent, acknowledged, executing, completed, failed and unknown. | Network success or ACK alone is not physical completion. Test ACK without state change and a delayed observation. |
| DEV-010 Household workflows | MUST operate supported lighting, fan, plug and climate actions, and return observed state. | Preserve manual overrides and device limits. Test partial scene failure, unsupported appliances and unavailable readings. |
| DEV-011 Sensitive access controls | MUST separately authorize locks, alarms, garage doors and other access/security changes. | Broad home-read authority cannot unlock or disable protection. Test role denial, revoked permission and auditing. |
| DEV-012 Vehicle monitoring | MUST support compatible cars of any brand/powertrain through documented interfaces; expose only supported location, fuel/battery, charging and condition data. | Availability is model/region/account-specific. Test missing fields and unsupported brands without fabricated values. |
| DEV-013 Vehicle commands and navigation | MUST offer authorized supported charging/climate/navigation actions and verify their results. | A destination request cannot become steering, acceleration, braking or proof of autonomous travel. Test unsupported motion requests refuse. |
| DEV-014 Robots, toys and drones | MUST map supported observations and bounded actions to the device's documented controller and operating envelope. | No generic raw motor command fallback. Verify first in simulation and a controlled physical environment with an accountable operator. |
| DEV-015 Motion authority and local safety | MUST require a validated device-local controller, operating envelope, supervision policy and tested stop mechanism before any physical motion. | Missing safety evidence blocks motion. Test interlock rejection, operator override and loss-of-link safe behavior on a copied/simulated system. |
| DEV-016 Stop and command expiry | MUST expose stop/cancel where the device supports it, attach deadlines and reject expired/replayed commands. | Remote stop delivery may fail; the device-local watchdog must implement its safe behavior. Test replay, expired commands and loss of connectivity. |
| DEV-017 Durable automation | MUST persist permitted schedules and triggers with execution logs, bounded retries and an explicit operator override. | Do not replay old motion/access commands after restart. Test crash recovery and duplicate delivery. |
| DEV-018 Multiple devices and conflicts | MUST coordinate supported workflows with dependency ordering and per-device authority. | Manual override and higher-priority safety actions win; partial success is visible. Test competing agents and partial scene execution. |
| DEV-019 Credentials and audit | MUST keep device keys in the established vault, redact sensitive payloads and record actor/device/action/result. | Secret disclosure and cross-tenant access refuse. Test redaction, scope isolation and revoked keys. |
| DEV-020 Compatibility proof and lifecycle | MUST register a capability as ready only after actual caller, adapter and end-to-end evidence exist; version and retire adapters. | Specification or simulator proof alone cannot certify hardware. Test firmware changes invalidate incompatible proof. |

### Remote commands versus autonomous transportation

The owner's desired outcome includes vehicle retrieval from far away. Record that as an aspirational workflow whose autonomous-driving dependency is **unsupported/unverified**, not as a generic callable capability. Internet access and a destination do not supply driving perception, planning, control or permission. A future transport provider integration must independently prove an authorized autonomous service, operating territory, vehicle eligibility, responsible controller and incident recovery. Do not bypass manufacturer restrictions, substitute an LLM for a vehicle controller or declare “drive home” successful after sending navigation coordinates.

Tesla is one checked example, not the architecture's owner: its Fleet API documents vehicle data and named signed commands; its navigation endpoints send destinations. The reviewed Model S Summon manual describes supervised nearby use on private parking lots/driveways and excludes Actually Smart Summon on public roads. Those interfaces do not establish a long-distance autonomous retrieval API. Apply the same evidence requirement independently to every other vendor.

### Delivery and acceptance

1. Implement the shared manifest, scoped enrollment, edge-gateway identity, telemetry and action-result contracts.
2. Prove a low-risk home-device workflow end to end with a real authorized device and loss-of-link tests.
3. Add vehicle read-only telemetry, then explicitly supported non-driving commands with per-operation proof.
4. Add robot/toy/drone adapters only with simulation, bounded physical tests and local safety controls.
5. Keep unsupported transports, models and motion workflows visible with reasons; add adapters as evidence permits.

Build evidence must identify device/model/firmware, adapter version, caller, commit, network conditions, permission scope, actual observation and negative cases. Do not claim all wireless protocols or all connected devices are implemented.

Sources checked 2026-10-13:
- Tesla Fleet API vehicle commands: https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-commands
- Tesla Model S Summon manual: https://www.tesla.com/ownersmanual/models/en_us/GUID-7D207174-88CD-4795-8265-9162A72AA578.html
- Home Assistant integration catalog: https://www.home-assistant.io/integrations/
- Matter controller integration: https://www.home-assistant.io/integrations/matter/
- Zigbee coordinator integration: https://www.home-assistant.io/integrations/zha/


### Location, public viewpoints and environmental awareness

Add these proposed contracts under the same device framework. Caller is the scoped location/observation dispatcher; sources must be authorized and reachable. A map, a geolocation fix, a satellite communication link and satellite imagery are different products.

| ID | MUST outcome | Failure and acceptance proof |
|---|---|---|
| GEO-001 Place search | Search public places, addresses, services and available public viewpoints; return coordinates, publisher, source link and freshness. | Test ambiguous names, absent locations and outdated listings; never invent a camera or service. |
| GEO-002 Access labels | Label every source public, permission-required, subscription-required, unavailable or unknown, with viewing/recording rights separate. | A public webpage is not permission to access a private feed. Test denied access and revoked grants. |
| GEO-003 Public view discovery | Discover deliberately published camera/view feeds from approved directories/providers, then verify compatibility before opening. | Authentication and unsupported formats remain visible. Test broken URLs and stale listings without bypassing controls. |
| GEO-004 Maps and directions | Render authorized current location, selected places, route alternatives and timestamped traffic data with accuracy/source metadata. | Denied GPS and missing routes refuse explicitly. Navigation guidance is not vehicle control. |
| GEO-005 Nearby vehicle availability | Show vehicles published by an authorized rental/fleet/transport service or enrolled owner devices. | Do not infer arbitrary private-car identity, availability or location. Test scope isolation, stale positions and permission denial. |
| GEO-006 Environment observation | Combine authorized cameras and sensors with geospatial/weather observations; distinguish observed facts from model inference. | Test blind spots, uncertain detections and missing sensors; never imply complete surroundings coverage. |
| GEO-007 Satellite imagery | Request supported provider imagery by area and acquisition window; show acquisition time, resolution, coverage, cloud/no-data masks and rights. | Historical imagery cannot be labeled live; test cloud obstruction, insufficient resolution, no imagery and provider outage. |
| GEO-008 Location boundaries | Scope location sharing, retention, geofences and alerts to granted devices/users with revocation and audit. | Test expired grants, retained-data expiry and cross-account access denial. |

These remain implementation requirements. Broad satellite imagery cannot establish live nearby-car detection or safe driving perception. Connect to an imagery provider rather than claim direct arbitrary satellite control. Satellite internet, if used as a transport, supplies connectivity rather than imagery. Real-time local awareness requires verified device-local sensors and an appropriate controller.

Additional primary source: Copernicus Browser documents imagery acquisition metadata and coverage, https://documentation.dataspace.copernicus.eu/Applications/Browser.html ; Sentinel-2 processing exposes cloud coverage and product metadata, https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L1C.html .


## 19. Built-in distributed maps, location intelligence and connected devices — owner addition, 2026-10-13

**Change baseline:** this addition preserves the universal-device/geospatial annex added at Arena HEAD `97811d4923c98e16d0accf4580a0add531b08a3d` and the preceding implementation commit `178f46df6c2f6c1154e79efa730325052c7e10d8`. Earlier sections retain their historical source-review boundary. The head/voice/media push previously described as unconfirmed is now confirmed by the remote commit and its implementation report. That commit reports frontend tests/build and fixture browser checks; this documentation update does not rerun or expand those runtime claims.

**Owner outcome:** the Hub MUST include an operational map workspace that can locate the host device with permission, display authorized remote devices, inspect satellite/aerial imagery, show live connected feeds, understand sourced environmental information, and invoke supported device actions with visible outcomes. This is a mandatory implementation outcome, not a declaration that it works today. The universal part is the shared adapter contract; support for each device/protocol/provider remains individually implemented and proven.

### 19.1 Distinct sources of location and environmental knowledge

| Source | Required treatment |
|---|---|
| Host phone/tablet/browser location | Request explicit location access; display coordinates, measured accuracy and observation time. Use the device's available positioning service. If the service does not identify whether GPS/Wi-Fi/cellular supplied the result, report the method as unknown. |
| Remote car, robot, drone or tracker | Read from its authorized manufacturer/service/edge adapter. Display its identity, last observation, connection state and reported uncertainty independently of the operator's phone. |
| Satellite/aerial basemap | Display provider attribution and capture date where available. Unknown capture dates remain unknown; retrieval time is not capture time. A basemap is imagery, not a live camera. |
| Earth-observation product | Query by area/time and product availability; show bands, resolution, acquisition time, processing level, coverage and cloud/no-data masks. A recent acquisition may still be delayed. |
| Live camera or sensor | Label live only against measured frame/sample arrival and freshness policy. Public snapshot feeds and recorded video retain their classifications. |
| Inferred environmental information | Keep observations, model detections and hypotheses separate. Show model/version, supporting observations, confidence and limitations. A map pin alone supplies no visual knowledge of its surroundings. |
| Satellite communications | Use a provisioned compatible modem/service/gateway where supported. This is a transport option; it does not grant access to satellite imaging instruments or arbitrary devices. |

There is no institutional minimum of 500 capabilities. The system grows by distinct operator outcomes and verified coverage. The 40 additions below are requirement contracts, not 40 completed or automatically distinct registry features. Existing 233 declarations and EXT-001–120 are retained.

### 19.2 Affected flows and success criteria

| Actor goal | Complete required flow | Failure/recovery requirement |
|---|---|---|
| Locate myself | Open map → choose Locate me → grant permission → inspect position/accuracy/time → optionally follow → stop sharing | Permission denial, unsupported browser, timeout and unavailable fix remain visible; manual search never impersonates a measured fix. |
| Find my connected asset | Choose authorized device → inspect location and connection → open telemetry/history → optionally request a supported command → inspect receipt and reported outcome | Offline/last-known/unknown states are explicit. Reconnecting never replays an expired movement command. |
| Inspect a place | Search address/coordinates → disambiguate → select layers → compare imagery dates → inspect permitted camera/weather/hazard records | Provider outages, missing imagery and ambiguous locations remain visible; no generated image substitutes for evidence. |
| Monitor a place or route | Configure area, source, threshold and retention → preview → activate durable watch → receive event → inspect evidence → acknowledge/stop | Watch execution survives browser closure only through the proven backend/edge service. Consent expiry stops collection/dispatch. |
| Control a home/device | Enroll supported adapter → verify capabilities → inspect actual state → request bounded action → policy decision → device execution → observed result | Accepted, sent, acknowledged, executed and unknown are different states. Stop and revocation remain available through supported local controls. |
| Send a vehicle destination | Select owned/authorized vehicle → verify navigation capability → confirm destination → send → observe accepted route/destination | Sending coordinates is navigation handoff, not autonomous driving. Autonomous/remote movement is a separate manufacturer-supported, governed capability with separate hardware proof. |

**Regression boundary:** preserve existing trading/risk/live gates, gold head artwork and panel attention behavior, media URL validation, privacy consent, ToolBus, job progress, event bus, workspace restoration and tenant boundaries. Map selection and spoken descriptions MUST NOT trigger physical actions or trading.

### 19.3 Shared data and command contracts

Implement through the existing governed tool/job/event framework. Resolve canonical owners/callers in `audit-2026-10/AI-HUB-RECONCILIATION.md` and the living implementation backlog before coding. Candidate adapter interfaces below are design contracts, not assertions that modules/endpoints already exist.

- **LocationObservation:** entity ID, tenant/access scope, source/provider/adapter/version, coordinates with declared CRS, observed/received timestamps, sequence, horizontal/vertical accuracy where measured, nullable altitude with datum, nullable speed/heading with units, quality, classification and retention policy. Reject invalid coordinate ranges/non-finite numbers; latitude/longitude zero are valid measurements, never missing sentinels.
- **LayerDescriptor:** stable ID, provider/type (vector/raster/terrain/imagery/camera/sensor), coverage, CRS, zoom/resolution limits, capture/published/retrieved times separately, license/attribution, credential reference, freshness policy, health and permitted operations. Provider credentials remain in the existing vault/server adapter.
- **DeviceDescriptor:** owner scope, stable device ID, adapter/firmware/protocol versions, enrollment proof, supported telemetry, commands with typed parameters and limits, transport, local safety prerequisites, offline behavior and last successful capability handshake.
- **DeviceCommand:** actor/authority context, target, operation, validated arguments, idempotency key, deadline, expected state version, approval/policy evidence and cancellation linkage. Natural-language requests compile into this contract; model output does not bypass validation.
- **CommandReceipt:** command ID, accepted/sent/acknowledged/executed/rejected/expired/cancelled/unknown state, adapter/device times, reason, observation evidence and recovery action. A network timeout is unknown until reconciliation; never blindly resend movement.
- **GeoWatch:** source/target/area, temporal/accuracy thresholds, hysteresis/debounce, schedule, authority/consent expiry, durable checkpoint, notification route and delivery evidence. Treat uncertain boundary overlap as uncertain, not an exact crossing.

Distributed architecture: source adapters and optional edge gateways emit scoped observations → existing ingestion/event services persist authorized history → map subscriptions publish visible-area/selected-entity updates → existing surfaces render map plus table/timeline/evidence inspector → permitted actions pass ToolBus and independent policy checks → device receipt and measured state reconcile. Browser clients do not expose raw device credentials or assume local-LAN discovery from a remote cloud server.

### 19.4 Protocol and connectivity catalogue

This is an extensible candidate catalogue, not a promise that every listed connector is installed. Each selected adapter MUST publish an evidence-backed support matrix per device, firmware, deployment and client. Standards support does not imply arbitrary device control.

| Connectivity family | Candidate path | Required limitation and adapter evidence |
|---|---|---|
| Wi-Fi/Ethernet | Authorized HTTPS/WebSocket/local gateway APIs | Being on the same network is not a command protocol; discovery requires a local component and scoped enrollment. |
| Bluetooth LE / Classic | BLE GATT profiles; native/edge bridge for supported Classic profiles | Web Bluetooth is limited in browser availability and concerns BLE; test the actual iOS/Android/browser path. Report unavailable and offer supported gateway enrollment. |
| Matter / Thread | Commissioned controller or home-automation gateway | Device type, fabric membership, commissioning and supported clusters determine commands. |
| Zigbee / Z-Wave | Compatible coordinator/controller gateway | Radio/controller hardware and device-specific support are prerequisites; no direct cloud-browser radio claim. |
| MQTT / CoAP | Authenticated broker or constrained-device gateway | Transport acknowledgements do not establish actuator execution; define application receipts and ACLs. |
| Cellular / NB-IoT / LTE-M | Manufacturer cloud or provisioned SIM/modem/edge service | Coverage, subscription, latency and device API determine reach; no arbitrary radio access. |
| LoRaWAN / proprietary RF | Authorized network server/receiver and documented adapter | Payload/airtime/range vary; classify sparse telemetry and bounded control separately from interactive video/control. |
| UWB / GNSS / indoor beacons | Compatible ranging/positioning hardware and surveyed anchors | Positioning is not internet transport. Preserve accuracy and local-to-geographic transform calibration. |
| Satellite communications | Approved modem/service and authenticated gateway | Requires hardware/service/coverage; latency and outage policy must be measured. |
| Camera/NVR | Authorized ONVIF/RTSP gateway, HLS/WebRTC/browser-compatible source or provider embed | Verify playback, PTZ and recording independently. Gateway conversion is additional work; public discoverability is not private-device authorization. |
| Vehicles / robotics / drones | Manufacturer APIs or supported robotics/autopilot bridge on edge | Telemetry, navigation and motion each require separate capability proof. On-device controllers retain local safety and stop behavior. |
| Infrared / proprietary smart-home devices | Supported IR/RF bridge or manufacturer integration | Remote send may have no state feedback; display unknown unless measured sensor/device state confirms execution. |

Long-distance connectivity can use an authenticated cloud/edge relay over available internet or satellite transport. It does not extend the physical range of Bluetooth, manufacture an API, or establish safe remote driving. Do not spoof location, defeat proximity restrictions or bypass manufacturer interlocks. The owner's desired remote vehicle workflows remain requirements only where a supported interface and governed hardware validation can establish them.

### 19.5 Map interaction, intelligence and resource depth

The built-in map MUST support pan/zoom, layer controls, search, selected-entity inspector, live-follow toggle, accuracy circle, stale marker, timestamped history/replay, routes/geofences and linked tables/timelines. Separate operator, selected asset and viewed area. Fit-to-selection and Stop follow must not move devices. Include keyboard/search/table alternatives, labeled controls, theme contrast, reduced motion and responsive layout. No camera stream, exact position or background collection starts merely because a map surface is restored.

Keep provider selection replaceable: a 2D map renderer such as MapLibre and an optional 3D globe such as Cesium are researched candidates, not installation decisions. Require imagery/map/routing/geocoding license and provider configuration before access. Maintain provenance on map exports. Use clustering, viewport queries, bounded histories, adaptive subscriptions and explicit layer budgets; measure workload/latency/frame/memory/device energy instead of claiming unlimited pins, streams or panels.

Environmental interpretation can combine licensed weather/hazard/traffic records, authorized camera observations and recent Earth-observation data. Every inference must retain its supporting time/area/resolution. Satellite products do not establish live person/car detection, indoor visibility or sub-resolution detail. Nearby cars/people are shown only from an authorized subscribed source; there is no blanket device or individual discovery capability.

### 19.6 Delivery and verification

1. Reconcile existing map/location/device/connector requirements and identify actual callers. Retain canonical IDs where behavior overlaps.
2. Prototype one map flow with denied, unavailable, approximate, stale, offline and selected-asset states; obtain the repository's required major-UI approval before production UI.
3. Build host-location → typed observation → real map surface → Stop lifecycle, using a configured map source. Browser-emulated location is test evidence, not physical GPS proof.
4. Add one owned test-device adapter, telemetry, command receipt and observed harmless state change. Inject duplicate, expired, disconnected, cross-tenant and revoked-authority cases.
5. Add imagery/time metadata and one durable geofence watch with bounded history/recovery. Demonstrate restart, browser closure and notification delivery separately.
6. Extend other device families only after adapter/hardware proof. Vehicle motion/drone flight require their separate supported-controller, operating-envelope and safety validation; no real movement is authorized by this document update.

Acceptance evidence MUST name commit, caller, command, environment/device/firmware, data source, timestamps, expected/actual outcomes and negative injections. Self-review of this documentation is lower assurance than independent hardware review. Runtime status for all new contracts below is **UNVERIFIED**. No new registry total, implemented map, satellite session or physical-device success is asserted.

### 19.7 Researched primary/maintainer sources and boundaries

Research performed 2026-10-13. Three search angles requested 15 result slots; selected primary/maintainer documentation was inspected through search excerpts and fetched pages. Some fetched pages were truncated; ROS documentation returned a bot challenge and is not used to substantiate robotics behavior. Reject unsupported GPS-spoofing results from the search corpus.

- [W3C Geolocation](https://www.w3.org/TR/geolocation/) establishes hosting-device location, permission, accuracy and source-agnostic positioning. It does not locate arbitrary remote assets. The retrieved March 2026 publication describes a Candidate Recommendation snapshot; do not label it an unqualified new final standard.
- [MapLibre GeolocateControl](https://maplibre.org/maplibre-gl-js/docs/API/classes/GeolocateControl/) documents browser location, tracking/follow states and disabled behavior.
- [Copernicus Sentinel-2](https://dataspace.copernicus.eu/explore-data/data-collections/sentinel-data/sentinel-2) documents multispectral Earth observation, band-dependent resolution and revisit planning. It is an illustration of temporal/spatial limits, not evidence for live surveillance.
- [Cesium imagery](https://cesium.com/learn/cesiumjs-learn/cesiumjs-imagery/) and [fundamentals](https://cesium.com/learn/cesiumjs-fundamentals/) document layered imagery, provider interfaces and globe/map display. Rendering a layer does not create imagery access rights.
- [Tesla vehicle commands](https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-commands) documents signed commands and sending destinations to navigation. This supports a navigation contract; it does not substantiate autonomous long-distance driving through HOPEFX.
- [Home Assistant MQTT](https://www.home-assistant.io/integrations/mqtt/) documents device/entity integration via a broker. [OASIS MQTT 5](https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html) describes transport delivery semantics, distinct from actual device execution.
- [Web Bluetooth](https://developer.mozilla.org/en-US/docs/Web/API/Web_Bluetooth_API) documents BLE access, user activation/permission and limited browser availability. Universal direct Bluetooth access from iOS is not established.

## Appendix H — Mandatory geospatial and device contracts EXT-121–EXT-160

All entries inherit section 18.1 and section 19 shared contracts, authority, privacy, failure and evidence rules. Each is an implementation obligation. Canonical production caller/module must be resolved in the existing backlog before implementation; the proposed IDs are trace identifiers, not an installed API. Display availability, prerequisites, real operation, result and completion evidence for each.

### CAP — proposal.ext.121 — EXT-121 — Built-in 2D operational map

- **MUST do:** Open a map with configured licensed layers, selected entity and linked evidence inspector.
- **Trigger/inputs:** Workspace context and layer IDs; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Map surface plus equivalent entity table; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** map renderer, layer registry. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Open/search/select/close using a real configured provider; denied and outage states remain operable.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.122 — EXT-122 — Host location permission and one-shot fix

- **MUST do:** Locate the host only after scoped permission.
- **Trigger/inputs:** Explicit Locate me action; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Position, accuracy, source method if known and time; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** browser/native location service, consent. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Granted/denied/timeout/unavailable cases; no fix is invented and valid zero coordinates survive.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.123 — EXT-123 — Continuous location follow and stop

- **MUST do:** Subscribe to measured host positions with separate follow-camera control and Stop.
- **Trigger/inputs:** Active consent and watch options; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Timestamped updates and visible sharing state; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** location watcher, subscription lifecycle. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Stop/unmount/revocation clears watchers; map panning does not stop observations or submit commands.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.124 — EXT-124 — Authorized remote asset location

- **MUST do:** Retrieve a selected asset position without substituting host coordinates.
- **Trigger/inputs:** Scoped asset ID; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Remote observation, age and link health; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** device adapter, scoped access. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Two assets and operator retain distinct identities; cross-tenant access refuses.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.125 — EXT-125 — Coordinate and accuracy normalization

- **MUST do:** Validate ranges/units/CRS and retain uncertainty.
- **Trigger/inputs:** LocationObservation; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Normalized record and rejection evidence; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** schema validation. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Invalid/non-finite/reversed data refuses; altitude datum/unknown fields are retained correctly.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.126 — EXT-126 — Address and place disambiguation

- **MUST do:** Search licensed geocoding results and confirm ambiguous places.
- **Trigger/inputs:** Query and optional area; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Ranked source-linked candidates; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** geocoder adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Ambiguous names require selection; query/permission/rate-limit failures remain visible.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.127 — EXT-127 — Reverse geocoding and place context

- **MUST do:** Describe a measured or selected coordinate through a configured source.
- **Trigger/inputs:** Coordinate and precision scope; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Address/context with source/time; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** geocoder, privacy policy. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Uncertain address and unavailable result remain unknown; selected coordinates are not device measurements.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.128 — EXT-128 — Routing and navigation handoff

- **MUST do:** Plan supported routes and send a confirmed destination to compatible navigation.
- **Trigger/inputs:** Origin/destination/mode/authorized target; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Route assumptions and navigation receipt; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** routing and manufacturer adapters. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Acceptance distinguishes route generation, navigation acceptance and autonomous movement; unsupported commands refuse.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.129 — EXT-129 — Geofence boundary monitoring

- **MUST do:** Monitor configured areas with uncertainty-aware crossings.
- **Trigger/inputs:** Area, target, threshold and consent; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Enter/exit/uncertain events and receipts; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** geometry service, durable watches. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Boundary jitter/accuracy overlap does not create false definite crossings; debounce and expiry tested.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.130 — EXT-130 — Trajectories and historical replay

- **MUST do:** Retain permitted observation history and replay measured paths.
- **Trigger/inputs:** Asset/time/retention scope; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Timeline/path with gaps and provenance; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** history store, query authorization. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Offline gaps stay gaps; replay cannot dispatch commands and expired data is removed.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.131 — EXT-131 — Satellite and aerial basemap layers

- **MUST do:** Render authorized imagery with attribution and capture metadata.
- **Trigger/inputs:** Provider/layer/area; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Layer with known or unknown acquisition date; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** imagery adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Capture and retrieval dates stay distinct; denied/missing tiles do not become generated imagery.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.132 — EXT-132 — Earth-observation catalogue queries

- **MUST do:** Discover acquired products for area/time/resolution needs.
- **Trigger/inputs:** Area/time/product filters; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Available scenes and coverage metadata; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** catalogue provider. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** No-result, cloud cover and partial footprint are disclosed; no live-video claim.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.133 — EXT-133 — Multispectral product inspection

- **MUST do:** Display selected bands/index products with actual calculation lineage.
- **Trigger/inputs:** Scene/bands/index/parameters; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Raster, legend, units/masks and recipe; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** raster processing job. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Known input fixture reproduces values; missing/cloud pixels remain masked.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.134 — EXT-134 — Imagery change comparison

- **MUST do:** Compare compatible acquisitions with alignment and limitations.
- **Trigger/inputs:** Two acquisitions/area/method; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Before/after/change layer and evidence; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** raster alignment, job runner. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Mismatched resolution/coverage and registration uncertainty are disclosed; derived changes cite inputs.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.135 — EXT-135 — Terrain and 3D geography

- **MUST do:** Offer optional terrain/globe and supported georeferenced asset models.
- **Trigger/inputs:** Layer/model/CRS; validate through section 19.3, with explicit scope and authority.
- **Result/display:** 3D view plus 2D/table alternative; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** 3D renderer, terrain adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Actual loaded backend identified; unsupported graphics/terrain degrade honestly.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.136 — EXT-136 — Public camera map catalogue

- **MUST do:** Locate provider-published permitted feeds and show access classification.
- **Trigger/inputs:** Place/area/provider catalogue; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Camera pins, provider, live/snapshot/recorded class; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** public catalogue and media framework. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Official public feed differs from exposed private endpoint; incompatible playback is unavailable.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.137 — EXT-137 — Owned camera and sensor map linkage

- **MUST do:** Associate authorized cameras/sensors with measured or configured locations.
- **Trigger/inputs:** Enrolled source and location evidence; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Pin, stream/sample and location provenance; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** camera/device adapters. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Configured installation position is distinguished from measured GPS; revocation stops access.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.138 — EXT-138 — Weather traffic and hazard layers

- **MUST do:** Inspect licensed/current environmental layers.
- **Trigger/inputs:** Area/time/source choices; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Layer, legend, coverage and age; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** external data adapters. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Stale/no-coverage/errors stay explicit; forecast and observation are distinguished.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.139 — EXT-139 — Grounded environmental interpretation

- **MUST do:** Explain observed surroundings from cited authorized data.
- **Trigger/inputs:** Area/time and permitted observations; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Evidence-linked detections/hypotheses; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** vision/analysis tools, source policy. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** No-data and insufficient resolution prevent unsupported object claims; confidence calibrated where evaluated.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.140 — EXT-140 — Indoor and relative positioning

- **MUST do:** Display compatible indoor/relative fixes with calibrated transforms.
- **Trigger/inputs:** Site/anchor/frame and sensor observations; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Floor/relative coordinates, uncertainty; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** positioning hardware/gateway. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Uncalibrated frames do not become geographic coordinates; real hardware/calibration evidence required.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.141 — EXT-141 — Durable location watch missions

- **MUST do:** Run authorized location/environment watches through backend/edge ownership.
- **Trigger/inputs:** GeoWatch and schedule; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Checkpoint, execution status and delivery evidence; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** existing job/event/notification services. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Worker restart/browser closure/consent expiry exercised without duplicate alerts.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.142 — EXT-142 — Map layers and live subscription budgets

- **MUST do:** Bound loaded layers, device updates and histories.
- **Trigger/inputs:** Visible area, selected entities and policy; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Budget/health/readiness measures; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** subscription ownership and telemetry. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Named workload/device latency/memory/frame measures; hidden panels release nonessential subscriptions.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.143 — EXT-143 — Location privacy sharing and retention

- **MUST do:** Enforce precision/tenant/sharing/expiry controls.
- **Trigger/inputs:** Actor, object and disclosure scope; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Authorized redacted views and audit; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** existing consent/permissions/history services. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Cross-tenant/expired export refuses; Stop sharing reaches all active recipients/subscriptions.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.144 — EXT-144 — Map evidence export and workspace restore

- **MUST do:** Save allowed view state and export attributed evidence.
- **Trigger/inputs:** View/layer/time and authorized output; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Restored layout and source-linked export; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** workspace store, export jobs. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Restore never restarts capture/commands; exports preserve provenance and omit credentials.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.145 — EXT-145 — Extensible device adapter registry

- **MUST do:** Register versioned supported device capabilities.
- **Trigger/inputs:** Adapter/device/firmware metadata; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Supported/unsupported telemetry/action matrix; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** existing discovery/ToolBus. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Discovery is distinct from invocation; unsupported actions have explicit reasons.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.146 — EXT-146 — Scoped device enrollment

- **MUST do:** Enroll owner-authorized devices/gateways and verify identity.
- **Trigger/inputs:** Enrollment proof and credential reference; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Bound identity/scopes and health; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** vault, authentication, gateway. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Wrong/revoked device credentials refuse without leaking secrets; removal terminates access.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.147 — EXT-147 — Local radio and LAN bridge

- **MUST do:** Discover/connect supported local equipment through compatible gateway/client.
- **Trigger/inputs:** Local gateway, protocol and permission; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Verified enrollment/transport state; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** native/edge agent, radio hardware. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Cloud clients do not claim local radio reach; unsupported iOS paths remain disabled with alternatives.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.148 — EXT-148 — Home automation gateway integration

- **MUST do:** Read/control compatible home entities through supported controller APIs.
- **Trigger/inputs:** Entity and bounded operation; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Actual state/receipt and failure; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** home gateway adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Fan/light harmless state change observed; locks and higher-impact operations use stronger policy.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.149 — EXT-149 — Broker and constrained-device telemetry

- **MUST do:** Ingest scoped MQTT/CoAP-compatible observations.
- **Trigger/inputs:** Authorized topics/resources and schema; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Source/sequence/time/availability; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** broker/gateway adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Retained/duplicate/out-of-order messages handled; transport QoS is not actuator execution.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.150 — EXT-150 — Wide-area cloud and cellular relay

- **MUST do:** Connect supported remote assets through authenticated provisioned services.
- **Trigger/inputs:** Registered asset/service and scopes; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Link/telemetry/command readiness; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** WAN/manufacturer/edge adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Outage/deadline/reconnect cases; distance does not imply universal support.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.151 — EXT-151 — Satellite communications adapter

- **MUST do:** Support compatible provisioned satellite telemetry/control gateways.
- **Trigger/inputs:** Modem/service/capability settings; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Measured link/latency/cost/coverage state; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** satellite hardware/service adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Hardware-backed exchange and blackout handling; no direct satellite instrument access asserted.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.152 — EXT-152 — Vehicle telemetry and navigation

- **MUST do:** Expose compatible vehicle state and supported navigation destinations.
- **Trigger/inputs:** Owned vehicle and explicit request; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Battery/charge/location and permitted receipts; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** manufacturer adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Actual vehicle/version/scopes verified; navigation does not claim remote autonomous driving.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.153 — EXT-153 — Robotics and drone supervision

- **MUST do:** Supervise supported controllers with telemetry and bounded mission interfaces.
- **Trigger/inputs:** Registered controller/mission/operating envelope; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Actual state, local safety status and result; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** robotics/autopilot edge adapter. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Simulator evidence separated from hardware; arming/motion blocked without fresh valid local prerequisites.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.154 — EXT-154 — Typed natural-language device commands

- **MUST do:** Resolve spoken/typed intent into validated scoped operation.
- **Trigger/inputs:** Request, selected target and actor; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Proposed command/policy result/receipt; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** planner, ToolBus, independent policy. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Ambiguous device/action requires disambiguation; model cannot expand authority.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.155 — EXT-155 — Device execution receipts and reconciliation

- **MUST do:** Track command state through device evidence.
- **Trigger/inputs:** Command ID and adapter updates; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Acknowledged/executed/rejected/unknown outcomes; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** command ledger, observations. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Lost receipt reports unknown; actual state reconciles without blind repeated movement.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.156 — EXT-156 — Device stop and authority revocation

- **MUST do:** Expose supported Stop and revoke pathways with honest reachability.
- **Trigger/inputs:** Stop/revoke target and actor; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Device acknowledgement or unavailable/unknown state; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** local controller, policy, gateway. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Local hardware stop remains independent; link loss does not falsely report successful remote stop.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.157 — EXT-157 — Expiry replay and duplicate protection

- **MUST do:** Prevent stale/replayed/duplicated physical commands.
- **Trigger/inputs:** Signed command/deadline/state version; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Execution or refusal evidence; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** idempotency, outbox, adapter policy. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Disconnect/reconnect cannot replay expired movement; duplicate requests do not duplicate actuation.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.158 — EXT-158 — Physical operation envelope and interlocks

- **MUST do:** Validate manufacturer/controller/local prerequisites for supported physical actions.
- **Trigger/inputs:** Operation/state/envelope/version; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Independent policy decision and device refusal; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** local certified/supported controller, governance. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Stale sensors/lost link/invalid boundary refuse; no spoofing or bypass of proximity/interlock controls.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.159 — EXT-159 — Device simulation and commissioning proof

- **MUST do:** Stage adapters against mocks/simulators before controlled hardware tests.
- **Trigger/inputs:** Adapter/version/test plan; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Separated simulated and physical evidence; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** existing sandbox/evals, device fixture. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Success/failure/deadline/stop/recovery proven for chosen hardware; simulator success is not hardware success.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### CAP — proposal.ext.160 — EXT-160 — Connector lifecycle observability and retirement

- **MUST do:** Measure health/version/support and retire safely.
- **Trigger/inputs:** Adapter inventory/events/retirement request; validate through section 19.3, with explicit scope and authority.
- **Result/display:** Audit, outage impact, cleanup and revoked access; retain source, timestamps, missing-state reason and evidence IDs.
- **Production caller/dependencies:** telemetry, registry, consent, backlog. Resolve canonical implementation owner and actual caller in the living backlog; do not count registration as execution.
- **Access/failure:** sections 18.1/19 apply. Unsupported, denied, expired, stale, disconnected and unknown outcomes remain distinct; never invent a successful observation/action.
- **Acceptance MUST prove:** Retirement stops missions and subscriptions, preserves required audit and declares affected capabilities.
- **Completion:** UNVERIFIED; source wiring, real caller/result/display and applicable recovery/device evidence required.

### Appendix H verification and handoff

This update adds exactly 40 requirement contracts, EXT-121–EXT-160, and retains all earlier baseline and extension contracts. Catalogue totals: 233 baseline records + 160 proposed requirement contracts = 393 contract records, before overlap reconciliation. This is not an implemented-capability count. Production code, registry flags, device enrollment and live-trading settings are unchanged. Continuing agents MUST add the selected canonical work packages to the existing backlog with real dependencies and measured acceptance, then implement flow by flow.

### Overlap crosswalk with the preserved DEV/GEO annex

The preserved 20 DEV and 8 GEO rows remain mandatory. The 393 count above refers specifically to CAP headings (233 baseline + 160 EXT); it excludes those 28 annex rows. Across these registers there are 421 requirement records before reconciliation, not 421 distinct capabilities. Do not add either number to deployed capability totals. Use the following trace to implement shared behavior once while retaining all acceptance criteria.

| Preserved annex requirements | Detailed contracts in Appendix H |
|---|---|
| DEV-001–005 | EXT-145–147, EXT-150, EXT-160 |
| DEV-006–009 | EXT-124–125, EXT-137, EXT-149, EXT-154–155 |
| DEV-010–011 | EXT-143, EXT-146, EXT-148, EXT-154, EXT-158 |
| DEV-012–016 | EXT-128, EXT-152–153, EXT-155–158 |
| DEV-017–020 | EXT-141–142, EXT-145–146, EXT-155–160 |
| GEO-001–003 | EXT-126–127, EXT-136, EXT-143–144 |
| GEO-004–005 | EXT-121–125, EXT-128, EXT-130, EXT-152 |
| GEO-006–007 | EXT-131–140 |
| GEO-008 | EXT-129–130, EXT-141, EXT-143–144 |

Canonical IDs and net-new counts MUST be settled by implementation reconciliation, with every DEV/GEO/EXT outcome linked to its caller and tests. No earlier annex row is retired by this crosswalk.
