# Gold volatility research, 2026-12-06 (pre-registered; research only)

Owner decision 2026-12-06: switch from direction to volatility forecasting. The sealed window
(from 2024-07-10) stays sealed. `bunqi/OANDA_XAUUSD_Gold` and `Henrik404/dukascopy-ticks` may be used for
research only (licences NEEDS REVIEW): nothing trained here may be registered, promoted or written to
`ml/saved_models` or any registry.

Read in this order: `DATA_VALIDATION.md` → `power.json` → `PREREG.md` (sha256 in `PREREG.sha256`, written
before any candidate was scored) → `RESULTS.md` / `summary.json`.

Files:
* `fetch_oanda_m1.py`, `fetch_dukascopy.py`: pinned downloads (Dukascopy streamed month by month,
  raw ticks deleted). Caches go under `.cache/` (gitignored); no raw data is in the tree.
* `vol_data.py`: the single loader; seal cut at parse; 21:00 UTC sessions; RV, BPV, semivariances, gaps.
* `build_daily.py`, `validate_data.py` → `validation.json`: data build and the OANDA/Dukascopy cross-check.
* `power_check.py` → `power.json`: step 1, burn-in only, baselines only.
* `vol_models.py`: HAR family, EWMA, purged walk-forward, Duan smearing, QLIKE, DM/Newey-West.
* `ttm_forecast.py`: TTM r2.1 zero-shot, fine-tune and the look-ahead check; runs only in the separate
  venv `.cache/ttm-venv` (CPU torch 2.11 + granite-tsfm 0.3.12; not in the repository requirements).
* `run_trials.py`: `forecasts` → `trials` (writes the ledger; refuses to run twice) → `summarise` → `checks`; T10: `t10_build` → `t10_checks` → `t10` (one run; refuses twice) → `summarise`. `t10_daily.py`: the production rule. `PREREG_ADDENDUM_T10.md` (+ `.sha256`), `checks_t10.json`.
* `results.jsonl`, `summary.json`, `checks.json`, `experiment_ledger_runs.jsonl` (copy of the 9 ledger runs).

A rerun must start with an empty `results.jsonl` and no runs of the entrypoint in the ledger, or N doubles.
The `research` package may not import `ml`, which is why this folder sits under `scripts/research`.
