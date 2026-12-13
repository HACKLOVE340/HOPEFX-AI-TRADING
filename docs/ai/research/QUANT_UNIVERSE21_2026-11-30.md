# A1/A2 on the 21-asset universe, with and without reduce-only vol targeting (2026-11-30)

Status: **PRE-REGISTRATION**, committed before any run. This is within the owner's "widen the universe"
approval. No new features, no tuning; development data only (before 2024-07-10); every trial goes into
the Gate M ledger; gates unchanged.

## Universe (21)

| class | assets |
|---|---|
| FX | EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD |
| metals | XAUUSD, XAGUSD, COPPER |
| crypto | BTCUSD, ETHUSD |
| indices | SPX500, US2000, DE30, UK100, EU50 |
| rates | US2Y, US10Y, US30Y |
| energy | WTI, BRENT, NATGAS |

Sources, one per asset:
- The 7 platform symbols other than XAU (FX and crypto) and XAUUSD come from the approved Dukascopy
  and Coinbase H1 bars.
- XAGUSD and the 12 CFDs come from the bunqi OANDA H1 mirror, under the HF-mirror exception.
- Both are cut at 2024-07-10.

## Family U (4 trials; Holm over these 4)

| id | book |
|---|---|
| U1 | A1 TSMOM-12, exactly `ml.benchmark.premia.tsmom(C, 12)` |
| U2 | U1's weights × the T0b reduce-only overlay: lev_t = min(1, 10% / √(wᵀ S w)), with S the EWMA covariance (centre of mass 60, annualised) to t−1, over the assets the book holds; fail closed to 0 if S is not measured |
| U3 | A2 MACD, exactly `premia.macd_trend(C)` |
| U4 | U3's weights × the same overlay |

- **Metric:** mean daily costed portfolio return > 0 (date-block bootstrap, block 20, 2,000 resamples).
- **Pass:** Holm-adjusted p < 0.05 AND DSR > 0.95 with the full ledger N.
- **Reported, not pass criteria:**
  - per asset class: annualised Sharpe of the class's mean sleeve, after costs;
  - for every trial: max drawdown, turnover and PSR;
  - the U2−U1 and U4−U3 Sharpe differences.

## Run attempts

- 2026-12-13 02:30 UTC: not run. The session's network refused `huggingface.co` (the 13
  mirror assets) and `datafeed.dukascopy.com` (FX and XAU H1 bars), and neither data set is
  in git. No data was loaded, no result was produced or seen, and nothing was appended to
  the ledger. A later run is the first run of U1-U4. Interrupted reruns follow
  `PREREGISTRATION_RERUN_RULE_2026-12-13.md`.
