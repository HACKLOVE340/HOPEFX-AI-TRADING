# Temporary chat agents

Implemented on the Arena branch, 2026-10-18. This extends the authenticated chat
tool path; it does not register permanent agents or change trading permissions.

## User flow and contract

When a separate investigation helps, the chat model can request:

```text
<tool_call>{"tool":"delegate","params":{"goal":"Inspect platform health and report uncertainty","tools":"platform_status,recent_incidents"}}</tool_call>
```

The parent waits for this child, receives its answer and tool outcomes as fenced
untrusted data, and composes the user's answer. Both buffered and streaming chat
support this path. Children do not stream their intermediate text to the user.
Separate delegation calls within one turn run sequentially.

| Boundary | Enforced behavior |
|---|---|
| Admission | Existing `ai.jobs.lineage.DelegationLedger`; maximum three children, depth one, zero descendant grant per child. Failed admissions/factories do not refund a child slot. |
| Identity | Same authenticated caller and gateway operator. No model-supplied credentials, operator, or permission grant. A mismatched identity refuses. |
| Context | `LLMAgent.fork_for_task` creates a new history and response state. Only the explicit child goal is copied; parent history, images and scratch are not. The platform-context callback and gateway routing are retained. |
| Tools | Explicit comma-separated subset of the parent's chat tools; empty means no tools. Unknown tools, shared department recall, trading actions and further delegation refuse. ToolBus checks scope in addition to its existing permissions and invariants. |
| Limits | Parent and children share 12 model requests, eight tool attempts and the original absolute turn deadline. Each existing loop still has its own three-tool limit. The gateway's operator cost controls remain authoritative; a request is not a token or provider-attempt allowance. |
| Lifetime | Every child joins within its parent turn. Root completion, cancellation or timeout closes the tree and cancels pending child waiters. No retry, background continuation, persistence or resume is introduced. |
| Result | `available`, `status`, bounded answer (8,000 characters), truncation indicator, child/root/parent IDs, and child tool outcomes. Refusals and failures return explicit unavailable results; private exception details are not returned. |

All children retain the same platform reference and must follow
[REFERENCE_INTEGRATION_POLICY.md](REFERENCE_INTEGRATION_POLICY.md). Referenced
repositories are used through their documented roles and available typed tools;
creating a child does not grant shell execution, external network access, or
new integrations. A tool-capable child does not gain more permissions than its
parent. Other department agents are not automatically granted this chat-only
capability; calling the delegate tool without a bound authenticated chat refuses.

## Implementation and failure behavior

`ai/assistant/subagents.py` binds a request-local scope and atomic budget.
`ai/assistant/agentic.py` uses the existing `ai.agent.loop.run_loop` for parent
and child planners. `ai/departments` registers `assistant.delegate` as read-only;
the usual `ToolBus.invoke` path still owns permission checks, audit and dispatch.
The child factory stays in `brain/llm_agent.py`; `ai` does not import `brain`.

Permission/audit work can consume the remaining time, so ToolBus rechecks
liveness immediately before handler dispatch without charging twice. Gateway
workers also check before starting a request. Results are rechecked before
streaming or saving history, including when synchronous work delays the event
loop's timeout callback. Child construction does not hold the cancellation lock.

Already-running synchronous provider or HTTP work may finish after cancellation;
Python cannot forcibly stop those threads. Cancellation prevents subsequent
dispatch and acceptance, not a refund of provider work already started. Model
and tool limits are shared counters, not a new reservation of monetary budget.
Exhausting the shared budget can stop the parent before it produces a summary.
The existing route then reports its timeout/unavailable outcome.

The model decides when to delegate; the prompt example is not a guarantee that
every provider/model will choose the tool correctly. Existing provider policy,
credentials, supported model formats and hardware limits still apply.

## Verification

`tests/unit/test_chat_subagents.py` exercises actual loop, ledger, scopes,
ToolBus and assistant handlers with deterministic replacements at the model and
endpoint boundaries. It covers fresh history/policy inheritance, successful
buffered and streamed delegation, two users concurrently, forbidden tools and
recursive delegation, child admission limits, shared budgets, cancellation,
slow factories, cancellation during audit, late answers and late gateway dispatch.

The new factory, budgets, delegation flow, cancellation races and deadline
regressions were observed failing before their implementation/fixes. Two
independent reviews cover security/spec compliance and code quality.

Run the focused suite in a complete checkout:

```bash
python -m pytest -q tests/unit/test_chat_subagents.py tests/unit/test_ai_tool_bus.py tests/unit/test_assistant_deadline_no_duplicate_calls.py tests/unit/test_assistant_tools_refuse_honestly.py tests/unit/test_delegation_bounds.py tests/unit/test_tool_bus_context_cannot_forge_authority.py tests/unit/test_chat_streaming.py tests/unit/test_departments_cluster_a.py tests/unit/test_departments_cluster_c.py
```

Authoring-workspace evidence and limitations are in
[TEMPORARY_CHAT_AGENTS_VERIFICATION.json](TEMPORARY_CHAT_AGENTS_VERIFICATION.json).
No deployed provider, live authenticated browser, VPS performance, full application
startup, or live-trading behavior is claimed by these tests.
