# enhanced_ml_predictor.py — parked ndarray fix (2026-11-19)

Status: **not applied**. Recorded OPEN as `ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS` in
`docs/audit/CORRECTION_REGISTER.md`. The per-module coverage hook holds `enhanced_ml_predictor.py` at
44%, so the module needs real tests past 80% before even this change can be committed.

Same defect and same repair as 68027b676 (`ml/features/advanced_features.py`) and cb40ede15
(`research/pipeline/mtf_fusion.py`). This is kept as text rather than a `.patch`, because the
repository's whitespace hooks rewrite blank context lines and corrupt a patch file.

## Lines removed

```python
                log_hl = np.nan_to_num(np.log(high_safe / low_safe), nan=0.0)
                pk_raw = log_hl.rolling(w, min_periods=1).mean() / (4 * np.log(2))  # type: ignore[attr-defined]
                log_ho = np.nan_to_num(np.log(high_safe / open_safe), nan=0.0)
                log_lo = np.nan_to_num(np.log(low_safe / open_safe), nan=0.0)
```

## Lines added

```python
                log_hl = pd.Series(np.log(high_safe / low_safe), index=high_safe.index).fillna(0.0)
                pk_raw = log_hl.rolling(w, min_periods=1).mean() / (4 * np.log(2))
                log_ho = pd.Series(np.log(high_safe / open_safe), index=high_safe.index).fillna(0.0)
                log_lo = pd.Series(np.log(low_safe / open_safe), index=low_safe.index).fillna(0.0)
```
