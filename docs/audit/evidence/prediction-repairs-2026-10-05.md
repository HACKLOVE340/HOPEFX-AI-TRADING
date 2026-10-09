# Prediction pipeline repair evidence — 2026-10-05

Branch: `claude/add-new-skills-lys862`

This follow-up records code repairs made after
`docs/audit/2026-09-25-prediction-component-audit.md`.
It does **not** claim a profitable model or a successful retrain.

## Repaired contracts

- **Basic fallback feature width** — `core/signal_engine.py::_predict_basic`
  now refuses an estimator whose declared width or named feature contract does
  not match the nine-feature fallback. It no longer relies on sklearn raising
  after receiving a 9-column frame intended for a 100+/historically 193-feature
  artifact.
- **MTF RSI semantics** — `ml/mtf_features.py::_rsi` now reports 100 for a
  completed all-up window, 0 for all-down, and 50 only for a genuinely flat
  window.
  `brain.hopefx_brain._edge_indicators` now reuses that same canonical RSI
  implementation so live edge routing and MTF model features cannot drift onto
  different RSI semantics.
- **Final holdout purge** — `ml/train_advanced.py::train_final_model` now uses
  a chronological purge equal to the forward-label horizon before the final
  holdout. Walk-forward CV already had the corresponding gap.
- **Phase-store probability scale** —
  `core/decision/HOPEFXDecisionEngine.py` converts directional confidence to
  absolute P(up) before anomaly/online/deep store processing, then converts
  back to confidence in the signal direction.
- **Live strategy OHLCV contract** — the signal engine now preserves the real
  bar dictionaries in its shaped payload. `StrategyBrain` uses those bars for
  DataFrame-oriented strategies and falls back to `on_bar(dict)` only when
  complete bars are genuinely unavailable. Historical opens are never
  reconstructed from closes.
- **Regime artifact path** — `ml.regime.RegimeDetector` resolves its default
  artifact through `ml.model_paths.model_dir()` rather than process-relative
  `./models/regime_hmm.pkl`.
- **SMC/ICT and ITS8OS live bar contract** — both strategies now declare the
  explicit `history_dict` input contract. `StrategyBrain` passes the original
  OHLCV bar dictionaries into `analyze()`, then passes that analysis into
  `generate_signal()`. The adapter does not activate either strategy and does
  not change their thresholds or measured skill weight.

## Regression evidence added

- `tests/unit/test_prediction_contract_repairs.py`
- `tests/unit/test_decision_engine_ml_phase.py`
- `tests/unit/test_live_strategy_bar_contract.py` (including SMC/ITS history-dict adapter coverage)
- `tests/unit/test_ml_regime_signal_macro.py`

## Deliberately still blocked / not claimed fixed

- **MovingAverageCrossover signal rule** — changing its confidence rule is a
  strategy-policy decision and requires a new measured baseline.
- **ITOS cone source for the adaptive edge selector** — repaired. The live
  engine injects the running `NuclearStrategyAgent` as a read-only cone evidence
  provider. `HOPEFXBrain` accepts only a fresh, same-symbol, finite 0..1
  `confidence_merged` from the provider's last result; stale, errored,
  cross-symbol or malformed evidence maps to no cone contribution.
- **SMC/ICT and ITS8OS canonical backtest contracts** — the live input adapter
  is repaired, but they still do not implement the DataFrame contract used by
  the canonical BacktestEngine. They remain explicitly NOT_CERTIFIABLE in the
  Net Edge runner until a real backtest adapter is built and measured.
- **Current directional ML edge** — no model is promoted by these repairs.
  Retrain and evaluate using purged OOS splits, baselines, costs, and the
  existing promotion gates. Do not weaken thresholds to make a model pass.
- **Model artifact verification / CI acceptance** — full CI remains account-level
  blocked while jobs execute zero steps; artifact provenance/loadability must be
  re-proved in an executing environment.

## Required next proof

1. Execute the focused unit tests above in an environment with repository
   dependencies installed.
2. Retrain affected model artifacts on the corrected feature definitions.
3. Run leakage-safe OOS evaluation and the canonical Net Edge report.
4. Keep the decision layer abstaining unless existing promotion gates pass.

## Documentation truth cleanup

- Removed the stale live-code comment claiming a fixed "122-feature, 68% OOS
  accuracy" predictor. Current model influence remains governed by measured
  component-skill gates; no historical headline is treated as current proof.


## Additional hardening

- **Active model integrity before skill weight** — `active_model_weight()` now
  returns zero unless the active artifact passes its checksum verification and
  the active version is not implicated in registry metric/provenance conflicts,
  stale metric records or missing-artifact findings.
- **Retrain candidate isolation** — weekly and quarterly full workflows now train
  with `scripts/retrain_horizon5.py` into `runner.temp`, verify that exact
  output, and upload candidate artifacts without presenting the committed
  `registry.json` as if it belonged to the new candidate.
- **Fresh-data fail-closed gate** — full workflows pass
  `--require-fresh-data`. The retrain script refuses before expensive training
  when the newest cached bar exceeds `MODEL_MAX_AGE_DAYS` (default 30).
  Smoke/research validation can still run on stale cache, but cannot be mistaken
  for a production-current candidate.


## Retrain-path closure

The scheduled model-candidate path now fails closed rather than manufacturing
freshness from a new training timestamp:

- weekly and quarterly full retrains call `scripts/retrain_horizon5.py` directly;
- both use the committed clean XAUUSD cache explicitly and prohibit download fallback;
- candidate artifacts are written under `runner.temp`, never directly over the
  packaged serving artifacts;
- `--require-fresh-data` refuses a full candidate when the newest source bar is
  older than `MODEL_MAX_AGE_DAYS`;
- verify-only checks the exact candidate directory produced by that run;
- uploaded review artifacts exclude `registry.json`, so training cannot silently
  become promotion;
- Gate M remains a separate deterministic feature/baseline regression check and
  is not represented as proof that the newly trained candidate is profitable.

Current external blocker: the repository's clean XAUUSD cache ends before the
freshness limit, so a production-quality retrain requires a current,
authoritative/licensed XAUUSD dataset. Until then the correct outcome is refusal,
not a newly timestamped model trained on stale prices.
