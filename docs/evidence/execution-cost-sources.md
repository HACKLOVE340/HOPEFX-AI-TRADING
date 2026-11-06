# Source-specific execution-cost evidence

This note accompanies `config/execution_costs.json`. The profile is for paper simulation only. It is not a broker quote, account agreement, or authorization to trade.

Coinbase Exchange documents maker/taker pricing by trailing 30-day USD volume. Market orders are takers. The published standard Exchange table lists a 60 bps taker fee and 40 bps maker fee for the `$0K-$10K` tier. The simulation therefore uses 60 bps per side for BTC/USD and ETH/USD market orders. The actual account tier must replace this assumption before any account-level certification.

Dukascopy documents that spreads are variable, depend on market conditions and sessions, and that its average-spreads tool reports bid/ask differences by session. The historical OHLC files used by this repository are not executable quote streams and do not contain ask prices. The Dukascopy entries therefore use conservative configurable spread, slippage, and financing assumptions, clearly marked as assumptions in the JSON. They must be replaced with captured bid/ask and account-specific financing data for a production claim.

The fresh Coinbase holdout was retrieved for 2026-10-31 through 2026-11-02 UTC, after the shared data cutoff of 2026-10-30. It contains source-native daily and hourly candles for BTC/USD and ETH/USD, plus derived H4/W1/MN1/Q1 views. The raw files, canonical files, manifests, and independent validation report are stored under `data/fresh_holdout/`.

Dukascopy did not return a non-empty post-cutoff XAU/USD file in the first retrieval attempt. The repository must not silently reuse the shared file ending 2026-10-30 or fabricate a holdout. The Dukascopy holdout remains blocked until the provider exposes a new post-cutoff export; this is an evidence gap, not a validation pass.

## References

1. [Coinbase Exchange fees](https://help.coinbase.com/exchange/trading-and-funding/exchange-fees) — official maker/taker fee table and market-order taker treatment.
2. [Coinbase Advanced fees](https://help.coinbase.com/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees) — official explanation that market orders are takers and account tier determines the fee.
3. [Dukascopy average spreads](https://www.dukascopy.com/swiss/english/marketwatch/average-spreads/) — official session-aware average-spread description.
4. [Dukascopy forex spread](https://www.dukascopy.com/swiss/english/marketwatch/articles/forex-spread/) — official explanation of bid/ask spread and variable-spread behavior.
