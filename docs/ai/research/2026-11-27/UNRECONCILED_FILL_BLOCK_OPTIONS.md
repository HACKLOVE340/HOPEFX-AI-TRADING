# UNRECONCILED-FILL-BLOCK-BYPASSABLE: the exposure, and three ways to close it (2026-11-27)

Status: a dated research record (tier T3). Documentation only: no code was changed, nothing was built or activated.
Finding: `UNRECONCILED-FILL-BLOCK-BYPASSABLE` (P1, OPEN; `python scripts/correction_register.py --id
UNRECONCILED-FILL-BLOCK-BYPASSABLE`). This is NEXT_DISPATCH job 6 (options first); the build waits for the owner's
choice. Every figure below was re-measured on the tip `a1cd39950`. Each row says **RUN** (I executed it) or **READ**
(I read the code and grepped; I did not execute it). Anything not examined is UNVERIFIED.

## 1. What the block is today

Commit `8a4e7b284`: a broker-confirmed fill with no usable price is tracked as an unknown-price position
(`execution/trade_executor.py:761`, `Position.with_unknown_price`), raises a CRITICAL alert (`:715-735`) and blocks
new orders on its symbol. The block is only this:

* `TradeExecutor.execute_signal` calls `_unreconciled_fill_ids(symbol)` (`execution/trade_executor.py:257-272`,
  `:1199-1211`), which reads `PositionTracker.unreconciled_fills()` (`execution/position_tracker.py:278-284`).
  An unreadable tracker refuses (`:1207-1209`): that fail-closed rule is correct and must be kept.
* `PositionTracker` is a plain in-memory `dict` (`position_tracker.py:127`). `grep -n
  "redis\|persist\|restore\|save\|sqlite" execution/position_tracker.py` finds nothing.
* The release is `reconcile_unknown_fill` (`trade_executor.py:1213`), reached by the 2FA superadmin route
  `api/superadmin/fill_reconciliation.py`. Both the list route (`:194`, `tracker.unreconciled_fills()`) and the
  reconcile (`position_tracker.get_position(id)`, `trade_executor.py:1234`) need the position to be IN the tracker.

## 2. Measurements (a temporary test file, deleted, not committed)

Setup: the fixture of `tests/unit/test_priceless_fill_policy.py` (a broker that fills XAU_USD with no price), then:

| Probe | Result | Mode |
|---|---|---|
| tracker after the priceless fill | `{'XAU_USD': ['ord-u1']}` | RUN |
| `execute_signal` second order, symbol `XAU_USD` | refused `[UNRECONCILED_FILL]` | RUN |
| **`execute_signal` second order, symbol `XAUUSD`** | **success, broker called once** | RUN, NEW |
| `PreTradeGate(rm, position_source=tracker).check(GateOrder('XAU_USD','BUY',0.1,price=2350,stop_loss=2340))` | PASSED | RUN |
| the same gate with no position source | PASSED | RUN |
| `RiskManager.position_state_unknown()` | `(False, '')` | RUN |
| `RiskManager.validate_trade('XAU_USD',0.1,'buy',price=2350)` | `(True, 'approved')` | RUN |
| `RiskManager.can_open_position(235.0)` | `(True, 'approved')` | RUN |
| `RiskManager.assess_risk({'equity':100000,...}, [])` | `can_trade=True` | RUN |
| a fresh `PositionTracker()` (a restart) | `unreconciled_fills() == {}`; `execute_signal` then fills, broker called | RUN |
| `mark_position_state_unknown('x')` then `clear_position_state_unknown([])` | latch set, then `(False, '')` | RUN |

Three findings beyond the register's text:

1. **The spelling bypass.** The block is keyed on the raw string. The fill was recorded as `XAU_USD`; an order spelled
   `XAUUSD` is not blocked, even through the covered path. `risk/pre_trade_gate.py` already has `_canonical_symbol`
   ("`XAU_USD` -> `XAUUSD`") and `api/trading.py` orders use `XAUUSD`. The check must key on the canonical symbol.
2. **A restart ends the block** while the broker still holds the position. `PositionTracker` has no persistence.
   The reconcile route then answers 404 for the id (nothing to find) and the list is empty, even though the broker
   holds an unpriced position. (The ledger trace is a separate record, section 4.)
3. **The existing global latch cannot carry this block.** `core/position_reconciler.py:162` calls
   `clear_position_state_unknown(raw_positions)` on every successful broker snapshot, and the run shows the latch
   clearing. A block set through it would be lifted within one reconcile interval without anyone attaching a price.
   Only its fail-closed rule is worth reusing, not the latch.

## 3. Current exposure table

"Live-capable" means the order reaches the deployment's shared broker (`core/startup_factories.py` `init_broker`,
which `s.broker` is); whether that broker is a live OANDA account is a deployment setting and live trading stays
disabled (DIR 17). Per-user isolated paper accounts (`core/account_registry.py:78-92`, `isolated=True`) hold their own
books and never hold a priceless fill (only `TradeExecutor` creates one: `grep price_unknown` outside tests finds
`position_tracker.py`, `trade_executor.py` and the 3-line guard added to `hopefx_engine.py` by `8a4e7b284`).

Every row's grep: `grep -c "unreconciled_fills\|position_state_unknown\|UNRECONCILED_FILL\|unknown_fill" <file>` is 0
for the file unless noted. The risk checks each path actually runs are listed, because that decides where a check can sit.

| Path (entry -> broker call) | Covered | Risk checks it runs | Reaches | Mode |
|---|---|---|---|---|
| `TradeExecutor.execute_signal` (`trade_executor.py:257`); callers `api/gateway.py:266`, `HOPEFXDecisionEngine` | yes, but raw-string key (finding 1) and in-memory | `PreTradeGate` (`:477-484`) | shared broker | RUN |
| `POST /api/trading/orders`, `/order`, hedge, GraphQL `placeOrder`, `/api/v1/orders` (`api/server.py:494` delegates to `trading.place_order`) -> `place_order_for_user` (`api/trading.py:2484`) -> `_run_order_lifecycle` (`:2536`) -> `_route_to_broker` (`:1607`) | **no** | `_apply_risk_checks` (`:1498`): `assess_risk`, `can_open_position`, CVaR; NOT `PreTradeGate` | shared broker when `resolution.isolated` is False (`:886-905`); personal paper otherwise (the personal `RiskManager` replaces the shared one, `:1355-1368`) | READ (the three risk methods RUN: pass) |
| signal engine auto-trade -> `_place_order_and_notify` (`core/signal_engine.py:1763`, broker call `:1796`) | **no** | `assess_risk` in `_assess_risk_and_size` (`:1711`) | shared broker; needs `ENGINE_AUTOSTART` and `SIGNAL_ENGINE_AUTO_TRADE` | READ |
| `HOPEFXBrain._execute_signal` (`brain/brain.py:1058`, broker call `:1101`) | **no** | `_risk_permits` -> `validate_trade` (`:1015`) | `self.broker` | READ (`validate_trade` RUN: pass) |
| advanced orders: OCO, trailing, stop-limit (`api/advanced_orders.py:166,208,250`) -> `execution/advanced_orders.py:823-883` | **no** | `enforce_pre_trade_gates` = kill switch, pause, risk manager present (`risk/enforcement.py:126-141`); NOT `PreTradeGate` | the manager's broker adapter. The stop-limit route does not constrain `side` against the position (`:240-280`); whether a trigger can raise exposure is UNVERIFIED | READ |
| `core/mcc/master_control.py` (gate `:527-530`, broker `:629`) | no, **inherits** a gate change | `PreTradeGate(rm)`, no position source | shared broker | READ |
| `ai/departments/markets_execution.py` (`:513-520`, broker `:547`) | no, inherits | `PreTradeGate(get_risk_manager(), position_source=...)` | shared broker | READ |
| `ExecutionEngine._run_pre_trade_gate` (`execution/engine.py:1521-1530`; broker `:1620,1637`); `hopefx_engine.py:1890,2045` | no, inherits | `PreTradeGate`; own `PositionTracker()` (`hopefx_engine.py:536`), in a standalone process | broker the engine is configured with | READ |
| `core/arbitrage/cross_exchange.py` (`:241-258`; orders `:385,402`) | no, inherits for the entry; `_emergency_hedge` has no gate | `PreTradeGate(rm)` | exchange adapters; UNVERIFIED which | READ |
| copy trading: `social/copy_trading.py:156`, `social/copy_trading_engine.py:271`; broker injected at `core/startup_factories.py:3098`; caller `execution/hopefx_engine.py:835` | **no** | none found in either file | the injected live broker | READ; runtime reachability UNVERIFIED |
| mobile: `mobile/api.py:480`, `mobile/api_v2.py:551`, `mobile/trading.py:107` | **no** | each its own `check_risk` | which broker `MobileAPIServer` gets (`core/startup_factories.py:3634`) is UNVERIFIED | READ |
| `execution/oms.py:442,807`, `execution/smart_router.py:920`, `brokers/manager.py`, `brokers/smart_router.py`, `execution/legacy.py`, `risk/orchestrator.py:390-505` | not examined | listed `open` in `tests/unit/test_order_route_gate_matrix.py` `OPEN_BASELINE` | UNVERIFIED | UNVERIFIED |
| closes: `SLTPMonitor._close_position` (`execution/sl_tp_monitor.py:374`), `_execute_close` | must stay allowed | | | READ |

`pytest tests/unit/test_order_route_gate_matrix.py -s -k print` lists every order-opening call site (6 rows `gated` by name, 2 `exempt`,
the rest `open`, counted from its printed output); "gated" there means a gate NAME appears in the function, not that it reads this block. Of the gate
callers, only `execute_signal` has a position source that could ever see the tracker: `master_control` builds
`PreTradeGate(rm)` with none.

A note on the register's own probe: `_p_unreconciled_block_bypassable` (`scripts/correction_register.py:7400-7416`)
flips to FIXED when the substring `unreconciled` appears in five files (`pre_trade_gate.py`, `api/trading.py`,
`signal_engine.py`, `brain.py`, `execution/advanced_orders.py`). It does not list copy trading, mobile or
`api/advanced_orders.py`, and a comment containing the word would satisfy it. When the fix is built, replace it with
an AST probe over every row above, in the same commit (hopefx-dead-controls).

## 4. Why neither "check at every path" nor "flag in the gate" is enough alone

* The paths split by which risk method they call: `PreTradeGate.check` (symbol known), `validate_trade` (symbol known),
  `assess_risk` and `can_open_position` (NO symbol argument), `enforce_pre_trade_gates` (no symbol), and none (copy
  trading). The REST path also swaps in a per-user `RiskManager` on isolated accounts. So a flag held inside a
  `RiskManager` instance cannot be read by `assess_risk` or `can_open_position` and is per-instance. Putting it in
  the gate covers only the gate callers, which are the MINORITY of paths (the `inherits` rows in section 3).
* A check at each path that reads the in-memory tracker is not durable and is invisible to the standalone engine
  process, a second worker, and anything after a restart (finding 2).
* A durable flag with the position still in memory has **no release path**: after a restart or on a second worker the
  flag would persist while the reconcile route returns 404 and the list is empty. The symbol would be blocked forever.
  This is the main risk of any durable design and the store must carry what the list and the reconcile need.

Existing durable record: `unconfirmed_fill_traces` (`database/models.py:1104`, migration `u1f2t3r4a5c6`) plus the JSONL
`var/state/unconfirmed_fills.jsonl` (`finance/fill_posting.py:48-54`). The priceless path writes a trace through
`record_fill_in_one_transaction` (`:411`, price guard `:488-500`); the JSONL is written first and the DB row is
BEST EFFORT (`:141-173`), and `reconcile_unknown_fill` resolves the trace without a session factory
(`trade_executor.py:1262`), so whether the DB row is resolved in a real database is UNVERIFIED (not executed).
Reuse versus a dedicated table: reuse needs no migration but the table also holds NON-price failures (ledger
unavailable, no order ref, close with no open trade), so reading "unresolved row for the symbol" would block orders
for failures that are not unknown prices; its `quantity` and `side` are text; the write is best effort (a missing row
would mean no block, a fail-OPEN); and the file copy is per host. A dedicated table is stricter and unambiguous.
Recommended below: dedicated.

## 5. The options

### Option A: a check at each order path (in-process)

* **What.** Add one call, `refuse_if_unreconciled(symbol)`, at every insertion point, reading the shared executor's
  tracker through `app_state`. Insertion points: `api/trading.py::_apply_risk_checks` (`:1498`; one place covers
  REST, `/order`, hedge, GraphQL and `/api/v1/orders`); `core/signal_engine.py` before `_assess_risk_and_size`
  (`:2099`); `brain/brain.py::_risk_permits` (`:1008-1015`); the three advanced-order routes
  (`api/advanced_orders.py:166,208,250`, which have `request.symbol`); `social/copy_trading.py:156` and
  `social/copy_trading_engine.py:271`; the mobile servers if reachable; `PreTradeGate.check` for the gate callers.
  Closes, stop-loss and take-profit exits stay allowed.
* **Chokepoint.** One for the REST family (`_apply_risk_checks`); none across families.
* **Fixes.** The paths above, in the main app process, today.
* **Leaves open.** Restart (finding 2); the standalone engine and any second worker (they hold other trackers);
  the spelling bypass unless the key is canonicalised; every future order path (the check is per path, so the
  `OPEN_BASELINE` pattern repeats).
* **Complexity.** Low to medium: about 8 call sites and a helper. **Migration.** None. **Hot path.** A dict read,
  negligible.
* **Failure modes.** Tracker unreadable: refuse (as `:1207`). Block lost on restart: silent, fail-open. A new path
  forgets it. Second worker: invisible.

### Option B: one shared, durable, per-symbol flag read by the gate (and the risk manager)

* **What.** A dedicated table (below) written by the executor in the same step that tracks the priceless fill;
  read by `PreTradeGate.check` (a new check, keyed on `_canonical_symbol`) and by `RiskManager.validate_trade`
  (symbol known). The reconcile route releases it with its existing audit.
* **Fixes.** The gate callers (executor, `master_control`, `markets_execution`, `ExecutionEngine`, arbitrage entry)
  across processes and restarts.
* **Leaves open.** The paths that do not call the gate: REST/hedge/GraphQL, signal engine, brain's non-`validate_trade`
  routes, advanced orders, copy trading, mobile. That is most of the bypass list. Alone, B does not close the finding.
* **Complexity.** Medium to high (migration, store, a sync DB read in `check`). **Migration.** Yes.
* **Failure modes.** See section 6.

### Option C: B as the backstop, A on the paths that bypass the gate (recommended)

* **Shape.** One store-backed helper, `risk/unreconciled_fills.py::symbol_block(symbol) -> None | Block`, with the
  fail-closed rule (any read error returns a block). `PreTradeGate.check` calls it (new check `unreconciled_fill`
  added to `GATE_CHECKS`, which `check` verifies it ran, `pre_trade_gate.py:77,390`), and each non-gate path calls the
  same helper: `_apply_risk_checks`, `_assess_risk_and_size`, `_risk_permits`, the three advanced-order routes, the
  two copy-trading calls. `TradeExecutor` keeps its in-memory check and UNIONS the store (never replaces it).
* **Fixes.** All the rows in section 3 that are not "not examined"; restart; second worker; the standalone engine;
  the spelling bypass.
* **Leaves open.** Paths not examined (OMS, legacy, mobile reach) until each is read; a path added later (mitigated by
  replacing the register probe with an AST check and adding a matrix rule: an order-opening call site must call the
  helper or be exempt with a checkable reason, like `EXEMPT` in `test_order_route_gate_matrix.py`).
* **Complexity.** High (the sum of A and B). **Migration.** Yes.

### The store (B and C)

A new table `unreconciled_fills` (dedicated, with an alembic migration; `scripts/schema_migration_check.py --check`
holds ORM tables to a migration): `id`, `account_id`, `order_ref`, `symbol_raw`, `symbol_canonical`, `side`,
`quantity` (text, exact), `commission` (text, nullable), `recorded_at`, `resolved_at`, `resolved_by`,
`resolution_source`, `trace_id` (link to `unconfirmed_fill_traces`). Constraints: unique `(account_id, order_ref)`
(idempotent write, a replay cannot double-block); a partial index on `symbol_canonical` where `resolved_at IS NULL`.
Nothing is deleted (history is kept, like the trace). It carries enough to LIST and RECONCILE from the store alone,
so the route keeps working after a restart: `GET .../unknown-fills` reads the union of tracker and store, and
`reconcile` looks the id up in the tracker and, if absent, in the store, then attaches the price, posts the fill
(`_post_trade_to_ledger`, `entry_type="trade_open"`) from the stored fields and resolves the row. The alternative is
rehydrating the tracker at startup from unresolved rows; either way a position that exists only in the store is a
case the route and its tests must cover.

Where it lives: a database table with a unique constraint (the OMS and engine are separate processes and a restart
must not lose it; Redis alone is not durable, and `database/connection.py`'s SQLite fallback is per host, so the
deployment's shared database is the source of truth: UNVERIFIED whether every host runs it).

## 6. Per option: failure modes, tests, rollout

Common failure modes for B and C:

* **Store down or unreadable.** `symbol_block` returns a block and the order is refused (fail closed, as
  `RiskManager.position_state_unknown` and `trade_executor.py:1207` do). Cost: a database outage stops new entries
  on every path; closes still pass. That is the intended trade.
* **Stale flag, never released.** Released only by the reconcile route (superadmin plus 2FA). Add an age figure to the
  list route and an alert if a flag outlives N hours; never an automatic release (an automatic release is what the
  reconciler does to the global latch, finding 3).
* **Any cache of "not blocked" is a fail-open window.** No negative cache. A positive (blocked) result may be cached
  for a few seconds; a block is only ever more strict.
* **Hot path.** `PreTradeGate.check` is synchronous, so a database read sits on the event loop. One indexed lookup
  per order (a primary-key or partial-index read on a tiny table) is the budget; measure before enabling and, if it is
  too slow, read through a thread (`asyncio.to_thread`) on the async paths rather than caching a "clear". UNVERIFIED:
  I did not measure this.
* **Second worker or process.** Reads the same table; the write is idempotent on `(account_id, order_ref)`. The write
  must happen before the order call returns to the caller, or a second worker could place in the gap: write it in
  the same step that tracks the position, and if the write fails, still track the position, set the in-memory block,
  raise CRITICAL (the fill is never abandoned), and mark the global position-state latch as well.
* **Release.** The reconcile route clears the in-memory block and the row in one audited step; a row that cannot be
  resolved leaves the block in place.
* **Gate evidence.** A new gate check needs a `docs/GATE_EVIDENCE.toml` row proving it can fail (45 proven today; 46
  after), and `GATE_CHECKS` changes.
* **Symbol key.** Use `_canonical_symbol` for write and read; test `XAU_USD`, `XAUUSD`, `xau_usd`.

### Failing-test sketches (each fails on today's tree)

1. `test_the_block_holds_for_every_spelling`: priceless `XAU_USD` fill, then `execute_signal({symbol:"XAUUSD"})`
   must refuse; today it fills (run above).
2. `test_gate_refuses_a_blocked_symbol`: `PreTradeGate(rm).check(GateOrder("XAU_USD","BUY",0.1,price=2350,
   stop_loss=2340))` raises `TradeBlockedError` with code `UNRECONCILED_FILL`, with and without a position source;
   passes today.
3. `test_rest_hedge_and_graphql_refuse`: with a block present, `place_order_for_user` on a non-isolated resolution
   refuses before `_route_to_broker`; the scripted broker `calls.broker` stays empty (the harness in
   `tests/unit/test_order_route_client_id_and_uncertain_outcome.py` stubs the gates, so use the real
   `_apply_risk_checks`); reaches the broker today.
4. Same for `_place_order_and_notify` / `_assess_risk_and_size`, `HOPEFXBrain._execute_signal` (broker mock not
   awaited), the stop-limit and OCO routes, `CopyTradingEngine.broadcast_trade` and `broadcast_signal`.
5. `test_the_block_survives_a_restart`: new `PositionTracker()` and a new process-level helper still refuse; today
   the new tracker is empty and the order fills.
6. `test_reconcile_works_with_the_position_only_in_the_store`: list and reconcile succeed with an empty tracker;
   reconcile attaches the price, posts once, resolves the row, and the symbol is released.
7. `test_unreadable_store_blocks`: a store that raises refuses the order, and a close still passes.
8. `test_a_close_and_a_protective_exit_are_never_blocked`.
9. `test_second_worker_sees_the_block` (two sessions over one database).
10. `test_the_latch_reconciler_does_not_release_it`: `clear_position_state_unknown([])` leaves the symbol blocked.
11. An AST test that every order-opening call site in the matrix calls the helper or is exempt with a checkable reason.

### Rollout order (never loosens the existing block)

1. Canonicalise the existing in-memory check (spelling bypass). A strict change; ships first and alone.
2. Add the table, the migration and the helper (dark: written, not yet read), plus the store-backed list and
   reconcile (test 6).
3. Read it in `PreTradeGate.check` and `validate_trade`, UNIONED with the in-memory block, gate-evidence row added.
4. Read it in the non-gate paths, one commit each, in the order of exposure: REST family, signal engine, brain,
   advanced orders, copy trading, then mobile and the paths not examined once read.
5. Replace the register probe with the AST check and the matrix rule (test 11); only then can the finding read FIXED.
6. Never remove the in-memory check; never add an automatic release.

## 7. Recommendation

**Option C**, starting with rollout step 1. Option A alone does not survive a restart or a second process; Option B
alone covers a minority of paths. C is more work but each step is strictly stricter than the one before.

**Main risk.** A durable flag whose position lives only in memory: after a restart the symbol is blocked with no way to
list or release it. Mitigation is the store carrying enough to list and reconcile (section 5) and test 6 written first.
A secondary risk is the blast radius of fail-closed on a database outage (new entries stop on every path).

**The one question for the owner.** Should a database outage, or an unreadable flag store, stop all NEW entries on the
shared broker (fail closed, my recommendation, consistent with `RiskManager.position_state_unknown` and the existing
tracker read), or only the symbol's entries once the flag is known? Answering "stop all new entries" starts the build.

## 8. UNVERIFIED

* Whether a database row for the priceless fill's `unconfirmed_fill_traces` entry is written and resolved on a real
  database (best-effort write; not executed).
* Runtime reachability of copy trading, mobile order routes, `execution/oms.py`, `execution/legacy.py`,
  `brokers/manager.py` and `risk/orchestrator.py` paths; which broker the mobile server gets.
* The REST, signal-engine, brain, advanced-order and copy-trading rows were READ, not executed, except the three
  `RiskManager` methods those paths call, which were run and passed.
* Whether an advanced stop-limit trigger can open or raise exposure (`side` is not constrained against the position).
* The latency of one store read on the order hot path; whether every host shares one database.
* That the standalone `hopefx_engine.py` and the app process place on the same broker account.
* Which adapters return a priceless fill in production (the policy handles it; no adapter was surveyed).
