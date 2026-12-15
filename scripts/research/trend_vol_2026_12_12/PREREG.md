# Pre-registration: volatility-targeted trend following, with and without a volatility-regime filter

Written 2026-12-12 at commit `ac16f808f01c7078093fc8c3e24276408fd3898a`, before
any code for this study existed and before any signal, position or return in
it was computed. The owner asked for the study on 2026-12-12 ("set up the
study"), after the review that found no direction edge in this repository.

This file is committed before the runner and is not edited afterwards (its
sha256 is in `PREREG.sha256`). Results go in `RESULTS.md` after one run. Nothing in this study is re-run with different parameters after the
result is seen. Nothing here registers, promotes or activates a model, and no
gate, threshold, staleness check, risk limit or live-trading control changes.
Live trading stays disabled.

## 0. What this study is, and what it is not

* It asks one question: does a fixed, rule-based trend signal, sized by
  volatility, earn money **after measured costs** on development data, and
  does skipping the most volatile periods help?
* The rules have no fitted parameters. Every number below is fixed here, from
  the trend-following literature (12-month time-series momentum, Moskowitz,
  Ooi and Pedersen 2012) and from this repository's own earlier choices (EWMA
  vol with a 60-day centre of mass, as trial T0b). So there is no training
  window and no walk-forward fit to leak through.
* The metric is **expectancy and Sharpe after costs**, not hit rate.
* It is a **second look at development data**. The same gold history was used
  by the 55 trials of 2026-12-06 and by earlier work. A pass here is
  development evidence, never evidence of a live edge.

## 1. Sealed window

`ml/benchmark/data.py::FROZEN_TEST_START = 2024-07-10`. Every series is cut at
`< 2024-07-10 00:00 UTC` immediately after it is loaded, and the runner refuses
to continue if any bar on or after that instant survives the cut. The sealed
window is not opened, read, plotted or scored. Opening it needs the owner's
approval (Gate C) and its own pre-registration.

## 2. Data (committed sources only)

| series | file | first bar used | bars a year |
|---|---|---|---|
| XAUUSD D1 | `ml.cached_series.load_cached_daily("XAUUSD", since=clean_since, exclude_flat=True)` (the frozen file) | `clean_since("XAUUSD")` = 2020-01-02 | 252 |
| BTCUSD D1 | same loader (`data/approved_sources/ohlcv/BTCUSD_D1.csv.gz`) | 2016-01-01 | 365 |
| ETHUSD D1 | same loader (`ETHUSD_D1.csv.gz`) | 2017-01-01 | 365 |
| BTCUSD H4 | `data/approved_sources/ohlcv/BTCUSD_H4.csv.gz` | `clean_since("BTCUSD")` | 2,190 |
| ETHUSD H4 | `data/approved_sources/ohlcv/ETHUSD_H4.csv.gz` | `clean_since("ETHUSD")` | 2,190 |

XAUUSD has no committed intraday history, so gold is daily only. The 21-asset
panel of the 2026-11-30 trend lane (`.cache/trend_panel.parquet`) is not in
this clone and is not used. Restricted data (Dukascopy, research OANDA) is not
used. Duplicate timestamps are dropped and counted; missing H4 bars are not
filled (a return spans the gap) and are counted.

## 3. Rules (identical for every series, in bars of that series)

* Return of bar t: `r_t = C_t / C_(t-1) - 1`.
* Volatility: `sigma_t = sqrt(EWMA(r^2, com = 60 days of bars, min_periods = 60 days of bars) * bars_per_year)`.
* Trend signal: `s_t = sign(C_t / C_(t-L) - 1)`, with L = 12 months for the
  daily series (252 bars for gold, 365 for crypto) and L = 30 days (180 bars)
  for H4. H4 uses a shorter lookback on purpose: a 12-month lookback on H4
  would be the daily trial again with more rebalancing.
* Size: `k_t = min(0.10 / sigma_t, 2.0)` (10% annual volatility target, at most 2x).
* Regime: `q_t` = share of `sigma` over the trailing 3 years of bars (at least
  1 year) that is `<= sigma_t`.
* Position decided at the close of bar t and held over bar t+1. Net P&L of bar
  t+1: `w_t * r_(t+1) - c * |w_t - w_(t-1)|`.
* Cost c: **4.106 bp per unit of position traded, each side** (the measured
  fill-versus-mid cost in `ml/saved_models/paper_evidence.json`), so a round
  trip costs 8.2 bp. This is measured on gold only. For crypto it is a floor,
  so crypto must also pass at a stress cost of 25 bp per side.

## 4. Trials (10) and baselines

| id | series | position w_t |
|---|---|---|
| T1-XAU-D1, T1-BTC-D1, T1-ETH-D1, T1-BTC-H4, T1-ETH-H4 | each | `s_t * k_t` |
| T2-XAU-D1, T2-BTC-D1, T2-ETH-D1, T2-BTC-H4, T2-ETH-H4 | each | `s_t * k_t`, set to 0 when `q_t > 0.80` |

Hypotheses, declared one-sided:

* H1 (T1): vol-targeted trend beats the vol-targeted long baseline B2.
* H2 (T2): skipping the top fifth of volatility beats B2 and beats T1. The
  opposite direction (trading only in high volatility) is not tested.

Baselines, not trials: B0 flat; B1 buy-and-hold (`w = 1`); **B2 vol-targeted
long (`w = k_t`)**, the one each trial is tested against. B2 matters because
gold and crypto rose over this window, so a trend rule that is mostly long can
look good while adding nothing over simply holding at the same risk.

Every trial and baseline of one series is scored on the same bars: from the
first bar where every input of T2 exists, to the last bar before 2024-07-10.

## 5. Statistics

All statistics use **daily** net returns (the sum of a UTC day's bar P&L), so
H4 and D1 trials are on one scale in the trial ledger.

* Sharpe: mean / standard deviation of daily net returns, annualised by
  sqrt(252) for gold and sqrt(365) for crypto.
* Expectancy per trade. A trade is a maximal run of bars with the same non-zero
  sign of `w`. Its net return is the sum of its bars' P&L, including the cost
  of opening it, resizing it and closing it (a flip charges the closing part to
  the old trade and the opening part to the new one). Expectancy is the mean
  net trade return. Hit rate is reported and not used.
* Test: paired moving-block bootstrap of (trial, B2) daily returns, block 20
  days, 5,000 resamples, seed 20261212. One-sided p = (1 + number of resampled
  Sharpe differences <= 0) / 5,001. Holm across the 10 trials.
* DSR: each trial is appended to `docs/audit/evidence/gate_m_trials.jsonl`
  (`ml.validation.trial_ledger.append`) with its daily Sharpe, n, skew and
  kurtosis. DSR uses N = the ledger's distinct trials after this run (68 + 10 =
  78) and the variance of the ledger's trial Sharpes. DSR with N = 10 is also
  reported.
* Sub-periods: each series' scored window is split into three equal parts.

## 6. Pass rule, written before the run

A trial **passes** only if all of these hold:

1. Holm-adjusted p < 0.05.
2. Net Sharpe >= 0.30 at 4.106 bp, and above B1's net Sharpe.
3. Expectancy per trade > 0 at 4.106 bp; for crypto also at 25 bp.
4. DSR (N = ledger) >= 0.95.
5. Net Sharpe > 0 in each of the three sub-periods.
6. At least 30 trades.
7. For T2 only: net Sharpe above its own T1.

Study verdict: **"no development evidence"** if no trial passes; **"development
evidence, sealed test needed"** if one or more pass. The second verdict still
trades nothing: it only makes the passing trials candidates for a sealed-window
test, which needs Gate C and its own pre-registration.

## 7. Power, stated before the run

The standard error of an annual Sharpe is roughly 1 / sqrt(years). Gold has
about 3.5 scored years (about 0.55), BTC daily about 7.5 (about 0.37), ETH
about 6.5 (about 0.39). So gold alone cannot reach rule 1 unless its edge is
very large, and a true edge of 0.3 Sharpe over B2 is unlikely to be detected
on any one series. A fail here therefore means "not shown", not "absent".

## 8. What happens after the run

The runner writes `results.jsonl` and `summary.json`, and the numbers go into
`RESULTS.md` with the code commit. If a bug is found after
the run, the fix and both sets of numbers are recorded; the parameters above
are not changed.
