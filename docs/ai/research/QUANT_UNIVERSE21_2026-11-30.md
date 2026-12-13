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

## Change of plan before the run, 2026-12-13 (recorded before any U-trial was scored)

Status: **AMENDMENT**, written before `scripts/quant_universe21.py` was run. Owner decision 2026-12-13
("fill the three missing pairs from the OANDA mirrors, go ahead"). The U1-U4 family, the metrics, the
pass rule and the gates are unchanged, and the run counts as the same planned trial family, not a new one.

Why: `datafeed.dukascopy.com` was unreachable from the research environment (HTTP 429, then connection
resets), so the approved Dukascopy H1 bars for the six XAU/FX symbols could not be fetched.

What changed:
- The six XAU/FX raw H1 files are rebuilt. Three come from the Hugging Face copy of Dukascopy ticks
  (`Henrik404/dukascopy-ticks` @ 5b39dfc0, licence "unknown") for XAUUSD, EURUSD and GBPUSD, resampled to
  hourly **bid** bars (volume = summed bid volume). That copy is incomplete for the other three pairs
  (USDJPY ends 2022-10, USDCHF 2020-10, AUDUSD 2019-07 with gaps), so **USDJPY, USDCHF and AUDUSD come from the
  `bunqi/OANDA_*` H1 mirrors** (the source already used for the other 13 markets; price side not stated by
  the mirror).
- **The universe is therefore built from two price sources**, and **history starts 2016-01 instead of
  2015-01** for these six symbols (the other 15 are unchanged).
- Everything is cut before 2024-07-10: ticks are dropped at parse; the mirror files are months starting
  before 2024-07-01 only, so those three pairs end 2024-06-30.
- Data files stay out of git (the Dukascopy and OANDA terms are personal / research use; written permission
  is needed before product use). Hashes below identify what was used.

| symbol | source | price | rows | span | csv sha256 (first 16) |
|---|---|---|---:|---|---|
| XAUUSD | Henrik404/dukascopy-ticks @ 5b39dfc0 | bid | 50,392 | 2016-01-03 to 2024-07-09 | `15fee08a14f83f47` |
| EURUSD | Henrik404/dukascopy-ticks @ 5b39dfc0 | bid | 53,149 | 2016-01-03 to 2024-07-09 | `a507a44c699ea6f1` |
| GBPUSD | Henrik404/dukascopy-ticks @ 5b39dfc0 | bid | 53,143 | 2016-01-03 to 2024-07-09 | `a051059de175370a` |
| USDJPY | bunqi/OANDA_USDJPY_USDJPY @ d2082fac | as published by mirror (unstated) | 52,857 | 2016-01-03 to 2024-06-30 | `40a2617fc05ebe8c` |
| USDCHF | bunqi/OANDA_USDCHF_USDCHF @ d0dba6e2 | as published by mirror (unstated) | 52,844 | 2016-01-03 to 2024-06-30 | `b4253bd76b448542` |
| AUDUSD | bunqi/OANDA_AUDUSD_AUDUSD @ 69b98082 | as published by mirror (unstated) | 52,834 | 2016-01-03 to 2024-06-30 | `ac59c46d865c25fc` |

## Result, run once on 2026-12-13 (`python scripts/quant_universe21.py`)

Same family and rules as above, with the data-source amendment above. No trades were placed and nothing was
registered or promoted. The four trials are in the Gate M ledger (`docs/audit/evidence/gate_m_trials.jsonl`,
chain verifies, 72 distinct trials, so N = 72 in the DSR).

| trial | span | Sharpe (ann.) | max DD (log) | turnover/day | PSR | p | Holm p | DSR | verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| U1 TSMOM-12 | 2004-08-02 to 2024-07-09 | 0.419 | -0.71 | 4.093 | 0.979 | 0.0189 | 0.0568 | 0.0391 | FAIL |
| U2 U1 + reduce-only overlay | same | 0.485 | -0.03 | 0.166 | 0.990 | 0.0106 | 0.0423 | 0.0764 | FAIL |
| U3 MACD | 2004-09-29 to 2024-07-09 | 0.366 | -0.46 | 2.385 | 0.962 | 0.0417 | 0.0835 | 0.0219 | FAIL |
| U4 U3 + reduce-only overlay | same | 0.344 | -0.03 | 0.155 | 0.953 | 0.0544 | 0.0835 | 0.0168 | FAIL |

Per-class annualised Sharpe of the class sleeve, after costs (reported, not pass criteria):

| trial | FX | metals | crypto | indices | rates | energy |
|---|---:|---:|---:|---:|---:|---:|
| U1 | -0.37 | 0.01 | 0.65 | 0.24 | 0.02 | 0.14 |
| U2 | -0.19 | 0.00 | 0.72 | 0.30 | -0.06 | 0.25 |
| U3 | -0.13 | -0.09 | 0.81 | -0.15 | 0.02 | 0.35 |
| U4 | -0.09 | -0.12 | 0.90 | -0.15 | -0.01 | 0.31 |

Reading: **no trial passes.** The pass rule needs Holm p < 0.05 AND DSR > 0.95. Only U2 clears the Holm test
(0.042), and every DSR is below 0.08, far from 0.95 once the ledger's 72 trials are counted. The overlay cuts
the drawdown from -0.71 to -0.03 and turnover from 4.1 to 0.17 per day, but does not lift the DSR. The
per-class numbers show the positive Sharpe comes mainly from crypto; FX is negative in all four. These figures
come from mixed-source data starting 2016 for six symbols, as recorded above, so they are not comparable with a
single-source Dukascopy run.
