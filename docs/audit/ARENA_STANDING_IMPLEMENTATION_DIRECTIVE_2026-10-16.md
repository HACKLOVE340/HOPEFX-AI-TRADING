# Arena standing implementation directive — 2026-10-16

## Owner instruction and scope

The owner requested this document be committed to the current Arena branch so that the unfinished work discussed with ChatGPT is carried forward while other jobs are performed. This is a standing implementation queue, not a claim of completion, an automatic agent trigger, or authority to override repository safety and approval requirements.

Continue on `arena/340fc2bc-hopefx-ai-trading` from its freshly fetched HEAD. Preserve newer commits and unfinished work. Do not restart the audit or duplicate working subsystems. Read AGENTS.md, CLAUDE.md and relevant repository skills first. This directive supplements the existing specifications; reference their owners rather than copying competing specifications.

## Read and reconcile at every resumption

Read the current versions of:
- `audit-2026-10/HANDOVER.md`, especially the latest dated section.
- `audit-2026-10/IMPLEMENTATION-BACKLOG.md` and `FINDINGS.md`.
- `audit-2026-10/HOPEFX_INSTITUTIONAL_AI_HUB_EXPANSION_2026-10-13.md`.
- `audit-2026-10/AI_HUB_HEAD_VOICE_MEDIA_IMPLEMENTATION_2026-10-13.md`.
- `docs/audit/CORRECTION_REGISTER.md`, `docs/ai/MASTER_OUTSTANDING.md`, relevant architecture/ADR documents and `docs/REGISTRY.toml`.

Run the project backlog and register instruments before quoting current counts. Reconcile this queue with actual callers and runtime evidence: a file, route, registry entry, test fixture or document alone does not prove a usable feature. Existing owner decisions and approved prototypes remain binding.

## Required work and acceptance evidence

### A. AI Hub intelligence grounded in the Bops reference
Locate the exact Bops repository/reference recorded in the existing expansion document and prior owner instructions. Do not substitute a similarly named project or invent a URL. If the reference is unavailable, record that precise dependency and continue independent work.
Map reference capabilities to existing HOPEFX components, identify real gaps, review licensing and adapt through the established architecture. Demonstrate one complete user task through the real AI Hub, with grounded context, permission checks, tool results and a usable outcome. A copied feature inventory is not completion.

### B. Reasoning, task execution and agent cooperation
Inventory every registered department/agent, including trading, model intelligence and operations; distinguish registered, callable, connected and runtime-proven.
Trace task intake, context retrieval, bounded planning, routing, tool invocation, handoff, results, verification and final user response. Reuse the existing gateway, ToolBus, memory, jobs and audit boundaries.
Handoffs must carry task identity, objective, relevant evidence, permissions, deadlines and result/error state. Bound recursion, retries, cost and duplicate side effects. Preserve tenant isolation, cancellation and restart behavior.
Expose concise decision explanations and evidence rather than claiming access to private model reasoning. Demonstrate a task requiring multiple departments, an unavailable department, a failed tool, cancellation and a recoverable interruption. Trading agents cannot bypass canonical risk or execution controls.

### C. Natural voice and responsive presence
Complete the real listen/transcribe/respond/playback flow through supported providers. Connect listening, thinking, speaking, interrupted, unavailable and error states to actual events. Support interruption, stop, retry and text fallback without duplicate execution or repeated speech.
Use short acknowledgements only when useful and truthful; never fabricate progress while a tool has not started. Verify microphone permission denial, missing audio provider, latency and cancellation. Separate emulated browser evidence from physical-device proof.

### D. Head and animated 3D background
Preserve the owner's selected head appearance and colours and existing workspace decisions. Reuse the established presence state machine; animation must reflect measured states.
Implement the requested background through the existing design/3D architecture, with reduced-motion, low-power and unsupported-device fallbacks. Measure rendering and interaction cost, especially narrow and tablet viewports.
Follow the repository prototype/approval rule for major UI changes. Record the actual approval or the remaining decision; this document alone does not approve a new visual design.

### E. Narrative into computed display surfaces
Turn applicable AI results into real charts, tables, evidence views, media players and action previews using the existing panel/schema machinery. Preserve a readable textual answer.
Each displayed value must carry a source, timestamp, scope and measured/unavailable state; never invent live prices, performance, balances, device readings or provider success.
Untrusted model output must not execute arbitrary code or HTML. Validate descriptors and preserve authorization and provenance. Prove the complete request-to-computation-to-display flow, including invalid data, stale data and provider failure.

### F. Multi-panel media workspace
Reconcile existing panel support with the requested 5/10/20-panel layouts; measure supported limits rather than claiming unlimited simultaneous operation.
Support video, music/audio and agent activity where real adapters exist. Label unavailable providers clearly. Preserve existing head-only and workspace constraints.
Verify panel identity, isolated loading/error state, close/cancel cleanup, persistence/recovery where intended, keyboard/touch access and resource budgets under concurrent panels.

### G. Every page becomes an operating surface
Use the existing route inventory and institutional page standards. Prioritize trading, positions, orders, journal, performance, AI Hub and admin workflows by impact.
Replace decorative controls and navigation-only substitutes with authorized in-context operations and record-level detail where required. Include loading, empty, validation, error, retry, cancellation and permission states.
Reconcile uncalled API and write-route inventories with real user flows; do not expose every endpoint merely to improve a coverage count.
Prove phone/tablet behavior, keyboard/focus, contrast, reduced motion and source/data freshness. Preserve default density unless an approved density decision authorizes changes.

### H. Financial truth and release blockers
Retain brokerless paper lifecycle proof: entry, price movement, equity/unrealized P&L, partial/full close, realized balance, recent trades, performance/charts and restart reconciliation. Ensure no invisible/background startup trades or fabricated counters.
Keep balance-source reconciliation, missing data and stale-model status explicit. A blocked stale model is not fixed by disabling the age gate.
Record retraining/promotion as owner-controlled work; this directive does not authorize training, promotion, live trading or deployment.

## Scheduling alongside other work

At the beginning of each substantive session, reconcile the queue and select the highest-impact unblocked slice, accounting for urgent security, correctness and current assigned work. Carry the queue forward rather than silently dropping it when another task arrives.
At each checkpoint, show which item advanced, the exact evidence, what remains and the next unblocked step. If urgent work consumed the session, record the deferral reason. Do not perform unsafe unrelated changes merely to show progress.
Continue implementation within existing authorization; ask only for genuinely unresolved decisions, required approvals, credentials or external dependencies. A blocked item must not halt independent permitted work.

## Tracking and completion protocol

Link this directive into the implementation backlog and latest handover at the next implementation checkpoint. Map A–H to existing workstream/finding IDs; add new IDs only for genuinely uncovered scope. Keep one authoritative status per item.
For each slice record: affected user flow; existing implementation; missing connection; acceptance conditions; dependencies/approval; failing-first regression where applicable; implementation; commands and exit results; runtime evidence; residual limits; commit.
Use `not started`, `in progress`, `blocked`, `implemented but unverified` or `verified` accurately. Mark verified only after the real caller reaches the behavior and applicable checks pass.
Regenerate `REMAINING.md` through `audit-2026-10/build_remaining.py`; never hand-edit generated counts. Run relevant document, register and gate-evidence checks. Do not weaken tests or gates to obtain green results.
Commit coherent checkpoints and push to the same Arena branch; verify the remote contains them. Preserve all unrelated work. Do not merge to main or deploy.
Report targeted tests separately from full suites and CI. Never claim this entire queue is complete from the fix-register percentage.

## Definition of completion

The owner-requested capabilities have working user entry points, canonical backend integration, correct permissions, truthful visible states, error/cancel/recovery behavior and reproducible runtime evidence. Remaining owner decisions, unavailable providers, physical-device gaps and unrun suites are explicitly listed. Documentation is the instruction and evidence index; working behavior is the deliverable.

## Whole-application repair mandate — owner clarification, 2026-10-16

The owner clarified that this instruction covers **everything already supposed to be fixed inside the application**, not just AI Hub or the eight tracks above. A–H are highlighted workstreams within the full programme; they are not a scope ceiling.

### Rebuild the complete remaining-work inventory without restarting the audit
Discover the repository's tracked Markdown and specification documents, audit registers, backlog files, plans, handovers, owner decisions, CI failures and prior repair evidence. Read relevant content, including the complete MASTER_OUTSTANDING, HARDENING_BACKLOG, AI Core remaining plans and programme plans; use source ownership and dated evidence to resolve duplicates and stale claims.
Reconcile each actionable requirement with current branch code, actual callers, migrations, tests and runtime. Classify it as verified complete, partial, disconnected/unreachable, missing, regression, blocked by an owner decision, or unverified. Preserve closed repairs unless new evidence demonstrates a regression.
Do not infer that every sentence in every document is a new requirement. Distinguish superseded plans, proposals, rejected alternatives and historical findings from standing owner instructions. Record conflicts with their sources.

### Coverage of the repair programme
Include frontend and navigation; backend APIs and background workers; authentication, roles and tenant isolation; notifications; generated-strategy registration and activation; streaming, timeout and cancellation; brokerless paper trading and account reconciliation; Redis multi-worker consistency and restart recovery; AI providers, memory, tool routing, departments, jobs and runtime controls; ML data integrity and status; broker adapters and execution/risk safeguards; database schema/migrations and financial precision; payments, subscriptions, affiliate and marketplace behavior; security defects; build/install/startup, WebSocket connectivity, configuration and deployment readiness; observability, accessibility, responsive layouts and performance.
This list routes inspection; it does not claim every named area is defective or authorize live activation. Follow the evidence to additional outstanding work.

### One complete queue, verified in dependency order
Map every outstanding actionable item to an existing canonical finding/workstream or create a unique linked item where none exists. Record source, impact, affected flow, dependency, acceptance evidence and current status.
Prioritize security and financial correctness, then broken end-to-end workflows, then partial/disconnected capabilities, then usability and performance. Repair shared root causes before duplicating local fixes.
Complete each authorized unblocked slice with meaningful regression evidence and real integration/runtime proof where applicable. Continue to the next item; do not stop at an inventory, a plan, a placeholder or a single successful unit suite.
Do not claim that every mistake has been found. State inspection coverage and remaining blind spots, including external services, physical devices and production-only paths that were not exercised.

### Required checkpoint output
At each implementation checkpoint reconcile the canonical registers and generated reports, list exactly what changed and was tested, and preserve the complete remaining queue in the handover. Identify blockers with the precise decision or dependency needed and continue independent work.
The completion claim must account for the whole standing repair programme, not only the selected task, AI Hub list or finding-register denominator.
No deletion of working features, gate bypass, fabricated test results, model promotion, real-money trading, production deployment or merge to main is authorized by this clarification.


## I. Whole-platform lifecycle maintenance department and workspace

### Owner direction — 2026-10-16
Design a dedicated department and substantial layered workspace responsible for coordinating maintenance across the whole platform, including the AI and trading lifecycles. This is part of the standing repair programme, not a replacement for its existing queue. The requested experience is institutional in depth, operability and clarity.

**Architecture status: unverified.** Earlier conversation inferred that no complete department exists, but no exhaustive architecture inspection established absence. First inspect existing departments, model intelligence, awareness watchers, operations, monitoring, incidents, jobs, audit, agent coordination and frontend surfaces. Document what already owns each responsibility. Extend and compose those systems; create a new department only for a demonstrated ownership gap. Do not duplicate services or infer that draft-only code improvement equals autonomous maintenance.

### Ownership and lifecycle
Give each incident or maintenance task a durable identity, accountable department/agent, affected services and accounts, severity, evidence, dependencies, current state and next action.
Cover market data quality and freshness; feature pipelines; model provenance, evaluation and drift; signal generation; pre-trade risk checks; paper execution; broker execution status; orders/fills; positions; balances and reconciliation; AI providers, memory, jobs and tool execution; security, infrastructure, persistence and frontend failures.
Separate technical health, data quality, model validity and trading performance. A healthy service does not establish a profitable strategy. Unknown and stale measurements must remain visible.

### Layered workspace design
1. **Overview:** measured service/lifecycle health, critical incidents, affected scope, responsible agents, active repairs, blocked approvals and data age. Allow immediate drill-down from every actionable summary.
2. **Lifecycle explorer:** trace data → features → model → signal → risk → order → fill → account reconciliation using existing identifiers and source links. Also trace AI request → provider/tool → job/handoff → verified result. Show the first failed boundary and downstream impact without claiming causality unsupported by evidence.
3. **Incident investigation:** timestamped evidence timeline, logs/traces/metrics with access controls and secret redaction, related changes, reproduction, hypotheses, confirmed cause and affected scope.
4. **Repair workbench:** proposed repair, scope/diff, authority, regression tests, execution evidence, approval state, rollback/recovery plan and post-repair verification. Drafted, approved, applied and verified are distinct states.
5. **Agent coordination:** department inventory, capabilities, ownership, assignments, handoffs, dependencies, deadlines, failures, duplicate-task prevention and escalation. Do not display private model reasoning; show concise operational explanations and evidence.
6. **Model and data operations:** provenance, freshness, evaluation history, drift, missing data, candidate versus serving identity and blocked promotion reasons. Training, promotion and live activation remain separate controlled operations.
7. **Trading integrity:** brokerless paper lifecycle, order/fill reconciliation, equity and realized/unrealized P&L, restart recovery and risk-gate events. Live state is observational unless a separately authorized canonical action exists.
8. **History and assurance:** searchable incident/repair history, evidence-backed closure, recurrence, audit trail and measured recovery performance. Display absent measurements as unavailable.
9. **Configuration and permissions:** scoped maintenance policies, alert thresholds, approved runbooks, role boundaries and approval requirements. No arbitrary shell, unrestricted code execution or generic privileged action endpoint.

### Interaction and visual requirements
Provide a clear global overview with progressively deeper detail rather than placing every control on one screen. Reuse existing design tokens, density tiers, panel system, inspectors and navigation conventions.
Keep incident context when moving between lifecycle, evidence and repair views. Support filtering, sorting, record detail, shareable routes and persistence where appropriate.
Design loading, empty, stale, disconnected, permission-denied, partial failure, retry, cancellation, approval-pending and recovered states. Make critical status understandable without colour alone.
Cover desktop, tablet and phone priorities; keyboard navigation, focus return, screen-reader labels, touch targets and reduced motion. Measure resource use before choosing expensive visual effects.
Produce the repository-required read-only flow prototype for owner review before major production UI changes. The owner has authorized design preparation and inclusion in the programme; that is not approval of an unseen prototype.

### Controlled maintenance behavior
Use existing authenticated routes, canonical jobs, ToolBus, audit and risk boundaries. A monitoring event may open a task; it must not silently authorize a repair.
Reuse approved safe runbooks for bounded recovery where current policy permits it. Code changes remain draft-only under ADR 0022 unless the owner approves a separate governance change.
Protect account isolation, secrets, financial records, kill switches and stale/drift gates. Preserve existing approval requirements for production changes, model promotion and live trading.
Design interrupted repair, worker crash, duplicate delivery, provider outage, lost connection and failed rollback behavior. Never label a repair successful until the relevant workflow is verified after the change.

### First implementation checkpoint
Deliver an evidence-backed architecture map, existing-versus-missing ownership matrix, linked backlog items and a staged flow prototype. Include one concrete incident journey from detection through verified recovery, with a failure/refusal branch.
Then implement approved vertical slices, beginning with overview → actual incident → evidence → existing authorized response → verified outcome. Use real sources and label fixtures.
Acceptance requires meaningful failure injection where relevant, permission tests, interruption/recovery proof, runtime evidence and responsive/accessibility checks. Keep unavailable adapters and physical-device gaps explicit.
Update the canonical backlog and latest handover, regenerate reports with their scripts and commit/push checkpoints on the current Arena branch. Do not mark this department built merely because this section exists.


## Operational screens first — owner design requirement, 2026-10-16

Applies to all operational pages and the maintenance workspace: **operations must outweigh explanatory prose**. The owner explicitly rejects pages that describe capabilities without providing usable on-screen operations.

- Lead with the actual workflow: live or truthfully unavailable data, operable tables, charts, filters, sorting, record inspectors, contextual controls and visible results. Choose controls appropriate to the user's task; do not add buttons merely to increase density.
- Keep headings, labels, status messages and essential instructions concise. Move extended explanations, methodology and reference material into contextual help or dedicated documentation. Do not remove information needed to act safely, understand financial risk, resolve errors or use assistive technology.
- Perform applicable operations in the current working context. Use inline detail, inspectors, drawers or dedicated detail routes according to the flow; preserve filters and selection on return. A button that only sends the user to another descriptive page does not satisfy the requested operation.
- Every action must reach its authorized backend behavior, show pending/success/failure states, handle cancellation or retry where applicable, and update the affected data. Preserve required confirmations and approvals for consequential actions.
- Never replace explanatory placeholders with fabricated charts, dead controls, sample data presented as live, or unauthorized write actions. An unavailable capability needs a concise honest state and a real next step where possible.
- Audit operational routes for prose-heavy sections, static capability cards, navigation-only substitutes and dead controls. Reconcile findings with F-35/F-37/F-40/F-41 and existing page standards instead of creating parallel counts.
- In the prototype and runtime proof, demonstrate what the operator can inspect, change, execute, verify and recover **on screen**. Show representative populated, empty, error, stale and permission-denied states. Owner review must assess actual task completion and information hierarchy, not the amount of text or number of controls alone.
- Keep legitimate policy, legal and reference-document pages as documents. This instruction transforms operational screens; it does not require turning every document into an interactive control panel.

Required outcome: concise language supporting a deep working interface. A descriptive page, feature inventory or documentation-only implementation cannot close an operational UI work item.


### Scope clarification — every page, owner instruction 2026-10-16

The operational-first design review applies to **every routed page across the platform**, not only maintenance or AI Hub. Inventory all routes, including admin, trading, account, onboarding, public and documentation surfaces, and record a per-page disposition with no silent exclusions.
For each page define its user's purpose, necessary information, meaningful interactions, actual data/actions and proof of completion. Reduce redundant prose and descriptive feature cards; surface the tools required to accomplish that purpose.
For legal, policy and reference content, preserve required wording and reading access while applying concise surrounding UI, search, navigation and contextual interaction where useful. These pages are included in the review; their purpose does not justify invented financial or maintenance controls.
Reconcile this requirement into the existing page-by-page backlog and prototype coverage. No global completion claim is valid while pages remain unreviewed or controls remain unverified.


## Visual design and implementation brief — owner authorization, 2026-10-16

The owner authorized design documentation and implementation preparation after asking for stronger visual design than conventional text-heavy dashboards. Deliver tangible visual concepts and working prototypes, then implement approved designs. Do not substitute repeated descriptions for visible design output or claim any concept is objectively "the best in the world."

### Design direction
Use a coherent HOPEFX visual identity derived from the existing tokens, selected head, colours and approved workspace decisions. Give pages a deliberate anatomy: primary focal area, supporting evidence, contextual operations, clear hierarchy and progressive disclosure. Rich visual composition is required where it helps the page's purpose; avoid one generic dashboard repeated everywhere.
Interpret "anatomy" provisionally as explorable visual structure and layered page composition, not a confirmed request for anatomical human imagery. Present the interpretation visibly for review.
Visual motion must communicate relationships, state or transitions. A decorative animation cannot claim measured health or activity. Prefer 2D where it communicates more clearly; justify 3D by inspection, spatial understanding or a distinctive appropriate brand experience.

### Representative screens to design first
- **Landing:** a signature hero visual showing the relationship between intelligence, market analysis, risk and execution, concise value statement and clear entry action. Follow with visually demonstrated product workflows rather than long feature essays. Public visuals are illustrative unless backed by an authorized real data source; no fabricated returns or claims of institutional certification.
- **AI Hub:** preserve the selected head and existing workspace constraints. Build around a visible request/result workspace, real voice state, media/panel outputs, task progress and contextual actions. Keep source/evidence and approval states inspectable.
- **Trading:** chart-centred composition with operable orders/positions, account truth, risk context and record detail. Prioritize precision, readability and execution safeguards over decorative motion.
- **Maintenance:** an explorable service/lifecycle map alongside incidents and agent assignments, with a selected entity opening measured health, evidence, dependencies and authorized response controls. Pair the map with an accessible table/list alternative.
Extend the approved design language to the complete route inventory through page-family patterns; do not force every page into the same layout or require 3D on every route.

### Required tangible design output
Inspect the committed platform research and existing design standards first. Identify relevant source patterns and the specific usability problem each solves; do not copy branding or import unreviewed code.
Prepare three visibly distinct, comparable design directions for the landing page, with matching representative maintenance/AI Hub treatments sufficient to judge consistency. Use the same content and tasks for fair comparison. Show desktop and tablet priorities and annotate only material tradeoffs.
Build a read-only interactive prototype of the recommended direction, including selection/drill-down, in-context operations, loading/error/stale states, reduced motion and permission boundaries. Label fixture data clearly.
Present the actual prototypes for owner review under flow-prototype before major production UI changes. Preserve previously approved prototypes; identify what new decisions remain instead of reopening settled choices.
After approval, build one real end-to-end slice using canonical components and authenticated APIs. Then expand by page family, with per-route tracking and evidence. Do not create a separate throwaway production app or replace the current application.

### Acceptance and delivery
Judge the design by task completion, visual hierarchy, information density, identity, accessibility, touch/keyboard operation and measured responsiveness. Define and measure performance budgets against the existing baseline rather than inventing "smooth" claims.
Every visible action must work or truthfully explain its unavailable state. Include real failure and interruption behavior. Keep essential labels, error explanations, risk disclosures and approvals readable.
Record source paths, prototype locations, approval outcomes, changed routes, tests/build commands and runtime evidence in the existing handover/backlog. Carry all unfinished work forward with the whole-platform queue.
This brief authorizes preparation and implementation within standing rules; it does not certify prototype approval, live trading, model promotion, deployment or merge to main.


## Dashboard correction — transient AI/risk assistance, 2026-10-16
The owner rejected the initial generated dashboard as too simple and explicitly rejected its stationary AI & Risk panel. This instruction supersedes any earlier concept requiring that fixed panel or decorative AI sculpture in the dashboard.
AI/risk assistance opens as a contextual popover, peek, drawer or appropriately sized overlay when requested or when a meaningful measured event requires notice. Keep it dismissible, return focus correctly and restore the working canvas after the interaction. Routine notices may auto-dismiss appropriately; critical alerts and pending approvals remain accessible and must not disappear unread or silently approve themselves.
Retain essential trading risk limits and mandatory disclosures in the appropriate execution flow; a transient assistant is not permission to hide safety controls.
Research 50 distinct products using public official sources, synthesize compatible patterns into one coherent HOPEFX dashboard concept, and show the design. Do not copy 50 visual styles together or claim image mockups are runnable interfaces.


## Superseding priority — feature freeze and existing repairs, 2026-10-16

The owner's latest direction is to stop adding features and finish existing defects first. This priority supersedes earlier instructions to advance expansion alongside routine repairs. Preserve all proposed designs and capabilities in the backlog; do not delete them or start new departments, redesigns or reference integrations merely because earlier sections describe them.
Use Bops/REA only where necessary and authorized to resolve an existing defect. Prioritize financial/security correctness, broken existing workflows, state/restart recovery and failing checks. Reconcile current code before reopening previously fixed work.
F-35/F-37 first inspected slice: ReplayPage.tsx still sends its empty-state CTA to /ai-chart despite an existing create form, hides mutation failures in console output, and places its feedback banner behind selected-session state. The continuation issue titled "F-35 repair handoff: Replay empty-state action leaves page; failures are invisible" records source evidence and behavioral acceptance checks. This is an open repair handoff, not a completed fix.


### Replay repair evidence and correction — 2026-10-16
Issue #387 now has a tested patch at `audit-2026-10/patches/issue-387-replay.patch`: empty-state action opens the existing creation form; list error and retry are distinct from empty; step/run/delete refusals are visible; feedback is not dependent on a selected player.
Correction to the initial handoff: creation errors already have visible inline text through createMut.isError; the repair adds role=alert for announcement, rather than inventing a second creation-error display.
Executed in a focused source snapshot with pinned npm dependencies and mocked API boundaries: before repair 6 failed / 12 passed; after repair 18 passed, including the existing 11-case replay suite and seven new cases. Patch reverse-application check passed.
This is a PATCH ARTIFACT, not an applied production repair. Full repository typecheck/build, hooks, backend/browser runtime and CI remain unverified. The continuing agent must inspect current source, apply the patch if still appropriate, run full relevant checks, reconcile documentation and commit/push the actual repair. Do not mark aggregate F-35/F-37 closed from this slice.

---

## Reference-integration policy (added 2026-10-16)

The **six** external references this directive's §2 and §4 govern — OpenTerminal, NautilusTrader,
ManimGX, REA, Bops and **APEX-UI** (`REF-07`) — are now covered by **one** maintained policy: `docs/ai/REFERENCE_INTEGRATION_POLICY.md`. It holds
the pinned commits, licences, roles, boundaries, the binding rules R-1..R-23, the executable capability
wiring (department table → registry → ToolBus → invariant gate), the freshness contract, the
troubleshooting table, the verification map and the deferred work. That file is the single copy; this
directive points at it rather than restating it.

## §4C. The AI Hub composition, and the operational-workspace standard (added 2026-10-16)

The owner selected **APEX-UI** (`a8732fad1078a809cadfa810cb0d89cf4445dbed`, MIT) as the AI Hub's visual
composition and restated the page standard in the same message:

> *"Most pages in the user interface are write-up. I want them to be operational workspaces. Some parts might
> be 3-D or any other annotation. I want us to have less write-up in pages — operational working-space pages,
> elite standard — and I don't want five pages packed up inside one page."*

Both are recorded in **`docs/audit/APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md`** — the maintained
instruction for the AI Hub's layers, the typed session/run state contract, the three rendering tiers, the
prototype-first order of work and the acceptance plan — with the reference evidence in
`docs/ai/APEX_UI_REFERENCE_REVIEW_2026-10-16.md` and the binding rules **R-19..R-23** in the reference policy.

Two consequences for this directive's queue, and neither widens scope:

1. **The page standard is a repair standard.** "Left the page without saying so" and "stayed and did nothing at
   all" are both defects, and both are already measured route by route by
   `audit-2026-10/browser/drilldown.mjs` (+ `browser/score-drilldown.py`). Workstream G and F-35 are the same
   work; a page that carries five other pages is split under Directive C — nothing is removed, everything
   moves to where it is operable.
2. **Authorization is not implementation.** APEX-UI is authorized to *complete* the AI-hub commitment; nothing
   is built, and R-23 keeps the prototype rule in force. HOPEFX installs no `three`/R3F/postprocessing yet
   (React is already the compatible 19.2.6); the reference's two community-component files carry unresolved
   upstream provenance, so the composition is re-implemented rather than copied (R-21).
