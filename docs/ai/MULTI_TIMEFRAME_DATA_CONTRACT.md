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
- **Default output path is a VPS path** (`/home/ubuntu/jobs/...`). The script
  cannot write into the repo or the sandbox by default; pass `--output`.
