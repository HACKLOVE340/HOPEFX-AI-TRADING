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

---

## Results (single run, code `94e1e2701`, after the pre-registration commit `8bbdeef7c`)

Portfolio of 9, development data to 2024-07-09, costed. Sharpe is annualised (√252). Drawdown is in
cumulative log-return units at the MOP convention of 40% ex-ante vol per asset, so it is large by
construction; compare drawdowns across rows, not to an account. Turnover is the mean daily
Σ|Δw| per asset. Output: `.cache/quant-premia.json`.

| trial | Sharpe | max DD | turnover | PSR | p | Holm | DSR (N=57) | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| A1 TSMOM 12m (MOP 2012) | 0.23 | −1.27 | 1.62 | 0.85 | 0.15 | 0.85 | 0.007 | FAIL |
| A2 MACD trend (Baz 2015) | 0.44 | −0.52 | 0.95 | 0.98 | 0.029 | 0.26 | 0.06 | FAIL |
| A3 vol-managed (Moreira-Muir) vs plain long | 0.30 vs 0.51 | −2.46 vs −1.14 | — | — | 0.91 | 1.0 | 0.02 | FAIL (worse than unmanaged) |
| A4 SMA-10 timing (Faber 2007) | **0.65** | −0.95 | 0.20 | 0.998 | **0.003** | **0.030** | 0.28 | FAIL (Holm passes, DSR fails) |
| B1a TSMOM 1m | 0.23 | −0.91 | 1.67 | 0.86 | 0.14 | 0.85 | 0.007 | FAIL |
| B1b TSMOM 3m | 0.00 | −2.21 | 1.62 | 0.50 | 0.50 | 1.0 | 0.000 | FAIL |
| B3 cross-sectional momentum 12m | 0.26 | −0.91 | 0.92 | 0.89 | 0.12 | 0.85 | 0.009 | FAIL |
| B4 portfolio vol target vs equal risk | 0.15 vs 0.06 | −0.46 vs −1.83 | — | — | **0.044** | 0.35 | 0.004 | FAIL |
| B5 combination A1+A2+B3 | — | — | — | — | p=1 | 1.0 | — | UNMEASURED (defect, below) |
| B2 FX carry | — | — | — | — | p=1 | 1.0 | — | UNMEASURED (no foreign rates) |
| A5 Deep Momentum Network | — | — | — | — | — | — | — | NOT_RUN (needs a training gate) |
| B6 intraday | — | — | — | — | — | — | — | NOT_RUN (no M1 / spread data within the disk floor) |

**Per-symbol sleeve Sharpe (annualised), the decisive pattern:**

| | XAU | EUR | GBP | JPY | CHF | AUD | BTC | ETH | XAG |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 TSMOM12 | −0.30 | −0.17 | −0.30 | −0.11 | −0.78 | −0.07 | 0.67 | 0.33 | −0.13 |
| A2 MACD | 0.16 | −0.13 | −0.23 | 0.27 | −0.68 | −0.07 | 0.79 | 0.61 | −0.04 |
| A4 Faber | 0.01 | −0.34 | −0.46 | −0.09 | −1.17 | −0.80 | 0.92 | 0.68 | −0.05 |
| B3 XSMOM | 0.06 | 0.13 | −0.12 | −0.11 | −0.40 | −0.24 | 0.48 | 0.27 | −0.31 |

**Defect, disclosed:** B5's equal-risk scaling divided by a trailing standard deviation that is zero
while the component books are still flat in warm-up. The result was infinite, so the trial is
UNMEASURED (p = 1 in Holm) and nothing was appended for it. A rerun would be a new trial; it was
not done.

Ledger: chain verifies, 57 distinct trials; best ledger DSR 0.62.

## Why each replication failed here

| trial | most likely cause | evidence |
|---|---|---|
| A1 TSMOM (MOP 2012) | **market and regime difference**, plus a much smaller universe | MOP use 58 futures over 1985–2009. Here every FX and metals sleeve is negative over 2005–2024, a period widely reported as poor for FX trend; only crypto is positive. With 9 assets there is little diversification |
| A2 MACD (Baz 2015) | same as A1, slightly better because the signal is smoother | its turnover is lower than TSMOM's (0.95 vs 1.62), so costs hurt less. Raw p 0.029 does not survive Holm |
| A3 vol-managed (Moreira-Muir) | **a real result that does not transfer**, plus asset mix | MM's effect is for equity factors, where vol and returns move against each other. For FX and crypto, scaling down after high variance cuts exposure without cutting losses; the drawdown doubles |
| A4 Faber SMA | **crypto beta in a bull sample**, not timing skill | its whole edge is BTC and ETH (0.92, 0.68) in long-only books over 2016–2024; every FX sleeve is negative. Holm 0.030 is genuine at the family level, but a DSR of 0.28 says it does not survive the 57 trials looked at |
| B1/B3 momentum | regime and universe, as A1 | the same per-symbol sign pattern |
| B4 portfolio vol targeting | **works as risk control**, not as alpha | drawdown falls from −1.83 to −0.46, and Sharpe rises from 0.06 to 0.15 (raw p 0.044, Holm 0.35) |
| B2 carry, A5 DMN, B6 intraday | data or gate missing | see table above |

No replication failure points to leakage in the original papers. None of these papers is a
look-ahead result; their findings are on different markets and periods.

## Verdict

**No strategy passes.** The closest is Faber SMA timing, which passes Holm (0.030) and fails DSR
(0.28). It is long crypto with a trend filter, measured over a period when crypto rose. Portfolio vol
targeting cut drawdown by three quarters. It is the only result here that should change how the
platform sizes positions, and it is a risk control, not an edge. Nothing is proposed for promotion.
