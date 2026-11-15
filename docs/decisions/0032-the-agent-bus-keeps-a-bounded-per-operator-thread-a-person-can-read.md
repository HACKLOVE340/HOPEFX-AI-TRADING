# 0032. The agent bus keeps a bounded, per-operator thread a person can read

- Status: accepted
- Date: 2026-11-04

## Context

BOPS row 6 is "a team of specialists that hand work to each other and report
back". Half of the machinery existed: `ai/bus/agent_bus.py` moves a typed
`AgentMessage` between agents, `ai/agent/orchestrator.py` decomposes work and
tracks steps, and thirteen department modules publish to it.

The other half did not. The bus's own docstring gives the reason the bus exists —
"nothing records that the handoff happened" — and then it recorded the handoff
only in the subscribers' state. `publish()` returned a `Delivery` to the caller and
kept nothing, so there was no thread for a person to read: the UI could show a
council of readings and not one word of what one specialist asked another.

## Options considered

- **A second store beside the bus** (a table, or a Redis stream). Costs: a second
  definition of what was delivered, free to drift from the one subscriptions saw —
  and the repository has already paid for that shape twice (`agent_bus` refusing a
  dict envelope; the page-shell ratchet with two counters).
- **Log at the subscriber.** Costs: a message with no subscriber has no log, which
  is exactly the case an operator needs to see ("nobody received this").
- **A bounded ring inside the bus, per operator** (chosen). Costs: it is memory,
  bounded at `THREAD_LIMIT = 200` per operator, and it does not survive a restart —
  so it is a view of the last hand-offs, not a record of record. The durable
  record is the audit trail and the tool bus; this is what the person reads.
- **Expose the bus's subscriber list instead.** Costs: it says who is listening,
  not what was said, and it is a different question from the one row 6 asks.

## Decision

`AgentBus` keeps `_threads: dict[operator, deque[row, maxlen=200]]`, written by
`publish()` after dispatch and by `deliver_remote()` — a hand-off that arrived
from another worker is part of the same conversation. `thread(operator=…, limit=…)`
returns the last `limit` rows oldest-first, and requires an operator: an unscoped
read raises rather than reading everybody's traffic.

A rejected publish (an expired message) is **not** recorded: it delivered nothing,
and showing it would invent a handoff. Each row carries `delivered` and `failed`
as measurements, so "no subscriber received this" is visible rather than looking
like success.

`GET /api/ai-core/agent-thread` returns the caller's own thread, with `operator`
taken from the authenticated token and never from a query parameter, and `scope:
"in-process"` stated so a second API worker's traffic is not implied. The frontend
`AgentThreadView` renders it: senders, recipients, the recommended action, the
evidence references, and whether it arrived.

## Consequences

Easy: an operator can see what the specialists did with the work, including the
case where nothing received it. The read is scoped by construction — the operator
is the dictionary key, the same rule the subscriptions use.

Hard: the thread is per process. With `API_WORKERS > 1` a caller sees only this
worker's hand-offs, and the response says so in `scope` rather than leaving it to
be discovered. Making it cross-worker would mean recording it in the transport
that already exists (`core/event_bus.py`), which is a durability decision this
does not make; the durable record remains the audit trail.

## Evidence

- `tests/unit/test_agent_bus_thread.py` — 14 cases: a published message appears, the
  scope does not leak, an empty thread is an answer, an operator is required, a bad
  limit is refused, only the last N rows oldest-first, an expired message is not
  recorded, `delivered` is a measurement, a failing subscriber is listed and not
  counted, a remote message joins the thread, the ring is bounded, and the route
  returns this operator's thread, says empty honestly, and refuses an oversized
  limit.
- `frontend/src/test/agent_thread_view.test.tsx` — 5 cases: the row renders, a
  zero-delivery hand-off says nobody received it, an empty thread is not an error,
  a refused read renders as a refusal, and a build without the endpoint says so.
- Gate row `agent_thread_is_scoped_to_the_operator`, with its mutation.
