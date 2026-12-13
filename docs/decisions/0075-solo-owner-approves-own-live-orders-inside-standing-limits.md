# 0075. A solo owner approves their own live orders, inside standing limits

- Status: accepted
- Numbering: 0075 on this branch, the next free number here. Draft PR 441 also adds a 0075 to 0078; when this
  branch is rebased onto it, this record becomes 0079 and every reference to "ADR 0075 (solo owner)" moves with it.
- Date: 2026-12-13
- Decided by: **not yet accepted.** The owner, Hop, stated the direction on a voice call on 2026-12-13,
  relayed through the coordinating session. His words, as the server copied them:
  - asked whether to close the gap where automated engine orders skip the live-order approval:
    "Close the gap";
  - asked about standing limits for the engine instead of per-order approval: "Yeah, do it that way.";
  - on a second person approving manual orders: "I don't think I need. I'm the only owner. It's a solo
    building hub.";
  - asked whether to replace directive 16 with a solo-owner rule (approve your own manual orders with a
    fresh 2FA code, inside the same standing limits as the engine, each approval single-use and logged,
    written up as an ADR for him to accept): "Yes, do that".

  An agent wrote this record from those statements. It changes nothing until the owner accepts it, and an
  outcome file is added only then. The code that would carry it out is built, and switched off.
- Would supersede in part: directive 16 in `docs/ai/OWNER_DIRECTIVES.md`, its last sentence only ("It does
  **not** apply to anyone other than the owner role, and it does not apply to financial or live-trading
  approvals"), and only for two approvals: one exact live order, and a set of standing limits. Also the
  two-person reading of ADR 0060 and ADR 0062 items 5 to 8 for those two approvals.
- Leaves in force:
  - directive 17: live trading stays disabled until the production release gates pass and the owner
    separately and explicitly activates it;
  - the kill switch, the live deployment gates (Gate M, the model check), the synthetic-data gate and
    every risk, staleness and drift check, which run before either approval is looked at;
  - two-person approval for authorized scans, red-team closure, interventions, HRI and the code quorum;
  - ADR 0062 item 6: self-approval belongs to **one named owner account** in protected config, and nobody
    is that account until it is named.

## Context

See Evidence below. In short: a person's live order needs a per-order approval; engine orders skipped
it; and directive 16 left no one to approve on a one-person platform.

## Evidence

Measured on branch `claude/project-thread-jhxl9l` (draft PR 448) on 2026-12-13:

- A person's live order (`POST /api/trading/orders`) needs an approval for that exact order. Through the
  queue built earlier that day, a trader asks, a **different** admin approves with a fresh TOTP, the
  approval expires after 15 minutes and is spent once.
- Orders the engines send by themselves never reached that check. Eight paths call the broker directly:
  the root engine's direct path, `SmartRouter`, the signal engine, `TradeExecutor`, the FIX router, the
  OMS, `BrokerManager` and the markets-execution department.
- Under ADR 0062 the owner is the only human. Directive 16 forbids self-approval of live trading. So with
  the queue switched on, no live order could ever be approved: there is no second person.

## Decision

1. **Standing limits for engine orders.** With live-order approvals on, a live engine order must fit the
   standing limits in force for its strategy: the symbols it may trade, a cap on one order's size, on the
   open position per symbol (gross, read from the venue) and on the day's loss (from the risk manager).
   The default is no limits, so engine live orders are refused, logged CRITICAL and written to the decision
   ledger. Limits expire (at most 7 days); any admin can revoke them at once. *Built.*
2. **Manual live orders fit the same limits.** A manual live order must also fit the limits kept under the
   strategy `manual`, checked after the kill switch and the release gates and before the approval is
   spent. *Built.*
3. **The solo-owner rule (the change to directive 16).** The pinned owner account may approve its own
   live order, and its own standing limits, with a TOTP code verified at that moment. A self-approval is
   for one exact order (or one set of limits), is single-use, expires (15 minutes for an order, the
   limits' own expiry for limits) and is marked `self_approved` in the ledger and the audit chain. It
   applies only when `HOPEFX_SOLO_OWNER_APPROVALS=on` and the approver is the pinned owner
   (`security/owner_account.py`); the switch is read again when a self-approved order is spent, so turning
   it off stops approvals already given. *Built, switched off.*
4. **Still owner decisions:** turning on `HOPEFX_SOLO_OWNER_APPROVALS` after accepting this record;
   naming the owner account in `/etc/hopefx/owner_account`; and the limits themselves.

## Consequences

- With the switch off (the default) nothing changes: directive 16 holds as written, and a live order or a
  set of limits still needs a second person.
- With the switch on, one account can authorise live trading alone. The controls that remain are the fresh
  TOTP at each approval, the standing limits, expiry, single use, the `self_approved` marker, the audit
  chain, and every gate that runs before the approval. That is weaker than two people, the same trade-off
  ADR 0062 made for model promotion.
- Limits are per strategy name. The engines use fixed names: `root_engine`, `smart_router` (or the
  caller's `strategy`), `signal_engine`, `trade_executor`, `fix_router`, `oms`, `broker_manager`,
  `markets_execution`, and `manual` for people.
- Paths that cannot measure an input are refused even with limits set: the FIX router (its adapter reports
  no positions), the OMS and `BrokerManager` (no risk manager is wired to them), and any broker whose
  positions a synchronous caller can only await.
- The weekly self-approval review list that directive 16 describes is not built for these two approvals.

## Options considered

- **Keep directive 16 and wait for a second admin.** Live orders stay impossible on a one-person platform.
  The code supports this: it is the switch-off state.
- **A per-order approval for every engine order.** Stops automated trading. Rejected by the owner.
- **Self-approval with no standing limits.** One account could then send any size. Rejected: the owner
  asked for the limits to bound his own orders too.
