# REF-16 — Supervisor AgentRegistry Unification Proposal

**Date:** 2026-11-17  
**Status:** PROPOSED — OWNER APPROVAL REQUIRED BEFORE CODE CHANGES  
**Scope:** Agent identity, delegation, ToolBus authorization, supervisor execution  
**Financial posture:** Read-only / paper-only. No live trading authorization.

## 1. Problem statement

The platform currently has two distinct agent execution paths:

1. **Governed chat path:** `hopefx.assistant.chat` is registered and approved as a READ_ONLY `AgentSpec`. The chat loop passes its `agent_id` to `run_loop`, which resolves the spec and applies tool allowlists, budget and time limits.
2. **Supervisor delegation path:** `AIOperations.tsx` calls the safe-platform task API. The API uses a static `_AGENTS` roster and constructs `CentralNucleus(workspace=ws)` without an `AgentRegistry`. The nucleus may generate synthetic `agent-{division}` IDs, selects divisions from prompt keywords, and calls `ToolBus.invoke(action, operator=...)` without an agent identity.

The supervisor still has meaningful controls: task ownership, human plan approval, superadmin 2FA, typed execution confirmation, ToolPermissionRegistry and invariant checks. This proposal does not claim those controls are bypassed. The defect is that per-AgentSpec identity, allowlist, budget and approval are not consistently applied to the supervisor delegation path.

The selected static specialist ID is not guaranteed to be the same division that CentralNucleus selects from prompt text. A task may therefore be approved for one specialist label while the runtime chooses a different division. This is a role-binding and audit-integrity problem.

## 2. Required invariants

1. Every executing agent has a stable, registered, approved AgentSpec ID. No synthetic identity is accepted in production.
2. The selected specialist ID, its declared division, the task plan, and the executing handler must match exactly.
3. Agent identity is server-derived from the approved task record, never trusted from user prompt text or client-supplied arbitrary fields.
4. Every tool invocation is authorized against both the global ToolPermissionRegistry/invariants and the specific AgentSpec allowlist.
5. Per-agent budget, time limit, concurrency, side-effect class, model route, data scope and approval requirements are enforced at execution time.
6. Suspended, revoked, unapproved, unknown, mismatched or expired agent identities fail closed before a tool handler runs.
7. Human approval, task ownership, superadmin 2FA and typed execution confirmation remain mandatory for the existing supervisor workflow.
8. No financial/live-trading permission is added. Existing trading routes, risk gates, kill switches and broker controls remain unchanged.
9. All selection, authorization, refusal, execution, result and cancellation events are correlated to task ID, AgentSpec ID/version, operator, approval record and ToolBus invocation ID.
10. No component may report a task as successful when its action is refused, unmeasured, cancelled, timed out or only partially completed.

## 3. Proposed target architecture

### 3.1 Single source of agent identity

Extend or seed the AgentRegistry with approved specialist AgentSpecs. Each spec must declare:

- immutable agent ID and version;
- owner and purpose;
- exact department/division binding;
- allowed ToolBus action IDs;
- read-only / paper-only side-effect class;
- allowed model/provider route;
- maximum token/cost/time budget;
- concurrency and delegation depth;
- memory/context scope;
- approval policy and required human role;
- enabled/suspended/revoked state;
- audit and provenance metadata.

Do not seed all twelve departments as executable agents merely because department modules exist. Only register a department after its implementation, tools, owner, budget, tests and failure behavior meet the acceptance contract. Others remain visible as staged/unavailable.

### 3.2 Supervisor plan binding

At task creation, store the requested AgentSpec IDs as immutable references. During planning:

- resolve each ID from AgentRegistry;
- reject unknown, suspended, revoked or unapproved specs;
- bind each plan step to exactly one approved AgentSpec and its declared division;
- validate each proposed action against that spec's allowlist;
- store the resolved AgentSpec version and plan digest;
- require approval over that exact digest.

At execution, re-resolve the spec and verify it is still approved and unchanged. If its version, allowlist, status, plan digest or division differs, require replanning and reapproval.

### 3.3 Execution and ToolBus authorization

Preferred design: create a bounded `run_agent_task` service that uses the same AgentRegistry authorization primitives as `run_loop`, but accepts a one-shot supervisor task. CentralNucleus must not independently mint identities.

The service should create a trusted server-side AgentExecutionContext containing task ID, AgentSpec ID/version, operator, approval record, budget, timeout, division and allowed actions. The context must not be constructible by a client.

ToolBus should continue enforcing its global permission registry, invariant checks, side-effect tiers, approvals, audit and fail-closed handler behavior. The agent context adds a second, narrower authorization layer; it never replaces the global checks.

Do not pass arbitrary `agent_id` strings through a client request. Do not add an optional permissive default that silently falls back to operator-only authorization for agent-originated actions.

### 3.4 Division selection

Remove prompt-keyword division selection as an authority mechanism. A model may propose a division, but the proposal must be checked against the AgentSpec selected and approved by the operator. A mismatch is refused or returned for replanning; it is never silently substituted.

### 3.5 Task graph and durability

The supervisor currently constructs graph tasks with empty dependencies and executes assignments sequentially. Preserve sequential execution until dependency edges and concurrency semantics are explicit and tested. Do not advertise parallel execution prematurely.

A separate follow-up should connect approved supervisor tasks to the durable job store/runner. That work requires restart/resume/idempotency tests and should not be smuggled into REF-16 without its own acceptance review.

## 4. Migration sequence

1. **Inventory only:** enumerate the static `_AGENTS` roster, every division, ToolBus action and actual handler; map each to an existing AgentSpec or mark it non-executable.
2. **Define contracts:** add explicit AgentSpec fields and schema validation for division, allowed tools, side-effect tier, budget, timeout, concurrency and approval policy.
3. **Seed minimum safe specs:** start with read-only supervisor agents only. Do not enable strategy, repair or risk actions until each has a reviewed allowlist and separate owner approval.
4. **Bind plan to spec:** persist selected IDs/version and plan digest; approval covers the exact binding.
5. **Route execution through shared authorization:** replace synthetic IDs and direct nucleus dispatch with the bounded registered-agent execution service.
6. **Keep ToolBus fail-closed:** preserve generic policy checks and add per-agent checks before handler invocation.
7. **Add negative tests before positive tests:** prove unregistered, revoked, suspended, mismatched, expired and over-budget agents cannot execute.
8. **Add integration tests:** exercise create → plan → approve → delegate → execute → audit → cancel through the real API/ToolBus path with controlled fake handlers.
9. **Add runtime canary:** read-only, non-financial task only; verify actual AgentSpec ID, tool calls, approval digest and audit records.
10. **Retire static roster only after parity:** preserve compatibility for existing UI/API clients during migration; do not silently break current supervisor workflows.

## 5. Required tests and acceptance criteria

### Unit / policy tests
- Unknown AgentSpec ID refuses.
- Synthetic `agent-{division}` ID refuses.
- Unapproved, suspended, revoked and expired AgentSpecs refuse.
- Selected specialist ID does not match division → refuse.
- Prompt injection requesting another division cannot change the approved division.
- Tool not in the AgentSpec allowlist refuses even if globally registered.
- Globally forbidden tool refuses even if listed in AgentSpec.
- Budget, timeout, concurrency and delegation-depth limits are enforced.
- Client cannot spoof AgentExecutionContext, operator, approval or AgentSpec version.
- Plan digest/spec version changes invalidate prior approval.
- Tool handler is not called on any refusal.
- Refusal and successful action both produce correlated durable audit records.

### API / integration tests
- Existing AIOperations create/plan/approve/delegate/execute flow remains functional.
- Approval is by an authorized reviewer and cannot be self-approved where policy forbids it.
- Execution still requires superadmin 2FA and exact confirmation.
- A delegated task invokes only the selected AgentSpec's allowed actions.
- Task ownership and cancellation semantics remain intact.
- ToolBus invariant/permission checks still run for every action.
- No broker, order, live trading or financial route becomes available.

### Release acceptance
- Static consumer and registry readiness tests pass.
- Unit and API integration tests pass with injected defects proving each refusal.
- Frontend AIOperations tests pass.
- One read-only runtime canary produces an audit trail with stable AgentSpec ID/version and approval digest.
- No new live-trading capability, broker permission or risk-gate weakening.
- Canonical project register and GATE_EVIDENCE are updated with exact test/run identifiers.

## 6. Risks and rollback

**Primary risk:** identity/authorization regression in the supervisor workflow.  
**Secondary risks:** breaking existing AIOperations clients, duplicate task execution, loss of audit correlation, incorrect division binding, budget bypass.

Mitigations:
- retain existing endpoints during migration;
- feature-flag only the new identity resolution path, default fail-closed;
- keep old execution disabled for agent-originated tasks once the new path is active;
- maintain a read-only rollback mode;
- do not roll back to synthetic IDs or operator-only authorization;
- leave trading and financial tools disabled throughout.

## 7. Approval required

This changes a security-sensitive execution and authorization boundary. Under the HOPEFX master directive, code implementation requires explicit owner approval.

**Requested decision:** approve or reject REF-16 implementation as described. Approval does not authorize live trading, financial tool access, removal of 2FA, weakening ToolBus, or enabling any currently disabled agent.
