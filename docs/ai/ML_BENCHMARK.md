# Out-of-sample benchmark and the regression promotion gate

Owner decision, 2026-11-24: **the evaluation harness comes first.** There is one
benchmark across every symbol and horizon, and a model counts only if it beats
the baselines out of sample. Targets, features and data are added against it
later. HAR volatility is the only target that has passed so far, so it gets a
regression promotion gate with the same discipline as the classifier gate.

Nothing in this document registers, promotes or activates a model. The
staleness, drift and risk gates are untouched.

## Where things are

| What | File |
|---|---|
| Read boundary: approved H1 bars become development-only daily rows | `ml/benchmark/data.py` |
| The only place an estimator is fitted | `ml/benchmark/models.py` |
| Trial family, walk-forward, CIs, Holm, ledger entry, report | `ml/benchmark/harness.py` |
| Runner | `python scripts/ml_benchmark.py --author "<name>" [--spec default\|prior]` |
| Holm step-down adjustment | `ml/validation/multiple_testing.py` |
| Date-block bootstrap | `ml/validation/block_bootstrap.py` |
| Regression promotion gate | `ml/loop/regression_promotion.py` |
| Measured report (development data) | `docs/audit/evidence/ml-benchmark-default.json`, `ml-benchmark-prior.json`, `ml-benchmark-direction-2026-11-29.json` (feature set v1, vol stale); `ml-benchmark-default-v2-2026-12-04.json`, `ml-benchmark-prior-v2-2026-12-04.json` (v2, BTCUSD/ETHUSD only) |
| Causality of every model input | `tests/unit/test_ml_benchmark_features_are_causal.py` |
| Tests | `tests/unit/test_ml_benchmark_frozen_test_split.py`, `test_ml_benchmark_harness.py`, `test_ml_multiple_testing.py`, `test_regression_promotion_gate.py` |

## The frozen test split is not read

The frozen test split starts at `ml.benchmark.data.FROZEN_TEST_START`, which
is 2024-07-10. It covers the last 20% of pooled symbol-days, and Gate C (the
owner's approval to score on it) has not been given.

- `load_h1` drops every bar at or after that date **as soon as it parses the
  file**, before any aggregation, feature or label is computed. A label whose
  window would reach into the test split has no value, so its row is dropped
  and counted. It is never filled.
- A later `end` raises `FrozenTestSplitRefused` unless `owner_gate_c_approval`
  names a human. Neither `run_benchmark` nor the runner can forward that
  keyword. A test checks this.
- A second test writes absurd prices on and after the cutoff (close 1e9) and
  checks that the report is identical to one run on a file that ends at the
  cutoff.

## What a trial is

The report declares one family of trials for every unit, target and horizon.
A unit is each symbol plus `POOLED`.

| Target | Label | Baselines | Candidates |
|---|---|---|---|
| `vol` | log mean realised variance over t+1..t+h, from H1 squared returns | persistence; HAR (OLS on log RV over 1, 5 and 22 days, plus next-day weekday) | HGB vs HAR, ridge vs HAR, HAR vs persistence |
| `regime` | tercile of the forward h-day log mean RV, against the trailing 252 values known at t | previous bucket; HAR mapped to a bucket; majority class of the out-of-sample window (the best of the three) | HGB, logistic |
| `adverse` | tercile of the long-side worst excursion over t+1..t+h, against the trailing values known at t | the same three | HGB, logistic |
| `direction` | close[t+h] > close[t] | majority class of the out-of-sample window, plus `ml.oos_skill.skill_over_base_rate_check` | HGB, logistic; deflated Sharpe of the sign strategy, with N = the number of direction trials |

How a trial is validated:

- **Walk-forward.** Expanding and purged, over trading *dates*
  (`ml.trainers.direction.purged_walk_forward`): 5 folds, at least 500 training
  dates, the purge equal to the horizon, then a 5-date embargo. Every fold
  passes `assert_no_leakage`.
- **Fitted on the training fold only.** Per-symbol offsets, scalers, HAR
  coefficients and the QLIKE bias term all come from the training fold. In a
  pooled fold, a symbol the training fold has never seen is left unscored.
- **Next-session weekday (`ndow_*`), fixed 2026-12-04 (feature set v2).** The
  vol models' next-day weekday is now the weekday of the *calendar-next*
  session, computed from the row's date alone (`_next_session_weekday` in
  `ml/benchmark/data.py`: +1 day for crypto, +1 business day for FX; holidays
  are not modelled). Until then (feature set v1) it was the weekday of the next
  row that survived the session filter, and whether day t+1 survives depends on
  day t+1's bars, so it read the future.
  **Labels are deliberately unchanged:** every target still describes the next
  *surviving* session(s). On the committed BTCUSD and ETHUSD history the
  calendar-next session is not the next surviving one on 5 and 9 rows (each a
  one-day gap); on those rows the weekday dummy names the calendar-next day
  while the label describes the day after. Making labels calendar-based would
  change every target and every trial, and is not part of this fix.
  Every model input, `ndow_*` included, is now checked against changed future
  bars, and the forward-looking columns must equal the label set exactly:
  `tests/unit/test_ml_benchmark_features_are_causal.py` (the strict xfail that
  pinned the leak is removed). Ledger runs record `feature_set_id`
  `ml.benchmark.data:v2`.
- **Confidence interval.** The loss or hit differential between baseline and
  candidate is resampled with a moving-block bootstrap over dates: blocks of
  20 dates, 2,000 resamples. The one-sided p comes from the bootstrap
  standard error.
- **Correction.** Holm is applied over every trial that is not `NOT_RUN`. An
  `UNMEASURED` trial enters as p = 1, so dropping it cannot shrink the family.
- **Verdicts.**
  - `PASS` needs the CI lower bound above 0 **and** a Holm-adjusted p below
    0.05. A direction trial also needs the base-rate skill rule.
  - `FAIL` covers everything else that was measured.
  - `UNMEASURED` means there is no committed history, or too few usable
    dates. The reason is given, and no metric is filled in.
  - `NOT_RUN` means the trial was declared, but training for its target is
    outside the scope the owner approved.
- **Ledger.** Each benchmark run writes one `ml.experiment_tracker` run, with
  the report file as its hashed artifact and a sha256 for each symbol's
  development bars. The harness never approves anything.

The models and their settings are fixed in advance: HAR/OLS, ridge (alpha 1),
logistic (C 0.1), and HGB (150 iterations, learning rate 0.05, depth 3, at
least 40 rows per leaf, l2 1.0, no early stopping). There is no
hyperparameter search.

## Measured, 2026-12-04, feature set v2 (BTCUSD and ETHUSD only)

Only `BTCUSD_H1_raw.csv` and `ETHUSD_H1_raw.csv` are committed now, so the
script's own run reports the six other symbols `UNMEASURED` (p = 1 in Holm, by
the harness's rule) and its `POOLED` unit is **BTCUSD + ETHUSD only** — a
different unit from the 8-symbol `POOLED` below, never to be compared with it.

- Reproduction first: at the pre-fix commit the script reproduced every
  committed BTCUSD/ETHUSD trial exactly (28 of 28 in the default family against
  `ml-benchmark-direction-2026-11-29.json`, 14 of 14 in the prior family), with
  identical development-bar digests. So the before/after difference below is
  the fix and nothing else.
- Evidence: `docs/audit/evidence/ml-benchmark-default-v2-2026-12-04.json`
  (126 declared: 6 PASS, 36 FAIL, 84 UNMEASURED) and
  `ml-benchmark-prior-v2-2026-12-04.json` (63 declared: 3 PASS, 18 FAIL, 42
  UNMEASURED). The older files are kept unchanged.
- Only vol trials moved (`ndow_*` feeds only `run_vol`); no regime, adverse
  or direction trial changed. **No verdict changed.** The largest moves:

| Unit | h | Candidate vs baseline | Mean loss improvement v1 → v2 | CI low v1 → v2 | Verdict |
|---|---|---|---|---|---|
| ETHUSD | 1 | HGB vs HAR | +0.00525 → +0.00162 | −0.0175 → −0.0202 | FAIL → FAIL |
| ETHUSD | 1 | ridge vs HAR | +0.01555 → +0.01611 | +0.0020 → +0.0026 | FAIL → FAIL (Holm p 0.84 → 0.64) |
| ETHUSD | 1 | HAR vs persistence | +0.28979 → +0.29177 | +0.2509 → +0.2528 | PASS → PASS |
| BTCUSD | 1 | HAR vs persistence | +0.35440 → +0.35595 | +0.3043 → +0.3051 | PASS → PASS |
| BTC+ETH pooled | 1 | HAR vs persistence | +0.31779 → +0.31976 | +0.2769 → +0.2787 | PASS → PASS |

- Holm "exactly as the repository does" in two forms, kept apart:
  - **Primary** — the script's family on the data present (above): 6 of 126
    PASS before and after, every pass HAR vs persistence (h = 1 and 5 on BTCUSD,
    ETHUSD and BTC+ETH pooled).
  - **Secondary, mixed v1/v2 inputs** — the v2 BTCUSD/ETHUSD p values put into
    the committed 8-symbol families (126 in the 2026-11-29 default run, 63 in the
    prior run) with `ml.validation.multiple_testing.holm_adjust`: no verdict
    changes in either family.

**The 8-symbol numbers below are now STALE for vol and unmeasurable here.**
They were computed with feature set v1 (the leaking `ndow_*`), and the FX,
XAUUSD and 8-symbol `POOLED` H1 history they used is no longer committed, so
they cannot be recomputed in this repository. Their non-vol trials (regime,
adverse, direction) did not read `ndow_*` and are unaffected by the fix. Read
every vol number for XAUUSD, EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD and the
8-symbol `POOLED` in `ml-benchmark-default.json`, `ml-benchmark-prior.json`
and `ml-benchmark-direction-2026-11-29.json` as **v1, stale, unmeasured since
the fix**.

## Measured, 2026-11-24, feature set v1 (development data, dates before 2024-07-10) — vol numbers stale, see above

The data is `data/approved_sources/raw/<SYM>_H1_raw.csv` for XAUUSD, EURUSD,
GBPUSD, USDJPY, USDCHF, AUDUSD, BTCUSD and ETHUSD. These numbers re-measure the
same development data as the 2026-11-24 target study: they are a second look
at that data, not new evidence.

- **The `prior` spec** is the pre-registered 63-trial family (vol h=1, regime
  h=5, adverse h=5, each on 8 symbols plus pooled). It reproduces the earlier
  study exactly, with every MSE, accuracy and CI bound equal. **9 of 63 pass,
  and every pass is HAR against persistence for volatility, one per unit.**
  Ridge and HGB never beat HAR on any unit. No regime or adverse-move model
  beats its best baseline after Holm.
- **The `default` spec** adds vol at h=5 and declares direction at h=1 and h=5,
  which makes 126 trials. 36 direction trials are `NOT_RUN`, because model
  training was approved for the volatility, regime and risk measurements only,
  so the Holm family is 90. *(Superseded 2026-11-29 and verified 2026-12-04: after the
  owner added direction to `APPROVED_TRAINING_SCOPE` (commit 4460634a3) the 36
  direction trials were run; `ml-benchmark-direction-2026-11-29.json` has
  NOT_RUN 0, and all 36 FAIL.)* **18 of 90 pass, and every pass is HAR against
  persistence:** h=1 and h=5 on all 8 symbols and on pooled. Ridge and HGB beat
  HAR on no unit and no horizon. No regime or adverse-move candidate passes.
  Read the h=5 result with care: persistence there is today's log RV, a weak
  baseline for a 5-day mean. A stronger h=5 baseline, such as a trailing
  5-day mean, has not been added yet.

None of this has been scored on the frozen test split. A PASS here is a
development result. It is not a promotion.

## The regression promotion gate

`ml/loop/regression_promotion.py` follows the classifier desk in
`ml/loop/promotion.py`:

1. **`OOSEvidence`** carries the walk-forward folds on the date axis and the
   end of each label. Each fold must pass `assert_no_leakage`, which checks the
   purge and the embargo, and must be walk-forward: no training date may come
   after the start of its validation dates. Every scored row must sit in a
   validation fold. A leak, an in-sample row or a non-finite prediction
   refuses the evaluation.
2. **Baseline.** The squared-error differential between the challenger and a
   named baseline is computed on the same rows. Its date-block CI lower bound
   must be above 0. A CI that cannot be measured refuses the evaluation.
3. **Family.** `family_pvalues` is required and has no default. Holm runs over
   the family including this trial, and the adjusted p must be below alpha.
4. **Margin.** Skill is `1 - MSE / MSE(baseline)`. The challenger's skill must
   beat the incumbent's by `margin` (0.01). With no incumbent, the bar is the
   baseline's skill of 0. With an incumbent, the paired CI against it must also
   be above 0.
5. **Desk.** Challenger and incumbent are recorded as tracker runs.
   `approve` is `ExperimentStore.approve`, which needs a human who is not the
   proposer. `promote` checks `promotion_eligible`, which covers approval,
   artifact hash and the threshold, and then **only logs an `eligible`
   decision**, with `activated: false`. It writes no registry, skill ledger or
   model file, and a test checks that those files are byte-identical
   afterwards. Activating an eligible forecast is a separate change, reviewed
   by the owner.

## Open, for the owner

- **Gate C.** Opening the frozen test split is the owner's call, and the code
  refuses it until then.
- **Direction.** ~~Training direction models is outside the approved scope. The
  harness declares those trials and reports them `NOT_RUN`.~~ Superseded in the
  code on 2026-11-29: commit `4460634a3` added `direction` to
  `APPROVED_TRAINING_SCOPE` citing the owner, and
  `ml-benchmark-direction-2026-11-29.json` ran all 36 direction trials (all
  FAIL). The 2026-12-04 orchestrator brief still describes direction training
  as outside scope; which statement holds is for the owner to confirm.
- **Wiring HAR in.** Nothing consumes a HAR volatility forecast yet, so there
  is no incumbent and nothing to promote. Which consumer it would feed, such
  as position sizing or a regime display, has not been decided.
