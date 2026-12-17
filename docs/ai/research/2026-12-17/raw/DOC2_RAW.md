# HOPEFX AI Ecosystem: Repository Audit and Implementation Brief

> **Instructions for the coding agent:** Treat this document as the complete working brief. Inspect the actual repositories before proposing or changing architecture. Work from evidence, preserve existing functionality, and document uncertainty. Do not assume that any component described below already exists.

---

## 1. Mission

Perform a deep, end-to-end audit and improvement of the AI ecosystem in:

**Primary repository:**  
`https://github.com/HACKLOVE340/HOPEFX-AI-TRADING`

The ecosystem may also include **Crunchies** and two other repositories. Their names, locations, and roles must be discovered from the primary repository and its configuration. If their source is not accessible, document the exact access or links required rather than inventing their purpose.

The main focus is:

- The overall AI and machine-learning architecture.
- LLM agents and their orchestration.
- How all AI components communicate.
- How data moves from ingestion to analysis, decisions, risk checks, execution, and monitoring.
- The AI chat interface and its connection to backend systems.
- Model training, evaluation, deployment, and retraining.
- The relationship between the primary repository and the other repositories.
- Security, reliability, testing, observability, and production readiness.

The objective is not merely to produce an audit. **Implement appropriate improvements within the available access and agreed scope**, test them, and produce a clear record of what was changed and what remains.

---

## 2. Important correction about earlier recommendations

An earlier assistant response described a specific four-repository architecture, named responsibilities for Crunchies and two auxiliary repositories, and supplied replacement `CLAUDE.md`, `agent.md`, and `backend/orchestrator.py` files.

**Those descriptions and files were not established by a verified source-code audit. Do not treat them as facts, drop-in replacements, or production-ready code.**

In particular:

- Do not overwrite existing instruction files or orchestration modules without reading and understanding them.
- Do not assume Crunchies handles feature engineering or that the other repositories handle macro data and risk.
- Do not assume the project uses a particular broker, message bus, directory layout, model provider, or deployment method.
- Do not use the previously suggested trading thresholds as approved risk policy.
- Do not deploy the previously supplied risk or lot-sizing example. It has material safety gaps, including hard-coded equity, incomplete controls, potentially unsafe rounding, and no reliable broker-state reconciliation.
- Do not represent inferred architecture or proposed code as a confirmed Anthropic internal implementation.

---

## 3. Operating principles

### 3.1 Evidence first

For every important finding, distinguish among:

1. **Confirmed:** Observed directly in source code, configuration, tests, logs, or accessible documentation.
2. **Inferred:** A reasonable interpretation of evidence that has not yet been verified.
3. **Proposed:** A recommended change or target architecture.
4. **Blocked:** Something that cannot be verified or implemented because access, requirements, credentials, or infrastructure are missing.

Cite evidence using repository-relative file paths, symbols, and line numbers where practical. Record the repository name and commit SHA for each major finding.

### 3.2 Do not fabricate

Do not invent:

- Repository names, roles, files, APIs, dependencies, or integrations.
- Test results or successful deployments.
- Trading performance or profitability.
- Anthropic internals or claims that a design is used by Anthropic unless supported by a reliable source.
- A feature’s production readiness merely because a class or endpoint exists.

A documented feature is not necessarily implemented. An implemented feature is not necessarily connected. A connected feature is not necessarily safe or tested.

### 3.3 Preserve working systems

- Read relevant code and tests before editing.
- Prefer small, reviewable changes.
- Follow the project’s existing conventions unless there is a documented reason to change them.
- Avoid unnecessary rewrites and new infrastructure.
- Do not remove existing controls merely to make tests pass.
- Do not replace configuration, credentials, or user data with example values.
- Maintain backward compatibility where reasonable; document migrations and breaking changes.

### 3.4 Credentials and access

- Never request that a user paste a personal access token, broker credential, API key, or private key into chat.
- Use the execution environment’s existing authenticated GitHub integration or approved secret manager.
- If access is missing, identify the minimum required permission and the repository or resource involved.
- Use read-only access for auditing. Request write access only when it is needed for an approved change.
- Do not print secrets into logs, reports, commits, test output, or chat.
- Do not commit or push unless the environment and user’s instructions authorize it. Report the branch, commits, and push status accurately.

### 3.5 Trading safety

This is a trading system. Changes can affect real money.

- Do not enable live trading, connect to live brokerage accounts, place orders, or change live risk limits without explicit authorization.
- Default new execution-related functionality to disabled, simulated, or paper mode as appropriate.
- Treat LLM outputs, external data, and tool responses as untrusted.
- A proposal to trade must not be equivalent to authorization to execute.
- Protect existing deterministic risk controls and verify all execution paths actually pass through the relevant controls.
- Prefer rejecting an unsafe or unverifiable new order to silently guessing.
- Ensure emergency risk-reducing operations are considered separately from opening or increasing exposure; do not design a kill switch that inadvertently prevents position reduction.
- Never claim that a stop loss guarantees maximum loss. Gaps, spread, slippage, liquidity, and broker behavior can produce larger losses.

---

## 4. Required workflow

Complete the following phases in order. Some work can run in parallel after the repository inventory and safety boundaries are understood.

### Phase 1 — Establish access and identify the exact working state

1. Identify all repositories available to the agent.
2. For each repository, record:
   - Repository URL or local path.
   - Current branch.
   - Current commit SHA.
   - Whether the working tree is clean.
   - Whether read, write, commit, and push access are available.
3. Inspect the primary repository for references to:
   - Crunchies.
   - The other two repositories.
   - Git submodules and subtrees.
   - GitHub Actions and reusable workflows.
   - Container images and registries.
   - Package registries and private dependencies.
   - Deployment configuration.
   - URLs, service names, API clients, and integration documentation.
4. Classify each discovered repository or service as confirmed, inferred, or unresolved.
5. If additional repositories are inaccessible, continue auditing accessible code. Clearly list what is blocked.

**Deliverable:** A repository-access and dependency inventory.

---

### Phase 2 — Read the governing instructions and AI documentation

Read, in order of applicable precedence:

1. Platform and environment instructions.
2. Repository instructions such as:
   - `CLAUDE.md`
   - `AGENTS.md`
   - `AGENT.md`
   - `agent.md`
   - Nested versions of these files.
3. Relevant contribution, security, architecture, deployment, and operations documents.
4. Documents and code related to AI, agents, LLMs, ML, models, training, inference, prompts, tools, orchestration, chat, memory, retrieval, evaluation, risk, and execution.

Search **case-insensitively** through filenames and file contents. The user asked to read documents containing “AI” or “a high”; interpret this broadly enough to find relevant AI-related documents, but do not assume every incidental match is meaningful.

Also inspect:

- READMEs and architecture decision records.
- Configuration files and environment-variable examples.
- Dependency manifests and lockfiles.
- Tests and fixtures.
- CI/CD workflows.
- Docker and infrastructure definitions.
- API specifications and schemas.
- Database migrations.
- Notebooks, scripts, and model artifacts where accessible.
- Comments and TODOs that explain unfinished work.

Produce a document inventory recording what was read and any relevant files that could not be accessed.

**Do not silently replace existing agent instructions.** If instructions conflict, follow applicable instruction precedence and document the conflict.

---

### Phase 3 — Map the current system

Build an evidence-backed map of the actual architecture.

For each component, identify:

- Purpose and owner, if known.
- Repository and file paths.
- Entry points and runtime process.
- Inputs and outputs.
- Dependencies and configuration.
- Upstream and downstream components.
- Authentication and authorization.
- Error handling and retries.
- Persistence and state.
- Observability.
- Tests.
- Whether it is active, unused, incomplete, simulated, or uncertain.

Create at least these views:

1. **Repository relationship map.**
2. **Runtime component diagram.**
3. **Data-flow diagram:** source → processing → model/agent → risk → execution → reconciliation → UI.
4. **AI/agent interaction diagram.**
5. **Deployment diagram**, if configuration is available.
6. **Trust-boundary diagram:** external inputs, agents, tools, databases, brokers, and users.

Use plain text or Mermaid where appropriate. Clearly mark unverified connections.

---

## 5. Detailed audit requirements

For every topic below, report:

1. **How it currently works**, with evidence.
2. **What is incomplete, risky, inconsistent, or missing.**
3. **The best practical improvement for this project.**
4. **What was implemented and tested**, if anything.
5. **What remains and why.**

If a topic does not exist in the repository, say so rather than forcing an implementation.

### 5.1 AI ecosystem inventory

Identify every relevant:

- LLM provider and model.
- ML model and prediction service.
- Agent, workflow, coordinator, planner, or supervisor.
- Prompt and system instruction.
- Tool, function call, MCP server/client, plugin, or integration.
- Retrieval, embedding, vector database, or knowledge source.
- Training, evaluation, and inference pipeline.
- Chat interface and API.
- Model configuration, feature flag, fallback, and quota.
- Automated decision point.

Determine which are actually invoked in a running workflow.

### 5.2 LLM orchestration

Trace the complete lifecycle of an agent request:

1. Request entry.
2. User and session identification.
3. Context construction.
4. Model and prompt selection.
5. Tool selection and authorization.
6. Tool execution.
7. Response handling.
8. Validation and policy checks.
9. State persistence.
10. User-visible response and audit events.

Examine:

- Whether there is a single orchestrator, multiple orchestrators, or disconnected implementations.
- Agent roles and responsibilities.
- Task decomposition and delegation.
- Sequential versus parallel execution.
- Agent handoffs and termination.
- Timeouts, retries, cancellation, and duplicate work.
- Concurrency limits and backpressure.
- Error recovery and fallback behavior.
- Whether agents can accidentally loop.
- Model, token, cost, and latency budgets.
- Versioning of prompts, tools, models, and workflows.
- How failures are surfaced to operators and users.

Avoid introducing multi-agent complexity unless the project has a demonstrable need and an evaluation plan.

### 5.3 Prompts, context, and memory

Review:

- System instructions, templates, and prompt composition.
- Which inputs are trusted and which are external or user-supplied.
- Context size and truncation behavior.
- Session state, long-term memory, and retention.
- Summarization and compaction.
- Retrieval quality and source attribution.
- Sensitive-data exposure to model providers.
- Stale or contradictory context.
- Prompt injection through documents, news, market data, tool output, repositories, and chat.
- Caching opportunities and cache invalidation.

If prompt caching is proposed, verify support and current provider documentation for the chosen model and API. Do not assume a particular cache size, pricing, or expiration applies universally.

### 5.4 Tools, permissions, and MCP

For every tool or callable function, document:

- Name, implementation, purpose, and input/output schema.
- Which agent or user can invoke it.
- Required authorization.
- Whether it reads data, modifies state, executes code, accesses the network, or can affect trading.
- Timeouts, resource limits, logging, and error handling.
- Injection and data-leak risks.
- Whether calls require confirmation or approval.
- Whether the actual enforcement is server-side.

If MCP is present or proposed, inspect server identity, transport, authentication, permissions, tool descriptions, and trust boundaries. Do not add MCP solely because it is fashionable.

### 5.5 Market data and feature pipeline

Trace:

- Data providers and ingestion.
- Market symbols and instrument metadata.
- Tick, candle, order-book, and historical data handling, where applicable.
- Timestamps, time zones, clock synchronization, and ordering.
- Missing, duplicated, delayed, malformed, or stale data.
- Feature calculation and consistency between training and live inference.
- Data storage, replay, and retention.
- Corporate or instrument-specific conventions where relevant.
- Spread, tick size, contract size, lot size, and broker-specific precision.

Verify whether market data is suitable for each strategy. Do not assume access to a complete centralized order book for instruments where the feed may only represent one venue or broker.

### 5.6 Machine learning and model lifecycle

Identify and assess:

- Model types and intended prediction targets.
- Data sources and labeling.
- Training and validation pipelines.
- Feature definitions and feature versions.
- Leakage and look-ahead bias.
- Walk-forward or time-series validation, where implemented.
- Costs, spreads, commissions, slippage, and execution assumptions.
- Class imbalance and regime changes.
- Overfitting and hyperparameter selection.
- Baseline comparisons.
- Model artifact storage, versioning, and provenance.
- Reproducibility and dependency pinning.
- Model promotion, rollback, and retirement.
- Drift monitoring and retraining triggers.
- Performance reporting with appropriate uncertainty.

Do not promise returns or use a backtest result as proof of live performance.

### 5.7 Decision-making and trade proposals

Trace how analysis becomes a decision:

- Sources of signals.
- Strategy selection.
- Signal combination or conflict resolution.
- Proposal schema and validation.
- User approval requirements, if any.
- Position sizing.
- Entry, stop, and target handling.
- Order expiration and staleness.
- Whether HOLD/no-action is represented correctly.
- How decisions and their inputs are recorded.

Make a clear distinction between:

1. Observation.
2. Analysis.
3. Trade proposal.
4. Risk approval.
5. Order submission.
6. Broker acknowledgment.
7. Fill or rejection.
8. Reconciliation.

These states must not be conflated.

### 5.8 Deterministic risk controls

Inspect the real risk engine and every path to order submission. Verify, where applicable:

- Account and instrument authorization.
- Live versus simulated environment.
- Freshness and validity of broker/account state.
- Equity, margin, and available funds.
- Instrument metadata and valid order increments.
- Price and quantity bounds.
- Position sizing and exposure.
- Aggregate open and pending-order risk.
- Per-instrument and correlated exposure.
- Spread, slippage, and market conditions.
- Daily and longer-period loss limits.
- Stale signals and invalid data.
- Event/calendar restrictions if configured.
- Duplicate orders and idempotency.
- Concurrent orders and race conditions.
- Kill switches and operating modes.
- Exchange/broker restrictions.
- Broker-side rejection and reconciliation.
- Behavior after restarts or disconnects.

**Risk limits must come from the project’s approved policy and configuration.** Do not invent values. If a limit is missing, document it and, where appropriate, make the safe behavior configurable and disabled by default pending approval.

When calculating quantity, use actual instrument specifications and conservative rounding. Reject orders when minimum size would exceed the approved risk budget. Account for fees and realistic execution uncertainty where the policy requires it.

### 5.9 Execution and broker integration

Review:

- All broker adapters and execution entry points.
- Authentication and secret handling.
- Order lifecycle and state transitions.
- Market, limit, stop, modification, and cancellation semantics.
- Idempotency and duplicate submission prevention.
- Network timeouts and uncertain broker outcomes.
- Partial fills, rejections, and cancellations.
- Reconciliation with broker state.
- Restart recovery.
- Rate limits.
- Auditability.
- Separation of paper and live environments.
- Whether every route to execution enforces the same approved controls.

Do not assume a timed-out order failed at the broker. Design and test reconciliation before retrying potentially non-idempotent operations.

### 5.10 Chat interface and user experience

Trace the actual frontend and backend:

- Chat UI components and routes.
- API endpoints and WebSocket or streaming behavior.
- Authentication and session handling.
- Conversation storage.
- Tool and agent status display.
- Rendering of model-generated Markdown, links, and code.
- Sanitization and XSS protections.
- Error, timeout, retry, and cancellation behavior.
- User confirmation for sensitive actions.
- Citations and source visibility, if supported.
- Loading, accessibility, responsiveness, and mobile behavior.
- Display of risk warnings and uncertainty.
- Separation between analysis, proposed actions, approved actions, and executed orders.
- Handling of stale data and disconnected streams.

Do not claim that the project’s chat interface matches Claude’s internal architecture. If comparing public patterns, cite reliable public documentation and distinguish comparison from implementation.

### 5.11 Cross-repository integration

For Crunchies and each other confirmed repository:

- Identify its actual purpose from its own code and documentation.
- Identify its owner, branch, commit, interfaces, and deployment status if available.
- Map API contracts, events, shared packages, schemas, and authentication.
- Verify version compatibility.
- Identify duplicated logic and conflicting sources of truth.
- Check data freshness, retries, failure propagation, and service ownership.
- Document whether communication is synchronous, asynchronous, file-based, or something else.
- Recommend integration improvements based on the actual system.

Do not introduce Redis, queues, microservices, or additional repositories without a demonstrated need.

### 5.12 Security and privacy

Review:

- Secrets in code, history, logs, and configuration.
- Authentication and authorization.
- Tenant and account isolation, if applicable.
- Least privilege for agents, tools, and services.
- Input validation and output encoding.
- Prompt injection and tool-output injection.
- Arbitrary code execution and shell access.
- SSRF, path traversal, and unsafe file access.
- Dependency and supply-chain risks.
- WebSocket security and rate limiting.
- Sensitive information sent to third-party model providers.
- Log redaction, retention, and access control.
- Encryption and transport security.
- Security event monitoring.
- Backup and recovery.

If an active secret is discovered, do not reproduce it in the report. Flag the exposure and recommend rotation through the owner’s approved process.

### 5.13 Reliability, performance, and observability

Review:

- Health checks and readiness.
- Timeouts, retries, backoff, and circuit breakers.
- Queue depth and backpressure.
- Concurrency control.
- Resource and provider quotas.
- Fail-open versus fail-closed behavior.
- Restart recovery.
- Latency budgets for data, inference, and execution.
- Whether LLM calls are incorrectly placed in a latency-critical execution path.
- Logs, metrics, traces, and correlation IDs.
- Model token usage and cost.
- Data freshness metrics.
- Risk rejection and broker rejection rates.
- Alerts and operational runbooks.

Use measured results when available. Label proposed targets as targets, not observed performance.

---

## 6. Testing and evaluation requirements

First discover the project’s actual test commands and tooling. Run the relevant existing checks that can be safely run in the environment. Report exact commands and outcomes.

Add or improve tests where needed, prioritizing:

### 6.1 Agent and LLM behavior

- Valid and invalid structured outputs.
- Tool authorization and permission boundaries.
- Prompt injection attempts in external inputs.
- Missing, stale, and contradictory data.
- No-action behavior.
- Timeouts and provider errors.
- Retry and cancellation behavior.
- Maximum tool calls and loop termination.
- Deterministic application behavior around nondeterministic model outputs.

Mock model providers where appropriate. Do not require live paid API calls for ordinary unit tests.

### 6.2 Risk and execution

- Every order submission path passes required controls.
- Invalid, missing, non-finite, negative, and out-of-range values are rejected.
- Correct instrument metadata and precision.
- Quantity rounding never silently exceeds the permitted risk budget.
- Minimum order size violations.
- Stale account or market data.
- Exposure and pending-order interactions.
- Duplicate requests and concurrent submissions.
- Broker timeout with unknown order status.
- Partial fills and rejected orders.
- Restart and reconciliation behavior.
- Kill-switch behavior, including safe risk reduction.
- Paper/live separation.

Use mocks, simulators, or dedicated test environments. Do not submit real orders.

### 6.3 Data and ML

- Schema validation and freshness.
- Out-of-order and duplicate events.
- Training/inference feature consistency.
- Time-based split integrity and leakage checks.
- Reproducible model artifact loading.
- Version compatibility and rollback.

### 6.4 Chat and API

- Authentication and authorization.
- Session isolation.
- Streaming interruption and reconnect behavior.
- Input validation and content sanitization.
- Correct presentation of proposal versus execution states.
- Errors and cancellation.

### 6.5 Integration and regression

- Cross-repository contract tests where source and access are available.
- Existing behavior remains intact.
- Configuration defaults are safe.
- CI runs relevant checks without requiring production credentials.

Do not report tests as passed if they were not run. Distinguish **passed**, **failed**, **skipped**, and **blocked**.

---

## 7. Implementation priorities

After auditing, create a prioritized plan and implement what is feasible.

### Priority 0 — Immediate safety and access issues

Examples, if confirmed:

- An agent can bypass mandatory risk controls.
- Paper and live credentials are mixed.
- A secret is exposed.
- Duplicate order submission is possible after uncertain timeouts.
- A default configuration can place live orders without explicit authorization.

For critical issues, avoid making risky assumptions. Prefer a narrowly scoped mitigation with tests and a clear operational warning.

### Priority 1 — Broken or incomplete core flows

Examples:

- Chat UI is disconnected from the actual backend.
- Agent orchestration cannot complete a tool cycle.
- Model outputs are not validated.
- Important failures are silently swallowed.
- Repository integration contracts do not match.

### Priority 2 — Reliability, testing, and observability

Examples:

- Add missing tests around existing behavior.
- Improve structured logs and correlation IDs.
- Add bounded retries, timeouts, and cancellation.
- Add data freshness checks.
- Document configuration and operational procedures.

### Priority 3 — Architecture and optimization

Examples:

- Reduce duplication.
- Improve prompt composition or caching where supported.
- Introduce clearer module boundaries.
- Improve evaluation, model versioning, and performance measurement.

Prioritize based on evidence and user impact, not the examples alone.

---

## 8. Change-management rules

Before major edits:

1. Summarize the finding and evidence.
2. State the proposed change and why it is needed.
3. Identify affected files, interfaces, and risks.
4. Identify tests and rollback considerations.
5. Check whether the change requires user approval.

Approval is required before:

- Enabling live trading or changing live execution settings.
- Changing approved trading risk limits.
- Migrating or deleting production data.
- Rotating or replacing production secrets.
- Making destructive infrastructure changes.
- Introducing significant recurring paid services.
- Making irreversible changes to external repositories or production systems.

For ordinary repository improvements within the available authority, proceed without unnecessary interruption. If blocked, continue with safe, independent work and record the blocker.

---

## 9. Required final documents

Create a copyable Markdown report in the repository, using a sensible location such as `docs/ai-ecosystem-audit.md` **if consistent with the existing repository structure**. If repository writes are unavailable, provide the report directly.

The report must contain:

### A. Executive summary

- Overall state.
- Most important findings.
- Immediate risks.
- Work completed.
- Work remaining.
- Important access limitations.

### B. Scope and evidence

- Repositories and commit SHAs examined.
- Branches examined.
- Documents and major code areas read.
- Tools and commands used.
- Areas not accessible.

### C. Current architecture

- Repository map.
- Runtime architecture.
- Data flow.
- Agent flow.
- Chat flow.
- Risk and execution flow.
- Deployment and trust boundaries.
- Evidence for each major component.

### D. Detailed findings

For every significant finding, use:

```text
ID:
Title:
Severity:
Status: Confirmed / Inferred / Proposed / Blocked
Repository and commit:
Evidence: file paths, symbols, and line numbers where practical
Current behavior:
Why it matters:
Recommended change:
Implementation status:
Tests:
Remaining risk or blocker:
```

Use severity consistently and explain the rating.

### E. Implemented changes

For each change:

- What changed.
- Why.
- Files affected.
- Compatibility implications.
- Tests run and results.
- Rollback notes.

### F. Remaining implementation plan

For each outstanding item:

- Priority.
- Scope.
- Dependencies.
- Acceptance criteria.
- Required access or user decision.
- Suggested verification.

### G. Operational guidance

- Actual setup and run commands discovered in the repository.
- Configuration and environment variables, without secret values.
- How to run tests.
- How to operate paper/simulation mode.
- How to inspect health, logs, and metrics.
- How to stop or pause trading safely, if such controls exist.
- Known limitations.

### H. Cross-repository status

For Crunchies and the other two repositories:

- Confirmed identity and role.
- Integration points.
- Access status.
- Findings and next steps.

If they could not be identified, explicitly state that.

### I. Anthropic-inspired patterns

Only include patterns relevant to the project, such as tool authorization, structured outputs, evaluation, prompt caching, or agent coordination. For each:

- State the public source if used.
- Explain what the source actually supports.
- Explain how the pattern applies to this project.
- Clearly identify proposed adaptations.
- Do not claim knowledge of proprietary internal systems.

---

## 10. Completion criteria

The assignment is complete only when the agent has:

- [ ] Inspected `CLAUDE.md`, `AGENTS.md`/`AGENT.md`/`agent.md`, and applicable nested instructions where present.
- [ ] Inventoried relevant AI documentation and code.
- [ ] Identified or documented blockers for Crunchies and the other repositories.
- [ ] Mapped the actual AI, chat, data, risk, and execution flows.
- [ ] Distinguished working functionality from placeholders and disconnected code.
- [ ] Identified and prioritized security and trading-safety issues.
- [ ] Implemented feasible, authorized improvements.
- [ ] Added or updated relevant tests.
- [ ] Run safe, available checks and reported their real outcomes.
- [ ] Produced the complete Markdown report and remaining plan.
- [ ] Clearly stated any unverified assumptions and blocked work.
- [ ] Reported whether changes were committed or pushed, including branch and commit SHA if applicable.

---

## 11. Start now

Begin by inspecting the primary repository and its governing instruction files. Then discover the related repositories from actual repository evidence.

Provide an initial progress update containing:

1. The branch and commit examined.
2. The instruction files found.
3. The AI-related areas discovered.
4. The related repositories identified or still unresolved.
5. Any immediate safety or access blockers.
6. The audit and implementation plan.

Then continue the work rather than stopping after the initial update.
