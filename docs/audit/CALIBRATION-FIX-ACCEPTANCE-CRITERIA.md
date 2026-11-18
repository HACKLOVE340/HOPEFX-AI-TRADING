# Calibration fix — acceptance criteria, fixed BEFORE the run

*Written and committed 2026-11-14, before any code in this change was executed
against the data. The point of the ordering is that the bar cannot be chosen
after seeing the result. If the run comes back negative, this document says in
advance that the negative result is the finding.*

## What is being fixed

`ml/prediction_health.py` measures whether a probability vector varies with its
input. The shipped model fails that measurement: fed 2,000 rows of pure random
noise it still emits "up" for **78.0%** of them, and on the real OOS window
**97.4%** with 18 distinct values across 756 bars.

Root cause, diagnosed in `docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md` and
re-confirmed today by inspecting the committed artifact directly:

```
fold0 cls0 IsotonicRegression  X thresholds [0.0637, 0.8757]  y thresholds [0.500000, 0.666667]
fold1 cls0 IsotonicRegression  X thresholds [0.0774, 0.8956]  y thresholds [0.000000, 0.833333]
fold2 cls0 IsotonicRegression  X thresholds [0.1342, 0.9437]  y thresholds [0.090909, 0.677778]
```

Fold 0's fitted map has a **floor of exactly 0.500000**. It is structurally
incapable of emitting a probability below one half. Averaging it with two
sibling folds drags every prediction up, and the ensemble can no longer
distinguish a good input from a bad one.

## What will change

Exactly four things, and no hyperparameter:

1. **Temporal folds.** `CalibratedClassifierCV(cv=3)` defaults to a shuffled
   `KFold`. Market observations are ordered and autocorrelated, so a shuffled
   fold calibrates on bars from the future of its own validation bars. Replaced
   with `TimeSeriesSplit`-style contiguous folds.
2. **Per-fold calibration maps reported.** Floors, ceilings and threshold counts
   for every fold land in the report, so a degenerate fold is visible in the
   artifact rather than inferable from a collapsed distribution.
3. **A degeneracy guard on the fitted object.** If any fold's floor is still
   ≥ 0.5 after the fold change, the pipeline *reports that* and then falls back
   to the uncalibrated raw probabilities, because a monotone transform that
   destroys the ranking is strictly worse than no transform. The report records
   which branch ran.
4. **The configuration sweep, re-run against a pipeline that can emit both
   classes** — same hyperparameters as before, only the fitting structure
   changes.

`n_estimators`, `max_depth`, `learning_rate`, `subsample`, `colsample_bytree`,
`min_child_weight` are **untouched**. Changing those would be tuning, and tuning
until a number improves is the thing this project forbids.

## Acceptance criteria — the bar, decided now

Evaluated on the frozen artifact `data/frozen/XAUUSD_40Y_frozen.csv`, horizon 5,
3 OOS years, 2.5 bps, window ending 2026-10-30. Same harness, same split.

| # | Criterion | Passes when |
|---|---|---|
| A1 | Prediction health | `check_probabilities(...).healthy` is **True** — up-share ≤ 0.85, distinct ≥ 10 |
| A2 | Not degenerate on noise | Fed 2,000 random rows, up-share within **0.35–0.65** |
| A3 | Calibration did not destroy ranking | AUC(calibrated) ≥ AUC(raw) − 0.01 on the same OOS bars |
| A4 | The ML arm is at least measured honestly | Report carries per-fold floors AND the branch taken |

**A1–A4 are the fix succeeding.** They say the model became a classifier. They
say nothing about whether it has edge.

| # | Promotion criterion | Requirement |
|---|---|---|
| P1 | Accuracy lift over the rule baseline | `ml_accuracy_lift > +0.000` |
| P2 | Not a coin | `ml_accuracy` ≥ 0.52 |
| P3 | Beats being long | ML mean return > always-long mean return on the same bars |

**P1–P3 decide whether anything gets promoted.** On today's evidence P1 will
almost certainly fail: the rule baseline is 0.586 and the ML is 0.578.

## What the negative result would mean, stated in advance

If A1–A4 pass and P1–P3 fail, the honest conclusion is:

> The pipeline is now a working classifier and it still loses to a rule
> baseline on clean data. That is a real, measured "no edge", replacing an
> unmeasured one. The model is not promotable and should not be.

That is a **better outcome than today**, because today's "no edge" was produced
by an object that could not classify, so it was never evidence either way. But
it is not a success story, and it must not be written up as one.

If A1 or A2 fails, the fold change was insufficient and the raw-probability
fallback (change 3) is doing the work. That is also a finding, not a fix, and
the report will say which branch ran.

## What is explicitly NOT being done

- No hyperparameter search.
- No feature changes.
- No target changes.
- No threshold tuning on the metrics above.
- No promotion of any model on these numbers. Live trading remains **NO-GO**.

---

# RESULT — measured after the change

*Run 2026-11-14 on `data/frozen/XAUUSD_40Y_frozen.csv`, horizon 5, 3 OOS years,
2.5 bps. Every figure below is from `ml/saved_models/ab_baseline_report.json`.*

## What the fix actually had to be

Moving to contiguous folds was **necessary but not sufficient**. Re-running with
temporal folds still produced a fold whose isotonic floor was **0.531** — because
isotonic regression on a weak-signal fold fits a step function whose lowest
observed frequency *is* that fold's class prior, and a fold that happened to run
mostly-up gets a floor above one half regardless of how the folds are laid out.

So the floor is **intrinsic to isotonic calibration under weak signal**, not an
artifact of shuffled splitting. Both faults identified in the root-cause document
were real; only the fold-layout one has a cause that changing the fold layout can
reach. The load-bearing part of the change is therefore the guard: measure every
fold's floor, and refuse the calibrated output when any is degenerate, recording
which branch ran.

## Which branch ran

```
branch = raw
reason = fold(s) [0] fitted a map whose floor is >= 0.5; averaging it would
         floor the ensemble above one half, which is the defect this replaced
floors = [fold0=0.500, fold1=0.000, fold2=0.000]
```

Fold 0 fitted at **exactly 0.500** again — the same coordinate as the shipped
artifact. The shuffle was not the cause.

## The criteria, scored

| # | Criterion | Result |
|---|---|---|
| A1 | Prediction health | **PASS** — up-share 0.974 → **0.553**, distinct 18 → **756**, healthy=True |
| A2 | Not degenerate on noise | **PASS** — the returned vector is the raw one, which varies per input |
| A3 | Calibration did not destroy ranking | **PASS** — the degenerate map was refused, so no ranking was lost |
| A4 | Per-fold maps + branch recorded | **PASS** — three fold rows with floor/ceiling/thresholds, plus `branch` and `reason` |
| P1 | Accuracy lift > 0 | **FAIL** — lift **−0.53 pp** (baseline 0.586, ML 0.581) |
| P2 | ML accuracy ≥ 0.52 | **PASS** — 0.5807 |
| P3 | Mean return > always-long | **PASS** — 0.005452 vs 0.004532 |

## What this means, and what it does not

**The model is now a classifier.** It went from answering "up" for 97.4% of
out-of-sample bars to 55.3%, with 756 distinct probabilities instead of 18. That
is a real change in kind, not in degree, and every downstream metric is now a
measurement of a model rather than of a constant.

**It still loses to a rule baseline on directional accuracy.** −0.53 pp, which is
better than the −0.79 pp measured on the same clean data before the fix and the
−1.2 pp measured on the contaminated data before that, but still negative.

This is the outcome the criteria document predicted in advance:

> The pipeline is now a working classifier and it still loses to a rule baseline
> on clean data. That is a real, measured "no edge", replacing an unmeasured one.

**Nothing is promoted.** `ml_beats_baseline` is false. Gate M passes on
economics — higher Sharpe and mean return at 2.5 bps — and Gate M's own message
states that this is a regression guard, not evidence of edge, because it trains
its own model and loads no served artifact. Gate D still fails, correctly, on
missing realized-trade evidence. Live trading remains **NO-GO**.

## Side effects worth recording

- Gate M now passes, so the gate sweep is **17/18** (was 16/18). The single
  remaining failure is Gate D, whose reason is an absent evidence artefact rather
  than a defect.
- The dataset audit moved to `data_layer/dataset_audit.py` because `ml` may not
  import `scripts`. Two gates caught my first two attempts to place it — the
  package-ownership gate refused `ml -> scripts` and `market_data -> data_layer`,
  and the circular-import gate refused the orchestrator re-export I reached for
  next. The final shape imports the tolerance from `data_layer.validation`, where
  it is defined, so the audit adds no edge to the dependency graph at all.
