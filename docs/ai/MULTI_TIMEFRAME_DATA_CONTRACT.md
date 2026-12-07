# Hierarchical Multi-Timeframe Data Contract

## Timeframe set

The candidate data layer supports M1, M5, M15, M30, H1, H4, D1, W1, and MN1 bars. Tick data is a separate event stream and may be aggregated into these bars; it must not be treated as OHLCV bars unless the source provides genuine tick events.

The hierarchy is:

- M1/M5: execution and scalping timing.
- M15/M30: short-term setup confirmation.
- H1: primary directional prediction.
- H4/D1: trend and regime context.
- W1/MN1: broad regime and risk context.

Only completed higher-timeframe bars may be aligned to a lower-timeframe decision. A forming H4, D1, W1, or MN1 candle is never available to the earlier H1/M15/M5/M1 decision.

## Cost-aware scalping labels

M1/M5/M15 labels include spread, two-sided slippage, commission, and latency. Latency is converted to a conservative number of bars and the entry is evaluated only after that delay.

A directional positive label requires the take-profit barrier to be reached before the stop-loss barrier and for the net result after round-trip costs to be positive. If both barriers are touched inside the same bar, the label is ambiguous and is treated as abstention. This avoids optimistic intrabar ordering assumptions.

The production candidate must use measured spread, slippage, and fill latency by symbol and venue. Placeholder costs may be used only in unit tests or clearly marked stress simulations.

## Provider and coverage policy

Provider responses are stored outside the repository by default and receive UTC, OHLC integrity, duplicate, monotonicity, and gap validation before use. Missing history is reported as missing; it is never filled with GBM, Heston, jump-diffusion, or other simulated prices.

Twelve Data documents support for 1min, 5min, 15min, 30min, 1h, 4h, 1day, 1week, and 1month intervals with up to 5000 points per request. This is a request-size limit, not a guarantee of long historical coverage. Pagination or repeated bounded requests are required for deeper history, subject to plan and rate limits.

Polygon/Massive aggregate bars support custom multiplier/timespan ranges and paginated responses, but access, asset class, plan history, and recency vary by subscription. A Polygon symbol is not substituted for spot XAU/USD unless the instrument contract explicitly accepts that basis.

Dukascopy can provide public FX and commodity historical exports from tick to monthly resolutions. Any data imported from it must retain source instrument, timezone, bid/ask or midpoint semantics, and provenance.

## Promotion policy

This contract only creates candidate datasets and validation evidence. It does not modify `SIGNAL_ENGINE_SYMBOLS`, serving pointers, active model registries, or promotion state. A multi-timeframe candidate must beat the H1-only baseline on leakage-safe OOS data after costs before it can be reviewed for promotion.

References:

- https://twelvedata.com/docs
- https://massive.com/docs/rest/stocks/aggregates/custom-bars
- https://www.dukascopy.com/swiss/english/marketwatch/historical/

## Review findings (2026-10-25)

- **Higher-timeframe alignment is leak-free after `5f6d9c7`.** Measured on
  synthetic daily data with `_resample_ohlcv` (`W-FRI`, `ME`) and
  `_align_to_daily`: before the shift, 43 weekly and 10 monthly daily rows used
  data from that day or later; after it, 0 do. The cost is conservatism: the
  weekly value lags a median of 10 days and the monthly value 45 days, where a
  rule that uses only bars closed before the decision day could lag about one
  day less. This is a quality question, not a leak, and is not changed here.
- **Provider keys are redacted from errors.** Polygon and Twelve Data put the
  API key in the query string. `_provider_json` raises without the request URL,
  so a failure cannot write the key into logs. Gate row
  `mtf_fetcher_redacts_provider_keys`; injection verified on a copied tree.
- **No host default path.** `--output` is now required. The fetcher previously
  defaulted to a VPS path under `/home/ubuntu/jobs`.

## Review findings (2026-12-04): closed-bar audit and the H1 path

Tests: `tests/unit/test_mtf_closed_bar_alignment.py` (31 cases). Each one
changes or removes only what lies after the decision and rebuilds from the raw
bars; a planted leaky alignment must fail the same check.

- **The daily -> W/M/Q path (`_resample_ohlcv` + `_align_to_daily`) passes,
  unchanged.** Scaling every bar after day t by 3, or truncating the file at t,
  moves no W-FRI, ME or QE value attached at or before t (three decision dates
  each). A planted leak — weeks stamped at their start and forward-filled
  without the shift — is caught. The conservative lag recorded above still
  holds on synthetic business days: median 10 days weekly, about 45 monthly.
- **Gap found: nothing built higher timeframes from H1.** The module takes
  daily bars only (its "H4-equivalent via 4-bar aggregation" docstring line
  describes daily bars, not hours). Extended, not duplicated, in the same
  module: `resample_closed_bars(h1, tf)` for `tf` in `1h`, `4h`, `1D`, `1W`
  (Monday 00:00 UTC), `1M`, and `align_closed_bars(htf, decision_times)`.
  - Input is H1 stamped at bar **open**. Verified on the committed BTCUSD
    history: D1 bars built from H1 match `BTCUSD_D1_raw.csv`'s open and close
    on all 3,268 complete days.
  - A bar closes at its **wall-clock** end (`closes_at` = open + period), not at
    the last H1 bar present; `n_bars` shows a short period. A decision at T
    receives the latest bar with `closes_at <= T`; a forming bar, including the
    trailing bar of a truncated file, is never attached. Decision time is
    `stamp + 1h` for an H1 row and `day + 1 day` for a daily row built from
    the whole day. This is about one period less conservative than the daily
    path's one-period shift, by design.
  - Build from `ml.benchmark.data.load_h1` output, so the frozen-test cutoff
    (2024-07-10) applies before aggregation.
  - **Nothing below H1 is derived.** `1min`/`5min`/`15min`/`30min`/`M5`-style
    requests raise: minute bars need a licensed minute/tick source, which is an
    owner decision not yet made (owner, 2026-12-04: a licensed multi-asset
    source is wanted; M5/M15 stay out of this layer until then).
  - Mutation check: attaching a bar at half its period fails 11 of the 31 tests.
- **Not added to any model or to the benchmark family.** Every new candidate
  enlarges the Holm family and the deflated-Sharpe N. Against the current
  default family (126 declared; units = 8 symbols + POOLED = 9): one
  MTF-augmented variant of one model on one target and horizon adds **9**
  trials; an MTF variant of each existing candidate (HGB and ridge/logistic)
  on every declared target and horizon adds **108** (vol 2x2x9, regime 2x9,
  adverse 2x9, direction 2x2x9), taking the family to 234 and the direction
  trial count used as the deflated-Sharpe N from 36 to 72. Pre-register the
  variant before running it.
