# Arena paper-study readiness contract

This directory is the result boundary for the Arena paper study. The study must not be marked complete, promoted, deployed, or used for live trading unless every gate below has independently verifiable evidence. Missing evidence is a failure, not a pass.

## Required inputs

### 1. Venue/account execution costs and calibrated slippage

Provide `execution-costs.json` in this directory. It must contain:

- the venue, account type, account/currency, instrument universe, and effective date;
- the venue's fee/commission schedule and a source document or URL;
- quote/fill observations with timestamps, side, requested quantity, reference quote, fill price, and order status;
- the calculation convention and units for spread, commission, market impact, and slippage;
- enough observations to calculate the reported mean, median, p95, and p99 slippage by instrument/session.

Do not replace missing values with repository defaults, assumed costs, or synthetic fills. A paper result with uncalibrated costs is incomplete.

### 2. Fresh, time-forward holdout

Provide `holdout.csv` (or a documented equivalent) containing **D1** observations strictly after the required 2026-10-30 cutoff and strictly after the recorded previous OOS end for every evaluated symbol. The file must include timestamps, symbol, source, `timeframe=D1`, feature/input fields, and separately labeled `target_1_bar` and `target_5_bar` fields. These are one-day and five-day horizons because the committed study contract has `base_timeframe=D1` and `target_horizons_bars=[1,5]`; an H1-only or Coinbase-only candidate is not a valid replacement. The study metadata must record:

- training cutoff and holdout start/end in UTC;
- the observation-availability timestamp;
- the source and raw-file hash;
- the row counts and missing-target counts for the 1-bar and 5-bar D1 targets;
- `target_formula=forward_return = (close[t+h] - open[t+1]) / open[t+1]`;
- `model_frozen=true`, with proof that no holdout row was available to model fitting, tuning, selection, or refitting;

The validator rejects any row on or before 2026-10-30 or at/before `previous_oos_end_utc`. A holdout that overlaps the prior OOS window is not fresh evidence.

Existing historical rows may not be relabeled as future observations. If H5 targets have not accrued, the H5 result remains unavailable.

### 3. Independent source and calendar evidence

Provide both `vendor-evidence.json` and `session-calendar-evidence.json`. These must identify an independent evidence source, retrieval timestamp, URL or local evidence hash, symbol/timezone/session rules, an independent reviewer, and the verification method. The local manifest and raw-to-normalized hash checks are necessary but do not by themselves certify vendor authenticity or the Dukascopy session calendar.

### 4. Authorized non-production staging

Provide `staging-evidence.json` with no secret values. It must identify a real authorized non-production endpoint (`endpoint_kind=authorized-non-production`, `not_mock=true`), environment, test-identity reference (not its credential), authorization source and owner, test timestamp, and the exact read-only/paper test performed. Loopback servers and locally created mock endpoints do not count. Credentials must come from the secure environment or secret manager, never from this file or chat. No live orders, model promotion, production deployment, or risk-limit change is permitted as part of this study.

## Readiness rule

Run:

```bash
python scripts/validate_arena_paper_study.py
```

The command exits non-zero until every required artifact is present, structurally valid, hash-linked where applicable, and consistent with the committed source manifest. It is intentionally safe to run before all inputs arrive. A failed readiness check is the correct result while any input is missing.
