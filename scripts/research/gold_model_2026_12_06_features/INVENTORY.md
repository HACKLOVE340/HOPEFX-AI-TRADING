# Inventory: the gold feature library and the "improvement" components

Measured 2026-12-06 at commit `691eeb5f2` on the XAUUSD series, cut at `< 2024-07-10` (the frozen
window stays sealed). Counts come from building each builder on the cut frame, not from reading
docstrings. "Causal" means a **prefix-truncation test** passed: the builder is re-run on `f[:t+1]`
at 12 cut points, and every column's value at `t` must be unchanged (tolerance 1e-9).

The static `security.code_analyzer` rule (`scan_file` + `scan_extended`) was also run on every
builder:
* `features_extended`, `advanced_features`, `mtf_features`, `macro_features`, `features/technical`,
  `tick_features` and `trainers/direction` each have **0** `lookahead_bias` hits.
* `features/advanced_features` has only one hit, a `nan_leak` warning at `:126`
  (`rolling(min_periods=2)`), which is not a look-ahead.
* The rule therefore **misses** the full-sample rank leak below.

Repo leakage guards applied in the experiment: `ml.validation.purged_cv.assert_no_leakage` on
every fold (`run_trials.py:139`), the purged/embargoed fold construction, and the frozen-window
cutoff `ml.benchmark.data.FROZEN_TEST_START_TS`.

## 1. The real feature count, and where it lives

The owner's "~190+" is real. It is **`ml/features_extended.py::build_extended_features` (193
columns)**, and it is **already** the feature set of the registered (quarantined) xgb pipeline.

| Builder (file:line) | Columns measured | Inputs needed | Causal verdict (prefix test) | Production users (import graph) |
|---|---:|---|---|---|
| `ml/features_extended.py:904` `build_extended_features` | **193** | OHLC(V); optional `macro_df` | Causal on OHLC. **13 columns are constant** without macro (`oi_chg`, `oi_z20`, `oi_price_confirm`, `im_gold_dxy_div`, `im_gold_spx_div`, `im_gold_oil_div`, `im_gold_strong_demand`, `im_forced_liquidation`, `cot_large_spec_proxy`, `cot_cb_buying_proxy`, `cot_cb_buying_freq20`, `cot_geopolitical`, `cot_geo_score20`). A further 7 (committed series) to 11 (OANDA) columns are at least 95% zeros. 180 are non-constant. | 24 production files, including `ml/train_advanced.py:1951` (the registered xgb pipeline), `ml/inference_engine.py:764/794`, and `ml/live_inference.py:607` (via `build_inference_features`, `:1225`) |
| `ml/advanced_features.py:615` `build_advanced_features` | 100 (the base of the 193) | OHLC(V); optional macro | Causal on OHLC. With `use_filtered_target=True` it **drops low-conviction rows** (the row set depends on the label). | via `build_extended_features` |
| `ml/advanced_features.py:330` `add_intermarket_features` | depends on macro | `data/macro/*.csv` | **Not point-in-time**: `macro.reindex(d.index, method="ffill").fillna(0.0)` at `:375` is a same-day join with no lag, and zero-fill turns "missing" into a value | via the builders above, when macro is passed |
| `ml/macro_features.py` `_add_macro_features_utc` | 29 `macro_*` | `data/macro/*.csv` | **Same-day join with zero-fill** at `:291`, so the same defect as above | `ml/macro_features.py` callers in the training path |
| `ml/mtf_features.py:230` `build_mtf_features` | 91 numeric | OHLC (weekly/monthly resample) | **8 leaky columns**: the whole MTF-5 block (`atr_pct`, `high_vol`, `low_vol`, `vol_z20` for w and m) derives from `atr.rank(pct=True)` at `:318`, a full-sample percentile rank. The prefix test flagged 7 of them; the 8th, `mtf_w_low_vol`, is the same construction. The other 83 are causal. | `scripts/retrain_mtf_accuracy.py:206` only |
| `ml/features/advanced_features.py` `AdvancedFeatureEngineer` | 85 | OHLCV | Causal | `core/startup_factories.py:5384` (`init_feature_engineer` sets `app_state.feature_engineer`), `enhanced_ml_predictor.py` |
| `ml/features/technical.py` `TechnicalFeatureEngineer` | 93 | OHLCV | Causal | **No production importer** |
| `ml/tick_features.py` | not built | ticks (exist for 2026 only, after the cutoff) | not testable before the cutoff | **No importer** |
| `ml/signal_features.py` | n/a | strategy signals | n/a | imported only by `ml/regime.py` |
| `ml/trainers/direction.py:27-43` `FEATURE_NAMES` | **15** | OHLC | Causal (shift-based returns, vol, SMA, RSI, day of week) | WP-1/WP-5 trainer (`ml/trainers/__init__.py:19-22`), `scripts/learning_cycle.py` |

Measured union, without duplicates: 193 extended + 91 mtf + 15 direction is about 290 names.
After removing the 8 leaky mtf columns, constant columns and duplicates, **LIB in this study has
the causal OHLC library minus the leaks**. AdvancedFeatureEngineer and Technical were left out of
LIB: they are near-duplicates of the same indicator families, and no production training caller
uses them.

## 2. Why `direction.py` and the registered pipeline do or do not use the library

* **`ml/trainers/direction.py` uses none of it.** It defines its own 15 features
  (`FEATURE_NAMES`, `:27-43`; `build_features`, `:46-75`). Its imports (`:14-25`, `:118-159`) are
  numpy, pandas, sklearn, `ml.cached_series`, `ml.benchmark.data` and `ml.oos_skill`; there is no
  `ml.features_*` import. `ml/trainers/__init__.py:19-22` registers only these trainers and the
  RL critic, so `ml.loop.interfaces.discover_trainers` never sees a library-backed trainer. The
  only recorded constraint is WP-5's "CPU, under 10 minutes" acceptance criterion
  (`docs/ai/AI_UNIFICATION_AUDIT.md:296`). No document records a decision to exclude the library.
  This is why the 2026-11-08 WP-1 measurement and the previous study had 15
  features.
* **The registered xgb pipeline already uses all 193.** `ml/train_advanced.py:1951` imports
  `build_extended_features`. In `ml/saved_models/registry.json` the active entry is `xgb_horizon5_v3`,
  quarantined, `feature_count` 193, macro False. On clean data that pipeline measured accuracy
  0.534 vs always-up 0.5578, AUC 0.520 (the `advanced_oos_v1` caveat), and the production
  calibrated XGB on 193 features had a skill weight of 0.000
  (`docs/audit/2026-09-24-a0-no-edge-investigation.md:180`). **"Not using the library" is not
  why the platform has no edge**: the one model that used all of it also had none.
* **The live scorer zero-filled 93 of the 193** features before the 2026-09-25 repair
  (`docs/audit/2026-09-25-prediction-component-audit.md:85,140`). Defects D3/D4/D8 in the A0
  investigation (`:254-259`) list constant-by-construction regime interactions, raw price levels
  posing as features, and constant offline macro columns.

## 3. The other "improvement" components: are they wired to a model?

| Component | Where | Wired to a trained model? |
|---|---|---|
| Hybrid ensemble (`HybridEnsemblePredictor`) | `ml/advanced_predictor.py:1310` | Served in the signal path, but with every leg failing it returned a **constant 0.5532** (prediction-component audit `:88`). No measured skill. |
| Causal ensemble (`blend_causal_forecasts`) | `ml/causal_ensemble.py` | **Scripts only** (`scripts/proxy_causal_ensemble_dry_run.py:11`, `scripts/run_full_causal_backtest.py:15`). |
| Regime models | `ml/regime.py` (no production importer); `ml/regime_conditional.py` (used by `ml/signal_filter.py:113` as a bubble-regime filter) | Filter only; not a model input. |
| Meta-labelling / triple barrier | `ml/benchmark/research.py:56` `triple_barrier` | Research scripts (`scripts/quant_*`, `ml/forward/features.py`); **no production model is meta-labelled.** |
| Component-skill weighting | `ml/component_skill.py`, `ml/component_skill_ledger.json` | Live, and by its own rule every strategy weighs **0** except `SMCICTStrategy` at 0.0026. Model components are unmeasurable because the active artifact is refused (staleness, feature set). |
| Learning-loop `peer:<name>` features | `ml/loop/datasets.py:193-206` | Built from **captured live decisions** (`ai/learning/decision_capture.py`, since 2026-11-09). None exist before 2024-07-10, so they cannot be tested historically. This study's PEER group instead feeds the 11 strategies' P(up) (`scripts/measure_component_skill.py::_series_for`) as features. |
| Multi-symbol adaptive (`correlation_score`) | `ml/multisymbol_adaptive.py:106-112` | Scripts only; see RESULTS.md §6. |

## 4. Macro data: in the repo vs missing

* **In the repo:** `data/macro/{dxy,us10y,us2y,vix,gold_etf_flow}.csv`, covering only
  **2021-03-29..2026-03-25**, yfinance-shaped, **no licence recorded**. That is too short for a
  2015-2024 test, and it is joined same-day with zero-fill by both repo builders (§1). The A0
  investigation (`:113`) records that SPX, oil, copper, USDCNY and all 7 WGC series have **no
  offline source**, so their 16 `macro_*` columns are zero-filled.
* **Added for this study (owner-approved, untrusted CSV parsed as data):** FRED `DFII10`, `DGS10`,
  `DGS2`, `T10YIE`, `DTWEXBGS`, `CPIAUCNS` in `macro_raw/`, with sha256, row counts, URL and a
  public-domain note in `macro_raw/PROVENANCE.json`. Missing values in these files are empty fields
  (no `'.'` occurred); both are parsed as NaN.
* **Still missing:** VIX history before 2021, COT, ETF flows, real-time CPI release dates (CPI
  availability uses the conservative month end + 20 days rule, with the Sep-2013 shutdown
  override), SPX/oil/copper.

## 5. Cross-asset files (`data/real/multi/`)

| File | Range (raw end; cut to 2024-07-09) | Frequency / shape | Source / licence | Used as |
|---|---|---|---|---|
| `EUR_USD.csv` (DEXUSEU) | 1999-01-04..2025-12-31; 6,400 valid obs after cut | business-day, **close-only** | FRED H.10, noon New York buying rate; public domain | dollar proxy |
| `USD_JPY.csv` (DEXJPUS) | 1971-01-04..2025-12-31; 13,415 | same | same | dollar proxy |
| `USD_CHF.csv` (DEXSZUS) | 1971-01-04..2025-12-31; 13,421 | same | same | dollar proxy |
| `GBP/AUD/NZD/USD_CAD` | 1971 → 2025-12-31 | same | same | not used (the proxy is pre-registered as 3 legs) |
| `XAG_USD.csv` | 1968-01-02..2026-02-25; 14,274 | daily, **close-only** (`silver_usd/gbp/eur`) | LBMA silver price (London noon); **provenance not recorded, licence NEEDS REVIEW** | silver returns, gold/silver ratio |
| `BTC_USD.csv` | 2011-08-18..2026-11-15; 4,710 | daily **OHLCV**, UTC days | Bitstamp; **licence unrecorded** | BTC returns |

Measured quality (cut window): **0 duplicate dates and 0 non-positive values in every file.**

| File | Missing values | Max gap overall | Max gap since 2010 | Gaps > 3 days since 2010 |
|---|---:|---:|---:|---:|
| EUR_USD | 257 | 5 d | 5 d | 115 |
| USD_JPY | 547 | 18 d | 5 d | 115 |
| USD_CHF | 541 | 10 d | 5 d | 115 |
| XAG_USD | 19 | 11 d | 5 d | 80 |
| BTC_USD | 0 | 1 d | 1 d | 0 |

Missing values are US/UK holidays. The gaps over 3 days are holiday-adjacent weekends, and the
3-day tolerance turns them into NaN. The least-covered exogenous columns over the whole arm-L
frame (2010–2024) are BTC (88–89% non-null, because BTC starts in 2011 and has rolling warm-up)
and `gold_silver_ratio_z60` (96%). On arm-L OOS rows the NaN share is 0.6% (XA) and 1.4% (MAC).

Quality notes:
* The handover documents refuse close-only series for training (`CLOSE_ONLY`). Here they are used
  only as lagged exogenous inputs, never as the traded instrument.
* H.10 is officially published weekly, so a t−1 value is market-observable, not
  officially published; the PREREG discloses this.
* Every exogenous value is aligned to the **last observation dated strictly before** the gold
  bar's date, within 3 days, else NaN. Nothing is forward-filled across a gap longer than 3 days.
* A perturbation test (randomise every exogenous value dated ≥ t; row t must be bit-identical)
  passed after amendment A1. The first run failed on 2 rows, where CPI was used **on** its
  availability date.
