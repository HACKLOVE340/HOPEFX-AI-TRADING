# Gold-model research, 2026-12-06

Pre-registered trials on validated Hugging Face XAUUSD data. Results are in `RESULTS.md`
and `summary.json`; none passes after correction (best deflated Sharpe 0.0008 against 0.95).

The trials ran from a dated folder under the top-level `research` package. It was moved here because
the `research` package may not import `ml` (see `package_register.toml`). `PREREG.md` and
`experiment_ledger_runs.jsonl` keep the original paths because they are records.
`run_trials.py` keeps the original `ENTRYPOINT` string, so a rerun counts in the same
trial family for the deflated Sharpe. A rerun must start with an empty ledger and an
empty `results.jsonl`, or the trial count doubles.

Every passing dataset has a licence marked NEEDS REVIEW. By owner decision they are for
research only: a model trained on them may be registered only under a licence that
allows commercial use.
