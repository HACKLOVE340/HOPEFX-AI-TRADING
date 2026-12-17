# Edge plan idea 2: currency carry

* `PREREG.md` — the design and pass bars, committed before any code or rate data
  (commit `5b2bc2aca`; its sha256 is in `PREREG.sha256`).
* `fetch_rates.py` — downloads the eight OECD 3-month interbank rate series from FRED
  into `rates/`. Needs network access to `fred.stlouisfed.org`.
* `run_trial.py` — the one run. Refuses, and writes nothing, until every rate file is present.
* `tests/unit/test_carry_study_rules.py` — the rules on synthetic data (no ledger write).

## Status (2026-12-17): NOT RUN

The session that wrote this cannot reach `fred.stlouisfed.org` (the network policy
refuses the host), and no rate data for the eight currencies is in the repository.
No other source was substituted. Nothing is in the Gate M ledger for this trial yet,
so the trial count is unchanged.

To run it, on a machine that can reach FRED, from the repository root:

    python scripts/research/carry_2026_12_16/fetch_rates.py
    python scripts/research/carry_2026_12_16/run_trial.py

then record the OECD licence text and the result in `RESULTS.md`, and commit
`rates/`, `results.json`, `RESULTS.md` and the ledger line together.
