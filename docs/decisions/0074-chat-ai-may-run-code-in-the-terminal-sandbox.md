# 0074. The chat AI may run code in the terminal sandbox, under a separate superadmin spec

- Status: proposed
- Date: 2026-12-07
- Decided by: **not yet accepted.** On 2026-12-07 the owner stated the direction, relayed through the
  coordinating session: once the sandboxed superadmin terminal exists, the chat AI may run code freely
  inside the sandbox, because the platform is used for research, data analysis, backtests, code drafts and
  tooling, not only trading. An agent drafted this record from that statement during the generative-UI
  audit (`docs/audit/plans/2026-12-07-generative-ui-audit.md` §9). The two conditions below are the
  coordinator's proposals to the owner. Nothing is accepted until the owner accepts this record, and an
  outcome file is added only then.
- Would supersede in part: ADR 0059 guardrail 4, first sentence only ("The presence, the chat orchestrator
  and every AgentSpec are refused at the terminal routes"), and only for the one spec named below.
  TERMINAL_DESIGN.md E3 would gain the same single exception.
- Leaves in force:
  - ADR 0022 as narrowed by ADR 0062 item 4 (drafts only; merge stays human);
  - ADR 0064 item 2 (the separate assistant code-run tool, which this does not replace);
  - ADR 0065 (one VPS, gVisor, flag off, runner unit masked);
  - ADRs 0067 and 0068 (containment, detection, automatic response);
  - ADR 0070 (tests T-15 to T-28 as release gates; a second VM before live trading);
  - ADR 0062 item 1 (the existing chat spec `hopefx.assistant.chat` is not widened);
  - every risk gate, kill switch, staleness and drift check.

## Context

ADR 0059 guardrail 4 made the terminal human-only. ADR 0064 item 2 accepted a separate code-run tool for the
assistant: a subprocess with no network and limits, built on `ai/sandbox/runner.py`, and **not** the
terminal. Neither is built. Measured on 2026-12-07:
- no code-run tool, chat tool or AgentSpec exists;
- no terminal route or `SUPERADMIN_TERMINAL_ENABLED` flag exists in code;
- the chat spec is READ_ONLY (`ai/agent/specs/chat.py:51-66`);
- `ai.agent.loop.run_loop` accepts only READ_ONLY actions (`ai/agent/loop.py:152`);
- the chat route checks no second factor (`api/chat.py:567`, `ai_quota(feature="chat")`).

The owner wants the chat AI to use the stronger sandbox, gVisor per ADR 0065, for open-ended work. The
risk is that the AI's context holds untrusted text (retrieval, tool results, news) that could ask it to run
code.

## Options considered

- **A. Keep the terminal human-only; the AI uses only ADR 0064's subprocess tool.** Costs: no kernel-level
  isolation for AI code, so any open-ended work stays inside a boundary that its own docstring says is not a
  jail.
- **B. Widen `hopefx.assistant.chat` to include terminal runs.** Costs: every user's chat spec would carry a
  superadmin capability. It contradicts ADR 0062 item 1. A spec bug would expose it to all tiers.
- **C. (Recommended) A separate spec, `hopefx.assistant.sandbox`, with one tool (`sandbox.run`) that
  targets the terminal runner.**
  - Superadmin only, approved by a human.
  - Only in a live, 2FA-verified superadmin chat turn.
  - Never from flows triggered by untrusted content.
  - Output leaves only as a draft.
  - Costs: a new tool tier and an E3 exception to build and test. Usable only after the terminal's release
    gates pass.

## Decision

Proposed: option C, if the owner accepts it.

1. **One new spec, one tool.**
   - `hopefx.assistant.sandbox` holds exactly `sandbox.run`.
   - Its owner is the platform; its approver is the pinned owner account (ADR 0062 items 5-7).
   - It is not `hopefx.assistant.chat`, and that spec is not widened.
   - The tool's tier is a new `SANDBOX_EXEC` in `core/ai_tool_permissions.py`. It is non-financial by
     construction and is never READ_ONLY.
   - It is invoked through `ToolBus.invoke`, outside `run_loop`, with an approval bound to the code digest
     (T-25).
2. **Condition 1: drafts only.**
   - Nothing leaves the sandbox into the platform except the recording and a size-capped output artifact,
     stored as a `NOT APPLIED` draft.
   - No sandbox output auto-applies, auto-merges, auto-promotes or writes to the repository, models,
     configuration or database.
   - A draft may become a branch and a PR under ADR 0062 item 4; merge stays human.
3. **Condition 2: a live, verified superadmin turn only.** The handler refuses unless all of these hold:
   - the bound caller's token has `role == superadmin` and `two_factor_verified is True`;
   - a step-up (`api/superadmin/step_up.py`) is fresh within a stated window;
   - the turn came from `POST /api/chat/stream` with a bound `UserCaller`.

   It also refuses:
   - any run from triggered jobs, the agent bus, proactive notices, A2A or another agent;
   - **any run planned after the turn has absorbed a tool result or retrieved text.** The run must be the
     first step after the human's own message.
4. **The walls are unchanged and are prerequisites.**
   - ADR 0065's gVisor runner: `--network=none`, no secrets with a start-time self-check, no container API,
     no host mounts, read-only root with one scratch directory, caps below the trading engine.
   - Recording hash-chained, or the session does not run.
   - The persisted kill switch: any superadmin trips it; the pinned owner with fresh 2FA clears it.
   - The flag plus a banner.
   - ADR 0067's detection and automatic response, which now also revokes `hopefx.assistant.sandbox`
     credentials.
   - **Layer B does not start before TERMINAL_DESIGN T-01 to T-28 pass on the VPS and ADR 0070 item 1's
     host-independent controls exist.**
5. **UI.**
   - A CodeRunPanel in the generative-UI registry, `min_role` superadmin.
   - Rendered only when the flag is on, the runner is healthy and the kill switch is clear.
   - It shows the recorded session read back, never the model's account of it.
   - It goes behind an approved flow prototype (directive 5).

## Consequences

- If accepted, the terminal is no longer human-only for one superadmin spec.
- The attack surface grows by one tool, and the controls on that surface are conditions 1 and 2 plus the
  terminal walls.
- ADR 0064's subprocess tool remains the code-run path for everything that is not a superadmin's sandbox
  session.
- Nothing is switched on by this record.
- The terminal stays off until its gates pass.
- Live trading still requires the second VM (ADR 0070).

## Evidence

- docs/audit/plans/2026-12-07-generative-ui-audit.md §9 (measured file:line for every "today" claim above)
- docs/decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md (guardrail 4)
- docs/decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md (items 1, 4-7)
- docs/decisions/0064-hosted-model-egress-an-assistant-code-sandbox-cpu-torch-in-the-default-image-and-an-eval-call-budget-lane.md (item 2)
- docs/decisions/0065-superadmin-terminal-on-one-vm-with-gvisor-and-the-owner-stated-pinned-account.md
- docs/decisions/0070-owner-accepts-option-c-of-0069-terminal-red-blue-hardening.md
- docs/security/TERMINAL_DESIGN.md (E3, §10), docs/security/TERMINAL_RED_BLUE_2026-11-30.md (T-15 to T-28)
