# F246 calibration A/B evidence — 2026-12-12

This records the measured result of `APP_ENV=test .venv/bin/python scripts/ci/gate_m_ml_edge.py` against the committed frozen dataset. The run was on branch HEAD `c22f4412a23c3c9ca3876934aec507f2eed7e37e`; the source files used by this gate (`ml/ab_baseline.py`, `ml/temporal_calibration.py`, `scripts/ci/gate_m_ml_edge.py`, and `ml/feature_set.py`) had no worktree changes relative to that HEAD. Unrelated files in the repository were modified, so this evidence is explicitly scoped to the unchanged gate/model source and immutable dataset below, not a clean-tree full-gate qualification.

## Inputs and result

- Frozen dataset: `data/frozen/XAUUSD_40Y_frozen.csv`
- Dataset SHA-256: `c102c2e1852b98265d23f7e4375de513746f91971d368783b8dfe021c24d4a4e`
- Machine-readable report: `ml/saved_models/ab_baseline_report.json`
- Report SHA-256: `1416840a0cebebaa344102ee73495b19de3ab19d67a6722fca7eeb5edc88b6ce`
- OOS sample: 756 bars, horizon 5, window end 2024-07-09.
- Calibration guard selected the `raw` branch because the calibrated output was degenerate (99.7% up, 10 distinct values); raw predictions were healthy (66.53% up, 756 distinct values).
- Rule baseline: accuracy 0.5079, Sharpe 0.504, mean return 0.000654.
- ML arm: accuracy 0.5026, Sharpe -0.0301, mean return -0.000039; accuracy lift -0.0053.
- Gate M outcome: **FAIL** — ML accuracy is below the 0.520 floor. This demonstrates that the degenerate calibration output is rejected, but it does not demonstrate model edge or justify promotion.

The JSON is retained as the full machine-readable run output, including the calibration fold report and prediction-health details. This is evidence about the calibration behavior only; the ML strategy remains underperforming, the model is not promoted, and live trading remains NO-GO.
