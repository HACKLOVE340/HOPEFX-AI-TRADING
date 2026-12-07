# Data and models: what was measured, on what, and what it does not prove

Every number here was produced by a command that ran in this repository against
the licensed data in `data/real/`. Nothing is estimated, extrapolated or
carried over from an earlier run against a different dataset.

## The dataset

**`data/real/XAUUSD_lbma_daily.csv`** — the LBMA gold PM fix, 14,544 daily
observations, 1968-04-01 → 2026-02-25. Repo MIT via
[forex-centuries](https://github.com/unbalancedparentheses/forex-centuries); the
series itself is a published benchmark. See `data/real/README.md`.

Held-out window used by every model below: **2023-02-20 → 2026-02-24**
(the last 3 years, ~756 bars). The training portion ends before it, so no
model saw the evaluation window.

## Measured results

| Model | Held-out bars | OOS accuracy | p (binomial) | Significant | AUC |
|---|---:|---:|---:|---|---:|
| `xgb_macro` (XGBoost, 103 features) | 756 | **0.5516** | 0.0025 | yes | 0.537 |
| `hybrid_ensemble` (xgb + lstm blend) | 697 | **0.5524** | 0.0032 | yes | 0.534 |
| `rf_macro` (Random Forest) | 756 | **0.5317** | 0.0437 | yes | 0.529 |
| `lstm_signal` (LSTM, 60-step sequences) | 757 | 0.5218 | 0.1224 | **no** | 0.551 |
| `advanced_oos` (195-feature stack) | 751 | 0.4927 | 0.6693 | **no** | 0.495 |
| `rl_ppo` (risk supervisor) | 756 | n/a — not a direction model | — | — | — |

The null is 50%: a direction call with no skill. Three of the five direction
models clear it; the 3–5 point edge over a coin flip is real but small.

### Reading these honestly

- **`advanced_oos` shows no edge.** p = 0.67 means its 49.3% is
  indistinguishable from chance — it is *worse* than the simpler models, not
  "also fine". A 195-feature stack that cannot beat 50% on 751 held-out bars is
  a negative result, and it is reported as one.

- **`lstm_signal` lost its significance when it was fixed, and that is the
  honest number.** An earlier run reported 0.5469 (p=0.0055). That model was
  trained on a 103-column feature matrix from `train_with_macro.build_features`,
  while `ml/lstm_signal_layer` builds its serving sequences from
  `ml.advanced_features.build_advanced_features`, which produces 100 columns.
  The saved network therefore raised `input.size(-1) must be equal to
  input_size. Expected 103, got 100` inside `predict()`, the layer caught it,
  and every call returned `reason='inference_failed'` with
  `probability=None` — while `is_available()` reported `True`. The 54.69% was a
  measurement of a model that could not be served at all. Retrained on the
  serving builder it scores 52.18% (p=0.1224) and is no longer significant.
  `ml/train_lstm_signal.py` now verifies the width against the serving layer
  and refuses to train on a mismatch.
- **A p-value is not an edge.** These are single comparisons on one instrument
  over one period. The walk-forward CV p-values (XGB 0.0409, RF 0.0438) and the
  held-out p-values agree in direction, which is the useful part; neither
  accounts for the ~200 feature/threshold combinations tried across the project.
- **Sharpe is not reported as a performance claim.** The trainer prints a 1-bar
  Sharpe with a ±0.54 standard error at N=45 trades and says outright not to
  rely on it. The credible number is OOS accuracy.
- **None of this clears the live-capital bar.** That gate is a trade-level
  backtest with ≥600 realised trades, SE ≤ 0.10, plus 30 days of paper trading.
  It is untouched by this work.

## Drift: from `reference_insufficient` to a real verdict

Twenty-four models are monitored: the six gold models plus the eighteen
per-symbol artifacts, which are discovered from `ml/saved_models/<SYMBOL>/`
rather than listed by hand. All 24 carry a measured reference
(`models_without_reference: 0`).

Before this work all six monitored models reported `reference_insufficient`,
because no trainer ever wrote the held-out probabilities the detector compares
against. `oos_probabilities` now lands in each `*_meta.json`:

| Model | Reference | n | Mean | Source |
|---|---|---:|---:|---|
| `xgb_macro` | held-out OOS | 756 | 0.5208 | `ml/train_with_macro.py` |
| `rf_macro` | held-out OOS | 756 | 0.5084 | `ml/train_with_macro.py` |
| `advanced_oos` | held-out OOS | 751 | 0.4990 | `ml/train_advanced.py` |
| `lstm_signal` | held-out OOS | 757 | 0.5103 | `ml/train_lstm_signal.py` (serving builder) |
| `hybrid_ensemble` | held-out OOS | 697 | 0.5314 | `ml/build_hybrid_reference.py` |
| `rl_ppo` | held-out OOS, P(NORMAL) | 756 | 0.4746 | `ml/build_rl_reference.py` |

Verified end-to-end through `record_deployment_prediction`:

| Window | n | KS | p | Verdict |
|---|---:|---:|---:|---|
| Drawn from the reference distribution | 60 | 0.092 | 0.698 | `stable` |
| Policy collapsed to 0.85–0.99 certainty | 60 | 1.000 | 0.000 | `drift_detected` |

Both directions are checked, because a detector that only ever says "stable" is
indistinguishable from one that is not running.

**`rl_ppo` needs its own note.** It is the risk supervisor — it maps market
state to NORMAL / PAUSE / HEDGE / NUCLEAR, so it has no probability of "price
goes up". Its reference is the policy's mass on `ACTION_NORMAL` over real
bars, which varies (sd 0.230) and therefore carries information. The metadata
records this explicitly so the number is not mistaken for a direction
probability. `P(NORMAL)` mean 0.475 with 445 NORMAL / 305 PAUSE / 0 HEDGE /
6 NUCLEAR decisions across the window.

**`hybrid_ensemble` is a two-component blend, not three.** It has no training
loop of its own; it blends xgb + lstm + rl. The RL component is unavailable as
a direction signal, so the reference was built from the two components that
exist, with weights renormalised (xgb 0.529, lstm 0.471). `missing_components`
records the absence rather than blending a zero in.

## Calibration: from `unmeasured` to measured

`ml/saved_models/calibration_report.json`, computed on the 751 held-out
`advanced_oos` predictions:

| Metric | Value |
|---|---|
| ECE | 0.0509 |
| Brier | 0.2498 |
| Calibration score (1 − ECE) | 0.9491 |
| Samples | 751 |
| Positive rate | 0.5499 |
| Single class | false |

`InferenceEngine._recorded_calibration_score()` reads 0.9491. An ECE of 0.051
means the stated probabilities are off by about five points — acceptable, not
excellent, and now a measurement instead of the old `1.0 if a pickle loaded`
placeholder.

## Every symbol, not just gold

Gold's edge is real but narrow. The obvious question is whether it is *gold's*
edge or a general property of daily direction. To answer that, every symbol with
a licensed history was trained on the same pipeline
(`ml/train_multi_symbol.py`, 3-year date-anchored OOS, XGB + RF, 100 features):

| Symbol | Bars | From | Best model | Acc | p | Majority | Edge | Beats 50%? | Beats majority? |
|---|---:|---|---|---:|---:|---:|---:|---|---|
| USD_JPY | 13,785 | 1971-01-04 | xgb | **0.5300** | 0.0539 | 0.509 | +0.0213 | no (p>0.05) | **yes** |
| USD_JPY | | | rf | 0.5180 | 0.1711 | 0.509 | +0.0093 | no | **yes** |
| EUR_USD | 6,770 | 1999-01-04 | xgb | 0.5127 | 0.2554 | 0.508 | +0.0043 | no | **yes** |
| USD_CAD | 13,797 | 1971-01-04 | xgb | 0.5087 | 0.3305 | 0.507 | +0.0018 | no | **yes** |
| XAG_USD | 14,688 | 1968-01-02 | xgb | 0.5073 | 0.3581 | 0.507 | +0.0001 | no | **yes** |
| NZD_USD | 13,775 | 1971-01-04 | xgb | 0.5073 | 0.3574 | 0.523 | −0.0152 | no | **no** |
| GBP_USD | 13,791 | 1971-01-04 | xgb | 0.5047 | 0.4132 | 0.500 | +0.0046 | no | **yes** |
| GBP_USD | | | rf | 0.5033 | 0.4419 | 0.500 | +0.0032 | no | **yes** |
| EUR_USD | | | rf | 0.5033 | 0.4419 | 0.508 | −0.0051 | no | **no** |
| BTC_USD | 5,569 | 2011-08-18 | xgb | 0.5023 | 0.4519 | 0.527 | −0.0243 | no | **no** |
| BTC_USD | | | rf | 0.5014 | 0.4759 | 0.527 | −0.0253 | no | **no** |
| AUD_USD | 13,784 | 1971-01-04 | rf | 0.5007 | 0.5000 | 0.519 | −0.0183 | no | **no** |
| USD_CAD | | | rf | 0.5007 | 0.5000 | 0.507 | −0.0062 | no | **no** |
| USD_CHF | 13,791 | 1971-01-04 | rf | 0.4967 | 0.5868 | 0.506 | −0.0098 | no | **no** |
| AUD_USD | | | xgb | 0.4913 | 0.6955 | 0.519 | −0.0276 | no | **no** |
| USD_CHF | | | xgb | 0.4913 | 0.6955 | 0.506 | −0.0151 | no | **no** |
| NZD_USD | | | rf | 0.4820 | 0.8469 | 0.523 | −0.0406 | no | **no** |
| XAG_USD | | | rf | 0.4729 | 0.9366 | 0.507 | −0.0343 | no | **no** |

**18 models, 9 symbols: none is significant against chance at p<0.05.** Seven beat
their own majority baseline; eleven lose to it.

### What this means

The gold result (`xgb_macro` 0.5516, p=0.0025) does **not** generalise. The best
of the other eight symbols is USD_JPY/xgb at 0.5300, and it misses the same gate
at p=0.0539 — close enough that more history could move it either way, which is
exactly why it is reported as *not significant* rather than as promising.

Two things worth recording separately:

- **Beating 50% is not edge.** NZD_USD/xgb scores 0.5073, above a coin flip, and
  is still *worse* than always guessing the common direction (majority 0.523).
  Both columns are in the table because either one alone is misleading.
- **BTC_USD is not trained-and-working.** Its window is 52.7% up-days, and both
  models land below that. XGB beats random forest on 7 of the 9 symbols (RF wins
  on AUD_USD and USD_CHF), so the ensemble is not adding an edge here — it is
  mostly a weaker version of the same signal.

### Coverage: 9 of 14

`ml/symbol_universe.py` lists 14 symbols. Covered: XAU_USD (separate LBMA path),
XAG_USD, EUR_USD, GBP_USD, USD_JPY, AUD_USD, NZD_USD, USD_CAD, USD_CHF, BTC_USD.
Missing, with reasons rather than silence:

| Symbol | Why it is absent |
|---|---|
| `ETH_USD` | No licensed daily OHLCV source found. GitHub searches returned unlicensed repos or non-daily formats; nothing was downloaded on speculation. |
| `CL_F`, `SI_F`, `GC_F` | `worldbank_commodities` in the forex-centuries repo is monthly/annual `.xlsx` only — cannot feed a daily-horizon trainer. |

Adding these needs a licensed daily futures feed; it is a data-acquisition gap,
not a modelling one.

### Reproducing

```bash
python ml/train_multi_symbol.py --oos-years 3            # all symbols present
python ml/train_multi_symbol.py --symbols USD_JPY --verbose
```

Report: `ml/saved_models/multi_symbol_report.json`. Per-symbol artifacts and
drift references live in `ml/saved_models/<SYMBOL>/`.

## Microstructure from real ticks

8,194,856 ticks across five 2026 weeks → 30 daily rows
(`data/real/xauusd_tick_features.csv`). These are measured from quotes, not
proxied from bars:

| Column | Median |
|---|---:|
| `spread_bps` | 1.53 |
| `spread_p90_bps` | 1.91 |
| `tick_imbalance` | 0.0013 |
| `up_tick_ratio` | 0.4975 |
| `microprice_bias` (bps) | −0.0008 |
| `realised_vol_bps` | 0.240 |
| `ticks_per_min` | 223 |

30 rows is not enough to train on, and they are not padded or resampled to
pretend otherwise. They establish the *measurement*; extending coverage means
downloading more weeks (see `data/real/README.md`).

## Reproducing

```bash
# 1. Licensed long history (already on disk; see data/real/README.md)
# 2. Gradient-boosted models + drift sidecars
python ml/train_with_macro.py --csv data/real/XAUUSD_lbma_daily.csv --no-macro --oos-years 3
# 3. Advanced stack, calibration report, advanced_oos sidecar
python ml/train_advanced.py --cached-csv data/real/XAUUSD_lbma_daily.csv --use-cached \
    --no-download --no-macro --years 60 --oos-years 3 --no-filter
# 4. LSTM
python ml/train_lstm_signal.py --csv data/real/XAUUSD_lbma_daily.csv --oos-years 3 --epochs 20
# 5. Risk supervisor + its P(NORMAL) reference
python ml/train_rl_nuclear.py --timesteps 40000
python ml/build_rl_reference.py --csv data/real/XAUUSD_lbma_daily.csv
# 6. Ensemble reference (after 2 and 4)
python ml/build_hybrid_reference.py --csv data/real/XAUUSD_lbma_daily.csv
# 7. Tick features (after downloading the weeks)
python ml/tick_features.py "data/real/ticks/*.csv.gz" -o data/real/xauusd_tick_features.csv
```

No step fetches market data from the network. Steps 1 and 7's inputs are the
only downloads, and both are documented with their licences above.
