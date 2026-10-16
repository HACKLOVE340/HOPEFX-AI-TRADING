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
