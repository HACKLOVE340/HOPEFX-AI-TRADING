# Volatility-targeted trend study, 2026-12-12

* `PREREG.md` — the plan, committed before any code (`PREREG.sha256`).
* `run_study.py` — `check` loads the data and prints its shape; `run` runs the
  ten trials once, refuses to run again (results.jsonl exists), refuses a
  changed PREREG.md, and appends each trial to the Gate M trial ledger.
* `results.jsonl`, `summary.json` — the single run's output.
* `RESULTS.md` — what the run found.

Development data before 2024-07-10 only. Research only: registers, promotes and
activates nothing. Tests: `pytest --noconftest tests/unit/test_trend_vol_study_rules.py`.
