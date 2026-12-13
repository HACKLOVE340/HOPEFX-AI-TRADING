# 0076. Owner accepts 0075 (solo-owner approvals inside standing limits)

- Status: accepted
- Date: 2026-12-13
- Decided by: the platform owner, Hop, on 2026-12-13 at 18:25 UTC, relayed through the coordinating session.
  Asked "should I mark the rule change that lets you approve your own orders as accepted? The switch stays off
  either way until you turn it on", he answered, as the server copied it: "Accept it". Recorded by an agent.
  ADR 0075 holds the design and his earlier words; only its status line changed, because committed records are
  immutable.
- Extends: ADR 0075. Leaves in force: directive 17 (live trading stays disabled until the production release gates
  pass and the owner separately activates it), every risk gate, kill switch, staleness and drift check, and
  two-person approval for every site other than a live order and engine standing limits.

## Context

ADR 0075 proposed that the one named owner account may approve its own live orders and its own standing limits
for the engine, with a fresh TOTP, single-use, expiring, marked `self_approved`, and only inside standing limits,
behind `HOPEFX_SOLO_OWNER_APPROVALS`. That narrows directive 16, which said owner self-approval does not apply to
live trading.

## Options considered

- **Accept 0075** (chosen).
- **Leave 0075 proposed.** Directive 16 would stand as written, and on a one-person platform no live order or
  set of limits could be approved.

## Decision

ADR 0075 is accepted. Directive 16 carries a dated note pointing to it. Accepting it turns nothing on:
`HOPEFX_SOLO_OWNER_APPROVALS` and `HOPEFX_LIVE_ORDER_APPROVALS` stay `off`, and the owner account is not yet named
in `/etc/hopefx/owner_account`. Each of those is a separate owner step.

## Consequences

Once the owner turns the switches on and names the account, one person can authorise live orders and engine
limits. The bounds are the fresh TOTP at each approval, the standing limits, expiry, single use, the
`self_approved` marker, the audit chain, and every gate that runs first.

## Evidence

- docs/decisions/0075-solo-owner-approves-own-live-orders-inside-standing-limits.md
- tests/unit/test_engine_standing_limits.py
