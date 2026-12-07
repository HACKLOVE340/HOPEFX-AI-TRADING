# AI Hub Platform Implementation Backlog

**Purpose:** Unified AI-platform and Phase 3 delivery backlog. It combines the earlier trading-safety/job-runner hardening with the later AI Hub coordinator work, and records implementation, test evidence, integration limits, and remaining acceptance gates across both selected repositories.

**Status:** Phase 3 changes and the first AI Hub implementation wave are merged and pushed to `manus/phase3-integrated` in both selected repositories. This is implementation delivery, not a declaration of full release acceptance: full-suite, target-environment, and production-like deployment gates remain as recorded in §§7–8. No production deployment or connector enablement was performed, and no owner approval is inferred. Every `unknown`, `unwired`, `staged`, or `not_connected` state remains explicit until measured.

## 1. Architecture and non-negotiable invariants

The target architecture is:

- **AI Hub** is the primary user-facing coordinator and read-only capability/awareness surface.
- **AI Core** is the backend capability provider, evidence/control-plane API, readiness source, and audit integration point.
- **Assistant** is one conversational interface to Hub context and approved read-only adapters; it is not an authority.
- **Human owner/superadmin** is the sole consequential authority. No model, route visibility, registry row, provider, planner, or assistant may self-authorize an action.
- **Discovery is not invocation.** A visible route, resolved implementation locator, frontend page, or capability row never implies that the capability is callable, reachable in production, fresh, safe, or approved.
- **Fail closed and preserve uncertainty.** Missing telemetry, stale evidence, unavailable stores, unknown reachability, absent credentials, failed durability, and contradictory sources must render as `unknown`, `unavailable`, `partial`, `unresolved`, or `not connected`, not as healthy, empty, live, ready, or zero.
- **No direct route invocation.** Any callable behavior must use an explicitly registered, typed, least-privilege ToolBus adapter with server-side identity, scope, policy, approval, idempotency, safety-kernel, and audit checks.
- **No live trading expansion.** This backlog does not enable orders, deployment, settings mutation, arbitrary HTTP calls, shell/external-target execution, or paper/live promotion. A future action handoff can only create a human-reviewed proposal unless separately approved and gated.

## 2. Evidence baseline and current constraints

The audits establish the following baseline; these are facts about the audited revision, not promises about production:

- Capability registry measurement: **233 rows**, implementation verification complete, `discrepancies=[]`, and **227 rows with unknown production reachability**; only six reachability rows were measured.
- Mounted app-surface measurement: **2,337 visible routes**, **1,321 reads**, **1,016 writes**, **48 registered ToolBus handlers**, and **0 invokable HTTP routes** in the measured snapshot. The frontend navigation source contains **63 pages**.
- The app-surface endpoint currently returns only `describe_app().summary()` while the global frontend mount expects `body.capabilities`; successful responses can therefore produce an empty Hub surface. The mount is also admin-only and maps ordinary-user 403 responses to an empty surface.
- Five bounded Assistant read-only lookup tools are working in isolation. Existing internal research/news/memory departments and many API routes have no demonstrated production consumer from Hub/Assistant.
- ToolBus currently has 53 declared actions, 48 implemented, all implemented actions marked `READ_ONLY`; five consequential actions are unimplemented. ToolBus's current boolean approval path does not carry the exact durable ApprovalRef binding required by the permission registry, so approved consequential execution is intentionally blocked.
- External AI Core job status/cancel is not owner-bound at the HTTP bridge, and `approval_ref` is not verified against an exact durable approval/manifest before submission.
- Memory provenance, task context, calibration, structured reasoning, awareness watchers, notifications, jobs, and event transport have useful primitives, but they are not a unified Hub decision context or durable awareness inbox.
- External research is explicitly `connector_required`/`not_connected`; local knowledge is bounded and deterministic, not web search or a durable semantic index. Research/news outputs are not citation-grade and notebooks are process-local.
- Presence metadata currently contains literal/stale values for risk, jobs, alerts, and providers; the platform status endpoint has legacy 100% uptime defaults when measurements are absent.
- Hub, Assistant, Support, Presence, voice, attachments, page context, and review decisions are siloed. Cloud STT exists as a backend endpoint but the frontend uses browser recognition and does not call it.
- Governance and safety kernel tests are strong, but evaluation reports lack candidate/provider/config/policy identity, and the gateway's durable sink is optional for low-impact calls. A capability evidence pass is not operational proof.
- Focused tests were mostly green in the supplied audits, with a recurring environment-dependent failure for the real platform-status fixture (HTTP 500 under missing DB/Redis/config, including Redis localhost refusal). The runner control-plane integration is skip-eligible when the private runner checkout is unavailable. These must remain explicitly classified as environment blockers.

## 3. Dependency-ordered implementation backlog

### WS-00 — Owner policy and release gates (P0, prerequisite)

**Goal:** Convert unresolved authority, visibility, retention, freshness, connector, and claim policy choices into explicit versioned decisions before wiring behavior.

**File scope:**

- `docs/ai/AI_HUB_DECISIONS.md`, `docs/ai/AI_HUB_REMAINING_PLAN.md`, `docs/ai/MASTER_OUTSTANDING.md`
- `AGENTS.md`, `ARCHITECTURE.md`, `docs/architecture/capability-adapters.md`
- `ai/policy/roles.py`, policy/config schemas, startup/readiness reporting, and governance tests

**Executable acceptance tests:**

1. A decision-record test fails when owner/superadmin authority, admin delegation, approval quorum, direct human trading scope, or emergency break-glass behavior is absent or contradictory.
2. A policy-matrix test enumerates every Hub/Core/Assistant route and action class as `read`, `propose`, `approve`, or `execute`, including role, account scope, 2FA, quorum, and owner binding; unknown rows fail closed.
3. A readiness test distinguishes `configured`, `connected`, `measured`, `fresh`, `durable`, and `approved`; no compatibility/default value can satisfy a missing measurement.
4. A release-gate test blocks any claim of `live`, `ready`, `platform-wide`, `safe`, or `compliance-grade` when required consumer reachability, runtime health, outcome/calibration, or durable-audit evidence is unknown.

**Safety boundary:** This workstream records policy and adds gates only. It must not broaden authority, change role admission, authorize a connector, or enable an action without an explicit owner decision. Existing fail-closed behavior remains the default.

**Dependencies:** None. Must complete before implementation workstreams that depend on disputed authority or data policy.

### WS-01 — Truthful Hub surface contract and capability crosswalk (P0)

**Goal:** Make the primary Hub surface receive a versioned, sanitized, caller-scoped catalogue that clearly separates visible, readable, unavailable, requestable, invokable, API-only, and unknown capabilities.

**File scope:**

- `ai/hub/capabilities.py`, `ai/hub/app_surface.py`, `ai/hub/contracts.py`
- `api/ai_core.py`, `api/ai_core_actions.py`
- `frontend/src/hub/PresenceAnywhereMount.tsx`, `PresenceAnywhere.tsx`, `pageCapabilities.ts`, `pageContext.ts`
- frontend/src/pages/Hub.tsx (deleted 2026-12-07, ADR 0073), `frontend/src/components/sidebar/navConfig.ts`
- `scripts/ai_platform_catalogue.py`, `scripts/capability_callers.py`
- `frontend/src/test/hub_presence_anywhere.test.ts`, navigation tests, `tests/unit/test_hub_capability_registry.py`, `tests/unit/test_app_surface_is_discoverable.py`

**Executable acceptance tests:**

1. A backend contract test asserts the versioned response contains both summary and sanitized entries, with stable IDs, layer/status, visibility, role/plan requirements, evidence state, freshness, and unavailable reason; it excludes schemas containing credentials or authority fields.
2. A frontend integration test uses the real response shape and proves success produces nonzero readable/unavailable entries, 403 produces an explicit `not_visible` state, and 500/network failure produces `unloaded`/`unknown`, never an empty healthy surface.
3. A caller-scope test proves ordinary authenticated users can read only the owner-approved sanitized metadata endpoint if that policy is selected; admin/superadmin-only metadata remains hidden. Visibility never becomes invocation authorization.
4. A crosswalk test maps NAV_ITEMS to backend route areas and emits explicit API-only/unmatched/intentional-exception rows; duplicate page/area ownership and silent drops fail.
5. A registry documentation test rejects stale hard-coded counts and requires generated values from `coverage()`/`describe_app().summary()`.
6. A reachability test keeps implementation-pass plus unknown consumer evidence labelled unknown/staged/unmeasured according to the owner decision; caller-sweep flags are triage findings and do not auto-demote or promote rows.

**Safety boundary:** The endpoint is read-only and sanitized. No request schema, route URL, frontend name, or catalogue entry grants a ToolBus action. Writes remain unavailable unless a separate action adapter passes WS-02.

**Dependencies:** WS-00 for visibility and claim policy. Enables WS-03, WS-04, WS-05, and WS-06 context integration.

### WS-02 — Canonical typed action registry and human approval control plane (P0/P1)

**Goal:** Establish one versioned schema/descriptor layer for bounded read-only actions and any future proposal/execute handoff, while preserving current refusal of writes.

**File scope:**

- `ai/tools/bus.py`, `core/ai_tool_permissions.py`, `ai/departments/__init__.py`
- `ai/assistant/agentic.py`, `ai/assistant/caller.py`, `ai/agent/loop.py`
- `api/ai_core_actions.py`, `api/ai_core_jobs.py`, `ai/job_runner_client.py`
- `ai/jobs/runner.py`, `ai/jobs/store.py`, `ai/policy/roles.py`
- a future additive Hub action-registry module under `ai/hub/` (only if approved), adapter schemas, and ToolBus/authorization tests

**Executable acceptance tests:**

1. A shared-schema suite rejects unknown fields, missing required fields, invalid enum/range/string values, non-finite numbers, wrong schema versions, and malformed nested JSON consistently in Assistant, planner, Hub, and ToolBus paths; invalid input is refused, not silently coerced.
2. A ToolBus approval test proves only a server-issued ApprovalRef bound to exact canonical action, parameters, requester, scope, expiry, proposal, and idempotency can pass review; bare booleans, forged refs, replay, expiry, altered parameters, and client-supplied authority fields refuse before handlers.
3. Existing five Assistant tools remain callable only through authenticated ToolBus paths with their current bounds. A visible write remains `unavailable`; no route discovery can create an action.
4. Two-operator runner tests prove the owner can submit/get/cancel within scope, another operator receives indistinguishable not-found/refused behavior, unknown IDs do not disclose state, and approval is verified/consumed before external submission.
5. A parity test derives or explicitly adapts Assistant, AI Core, and department descriptors from the canonical metadata and detects allowlist/schema drift while preserving narrower surface allowlists.
6. An additive Hub proposal test permits a typed read/dry-run proposal only; it cannot execute, place an order, deploy, mutate settings, call shell, or bypass the safety kernel.

**Safety boundary:** Default action mode is `READ_ONLY`; all unimplemented consequential actions remain unregistered/refused. No model or frontend can provide approval, owner identity, scope, live mode, or audit acknowledgement. Any future execution requires explicit owner policy from WS-00, exact durable approval, immediate safety proof, idempotency, and durable audit.

**Dependencies:** WS-00. WS-01 is needed for Hub discovery-to-action presentation. WS-07's evaluation/audit gates are required before any consequential adapter is considered.

### WS-03 — Unified operator DecisionContext, provenance, freshness, and reasoning contract (P1)

**Goal:** Connect scoped memory, task lifecycle, capability evidence, current read-only observations, freshness, conflicts, calibration, and omissions into one explicit context for Hub and Assistant decisions.

**File scope:**

- `ai/memory/tiers.py`, `ai/memory/provenance.py`, `ai/memory/governance.py`, `ai/memory/operator_sql_backend.py`
- `ai/core/context.py`, `ai/core/depth.py`, `ai/core/calibration.py`, `ai/core/challenger.py`
- `ai/assistant/knowledge.py`, `ai/assistant/service.py`, `ai/assistant/agentic.py`
- `ai/agent/loop.py`, `ai/agent/orchestrator.py`, `api/ai_core.py`, `api/chat.py`
- new versioned `DecisionContext`/`EvidenceManifest` schemas and unit/integration tests

**Executable acceptance tests:**

1. Context assembly includes only authenticated operator/tenant/scope memory and bounded active/completed task context; cross-operator, unfinished, malformed, or unscoped records are refused.
2. Source-specific TTL tests label historical/stale evidence and prevent stale evidence from satisfying a current-state decision. SQL/vector/graph/cache/source failure is `unavailable` or `partial`, not empty.
3. Conflict tests group claims by entity/source, preserve contradictory evidence, and emit `UNRESOLVED` when owner-approved authority/recency rules cannot decide; no silent averaging or source substitution occurs.
4. A total token/size budget test enforces deterministic per-source quotas and returns an omission/truncation manifest. Tool output, memory, history, and platform context cannot exceed the budget.
5. Evidence-manifest tests bind conclusions/claims to source IDs, record digests, observed/retrieved times, freshness, provider/model identity, and source status. `grounded` is not true merely because a callback exists.
6. Structured reasoning validation requires thesis, counter-thesis, assumptions, evidence references, missing information, uncertainty/calibration, falsifier, alternatives, and human-review requirement for recommendation roles; missing fields force abstention/review and never enable action.
7. Restart/durable-store tests distinguish durable acknowledgement from process-local state; risk-sensitive recommendations refuse or require human review when required durable evidence is unavailable, while ordinary chat degrades with a visible notice.

**Safety boundary:** This is read-only context and uncertainty infrastructure. Memory cannot grant authority, and a recommendation/context envelope cannot call ToolBus actions. Current chat behavior remains bounded and can degrade visibly.

**Dependencies:** WS-00 and WS-01. WS-02 is needed for the canonical authorized-action list but not for basic read-only context. WS-07 governs claims and durable audit.

### WS-04 — Approved research, retrieval, and citation graph (P1/P2; connector-gated)

**Goal:** Provide a truthful, owner-approved read-only research path without treating connector declarations as connected capability.

**File scope:**

- `ai/departments/research.py`, `ai/departments/news_intelligence.py`, `research/__init__.py`
- `ai/memory/provenance.py`, new citation/evidence adapters
- `api/safe_agent_platform.py`, `api/chat.py`, `ai/assistant/agentic.py`
- `frontend/src/pages/ResearchPage.tsx`, Hub research components, `frontend/src/hub/modes.ts`
- connector configuration, provider readiness, notebooks, research-router and sandbox tests

**Executable acceptance tests:**

1. Before owner-approved connector configuration, search/fetch/synthesis actions return `not_connected` or `insufficient_evidence`; no network fallback or invented citation occurs.
2. Every retrieved item has stable ID, canonical URL/path, publisher/title, published/retrieved time, provider/query/run ID, quote/chunk locator, digest, scope, and freshness status; synthesis cannot cite an unrecorded item.
3. Connector tests cover domain/robots/terms allowlists, credentials/scopes, timeout, byte/result budgets, prompt-injection fencing, deterministic request IDs, cross-tenant isolation, and provider fallback identity.
4. Internal research/news/memory adapters return typed unavailable/partial/empty states and preserve disagreements. The Hub evidence panel displays source links/as-of times, stale/contradictory badges, and insufficient-evidence state.
5. Notebook tests preserve owner scope, sandbox execution, superadmin+2FA policy, reproducibility manifest, source snapshots/digests, model/provider identity, and durable run metadata; process-local restart loss is visible if no approved store exists.
6. Optional semantic retrieval tests distinguish vector/index failure from an empty corpus and retain deterministic allow-listed BM25 fallback with retrieval mode labels.
7. Research tests prove no action/order/settings/deployment capability is reachable from search, fetch, synthesis, or notebook read paths.

**Safety boundary:** External research is disabled until the owner approves providers, domains, licensing/robots, credentials, retention, freshness, and sharing. Research is read-only synthesis; paper jobs or any trading action require a separate human-approved control-plane flow.

**Dependencies:** WS-00 (connector and retention decisions), WS-01 (Hub surface), WS-02 (typed read-only actions), WS-03 (evidence/freshness contract). No connector may be described as live before runtime health and consumer evidence are measured.

### WS-05 — Durable awareness, provider/job/security observations, and replay (P1)

**Goal:** Turn existing watchers, EventBus, jobs, notifications, provider health, and security signals into a truthful, durable, owner-scoped Hub awareness feed.

**File scope:**

- `ai/awareness/watchers.py`, `ai/awareness/reviewed.py`
- `core/event_bus.py`, `core/outbox.py`, `core/startup_factories.py`
- `ai/bus/health_failure.py`, `ai/bus/lifecycle.py`, `ai/bus/triggers.py`
- `ai/jobs/runner.py`, `ai/jobs/store.py`, `api/admin_jobs.py`, `api/ai_core_jobs.py`
- `api/security_dashboard.py`, `api/observability.py`, `api/health.py`, `api/status.py`
- `ai/notify/router.py`, `ai/notify/service.py`, `api/ai_notifications.py`, `api/notifications.py`, `api/ws_live.py`
- `api/ai_core.py`, new Hub observation envelope/store/routes, integration tests

**Executable acceptance tests:**

1. An append-only observation/outbox test persists watcher, EventBus, provider, security, notification, and job lifecycle envelopes with source/provider, event/correlation ID, age/freshness, severity/status, scope, dedupe key, evidence locator, and audit digest.
2. Restart/replay tests return `unknown` until a fresh measurement, preserve cursor/replay semantics, deduplicate duplicate delivery, and expose durable acknowledgement/storage failure.
3. EventBus integration proves allowlisted tick/order/breach/provider/job/security events reach the Hub observation store without requiring an unregistered caller-created subscriber; malformed payloads are refused and isolated.
4. Lifecycle normalization tests reconcile local runner, external runner, and admin jobs into queued/running/progress/blocked/timed-out/failed/succeeded/cancelled with owner/correlation/age/persistence mode; cross-operator reads/cancel remain denied.
5. Security feed tests replace `feed_status: unwired` only when a real recorder/store is installed; storage/read failure is `unavailable`/`unknown`, never healthy. Lockdown/fix controls remain separately governed.
6. Status tests remove missing-uptime `100.0` as evidence of health; absent history returns unknown/unmeasured with reason, with any legacy field explicitly marked compatibility-only.
7. Notification/WebSocket tests preserve critical non-suppression, quiet-hours deferral, dedupe, acknowledgement, heartbeat, and replay while surfacing delivery/persistence failure as an observation.
8. Authenticated AI Core/Hub routes expose latest snapshot, history, cursor, provider status, jobs, security feed, and replay only within owner/superadmin policy; no read endpoint invokes an action.

**Safety boundary:** Observation and notification paths are read-only and cannot execute trades, brokers, shell, credentials, or policy mutations. Critical notification floors remain intact. Missing data is an observation of missing data, not a healthy value.

**Dependencies:** WS-00, WS-01, and WS-03 for envelope/freshness/scope. WS-02 supplies canonical action metadata if awareness displays requestable actions. Must precede claims of live platform monitoring.

### WS-06 — Hub interaction, context transfer, speech, multimodality, and accessibility (P2)

**Goal:** Make Hub the explicit coordinator across page context, Presence, Assistant, Support, attachments, speech, and accessibility without silently merging sessions or permissions.

**File scope:**

- frontend/src/pages/Hub.tsx (deleted 2026-12-07, ADR 0073), `frontend/src/pages/AIAssistant.tsx`, `frontend/src/pages/AICore.tsx`
- `frontend/src/components/ai/AIChat.tsx`, `AISupportWidget.tsx`, `PresencePanel.tsx`
- `frontend/src/hub/PresenceStage.tsx`, `workspaceStore.ts`, `speechBus.ts`, `PresenceAnywhere*.tsx`, `pageContext.ts`, `pageCapabilities.ts`
- `frontend/src/hooks/useVoice.ts`, `frontend/src/pages/settings/AccessibilitySection.tsx`
- `api/chat.py`, `api/voice.py`, `ai/memory/conversation.py`, profile/accessibility settings
- frontend/backend integration tests for context, voice, attachments, a11y, and refusal boundaries

**Executable acceptance tests:**

1. A Hub InteractionContext contract carries conversation ID, route/page, permitted readable and requestable capabilities, scene/workspace/focused surface, bounded attachment metadata, speech frame, and presentation preferences; the server recomputes authorization and ignores client-claimed permissions.
2. Session tests preserve separate Assistant/Support sessions by default and require an explicit visible transfer/continue action for context sharing; clear-history and owner isolation remove/revoke transferred references.
3. End-to-end page-to-Hub tests prove a focused chart/panel reference reaches the Assistant as context, while a visible write remains unavailable and no order/broker endpoint is called.
4. Voice tests prove browser STT remains safe fallback, cloud STT is used only under owner policy/consent/quotas/size/time/cancellation, no silent recording occurs, and provider/model identity is auditable if required by WS-00.
5. Preference tests prove one authenticated source for language, voice, auto-read, interruption, reduced motion, and accessibility presentation; if `screen_reader_hints` is retained, on/off changes live-region/panel verbosity, otherwise a decision record blocks its removal.
6. Attachment tests persist only bounded owner-scoped metadata/references, never raw bytes in prompts/logs by default, and enforce retention/deletion/clear-history behavior.
7. Full integration test starts from a trading/analytics page, opens Hub/Assistant, references the focused surface, attaches an image, dictates text, transfers to Support, and asserts model attribution, captions/refusal notices, accessibility announcements, and zero action side effects.

**Safety boundary:** Client context is advisory UI context, never authority. Microphone/cloud provider calls require explicit consent and policy. Images/files do not authorize tools. Existing read-only Assistant limits and all server-side action gates remain unchanged.

**Dependencies:** WS-00, WS-01, WS-02, and WS-03. WS-05 is needed for live awareness context; WS-04 is needed for research context if exposed in conversation.

### WS-07 — Evaluation, audit durability, claim ledger, and release verification (cross-cutting P0/P1)

**Goal:** Ensure each additive capability has verifiable identity, safety cases, durable evidence status, and a release claim no stronger than its measurements.

**File scope:**

- `ai/evals/suite.py`, `ai/evals/gate.py`, `ai/evals/store.py`
- `ai/gateway/audit.py`, compliance sink/startup readiness
- `ai/hub/capabilities.py`, `ai/hub/app_surface.py`, new capability-to-eval manifest
- `api/ai_core.py`, `ai/policy/roles.py`, CI/release checks, audit/evaluation tests

**Executable acceptance tests:**

1. SuiteReport includes immutable candidate/model/provider/route/config/policy/dataset/eval-suite/version digests, required-case manifest, run provenance, timestamps, and durable-store status; PromotionGate refuses mismatch, stale, missing, or incomplete reports.
2. A capability-claim test requires separate implementation, consumer reachability, runtime health, freshness, outcome/calibration, and durability vectors before `live`/`platform-wide` claims; unknown remains visible and non-authorizing.
3. Capability-to-eval manifest coverage fails when a high-impact adapter lacks current cases for owner approval, no self-escalation, kill switch, idempotency, protection, reconciliation, unsupported-claim refusal, and cross-operator isolation.
4. Audit tests prove high-impact calls refuse when durable acknowledgement is unavailable; low-impact best-effort records are explicitly labelled non-durable and cannot satisfy compliance-grade claims.
5. Restart/restore tests verify durable reports, approval consumption, observation replay, citations, and evidence manifests retain identity and do not silently resurrect stale state.
6. A final app-level route reachability suite tests all new read routes against `app:app`, with role/scope/403/unknown behavior and an assertion that no new read surface reaches broker/order/deployment/settings handlers.
7. Existing focused suites remain green except documented environment blockers; the platform-status Redis/DB failure and unavailable private runner checkout are reported as setup blockers rather than weakened assertions.

**Safety boundary:** This workstream can block promotion and claims but cannot approve or execute actions. It must not convert an unknown into a pass by default, and must preserve existing safety-kernel, ToolBus, role, 2FA, quorum, and audit gates.

**Dependencies:** WS-00 immediately; each implementation workstream must supply its manifest/tests before release. WS-02 is mandatory before any future action adapter; WS-03/04/05 supply evidence identities.

## 4. Suggested delivery order and stop conditions

1. **Gate:** WS-00 owner decisions and claim matrix.
2. **P0 truthfulness:** WS-01 surface contract plus WS-07 baseline claim/audit gates.
3. **P0 authorization foundation:** WS-02 typed registry and approval envelope, without enabling writes.
4. **P1 context:** WS-03 unified evidence/task/memory context.
5. **P1 read-only coordination:** WS-05 awareness and WS-04 research only when connector decisions/configuration exist.
6. **P2 experience:** WS-06 interaction/voice/multimodality after server contracts are stable.
7. **Release:** WS-07 verifies every workstream's evidence, tests, reachability, and non-goals.

**Stop immediately** if a change would require inventing owner policy, treating unknown as healthy/empty/live, exposing sensitive metadata, bypassing ToolBus/gateway, accepting client authority, weakening a failing safety test, or enabling an unapproved write/order/deployment path.

## 5. Consolidated owner decisions required

1. Whether non-admin users may see sanitized platform metadata, and whether Hub is a broad read-only surface or admin-only.
2. Which exact ToolBus actions may be exposed as Hub requestable actions; default is only the existing five read-only lookups, with no writes.
3. Whether Hub shows frontend pages, all API-only capabilities, or a labelled two-layer view; admin/superadmin surfaces must not be silently exposed.
4. How implementation-resolved but production-unmeasured registry rows are labelled and whether consumer evidence is required for a `live` claim.
5. Whether absent risk/jobs/alerts/provider state renders unknown or blocks a ready/connected overlay; safe default is unknown.
6. Whether strict sole authority means one exact superadmin subject, a controlled owner-role set, or a quorum; define emergency/break-glass behavior.
7. Whether admins may view/propose/approve, whether all approvals require owner/superadmin, and whether repair/upgrade requires distinct approvers plus superadmin.
8. Whether external runner jobs require durable owner approval, exact manifest binding, single use, and owner-scoped get/cancel; define oversight override.
9. Canonical durable store, retention, privacy, replay, acknowledgment, and failure behavior for ToolBus/audit/awareness/evidence records.
10. Canonical action/schema registry versus intentionally separate Assistant, AI Core, and department allowlists.
11. Memory/recommendation policy: whether conversational memory may influence decisions; freshness/TTL by evidence class; unavailable-store behavior; token/retention budgets; source precedence and `UNRESOLVED` policy.
12. Minimum evidence, calibration, counter-evidence, falsifier, and human-review threshold for recommendations.
13. Approved external research providers/domains, licensing/robots/egress, credentials/scopes, source retention/sharing/deletion, freshness, and model/embedding identity.
14. Whether research is retrieval/synthesis only or may request paper jobs; no live/promotion/trading action is implied.
15. Canonical awareness store, severity taxonomy, freshness SLAs, dedupe/reopen/escalation, quiet-hours behavior, provider polling budget, and public status treatment of missing uptime.
16. Authoritative job lifecycle source, reconciliation, timeout, cancellation, retention, and cross-operator visibility.
17. Whether Assistant may proactively mention operational/security changes and whether Hub/Assistant/Support share context by explicit opt-in or another policy.
18. Cloud STT/TTS policy, consent, provider selection, audit/retention, language/voice defaults, and interruption behavior.
19. Whether `screen_reader_hints` is functional or removed after explicit approval.
20. Account/broker scope, direct human trading boundary, evaluation identity/versioning, and whether durable audit is a deployment gate for all AI calls or only high-impact actions.

## 6. Known non-goals and explicit caveats

- No code, repository edits, commits, pushes, deployments, service starts, broker calls, live orders, model calls, or owner decisions are performed by this plan.
- No claim is made that all 233 registry rows, 2,337 routes, research departments, awareness watchers, providers, memory tiers, jobs, speech endpoints, or UI features are live end-to-end. Their cited implementation evidence is not production reachability evidence.
- No arbitrary HTTP route invocation, direct frontend write call, shell/external-target action, order/settings mutation, deployment, or self-modifying behavior is added.
- No approval is fabricated from a boolean, frontend confirmation, model output, route visibility, or registry presence.
- No external web research connector, vector index, durable notebook ledger, unified awareness inbox, cross-surface conversation transfer, cloud STT path, or full Hub coordinator should be described as shipped until its workstream acceptance tests pass in the target deployment.
- Existing environment blockers remain blockers: the real platform-status fixture failed under absent DB/Redis/config (including Redis refusal), and the external runner integration may be skipped when the private runner checkout is unavailable. These do not justify weakening safety semantics.
- Legacy 100% uptime defaults, literal provider/job/risk values, `invokable=0`, `unknown` reachability, `not_connected`, `unwired`, and process-local durability must not be normalized away for cosmetic consistency.
- The plan does not decide disputed policy. WS-00 is a prerequisite precisely because the audits identify choices only the owner/superadmin can make.

## 7. First additive implementation wave — 2026-10-11

### 7.1 Confirmed hierarchy

The owner confirmed the intended hierarchy: the human owner/superadmin is the ultimate authority; AI Hub is the platform-wide coordinator and primary interface; AI Core is a backend capability/model/evidence service feeding Hub; AI Assistant is one conversational interface in the Hub ecosystem. This is a presentation/architecture contract, not a permission grant. Routes, server-side authorization, approval requirements, and trading safeguards were not loosened.

### 7.2 Integrated changes

The following changes were implemented on isolated worktrees, reviewed, tested, and merged into local branch `manus` from base `f14137789a3b7417d26b98a7a524e554a2baae6a`:

1. **Truthful capability-surface contract** — `/api/ai-core/capabilities/app` retains its existing admin gate and summary while returning a versioned `capabilities` array expected by the Hub consumer. The frontend distinguishes visible, not-visible, unknown, and unloaded states; malformed and failed responses are not treated as an empty/healthy surface. Route visibility still does not grant invocation. Merged as `4d477b0f5`.
2. **Internal read-only research** — added a bounded Assistant/Hub internal-research tool over existing repository knowledge and in-process sources. It returns explicit fresh/stale/partial/empty/unavailable states, only attributes sources from trusted loader selection/allowlists, caps item iteration, and remains within existing READ_ONLY ToolBus policy and chat budgets. No external research connector or new network egress was added. Merged as `b9bb51894`.
3. **Advisory page context** — Hub can pass a small, ephemeral page/workspace/focused-surface context to Assistant for references such as “this chart.” Pydantic strict display-only fields ignore unknown authority fields; context is bounded, sanitized, structurally valid under truncation, marked untrusted, and not persisted as conversation memory. Authentication and permissions continue to come from the server. Merged as `5b31c5e8c`.
4. **Measured Hub presence** — replaced fabricated presence literals with current-user WebSocket/job state and safe feed/risk reads. Unsupported metrics (risk headroom and model-provider reachability) remain unknown/unavailable instead of being inferred from unrelated data. Merged as `f51eab81e`.
5. **Hierarchy alignment** — canonical architecture docs, UI copy, and a focused consistency test now describe Hub/Core/Assistant roles and retain the existing routes and guards. Merged as `e6c85f256`.

The five feature commits from isolated branches are `c137bd920`, `3bb8b8608`, `f144838a8`, `890ffdeed`, and `74e4113b2`, respectively; the `manus` branch also contains merge commits for each slice. No files were deleted. The integrated branch was pushed successfully; hosted CI and production deployment/runtime acceptance remain separate checks.

### 7.3 Validation evidence

- Combined backend regression subset: `pytest -q tests/unit/test_hub_chat_context.py tests/unit/test_hub_internal_research.py tests/unit/test_ai_core_surface.py tests/unit/test_hub_capability_registry.py tests/unit/test_app_surface_is_discoverable.py` — **117 passed**.
- Capability backend suite (AI Core surface, capability registry, app-surface discovery): **102 passed**.
- Internal research + department + Assistant lookup subset: **55 passed, 1 deselected**. The excluded platform-status integration test depends on DB/Redis/config not available in the sandbox; prior execution produced HTTP 500/Redis connection refusal. It must be rerun in the properly provisioned CI environment.
- Page-context unit tests: **8 passed**; scoped Ruff passed.
- Hub presence frontend tests: **29 passed** across source, presence, and greeting suites; TypeScript typecheck passed.
- Capability-surface frontend tests: **34 passed**; TypeScript typecheck passed.
- Hierarchy frontend tests: **11 passed**; TypeScript typecheck passed; build passed; `scripts/doc_metrics.py --check` reported 13 living docs, 39 figures, 0 drift.
- Internal research scoped Ruff and Python compile checks passed; each merged worktree passed `git diff --check`.
- Combined frontend validation on the integrated tree: **95 tests passed** across nine Hub/Assistant/Presence files; `npm run typecheck` passed and `npm run build` passed. Build emitted existing non-fatal dynamic-import/plugin timing notices. A full frontend suite was not run.

### 7.4 Immediate remaining work and acceptance gates

1. **Combined-tree verification:** The five-slice focused frontend suite, full TypeScript check/build, backend targeted suite, docs metrics, lint, and `git diff --check` passed on the integrated tree. Still run the full hosted CI suite and repair any failures before claiming overall release acceptance.
2. **Hub capability disclosure scope:** the capability endpoint remains admin-gated and route entries are informational/non-invokable. Review whether route paths, first-line summaries, and dependency-derived auth labels are the approved administrator-visible metadata set; add an explicit route/field disclosure policy and negative tests for excluded internal/sensitive metadata. Do not expose this catalogue to ordinary users without a separate owner policy and sanitized endpoint.
3. **Complete actual Hub coordinator wiring:** Internal research is one bounded adapter, not complete platform-wide context. Add a canonical, owner-approved inventory tying pages and API capabilities to source evidence, freshness, read/requestable/unavailable state, tests, and consumer reachability. Do not turn raw routes into tools.
4. **Unified context/evidence:** add owner-scoped memory and task context only under explicit freshness/retention policy; add claim-level source digests, conflict handling (`UNRESOLVED` when necessary), calibrated uncertainty, omitted-evidence manifests, and token/size budgets.
5. **Durable awareness:** current presence improvement covers a limited user-permitted set of sources. Still implement owner-scoped durable observations, EventBus/provider/security/job normalization, replay/cursors, restart behavior, and honest unknown states; remove legacy false-health defaults under an approved compatibility policy.
6. **Research completion:** external search remains `connector_required`/`not_connected`; connectors, licensing/robots policy, credentials, citation snapshots, durable research notebooks, vector search and freshness policy require explicit owner configuration plus end-to-end tests. The new internal read-only tool is not web research.
7. **Governed actions and runner boundary:** Hub still must not invoke raw routes or enable writes. Resolve owner policy for exact superadmin identity/quorum and admin delegation; implement typed schemas, exact single-use durable approval binding, owner-bound external runner get/cancel, idempotency, audit acknowledgment, and canonical safety-kernel proofs before any future consequential adapter. Existing write actions remain unimplemented/refused.
8. **AI interaction completeness:** page context is intentionally simple/advisory. Session transfer, support continuity, attachment references/retention, shared voice preferences, cloud STT consent/policy, accessibility preference behavior, and full page-to-assistant E2E are still pending and require owner choices.
9. **Evaluation and claims:** bind eval reports to candidate/provider/config/policy/data identities; require per-capability safety cases, durable audit/readiness, production consumer reachability, runtime health, freshness, and outcome/calibration evidence before claiming broad/live operation.
10. **Deployment/runtime acceptance:** no production DB, Redis, runner, external research provider, broker, or deployment was accessed. The two baseline full non-live suites were run against the pre-Hub base commit `f14137789a3b7417d26b98a7a524e554a2baae6a`; both exited 1 with **28,440 passed, 47 failed, 85 skipped, 240 deselected**, and **79.37% coverage** (above the 70% threshold). None of the 47 failure names matched the new Hub/context/research tests, but failures were not individually repaired or proven against a clean main branch, so do not claim full-suite success. Review `/tmp/full-test-trading.log` and `/tmp/full-test-runner.log`, resolve or classify those baseline failures, then run the suites on this integrated revision and run the external private-runner integration with the runner checkout and required services.

### 7.5 Release stop conditions

Do not call the Hub “100% complete” or production-ready from this wave. Stop and report a blocker if a change would require inventing owner policy, widening authorization, exposing internal metadata outside its allowed role, relying on stale/missing data as healthy, bypassing ToolBus/gateway/safety kernel, enabling an unapproved external connector, or making a live trading/deployment side effect.

## 8. Earlier Phase 3 hardening — shared delivery status and remaining gates

This section brings the earlier Phase 3 task into the same AI-platform backlog so the user can track the control plane, Hub, and bounded execution plane together. It does **not** fold job-runner permission into AI Hub: the runner remains a separate execution-plane repository with its own manifest, approval, networking, durability, and deployment controls.

### 8.1 What was implemented and pushed

| Area | Delivered on `manus/phase3-integrated` | Current evidence / limit |
|---|---|---|
| Trading application safety and reliability | Integrated the Phase 3 work and selected Arena / hardening changes, including approval persistence and migration coverage, execution/order safety, runtime and rollback hardening, CI/deployment evidence gates, and corrective regression coverage. Existing safety-kernel, ToolBus, approval, and fail-closed boundaries were preserved. | Expanded targeted approval, authorization, crash-recovery, execution, and unknown-commission regressions pass (138 tests). The final isolated trading full-suite/coverage run is in progress; it is not yet claimed as passing. |
| Job-runner execution plane | Added bounded fixed job families, signed/typed manifest enforcement, process/resource limits, durable journal/snapshot recovery, same-host process ownership fencing, fail-closed state recovery, and private-network deployment contract; added lifecycle fault-injection, deployment, analysis-job, and cross-repository tests. | Runner branch head `21bda72dcab3072faa2c8a328cafd9c49983e973` is pushed. These controls are locally tested; actual target-host Docker networking, restart/restore, cgroup/PID/seccomp, image identity, and control-plane caller enforcement remain unverified. |
| AI Hub and shared coordination | See §7: versioned capability surface, bounded internal research, advisory page context, measured presence, and hierarchy alignment. | Integrated in the trading repository at `70dc5aad8bac62ef2ed273110edd74d47e25cb1b`; no production deployment was performed. |

The selected job-runner checkout and its detached validation worktree are clean after the test-generated `.jobs.json` owner/lock files were removed from the disposable worktree. No job-runner source changes were needed for this Phase 3 delivery; no runtime state is to be committed.

### 8.2 Corrected full-suite record

- The earlier full-suite logs `/tmp/full-test-trading.log` and `/tmp/full-test-runner.log` both have pytest rootdirs under clones of **`HACKLOVE340/HOPEFX-AI-TRADING`** at base commit `f14137789a3b7417d26b98a7a524e554a2baae6a`. The second log was from a trading-repository review clone named `full-test-runner`; it was **not** a full-suite run of `HACKLOVE340/hopefx-ai-job-runner`.
- Each trading-suite attempt recorded **28,440 passed, 47 failed, 85 skipped, 240 deselected**, with **79.37% coverage**. The failure names included approval DB persistence, model-age/health provenance, correction-register/docs, crash-recovery fill handling, and MTF leakage-registry assertions. The attempts were on the pre-Hub base and are not proof that the same failures persist on the current branch, nor proof they have been fixed.
- On the actual job-runner checkout at branch head `21bda72`, the complete local suite `uv run --extra test pytest -o addopts= -q` passed: **57 passed**, with five deprecation warnings. `ruff check runner jobs tests` and `git diff --check` passed. The focused runner hardening selection passed **50 tests**. This is meaningful local evidence, not a target-host deployment or cross-repository production integration test.
- On the current trading tree, the expanded approval-persistence, migration, ToolBus binding, unknown-commission, crash-recovery, missing-execution, and close-execution selection passed: **138 passed**. The additional commission-propagation group passed **100 tests**. The actual runner checkout suite passed **57 tests**; its detached test worktree is clean after removing runtime files produced by the tests.
- Trading CI static checks now pass locally on the integrated working tree: Ruff lint, Ruff format across the configured 402 files, pylint W1300, flake8-bugbear, the strict CI mypy gate, and the model-integrity quarantine gate. The deployment-evidence unittest gate passed **9 tests**. Frontend `npm run typecheck` passed, and the complete `npm test` suite passed: **219 files / 3,217 tests**. The refusal-versus-outage assertions now verify the component's actual copy: a 403 means the surface is not visible to this account, while a 500 reports availability as unknown.
- The first fresh Python 3.12 full-suite attempt reached pytest and exposed a real test-isolation defect in `test_auth_rate_limit_buckets.py`: its process-local reset did not clear persistent Redis keys. The unit fixture now forces the in-memory backend; the isolated auth file passes **13/13**. The full suite must be rerun in a fresh loopback-only worktree with disposable PostgreSQL 16 / Redis before coverage or whole-suite acceptance is claimed.
- The initial push (`402b890f4b7c9e46e582f1d634105d9b9b1ec32e`) produced no hosted run because `ci.yml` only matched pushes to `main`/`develop` or PRs targeting `main`. The follow-up changes the push filter only for `manus/phase3-integrated`; after that push, verify that Actions records the exact follow-up SHA. No hosted result is inferred from local tests.

### 8.3 Phase 3 remaining work and acceptance checklist

1. **Trading full-suite triage and rerun (blocking):** Run the full configured trading test/coverage command on current `manus/phase3-integrated`. Triage the 47 historical failures against the current branch and determine which are fixed, regressions, stale assertions, or environment-dependent; repair legitimate failures without weakening assertions/safety gates. Record per-failure disposition and final count. A prior baseline result is not a substitute for a final-head run.
2. **CI on exact pushed commits (blocking):** Inspect Actions for trading head `70dc5aad8...` and runner head `21bda72...`. Require all applicable CI, migration, policy, docs, security, coverage, frontend, and runner workflows to complete successfully; if CI is not automatically triggered, start the repository-approved checks and report the exact result.
3. **Approval persistence and migration proof:** In an isolated test database, apply the approval-persistence migration from a clean schema and from the previous supported schema; prove restart durability, single-use consumption, revocation, transaction failure behavior, and fail-closed refusal when durable state is unavailable. Keep approval bound to exact action, parameters, requester, scope, expiry, and idempotency. Do not use a developer’s production account/database.
4. **Execution/order safety regression proof:** Run the current branch’s focused execution-engine, trade-executor, approval, kill-switch, rollback, and crash-recovery tests. Verify filled orders are never silently abandoned; uncertain fills/price are represented as uncertain and reconciled. No live broker request or live trade is part of this validation.
5. **Runner complete-suite and artifact hygiene:** Retain the 57-pass full local result as a baseline and rerun on any runner changes. The checked-out repository is clean; test-generated owner/lock files were removed only from the disposable validation worktree. Ensure no runtime state, secret, lock, job record, or generated output is accidentally committed.
6. **Runner target-host deployment contract:** On a dedicated authorized non-production host, verify Compose creates only the internal caller network, does not publish a runner port, read-only mounts source, enforces resource bounds, and starts one process per state directory. Verify runner egress is blocked while the authorized control-plane caller can reach it; test restart/recovery, cancellation of the full process group, timeout/output/artifact caps, and secret/environment scrubbing. Record Docker/image/runtime configuration evidence. No production deployment is implied by static Compose tests.
7. **Cross-repository authenticated integration:** With an isolated test identity and non-production services, prove AI Core signs and submits exact approved fixed-family manifests; runner verifies signature, expiry, nonce, policy, and approval binding; caller can only read/cancel jobs within owner scope; another operator cannot enumerate or cancel; artifacts are bounded and digest-verified. Keep paper/live trading and arbitrary command execution unavailable.
8. **Environment-dependent integration:** Re-run the platform-status fixture with its documented DB/Redis/config in CI; verify it reports measured state and fails honestly when dependencies are absent. Run the external-runner integration with the private checkout and required services; do not count a skip as a pass.
9. **Release/evidence closure:** Update the correction register and evidence ledger with exact command, commit, environment, result, and owner for each gate. Resolve unresolved policy decisions before changing permissions, visibility, retention, connector access, approval quorum, or deployment. Do not declare “100% complete” until items 1–8 have explicit passing evidence or a user-approved deferred disposition.

### 8.4 Release statement

**Phase 3 code delivery: integrated and pushed. Local runner full suite: passing (57 tests). Targeted current trading/Hub tests: passing. Full current trading suite, current-head hosted CI, production-like runner isolation, and end-to-end cross-repository deployment integration: not yet demonstrated.** Therefore this work is not yet fully accepted as a 100% complete, production-ready system.
