# 0054. The operator asks, the platform answers — governed tasks, streamed

- Status: accepted
- Date: 2026-11-06
- Requires: 0049–0053 (the presence line); `ai/tools/bus.py` (both gates);
  `core/ai_tool_permissions.py`; `ai/policy/roles.py`
- Reads: the owner's capability inventory (2026-10-17) — item 4: "the first
  agent integration gate" is a request → authorized tool → streamed progress
  → verified result panel walk, with cancel/reconnect/restore.

## Context

The tools endpoint answers one invocation, synchronously, with no task
identity: an operator cannot watch progress, cancel a sweep halfway, or
reopen a finished result after a reload. No complete walk of the gate had
ever been executed on this line.

## Options considered

- **Wait for the external job runner.** Unavailable by the inventory's own
  record, and read-only local tools never needed it. Rejected as a blocker.
- **Stream over the live WebSocket.** The `/ws/live` socket is a specialised,
  price-shaped surface; bolting task events onto it would couple two
  unrelated lifetimes. Rejected.
- **A governed task resource with its own SSE stream.** Accepted.

## Decision

- `api/ai_core_tasks.py`: one task kind — `platform_health_sweep`, three
  read-only allowlisted tools — run through `build_tool_bus` so every step
  passes **both gates** exactly as a one-shot call does. No caller arguments
  reach a tool. Admin-gated; policy rows added to the single source of truth
  (create = propose tier, cancel = approve tier, reads = view tier).
- Progress streams as typed server-sent events (`snapshot`, `progress`,
  `terminal`), with a plain GET of the same state beside it — a reconnecting
  client restores rather than re-runs. Cancel is cooperative, checked at
  step boundaries; what already ran is kept and what never started is
  visible. Oversized tool values are capped with the truncation stated.
- History is in-process and bounded (32 terminal tasks), and the record says
  so on its face: cross-restart durability is not claimed.
- The result panel lives where the operator already is: `AiTaskPanel` beside
  the presence overlay — run, watch, cancel, restore — with the §27 focus
  and hit-area tokens, reduced-motion respected, and refusals shown as
  refusals. The frontend degrades honestly: SSE when the browser has it,
  polling of the same measured state when it does not.

## Consequences

- The inventory's first agent-integration gate is walked, live: login →
  allowlist refusal (403) → sweep 201 → `snapshot, progress×3, terminal` →
  cancel mid-flight (step kept, rest pending, double-cancel 409) → restore.
- A live bug was caught by the walk itself and fixed with a regression
  test: an early stream client would have received no progress events,
  because the generator jumped its cursor past unfinished steps. Progress
  events now replay from index 0 — idempotent step facts.
- The sandbox gained a real Redis (`redislite`), which the preview needed
  anyway: rate limiting, token revocation and the event bus now run on a
  real store instead of flapping to 503.

## Evidence

```bash
.venv/bin/python -m pytest tests/unit/test_ai_core_tasks.py tests/unit/test_ai_core_governed_actions.py -q
cd frontend && npx vitest run src/test/ai_task_panel.test.tsx src/test/hub_a11y_guard.test.ts
```
