# Replication audit and premia study (2026-11-30)

Status: **PRE-REGISTRATION**, committed before any trial in this family runs. Development data only
(every bar before 2024-07-10). Each trial is appended to the Gate M ledger. Holm runs over the whole
family. Gates unchanged. Pass = Holm-adjusted p < 0.05 AND DSR > 0.95 (N = all distinct ledger
trials). The classifier skill rule does not apply: no trial here is a classifier.

## A. Replication: selection

Criteria:
1. A peer-reviewed or arXiv paper with a full, rule-level specification.
2. Assets and frequency that match ours (daily futures/FX/crypto).
3. Can run with **no fitting**. The only Gate B on record (`ml_pipeline/PIPELINE.md`) covers the
   single C1 fit, so a model that must be trained needs a new owner gate.
4. A public citation.

No third-party code or weights are downloaded: each method is re-implemented from its paper. GitHub
search (api.github.com, 2026-11-30) found TSMOM repositories with no licence (harshitcodes/
momentum_trading_testing, mirkovicdev/TSMOM), so they were not used. FinRL (MIT) is an RL framework
with no fixed published strategy to replicate.

| id | paper | rule | status |
|---|---|---|---|
| A1 | Moskowitz, Ooi & Pedersen (2012) "Time series momentum", JFE (not opened at source) | sign of trailing 12-month return; position = sign × 40% / σ̂ (EWMA vol, centre of mass 60 days), rebalanced monthly | run |
| A2 | Baz, Granger, Harvey, Le Roux & Rattray (2015) "Dissecting investment strategies in the cross section and time series" (not opened at source); as used by Lim, Zohren & Roberts (2019) arXiv:1904.04912 (abstract read at source) | MACD on EWMA pairs (8,24), (16,48), (32,96); each normalised by 63-day price std, then by its own 252-day std; response φ(y) = y·exp(−y²/4)/0.89; average of the three; × 40%/σ̂; daily rebalance | run |
| A3 | Moreira & Muir (2017) "Volatility-managed portfolios", JF (not opened at source) | each asset long, scaled monthly by 1 / previous month's realised variance; vs the same long unscaled | run |
| A4 | Faber (2007) "A quantitative approach to tactical asset allocation", JWM (not opened at source) | long when the month-end close is above its 10-month SMA, else flat; monthly | run |
| A5 | Lim, Zohren & Roberts (2019) Deep Momentum Networks, arXiv:1904.04912; and Wood, Roberts & Zohren (2021) arXiv:2105.13727 (abstracts read at source) | LSTM trained on a Sharpe loss | **NOT_RUN**: needs training outside the recorded Gate B scope; owner decision |

## B. Premia study (portfolio of 9: the 8 symbols + XAGUSD)

| id | strategy | metric | status |
|---|---|---|---|
| B1a | TSMOM, 1-month lookback (A1 rule otherwise) | mean daily portfolio return > 0 | run |
| B1b | TSMOM, 3-month lookback | same | run |
| (A1) | TSMOM, 12-month lookback | same | counted once, as A1 |
| B2 | FX carry | — | **UNMEASURED** (enters Holm as p = 1): we hold US Treasury yields only, with no foreign short rates for EUR, GBP, JPY, CHF or AUD |
| B3 | cross-sectional momentum: rank the 12-month return; long the top 3, short the bottom 3; each × 40%/σ̂; monthly | mean > 0 | run |
| B4 | portfolio vol targeting: an equal-risk long book (w_i ∝ 1/σ̂_i) scaled to 10% by trailing 60-day portfolio vol (clip 0–3), vs the same equal-risk book unscaled | Sharpe difference | run |
| B5 | combination: A1, A2 and B3 at equal risk (each scaled by its trailing 252-day vol, lagged) | mean > 0 | run |
| B6 | intraday around session opens and releases, with real spread costs | — | **NOT_RUN**: the M1 cache was pruned to keep 4 GB free (re-fetch would leave about 3.9 GB); no real spread data (Exness terms pending) |

**Data.** Daily closes are built from the approved Dukascopy (FX, XAU) and Coinbase (BTC, ETH) H1
bars through `ml.benchmark.data` (cut at 2024-07-10). XAGUSD comes from the bunqi OANDA H1 mirror,
cut at the same date. One source per symbol, never mixed.

**Method.**
- **Signals:** use data up to t and apply from t+1.
- **Monthly rule:** decided on the last bar of each month.
- **Volatility:** σ̂ is the EWMA of daily returns (centre of mass 60), annualised with 252 days
  (365 for crypto).
- **Cost:** 1.25 bps per unit of |Δw| per asset (= the 2.5 bps round trip used throughout).
- **p-value:** date-block bootstrap (block 20, 2,000 resamples) of the daily portfolio return, or of
  the standardised difference for B4 and A3.
- **DSR:** with ledger N.
- **Reported for each strategy** (and for each symbol's sleeve): annualised Sharpe after costs,
  turnover (mean daily Σ|Δw|), max drawdown, and PSR.

## C. Gap analysis

`docs/ai/research/QUANT_GAP_ANALYSIS_2026-11-30.md`, written after the runs.
