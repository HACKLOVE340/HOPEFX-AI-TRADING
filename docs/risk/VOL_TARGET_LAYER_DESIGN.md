# Portfolio volatility-targeting layer — design (paper only)

- Status: **built 2026-12-13 for paper, both flags off by default** (ADR 0072
  accepted option (a)). Code: `risk/vol_target.py`, `risk/vol_target_trim.py`,
  `api/vol_target_trim_runner.py`; hook in `RiskManager.size_order`, gate
  `portfolio_vol_target` in `api/trading.py::_run_standard_risk_check`, validation
  and audit in `api/superadmin/platform.py`. Tests: `tests/unit/test_portfolio_vol_target.py`,
  `test_vol_target_trimmer.py`, `test_vol_target_api_paths.py`. See section 14 for
  what was built differently and what was not built. The decision record below is
  [ADR 0071](../decisions/0071-a-portfolio-volatility-target-that-can-only-reduce-paper-size.md)
  (proposed, immutable) and ADR 0072 (accepted).
- Owner approval of 2026-11-30 covers *designing* this layer for **paper
  trading only**. The owner answered D0–D6 the same day (section 13). Building
  is **blocked on T0/T0b** (D0): the pre-registered re-measurement on the
  `claude/quant-research` branch. Live trading is out of scope.
- Written 2026-11-30 against `origin/claude/brave-hamilton-f9ih9s` at
  `2d00d9206`.

## 1. Why, and what the evidence does and does not say

The research lane (branch `claude/quant-research`,
QUANT_PREMIA_REPLICATION_2026-11-30.md (in docs/ai/research on that branch, not on this one), trial B4; code
`ml/benchmark/premia.py::equal_risk`) measured an equal-risk long book over 9
instruments on development data to 2024-07-09, costed:

| trial | Sharpe | max DD | raw p | Holm | DSR (N=57) | verdict |
|---|---|---|---|---|---|---|
| B4 portfolio vol target (10%) vs equal risk | 0.15 vs 0.06 | −0.46 vs −1.83 | 0.044 | 0.35 | 0.004 | FAIL (edge gates) |

It failed the edge gates, so it is **not alpha** and must never be presented
as a source of return. It is adopted here only as a **risk control**: the
drawdown fell by three quarters.

Two limits on that evidence the build must respect:

1. **The study's leverage was clipped to [0, 3]; this layer is clipped to
   [0, 1].** `equal_risk(target_port=0.10)` multiplies by
   `(target / pvol).clip(0, 3)`, so in calm periods the study *levered up* to
   3x. This layer can only reduce size (section 3). Some of the measured Sharpe
   difference may come from the levered-up calm periods, which this design
   forbids. **Measured 2026-11-30 (T0/T0b, `claude/quant-research` `f227a5d0e`):**
   with `clip(0, 1)` the result is unchanged (Sharpe 0.152 vs 0.058, max DD −0.465
   vs −1.826): the 3x bound never bound. The design's covariance estimator (T0b)
   gives Sharpe 0.141 vs 0.089 and max DD −0.459 vs −1.826. Both pass the
   pre-registered survival rule and both fail the edge gates (Holm 0.082).
2. Drawdown units are in the study's construction (mean of per-asset sleeves),
   not an account's equity. Compare rows, not to an account.

## 2. What already exists (inventory, read 2026-11-30)

| Where | What | Relation to this layer |
|---|---|---|
| `risk/manager.py::size_order` (l.1235) | The one engine sizing funnel. Hard gates (halt, non-finite equity, daily DD, max DD, open positions, measured data quality, constitutional invariants incl. tick staleness `_MAX_TICK_STALENESS_S`), then `equity × kelly_f × _KELLY_FRACTION × quality × sentiment × impact × drawdown`, then min with `equity × effective_position_cap_pct()` and with loss-at-stop. | The layer is **one more multiplicative cap at the very end of this function**, after every existing cap. It reuses `_zero_sizing` for refusals. |
| `risk/manager.py::assess` (l.795), `calculate_position_size` (l.1710) | Both call `size_order`. | Covered automatically by hooking `size_order`. |
| `risk/manager.py::_kelly` (l.2043) | Kelly fraction. | Untouched. Vol target never feeds Kelly. |
| `risk/pre_trade_gate.py::PreTradeGate` | Refuse-only gate (`GATE_CHECKS`): kill switch, halt, position state, daily loss, drawdown, CVaR. Sizes nothing. | The layer does **not** add a check to `GATE_CHECKS` in phase 1 (that tuple is pinned and a drift blocks every order). See option ADR (b). |
| `api/trading.py` order route (`place_order_for_user`, l.2536; size gate l.1449) | Personal paper orders: the **user** chooses `quantity`; `can_open_position(notional)` refuses, never resizes. | The layer cannot silently shrink a user's order; here it must **refuse** an order whose notional exceeds the vol-target cap (owner decision D2). |
| `portfolio/pms.py` (l.273) | `target_volatility = 0.15` used as a penalty inside a scipy Sharpe optimiser. Optimiser weights, not order sizing. | Not reused: it is a weight optimiser, it zero-fills NaN (`nan_to_num`) — the opposite of fail-closed — and its 0.15 is not the 0.10 evidenced. Not changed. |
| `api/superadmin/_shared.py` l.400/569, `api/superadmin/platform.py` l.140/311 | Config keys `allocator_target_volatility` (default 0.10) and `position_sizing_volatility_target` (0.01). A repository-wide grep (excluding tests) found **no reader** of either: dead settings today. | Owner D5: both become live, tighten-only inputs to this layer (section 7a). |
| `api/superadmin/platform.py::_load_platform_config` (l.507) | Permissive loader: an unreadable store or bad JSON returns the **defaults**, logged at DEBUG. | Must **not** be used to read these two keys: a store outage would silently present the defaults as the saved policy. The layer reads through `read_with_status` like `_load_platform_config_for_editor` (l.521) and fails closed (section 7a). |
| `PATCH /platform/config` (l.563) and `save_full_platform_config` (l.956) | Two write paths; both merge and save without per-key validation; `_log_superadmin_action` records **key names only**, not old and new values. | Both must validate the two keys and record old → new values (section 7a). |
| `ml/benchmark/` (this branch) | `models.py` / `harness.py`: HAR (OLS) regression used in the benchmark harness. No TimesFM adapter on this branch. | HAR is the challenger estimator; TimesFM is a weight-0 peer only if/when an adapter lands. |
| `ml/benchmark/premia.py::ewma_vol` (research branch only) | Annualised EWMA, com 60, min_periods 60, each column on its own days, then `ffill()`. | The primary estimator copies the formula but **not the `ffill()`**: a forward-filled vol is a stale vol presented as current. |

Nothing in production today targets portfolio volatility on the order path.

## 3. The rule: it can only reduce

```
final_qty = min(existing_qty, vol_target_qty)          # never max, never replace
vol_target_qty = floor_to_lot(existing_qty × s)
s = min(1, σ_target / σ̂_portfolio_after_order)         # s ∈ [0, 1]
```

* `s` is clamped to `[0, 1]`. There is no branch that can produce `s > 1`; a
  unit test asserts `final_qty <= existing_qty` for every input including
  adversarial ones (T3).
* The layer reads no limit and writes no limit. It never touches
  `effective_position_cap_pct`, `_MAX_*`, `RiskConfig`, the superadmin risk
  override, or the kill switch. It has no setter.
* A superadmin risk override that **widens** the position cap does not widen
  the vol target: the min is taken after the cap, so the override can only be
  re-narrowed by this layer, never extended.
* It applies to **opening and increasing** orders only. Orders that strictly
  reduce or close exposure are never scaled or refused by this layer (closing
  reduces risk; same rule as close/close-all and the kill switch today).

## 4. Fail closed

Every one of these returns size **0** with a named refusal through
`_zero_sizing(..., "vol_target:<reason>")`, never a fallback to the unscaled
size:

| condition | reason |
|---|---|
| estimator returns `None`, NaN, ±inf | `vol_target:non_finite` |
| σ̂ ≤ 0, or below a floor `VOL_TARGET_MIN_VOL` (e.g. 0.5% ann.) — a "zero vol" from a flat/stale feed would otherwise give s = 1 at best, or divide-by-zero | `vol_target:degenerate` |
| fewer than 60 valid daily returns for any held or ordered instrument | `vol_target:insufficient_history` |
| last bar used is older than `VOL_TARGET_MAX_AGE` (default: 1 trading day + 6 h grace for D1; owner D4) | `vol_target:stale` |
| bar timestamps not strictly increasing, duplicate, or in the future | `vol_target:bad_series` |
| the estimator raised | `vol_target:error:<ExceptionType>` (type only) |
| flag on but the layer cannot be constructed at startup | process refuses to size anything (`vol_target:unavailable`); it does not run without the layer it was told to run with |

No `ffill`, no `nan_to_num`, no "last good value". The `hopefx-invariants`
rule applies: an unmeasured input is a refusal, not a perfect score.

## 5. Paper only, flag off by default

* Flag `VOL_TARGET_PAPER_ENABLED`, default **false**. Off ⇒ the layer is not
  constructed and `size_order` is byte-identical in behaviour (T1).
* Active only when the canonical paper predicate holds (`TRADING_MODE=paper`
  and none of `LIVE_TRADING_ENABLED` / `FEATURE_LIVE_TRADING` true — the same
  fail-closed reading the FIX adapter uses; CLAUDE.md notes there is no single
  live predicate yet).
* Flag on in a live-looking environment: the layer **still applies** (it can
  only reduce, so applying it is never less safe) and logs at WARNING that it
  is unvalidated for live. (D1 = (i), the owner's default; changeable.)
* `/health` reports `components.vol_target` as `off`, `on:paper`,
  `on:unvalidated_live`, or `on:refusing:<reason>`; the last refusal is
  visible, not DEBUG-logged.

## 6. Estimator

**Primary: EWMA**, matching the evidence.

* Per-instrument: `σ̂_i = sqrt(EWMA_com60(r_i²) × A_i)`, `r` = daily log
  return on D1 closes, `A = 252` (365 for crypto), `min_periods = 60`, no
  forward fill.
* Portfolio after the order: `σ̂_p = sqrt(wᵀ Σ̂ w)` where `w` is post-order
  notional / equity for every open position plus the proposed order, and
  `Σ̂` is the EWMA covariance (com 60) on the common-date intersection. With a
  single instrument this reduces to `|w| σ̂_i`.
  *The study used the realised EWMA (com 30) of the book's own return series.*
  The covariance form is used here because a paper account changes holdings
  order by order and has no stable book history. This is a deviation from the
  evidence and is measured by T0b.
* Source: `ml.cached_series` / the data layer's D1 bars from `CLEAN_SINCE`,
  read through `data_layer` public surface; the same bars the size gate's
  quote freshness does not cover, hence its own staleness check (section 4).

**Challenger: HAR** (`ml/benchmark` HAR-OLS on RV_d, RV_w, RV_m). Computed in
shadow, logged beside the EWMA, **weight 0** until it beats EWMA on held-out
QLIKE loss under the same purged walk-forward used by `ml/validation`; even
then a switch is an owner decision, not automatic.

**TimesFM: weight-0 peer only.** No adapter exists on this branch. If one
lands it is recorded beside the others and never sizes.

Weights of HAR/TimesFM are constants in code (0.0), not config, so a config
change cannot promote them.

## 7. Target, caps, rebalance

| parameter | proposed | note |
|---|---|---|
| `σ_target` | **10% annualised** portfolio, from `allocator_target_volatility` (D5) | the value measured in B4; not `pms.py`'s 15% |
| per-position budget | `position_sizing_volatility_target` (default 0.01 = 1% ann.): the cap on one position's contribution to portfolio vol (D5) | section 7a |
| scale clamp | `[0, 1]` | only reduces; study used `[0, 3]` |
| per-instrument cap | none new | existing `effective_position_cap_pct` and loss-at-stop remain the caps |
| min tradable | existing lot step; a scaled qty that floors to 0 is a refusal `vol_target:below_min_lot`, not a rounded-up 1 lot | same rule as S1-07: risk factors must be able to prevent a trade |
| rebalance | **both** (D3): new opening/increasing orders are sized at order time, **and** open positions are trimmed when vol rises, through the trim path in section 9a. Never adds size. | owner decision D3 |
| estimator refresh | once per D1 close; cached with the bar timestamp it was computed from, so staleness is checkable | |
| `σ_target` bounds | see section 7a | |

## 7a. The two superadmin keys (D5)

Both keys become live inputs. Each can only **tighten**: config may lower it,
never raise it past the code ceiling.

| key | meaning | code ceiling | valid range | default |
|---|---|---|---|---|
| `allocator_target_volatility` | portfolio target σ_target | `0.10` (the B4 value) | finite, `0.005 <= x <= 0.10` | 0.10 |
| `position_sizing_volatility_target` | per-position budget: the cap on one position's **contribution** to portfolio vol, `c_i = w_i (Σ̂ w)_i / σ̂_p` (Euler decomposition; Σ c_i = σ̂_p). For a lone position, `c_i = |w_i| σ̂_i`. | `0.01` | finite, `0.0005 <= x <= 0.01` | 0.01 |

The per-position budget gives a second scale for the order's instrument:
`s_pos = min(1, budget / c_i_after_order)`. The order is sized with
`min(s_portfolio, s_pos)`. The trim path (9a) uses the same budget per open
position. Both scales sit in `[0, 1]`.

**Read.** At sizing time, through a dedicated reader
`risk/vol_target.py::read_vol_target_config()` that calls
`config_store.read_with_status(_PLATFORM_CONFIG_KEY)`. It never uses
`_load_platform_config`, which turns a failed read into the defaults.

* Store available and key absent ⇒ the code default (0.10 / 0.01). That is
  the documented default, not a guess.
* Store **unavailable**, JSON invalid, or the value not a real number
  (bool, string, NaN, ±inf) ⇒ **refuse** (`vol_target:config_unavailable` /
  `vol_target:config_invalid:<key>`). There is no fallback to the default when
  the saved value cannot be read, because the saved value may be tighter.
* Value outside its range ⇒ refuse (`vol_target:config_out_of_range:<key>`),
  including a value above the ceiling. An attempted loosening is a refusal, not
  a clamp, so it is noticed.
* Cache it for at most 60 s, keyed by the value read. The cached value is what
  `/health` reports.

**Write and validate.** `PATCH /platform/config` and
`save_full_platform_config` both call one validator
`validate_vol_target_keys(updates)` before saving. A value that is not finite
or out of range is a **422** and nothing is saved. Today neither route
validates per key, so without this a bad value would be saved and then refused
at every sizing call. That fails closed, but it is an outage.

**Audit.** For either key, the change is recorded with old value, new value,
actor (`sub`), timestamp and route. Today `_log_superadmin_action` writes
only key names, so the record is a new append-only entry, for example in the
`ai/ledger/decisions` refusal/decision ledger as `vol_target_config_changed`.
A threshold event is emitted (`_emit_threshold`, as the cap override does), so
the change is visible to the operator.

**Proof that each key is read** (dead-controls rule). See tests T13–T16:
set the key through the real route, then size an order through the real
`size_order` and observe the size change.

## 8. Money boundary (Decimal)

Follows `hopefx-money-precision`:

* σ̂, Σ̂ and `s` are statistics and are computed in float64 (numpy).
* `s` crosses into money once: `Decimal(repr(s))` → validated finite and
  `0 <= s <= 1` → quantized to 6 dp with `ROUND_DOWN`.
* `vol_target_qty = (Decimal(existing_qty) × s).quantize(lot_step,
  rounding=ROUND_DOWN)`. Always round **down**: rounding is a size decision and
  must not increase size.
* `final_qty = min(existing_qty, vol_target_qty)` compared as Decimal. No `==`
  on floats; equality tests in the suite use Decimal.
* Notional for the post-order weights uses the same reference price the size
  gate uses (`_order_reference_price` / the paper quote), never a second
  price source.

## 9. Every order path it must sit on

From `tests/unit/test_no_order_route_skips_the_gate.py` (`NON_LIVE_ROUTES`, the
gate-marker scan, and the MainLoop/PaperRunner constructor test) plus the
sizing call graph:

| path | how it sizes today | layer placement |
|---|---|---|
| `risk/manager.py::size_order` (via `assess`, `calculate_position_size`, `trader_full.py`) | engine sizing funnel | **final min at the end of `size_order`** — covers every caller below that sizes through it |
| `hopefx_engine.py` l.857 (nuclear decision) and l.1717 (`_execute_decision`) | `size_order` | covered by the hook |
| `core/signal_engine.py::_execute_if_approved` | risk sizing through RiskManager | covered if it sizes via `size_order` — **verify in T6** |
| `api/trading.py` `POST /api/trading/orders` (`place_order_for_user`) and GraphQL order mutation | user-chosen quantity; refuse-only size gate | D2: **409** when the requested qty exceeds the vol-target qty. The body states `max_allowed_quantity` (Decimal string, `ROUND_DOWN` to lot) and the binding reason (`portfolio_target` or `position_budget`). The user's quantity is **never** shrunk silently. If the allowed qty is 0, the 409 says so, and says why (for example `vol_target:stale`). It runs after the existing size gate, so an existing 403 still wins. The `Idempotency-Key` is released on this 409, because it is a refusal before the broker. |
| `execution/engine.py::_run_pre_trade_gate` | refuse-only `PreTradeGate` | refuse-only check in phase 2 (ADR option b), not phase 1 |
| `execution/paper_runner.py`, `core/main_loop.py` via `FIXRouter` + `RiskManagerGate` | `assess()` on a dict order | covered by `size_order`, **but** `assess` reads a dict with `getattr` and sizes the wrong instrument (CLAUDE.md 2026-11-22). The layer would then target vol for `XAU_USD` regardless of the order. That defect must be fixed first or these paths must be excluded (T7). |
| hedge route, `risk/orchestrator.py`, `execution/algo_orders.py`, SmartRouter children, mobile and copy-trading submit paths | own submit paths | **out of scope for phase 1, listed explicitly**; T8 asserts each either sizes via `size_order` or is recorded as not covered. A path not covered must not be described as covered. |
| close, partial close, close-all, cancel | reduce risk | user-initiated closes are **never** scaled or refused by this layer |
| **new:** vol-target trimmer (section 9a) | originates reduce-only partial closes | full gate stack of 9a; its own flag; ledger; rate limit; no retry on unknown |

## 9a. The trim path (D3): a new automatic order path

The owner chose to trim open positions when vol rises. That makes the layer an
**order originator**, so it is designed as an order path, not as a sizing
tweak.

**Flag.** `VOL_TARGET_TRIM_PAPER_ENABLED`, its own flag, default **false**.
It needs `VOL_TARGET_PAPER_ENABLED` as well and the paper predicate. In a
live-looking environment the trimmer **does not start** (unlike the sizing
cap, the trimmer sends orders, so D1's "apply anyway" does not extend to it).
It runs per personal paper account, in that account's isolated broker. It
never runs on the shared engine book.

**When.** Once after each D1 close, when the estimator refreshes, plus at most
once per `VOL_TARGET_TRIM_MIN_INTERVAL` (default 4 h) intraday if the
estimate has been refreshed. It does not run per tick.

**What.** For each open position `i`:

```
s_i     = min(1, σ_target / σ̂_p, budget / c_i)     # same inputs as sizing
target  = floor_to_lot(|qty_i| × s_i)               # ROUND_DOWN, Decimal
trim    = |qty_i| − target                          # >= 0 by construction
```

* `trim <= 0` ⇒ no order. A trim smaller than a hysteresis band
  (`VOL_TARGET_TRIM_MIN_FRACTION`, default 10% of the position) ⇒ no order,
  so noise does not churn.
* The order is a **reduce-only close of `trim` units** on the position's own
  side, sent through the existing partial-close route
  (`POST /positions/{id}/partial-close`'s handler, `_require_broker_ack`), not a
  new opposite-side market order. **It never reverses**: `trim <= |qty_i|` is
  asserted in Decimal before submit. If the venue cannot do a reduce-only
  partial close, the trim is refused, never sent as a plain sell.
* It never opens, adds, or increases any position. A fall in vol produces no
  order.
* Fail closed means **no trim**. Missing, stale or invalid vol or config ⇒
  the trimmer does nothing and records `vol_target_trim:skipped:<reason>`. It
  must not "trim to zero" on an unmeasured vol. Not trading is the safe action
  for a reducer, and flattening a book on a data outage is itself a risk event.
  (New orders still refuse in that state.)

**Gates.** Every trim, before submit:

1. kill switch: if it is active, **no trim**. This is unlike the manual close
   route, which ignores the kill switch because a human chose to close; an
   automatic order path stops when the switch is on.
2. trading halted / pause flag ⇒ no trim.
3. quote staleness (`_MAX_TICK_STALENESS_S`, `PAPER_RAISE_ON_STALE`) ⇒ no trim.
4. constitutional invariants (`enforce_pre_trade`) on the trim as an order ⇒
   refused if they refuse.
5. the D1-bar staleness check of this layer.

Each decision (sent, skipped, refused, outcome) is written to the ledger
(`ai/ledger/decisions`) with the position id, from/to quantity, σ̂, the
binding scale and the gate verdicts.

**Rate limit.** Per account: at most one trim per position per
`VOL_TARGET_TRIM_MIN_INTERVAL`, and at most `VOL_TARGET_TRIM_MAX_PER_DAY`
(default 3) per account per UTC day. Over the limit ⇒ skipped and recorded,
not queued.

**Unknown outcome.** Each trim carries a deterministic idempotency key
`trim:<account>:<position_id>:<estimate_bar_ts>`. If the broker answer is
unknown (timeout, `None`, unrecognised status: the `interpret_broker_ack`
UNKNOWN cases), the key is marked unknown (`core.idempotency.mark_unknown`)
and **no retry is sent on that key or on a new key**. The position is
re-read from the broker on the next cycle. If the state still cannot be
verified, the trimmer for that account is **suspended** until an operator
releases it, and the suspension is shown on `/health`. A refused (409)
outcome is recorded and not retried in that cycle.

**Restart.** The trimmer holds no state that a restart can double. The key is
derived from the estimate bar, so a restarted process in the same cycle
produces the same key, and the idempotency store refuses a duplicate.

## 10. Kill switch and staleness gates

* The layer runs **after** every existing hard gate in `size_order`, so a
  halt, an active kill switch (via `PreTradeGate._check_kill_switch` and the
  router's per-order read), daily/max drawdown, open-position limit, data
  quality, invariant and tick-staleness refusal all win first. It never
  consults, sets, clears or latches the kill switch.
* It is **not** a substitute for the tick staleness gate
  (`_MAX_TICK_STALENESS_S`, 5 s) or `PAPER_RAISE_ON_STALE`: those govern the
  quote; this layer has its own, separate D1-bar staleness check. Both must
  pass. It does not relax either.
* The model staleness gate (`MODEL_MAX_AGE_DAYS`, `STALE_MODEL_BLOCK`) is
  unrelated and untouched; vol targeting does not use a trained model.
* A refusal is recorded like any other sizing refusal (lineage refusal channel
  and `ai/ledger/decisions`), so a vol-target refusal is visible on the
  presence signals as a ledger refusal.

## 11. Tests that must fail before the build

Each written first, run against the pre-build tree and seen to fail (or, for
T0, produce the number):

* **T0** research re-run: B4 with `clip(0, 1)` instead of `clip(0, 3)`;
  **T0b** with covariance-based post-order σ̂. Record Sharpe/maxDD; if the
  drawdown benefit does not survive the [0, 1] clip, stop and report.
* **T1** flag off: `size_order` output is identical for a fixed corpus of
  signals with and without the module importable.
* **T2** flag on, σ̂ = 2 × target ⇒ qty halves (Decimal, `ROUND_DOWN` to lot).
* **T3** property test: for random signals and σ̂ (including 0, negative,
  NaN, inf, huge), `final_qty <= existing_qty` always; never > 0 when σ̂ is
  invalid.
* **T4** fail-closed: each row of section 4 yields 0 with its named reason;
  in particular a forward-filled/stale vol refuses (would pass on a naive
  `ffill` copy of `premia.ewma_vol`).
* **T5** it never raises a limit: with a superadmin override widening the cap,
  final qty ≤ the vol-target qty; no attribute of `RiskManager` limits changes
  after a call (snapshot compare).
* **T6** `core/signal_engine.py` and `hopefx_engine.py` sizing pass through
  the layer (call-count spy), proving the hook runs on the path (dead-controls
  rule: a control not traced to run does not exist).
* **T7** dict-order path (`RiskManagerGate`): an order for a non-XAU symbol is
  vol-targeted on **its** symbol, or refused — fails today because `assess`
  ignores dict keys.
* **T8** route inventory: every module in `NON_LIVE_ROUTES` and every
  gate-marked module is classified covered / not-covered in a table the test
  reads; an unclassified new route fails.
* **T9** reducing/closing orders are never scaled or refused.
* **T10** `σ_target` > 0.10 in config refuses startup; `σ_target` ≤ 0 refuses.
* **T11** kill switch active ⇒ refusal reason is the kill switch, not
  `vol_target:*` (ordering).
* **T12** `/health` reports `components.vol_target`, including the last
  refusal reason.
* **T13** `allocator_target_volatility` is read: save 0.05 through
  `PATCH /platform/config`, size a fixed signal through `size_order`, and the
  qty halves against 0.10 (fails today: nothing reads it).
* **T14** `position_sizing_volatility_target` is read: lowering it to 0.005
  shrinks a single-position order whose contribution exceeded it (fails today).
* **T15** each key, set to NaN, inf, a string, a bool, 0, negative, or above
  its ceiling, is a 422 on **both** write routes and nothing is saved. Injected
  directly into the store, it makes sizing refuse with
  `vol_target:config_*`, never use the default.
* **T16** config store unavailable ⇒ sizing refuses
  (`vol_target:config_unavailable`). It fails today in the sense that
  `_load_platform_config` would return defaults.
* **T17** a change to either key writes an audit entry with old and new
  values and the actor.
* **T18** D2: an over-size user order is 409 with `max_allowed_quantity`
  equal to the Decimal `ROUND_DOWN` vol-target quantity. The broker is called
  0 times, the quantity is not altered, and the idempotency key is released.
* **T19** trim never reverses or adds: property test over positions, σ̂ and
  budgets; the submitted quantity is always `0 < trim <= |qty|`, on the
  position's own side as a reduce-only partial close; and a vol fall yields no
  order.
* **T20** trim gates: kill switch active, halt, a stale quote, an invariant
  refusal, stale D1 bars, or invalid config each yield **no** order and a
  ledger entry with the reason.
* **T21** trim unknown outcome: a broker timeout or `None` marks the key
  unknown. The next cycle sends nothing on the same key or a new one, and the
  account trimmer is suspended until it is released.
* **T22** trim rate limit: the per-position interval and the per-day cap hold
  across a process restart.
* **T23** trim flag off (default), or flag on in a live-looking environment ⇒
  the trimmer is not constructed and sends nothing.
* **T24** trim fail-closed is "no trim": an unmeasured vol never produces a
  close-to-zero order.
* Plus a `docs/GATE_EVIDENCE.toml` row per refusal reason, proven able to fail
  by injection (`scripts/gate_evidence.py`).

## 12. Not in this design

Live trading; adding to positions when vol falls; levering up; using the result as a
signal or for strategy selection; reading the dead superadmin keys; any
change to Kelly, the position cap, the drawdown limits, the kill switch or any
staleness threshold.

## 13. Owner answers (2026-11-30)

These are recorded as preferences pending T0. ADR 0071 stays proposed.

| | answer | status |
|---|---|---|
| D0 | Re-measure first: T0 and T0b, pre-registered on `claude/quant-research`. Build only if the drawdown benefit survives. | owner answer |
| D1 | (i) apply with a WARNING in a live-looking environment (sizing cap only; the trimmer does not start) | default, owner may change |
| D2 | 409 with the largest allowed quantity; never shrink silently | owner answer |
| D3 | both: size new orders **and** trim open positions (section 9a) | owner answer |
| D4 | (i) 1 trading day + 6 h | default, owner may change |
| D5 | both keys live, tighten-only (section 7a) | owner answer |
| D6 | (i) EWMA primary, HAR and TimesFM at weight 0 | default, owner may change |

## 14. As built (2026-12-13)

Built to sections 3–9a, with these differences, each stated rather than hidden:

* **Exact limit, not only the linear scale.** `s = min(1, target / sigma_after)`
  can leave a book above target when other positions exist (sigma is convex in
  the order size). The code takes the linear scale, then keeps shrinking until
  both limits hold, so the quantity returned is never above the design's linear
  scale and resubmitting it passes. The 409's `max_allowed_quantity` is that
  quantity, `ROUND_DOWN` to the lot step 0.0001.
* **With the owner's defaults the per-position budget binds first for a lone
  position** (contribution = portfolio vol for one instrument, 0.01 < 0.10). The
  portfolio target binds only once a book holds several positions or the target
  is set below the budget.
* **Bar source on the order route:** the approved daily export, else yfinance.
  The price engine is not used, because its bars can be the paper simulation.
  XAUUSD has no yfinance ticker by design, so with the flag on gold orders refuse
  `vol_target:stale:XAUUSD` until a fresh licensed daily feed exists.
* **Engine path (`size_order`)**: reads through injected
  `vol_target_bar_provider` / `vol_target_book_provider`, wired at startup by
  `core/vol_target_engine_feed.py` (component `vol_target_engine_feed`). Bars come
  from a cache that a background task refreshes every 600 s through the order
  route's source (`api.trading._vol_target_daily_bars`), only while the flag is
  on; sizing never waits on the network, a symbol not fetched yet refuses
  `insufficient_history`, and an entry older than 3 h is not served. The book is
  the shared paper broker's open positions, read at sizing time; any other broker
  or a failed read refuses `book_unmeasured`. Gold keeps refusing
  `vol_target:stale:XAUUSD`: its only daily history is the frozen export and no
  source was added. A known-empty book (open-position count 0) is measured
  without a book provider.
* **Trimmer cadence:** every `VOL_TARGET_TRIM_MIN_INTERVAL_HOURS` (default 4)
  per personal paper account, not tied to the D1 close; the per-position interval,
  the daily cap and the per-bar idempotency key bound it. The quote gate is the
  sizing tick-staleness limit (`_MAX_TICK_STALENESS_S`) on the paper broker's own
  quote timestamp. An operator releases a suspension with
  `POST /api/superadmin/risk/vol-target/trim/release` (superadmin + 2FA; the
  actor is the token's subject; the audit row is written first and a 503 releases
  nothing if it is not persisted) or `scripts/vol_target_trim_release.py`;
  `GET /api/superadmin/risk/vol-target/trim/suspended` lists them.
* **Config writes:** a bad value for either key is a 422 on both routes and
  nothing is saved; a valid change is written to the decision ledger as
  `vol_target_config_changed` with old and new values, actor and route, emits a
  threshold event, and clears the 60 s config cache.

Not built:

* HAR shadow logging and the TimesFM peer (D6). Their weights are code constants
  at 0.0 and recorded on every decision; nothing computes them yet.
* Phase 2, a refuse-only `PreTradeGate` check (ADR 0071 option (b)).
* T8 (route-inventory classification). T6 is built:
  `tests/unit/test_vol_target_engine_feed_and_tracing.py` proves that
  `core/signal_engine.py::_assess_risk_and_size` sizes through
  `calculate_position_size` -> `size_order` and returns no order when the cap
  refuses, and that `HopeFXEngine._execute_decision` sends nothing to the
  execution engine on a refusal and sends the capped quantity otherwise.
* **Fixed with this:** both engine paths sized every decision as long.
  `_assess_risk_and_size` did not pass `direction` to `calculate_position_size`,
  and the root engine's brain decision carries `action`, not `direction`, so a
  SELL was sized, stopped and token-bound as a long, and the vol target read a
  short added to a short book as a reduction (no cap). The signal engine now
  passes its side and the root engine sizes a `_SizedAs(decision, side)` view.

Not verified: no paper account has run with either flag on, so no drawdown change
has been observed. `test_vol_target_api_paths.py`,
`test_vol_target_trim_release_route.py`, the runner and `wire()` need fastapi,
which the authoring environment did not have; they have not been run.
