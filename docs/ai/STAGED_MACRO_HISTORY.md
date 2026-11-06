# Staged macro history for batch retrains

Status: active. Training input only. Trading does not read this path.

## What it does

When `ML_MACRO_HISTORY_CSV` is set, `ml/training.py` uses that CSV in place of the
live macro fetch. The loader is `load_staged_macro_history` in `ml/macro_history_staging.py`.

The file must have a date index and the series `dxy`, `yield_10y`, `yield_5y`,
`gold`, and `silver`. It must cover the training window within one week of slack.

## Fails loudly

Once the variable is set, the file is authoritative. Each of these stops the run:

- the path does not exist (no fallback to a live fetch);
- the file cannot be read;
- the index is not dates, or has missing or duplicate dates;
- a required series is missing;
- no finite observations remain;
- the file covers less than the training window. A short file would otherwise
  forward-fill stale values across the rest of the window.

Naive dates are read as UTC.

## Verification

- `tests/unit/test_macro_history_staging.py`: 10 tests, including one per refusal
  above and the weekend-slack tolerance.
- Gate row `staged_macro_history_fails_loudly` in `docs/GATE_EVIDENCE.toml`.
  Injection: remove the coverage check. Two tests then fail on a copied tree.

## Not verified

No staged macro file exists in this sandbox, so no training run has used this
path here. Training on the VPS data is blocked on VPS access.
