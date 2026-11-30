# Owner request 2026-12-01: the presence should use the terminal, the red team and everything in the platform

Status: **awaiting a new owner ADR. Not implemented.**

The owner asked that the presence be able to use the superadmin terminal, the red
team and the rest of the platform. That conflicts with records that still stand:

| Standing record | What it says |
|---|---|
| ADR 0059 / directive 14 | The terminal may not be driven by the presence or by agents. It is not built (design only until a separate VM exists, ADR 0060) |
| Directive 15 | The presence may submit only NON-FINANCIAL actions through ToolBus, under an approved AgentSpec with a digest-bound approval. Read-only is the default |
| ADR 0060 | Red-team closure and authorized scans stay two-person |

Until a new ADR decides otherwise, the presence stays **read-only**, and its
action scope is unchanged. A new ADR would have to decide, per capability (terminal, red team,
browser automation, other mutating tools): whether it is allowed, through which
AgentSpec, whose approval (fresh 2FA, never self-approval at the sites ADR 0060
lists), and which audit record carries the outcome.
