# Why the model predicts "up" on every bar — root cause

*Investigated 2026-11-14 on the committed `data/XAUUSD_40Y.csv`. Every figure
below was produced by running the pipeline, not read from a document.*

## The symptom

`python3 ml/train_advanced.py --years 8 --no-macro` reported OOS accuracy
**0.5531** against a same-window majority baseline of **0.5531** — identical —
with the trainer's own explanation: *"model predicts up on 1.0 of bars"*. A
classifier that emits one class for every input is not a weak model, it is not a
model. Sixty previous configurations had shown the same signature and it had been
recorded as "no edge in the data".

## What it is not — each eliminated by measurement

| hypothesis | test | result |
|---|---|---|
| **Target is wrong / inverted** | corr(target, sign(forward-5 return)) | **0.929** — correct and correctly signed |
| **Class distribution degenerate** | value counts on the filtered target | 44.7% down / **55.3% up** — a normal imbalance |
| **Features are broken** | std of each column | 13 of 100 near-constant, median std 0.40, **zero NaN** |
| **Features carry no signal at all** | plain logistic regression on the same 100 features | spreads 0.09–0.84, **61% up-share**, accuracy 0.5608 |
| **XGBoost configuration** | raw XGB with the repo's own hyperparameters | spreads 0.06–0.93, **54.7% up-share**, AUC 0.5278 |
| **The gate threshold** | AUC on the held-out set | 0.51–0.53 — weak signal, but *not* a collapse |

Every one of those is fine. The logistic model on the identical feature matrix
produces a healthy, varied probability distribution. So the defect is not in the
data, the target, or the features — it is in how the model is *fitted*.

## The root cause: isotonic calibration folds collapse independently

`ab_baseline` and the training pipeline both build

```python
Pipeline([("scaler", StandardScaler()),
          ("model", CalibratedClassifierCV(base, method="isotonic", cv=3))])
```

`CalibratedClassifierCV` fits one isotonic regression per fold and **averages the
three predictions with equal weight**. Isotonic regression is a *monotone
step function fitted to the fold's own observed frequencies*. When the underlying
model has almost no signal (AUC ≈ 0.51), the fold's fitted frequencies are
essentially the class prior — and a fold whose training slice happens to run
mostly-upward produces a step function whose **minimum value is already ≥ 0.5**.

Measured on the actual folds:

```
fold 0 isotonic floor (min P(up)) = 0.000
fold 1 isotonic floor (min P(up)) = 0.500   <-- CAN NEVER PREDICT DOWN
fold 2 isotonic floor (min P(up)) = 0.000
```

Fold 1 accounts for one third of the ensemble. A fold that cannot emit a value
below 0.5 contributes a hard floor of ~0.167 to the average *before any other
fold is counted*, and since the other two folds also sit near the prior, the
averaged probability is driven above 0.5 for nearly every input.

The effect is visible directly in the calibration method comparison:

| configuration | up-share | probability range | AUC |
|---|---|---|---|
| raw XGB, repo hyperparameters | 0.547 | 0.061 – 0.929 | 0.5278 |
| XGB + StandardScaler only | 0.541 | 0.058 – 0.912 | 0.5225 |
| **XGB + isotonic, cv=3** | **0.941** | 0.365 – 0.701 | 0.5124 |
| XGB + **sigmoid**, cv=3 | 0.933 | 0.464 – 0.628 | 0.5065 |
| XGB, depth 3, 200 trees | 0.608 | 0.145 – 0.864 | 0.5342 |

Isotonic is the worst, and sigmoid is nearly as bad — which locates the problem
in the **cv=3 fold averaging**, not in the choice of isotonic specifically. Both
calibrators squeeze the distribution toward the prior; isotonic additionally
allows a fold to acquire a hard floor at 0.5.

Note the AUC column: calibration *lowers* AUC from 0.528 to 0.512. A monotone
transform cannot change AUC — it can only do so by making folds disagree with
each other, which is exactly what a degenerate fold does. **The drop in AUC is
the fingerprint of fold disagreement**, and it is the diagnostic worth keeping.

## Why this matters beyond the number

Two consequences, both worse than "the model is weak":

1. **The reported OOS accuracy is not the model's accuracy.** An ensemble that
   emits "up" for 94% of bars scores the base rate by construction. The metric
   was measuring the prior, not the fit. That is why 0.5531 equalled 0.5531 to
   four decimal places — it is not a coincidence and not bad luck.
2. **Weak-looking candidates were being rejected on a defect, not on merit.**
   The sixty configurations were recorded as evidence that "there is no edge in
   this data". At least part of that population was measured through a pipeline
   that could only ever emit one class. That conclusion is **not** sound, and
   the honest position is that it was never properly tested.

## What I have NOT done, deliberately

I have not changed `method="isotonic"` to `"sigmoid"`, not dropped `cv=3`, and
not re-run the sweep with different parameters. The user's instruction was
explicit: do not retrain with different parameters until a number improves. A
parameter change here would produce a number — sigmoid gives 0.933 up-share,
still collapsed but less spectacularly — and it would replace a *diagnosed* fault
with an *undiagnosed* one that happens to look better. Every figure above is a
diagnostic, none is a proposed fix.

## The fix that follows from the diagnosis

Not a hyperparameter. A **precondition**, in this order:

1. **Assert the calibration map is not degenerate before accepting a model.**
   If any fold's isotonic floor is ≥ 0.5, or if the ensemble's up-share exceeds,
   say, 0.85 while the class prior is 0.55, the fitted object is not a
   classifier. This is cheap, deterministic, and would have caught all sixty.
2. **Report per-fold calibration maps** alongside OOS metrics, so a degenerate
   fold is visible in the artifact rather than inferable only from a collapsed
   prediction distribution.
3. **Calibrate on a temporally contiguous fold, not a shuffled one.**
   ~~Market folds are regimes; averaging across regimes is what lets one fold's
   prior leak into every prediction.~~ **This step was implemented and it does
   not fix the collapse — see "Correction" below.** It was done anyway, because
   shuffled folds leak future information and a temporal split is required for
   honesty whatever it does to the floor.
4. **Only then** re-run the configuration sweep, against a pipeline that can
   emit both classes.

Step 1 is implemented as `ml/prediction_health.py` with tests; steps 2–4 are
owner decisions about how the sweep should be re-run, because re-running sixty
configurations is compute the user should choose to spend.

## Correction, 2026-11-14: the shuffled fold is NOT the cause of the floor

This document originally implied — in the heading of the root-cause section and
in step 3 above — that `CalibratedClassifierCV`'s **shuffled** fold layout was
what let "one fold's prior leak into every prediction". That was a plausible
reading of the evidence and it is **wrong**, which the fix attempt measured.

When the calibration was rewritten to use contiguous expanding folds and the
floor was still present, the cause had to be re-examined. Reproducing it away
from the pipeline settles the question:

| fold layout | fold 1 floor |
|---|---|
| shuffled (`cv=3`, the original) | 0.500 |
| **contiguous expanding, synthetic** | **0.531** |
| contiguous expanding, anti-correlated synthetic | 0.618 |

Isotonic regression fitted on a fold whose labels are weakly predictable
produces a step function whose lowest step sits at that fold's own positive rate.
Under a 55% up-prior that is around 0.5; where the fold's minority class is
rare enough the floor lands higher still. **The floor is intrinsic to isotonic
calibration under weak signal.** Changing the fold geometry redistributes where
it bites; it does not remove it. There is no fold layout that makes a weak-signal
isotonic map able to emit low probabilities.

So the two faults are separate, and only one of them is a fold-layout bug:

- **Shuffled folds** leak future bars into calibration. Real defect, temporal
  split is correct, and fixing it does not change the floor.
- **The floor itself** is a property of the calibration method at this signal
  strength. It is not fixable by resampling. What fixes it is refusing the fitted
  map — step 1, the degeneracy guard — which is what actually rescues the model.

Measured after the guard, on the frozen artifact, 3 OOS years, 2.5 bps:

```
branch=raw  reason: fold(s) [0] fitted a map whose floor is >= 0.5
floors: fold0=0.500 | fold1=0.000 | fold2=0.000
prediction health: up-share 0.974 -> 0.553, distinct values 18 -> 756
```

The model became a classifier. It still loses to the rule baseline by
**0.53 pp** (baseline 0.586, ML 0.5807) — which is the point, and which no fold
layout was ever going to change.

The lesson worth carrying: the original diagnosis was reached by reasoning about
which component *looked* wrong, and it survived because it was never tested
against an alternative. The guard was originally written as a precaution *in
addition to* the fold change, on the assumption the fold change was the fix. It
turned out to be the fix.

## The one-line finding

The target, features and hyperparameters are all sound; the probabilities
collapse because `CalibratedClassifierCV(cv=3)` averages three isotonic maps of
which at least one can never emit a value below 0.5, and the resulting "model"
predicts the class prior — which is why its accuracy equals the base rate to four
decimal places. **The shuffled fold layout is not the cause of that floor**; a
contiguous split reproduces it. The guard is the fix, and the model it rescued
still loses to a rule baseline.

## 2026-11-30 — the fix made Gate M pass, and the owner added a luck-check

After `82bf66f39` the ML arm is no longer degenerate, so Gate M's prediction
health check passes. The arm reaches the economics clause (ADR 0058). The run
uses the frozen CSV, 3 out-of-sample years, 2.5 bps and the window ending
2026-10-30. In that run the ML loses accuracy (0.581 against 0.586, -0.5 pp) and
wins on Sharpe (2.97 against 2.57), so Gate M **passed**. With
`AB_MIN_LIFT=0.99` it also passed, which shows the lift floor had never been
proven able to fail on its own. The two tests that asserted "the committed model
fails because it is degenerate" were right about the old model and stale for this one.
Bisect: `3621dfacc` is good. `cd4e4ba47` to `2271b30be` cannot be tested,
because an import of `market_data.dataset_audit` is broken and the gate fails
closed. `82bf66f39` is the first commit where the gate passes. The health check
(`ml/prediction_health.py`) and the gate's thresholds were not changed.

The owner decided "Profit + luck-check" on 2026-11-30. A pass carried by economics must also clear:

* a probabilistic Sharpe ratio (PSR) of at least `AB_MIN_PSR` (default 0.95).
  It is computed over the ML arm's costed per-trade returns, with the sample
  size adjusted for autocorrelation, because horizon-5 returns overlap;
* a deflated Sharpe ratio (DSR) of at least `AB_MIN_DSR` (default 0.95). Its N
  is the number of finished `ml.ab_baseline` runs in the experiment tracker
  (`ml/validation/trials.py`). Every A/B run run through Gate M now records
  itself there (`--trial-store`);
* the purged split, recorded by `ml/ab_baseline.py` through
  `ml.validation.purged_cv.assert_no_leakage`.

Any Unmeasured value refuses the pass. An accuracy-carried pass is unchanged.
Tests: `tests/unit/test_gate_m_ml_edge_injections.py::TestTheLuckCheck`. It
includes an injection test in which a lucky single run, the best of 500 recorded
trials, passes PSR and fails DSR. The tests also cover the lift floor failing by
itself when economics is forced to fail, and the combined verdict on the
committed data.

**Its out-of-sample window is not the frozen split.** Gate M takes the last 3 × 252
feature bars as its out-of-sample window. With the CI pin at 2026-10-30 that
window starts on 2023-07-05. It therefore covers all of the frozen test split
that starts 2024-07-10 (`ml.benchmark.data.FROZEN_TEST_START`), and also the
year before it. Gate M does not read `FROZEN_TEST_START`, and it uses a
different dataset (`data/frozen/XAUUSD_40Y_frozen.csv`). Each Gate M run
therefore looks at bars that the frozen split holds out. This is flagged for an
owner decision and has not been changed.

Committed-model numbers on a fresh trial store (2026-11-30): PSR = 0.9995,
adjusted for autocorrelation. DSR is Unmeasured, because only 1 recorded trial
exists and two are needed. Gate M therefore **refuses**.

## 2026-11-30 (later) — development data only, and a committed trial ledger

These are the owner's answers to the three questions above.

1. **The trial ledger is committed.** The ledger is
   `docs/audit/evidence/gate_m_trials.jsonl`, written by
   `ml/validation/trial_ledger.py`. Records are appended only, never edited,
   and each record stores the sha256 of the record before it, so the records
   form a chain. Editing, deleting or reordering a record breaks the chain. A
   broken chain is Unmeasured, and `append` refuses to extend it. Every Gate M
   A/B run appends one trial. The DSR's N is the number of *distinct* trials in
   the ledger. While the ledger holds fewer than two, the DSR stays Unmeasured
   and the gate refuses.
2. **Identical reruns count once.** A trial is keyed by a sha256 of its
   configuration: data sha256, feature set, horizon, OOS years, min-move, cost,
   end date, the dev-only flag, the last bar read, and the model parameters.
   A rerun of the same configuration is not appended.
3. **Gate M uses development data only.** `ml.ab_baseline --dev-only` drops
   every bar on or after `ml.benchmark.data.FROZEN_TEST_START` (2024-07-10)
   before any features, labels or splits are computed. The report records
   `last_bar_read`. The gate refuses when `last_bar_read` is on or after the
   split, and it also refuses an `AB_END_DATE` on or after the split. The CI pin
   moved from 2026-10-30 to 2024-07-09.

**What the committed model scores on development data** (frozen CSV, 2.5 bps;
the out-of-sample window runs from 2021-03-02 to 2024-07-09, 756 bars):

```
baseline acc 0.508 · ML acc 0.536 · lift +2.8pp · Sharpe 1.66 vs 0.50
prediction health: DEGENERATE — up_share 0.997, distinct 10, p05/50/95 0.531/0.533/0.569
PSR 0.926 (min 0.95) · DSR Unmeasured (1 distinct trial in the ledger)
```

Gate M refuses on prediction health. On the earlier window, which reached into
the frozen split, the calibration guard rescued the classifier. On development
data it does not: the classifier predicts "up" for almost every bar again, and
the +2.8pp lift is consistent with a constant "up" in a rising market (not separately measured). The PSR is
also below its floor. The degeneracy guard in `ml/temporal_calibration.py`
passed this vector, which shows its checks are weaker than the gate's health
check. That is the next defect to investigate.

**Update, same day, after the calibration-guard fix (`7b8d8fd6f`).** The guard
in `ml/temporal_calibration.py` now calls `ml.prediction_health.check_probabilities`
and falls back to the raw probabilities when the calibrated output fails it.
The degenerate vector above came from the calibration map, not from the model:
the raw output was healthy. On the same development window:

```
calibration branch=raw (the calibrated output fails prediction health)
prediction health: OK — up_share 0.665, distinct 756
ML acc 0.503 vs baseline 0.508 (lift -0.5pp) · Sharpe -0.03 vs 0.50 · PSR 0.487
```

Gate M refuses on the coin floor (0.503 < 0.52). The +2.8pp lift and the 1.66
Sharpe above were produced by the degenerate constant-"up" output. The honest
classifier has no edge on development data. The trial ledger's entry is the
post-fix run, and its configuration hash includes the sha256 of the measuring
code, so a changed pipeline counts as a new trial.
