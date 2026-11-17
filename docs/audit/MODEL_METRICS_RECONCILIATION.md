# Reconciling the model's four numbers

*Written 2026-11-14. Every figure below was produced by a command in this repo;
none is copied from an earlier document.*

The repository carries four numbers that all look like "how good is the model,
really" and are not comparable. Read together without their provenance they
suggest the model is strong (Gate M Sharpe 3.03) and weak (registry Sharpe 0.684)
at the same time. They are not in conflict. They describe **different objects,
on different windows, with different cost assumptions and different arithmetic**,
and three of the four are answering a question that has nothing to do with live
performance.

This document exists because that ambiguity was load-bearing: an earlier
description of the model quoted "68% accuracy" while the registry recorded 0.5734
and the clean measurement was 0.534. Three different numbers, one sentence.

---

## The four numbers

| # | Figure | Value | Object measured | Cost model | What it can decide |
|---|--------|-------|-----------------|------------|--------------------|
| 1 | Registry `oos_accuracy` | **0.5734** | the served artifact, contaminated window | none | nothing — disowned by its own caveat |
| 2 | Clean-OOS accuracy | **0.534** (AUC 0.520) | the served artifact, clean window | none | that it does not beat the base rate |
| 3 | Ledger Sharpe | **0.6841** (SE 0.0404, n=756) | the served artifact, clean window | **2.5 bps per trade** | Gate D — and it fails |
| 4 | Gate M Sharpe | **FAILS** (was 2.889 vs 2.720) | a *freshly trained* XGBoost, which **cannot classify** (97% one class) | **2.5 bps** (OD-05) | nothing — the model is degenerate |

The always-up baseline on the clean window is **0.5578**. That is the number
figure 2 must be read against, not 0.5 and not 0.68.

---

## Why each is what it is

### 1. `oos_accuracy` = 0.5734 — not a measurement of skill

Recorded on the served bytes from a window where, by the registry's own
`metrics_caveat`, always-predict-up scores 0.5516 and **37% of the bars are
synthetic flat bars priced at the month's mean close**. The 0.5734 is base rate
plus leakage. `serving_state()` refuses to promote on it and labels the model
`paper-only`.

It is retained rather than deleted because deleting a recorded measurement is how
a registry becomes a marketing page. It is marked, and it gates nothing.

### 2. Clean-OOS accuracy = 0.534 — the honest accuracy

Same artifact, evaluated on `data/XAUUSD_40Y.csv` features instead. Against
always-up at 0.5578 it is **below the base rate**: the model would have been
better off predicting "up" every time. AUC 0.520, and **no confidence bound was
ever measured** — which is why the base-rate promotion gate refuses these bytes
outright rather than merely scoring them low.

This is the number to quote. It is not a number anyone wants to quote.

### 3. Ledger Sharpe = 0.6841 — the one that gates

From `ml/saved_models/trade_evidence.json`: 756 reconstructed trades, cost
**2.5 bps per trade actually deducted**, annualised by √(6240/5). Sharpe 1.0 is
required; 0.6841 fails with SE 0.0404, so it is not a near miss that more data
would fix. A cost sweep from 0.0 to 3.0 bps moves it from 0.8651 to 0.6479 —
**it fails at zero cost too**. The conclusion does not depend on the cost
assumption, which is the useful property of doing the sweep.

Note what this ledger is: a **reconstruction** from the model's own out-of-sample
probabilities, not a record of executed trades. Since 2026-11-14 it cannot pass
the promotion gate even if its Sharpe cleared 1.0, because
`ml.verify_model.REALIZED_EVIDENCE_KINDS` excludes it. Before that check existed,
adding 0.0005 to every return took it to Sharpe 1.046 and it **passed**.

### 4. Gate M Sharpe = 2.889 — a different model, with costs since OD-05

This is the trap. **Gate M does not evaluate the served artifact.** It trains a
fresh `XGBClassifier` on the in-sample window and compares it to a trend rule on
the OOS window (`ml/ab_baseline.py`, steps 4–5). So:

* it measures *a model that has never been served*, on the same features;
* it applied **no transaction costs at all** until OD-05 (2026-11-14), when
  `ab_baseline.run_ab` gained `cost_bps` and Gate M began passing 2.5 bps — the
  same figure the Gate D ledger deducts. Measured after the change: Sharpe
  **2.889** against the rule's **2.720**, still passing. The costless figure was
  3.03/2.86, so charging a spread moved both arms by ~0.14 and did not change
  the verdict;
* even costed, its 2.889 and the ledger's 0.684 share a name and nothing else.
  The gap is a different fit on a different target plus a different return
  convention, and it is not a contradiction to be explained away — it is
  precisely why a regression guard must not be quoted as evidence of edge.

Gate M is a **regression guard**: it catches a silently broken feature builder or
a leak introduced into the pipeline. That is a real and useful job. It is not
evidence about the model's edge, and it must never be cited as such.

---

## The Gate M verdict, stated plainly

Gate M **passes**, and its own log says the ML **underperforms**:

```
baseline   acc=0.595  sharpe=2.86  (n=756)
ml         acc=0.583  sharpe=3.03  (n=756)
ML lift    -1.2pp
VERDICT: ML UNDERPERFORMS the rule baseline (-1.2pp) — investigate before trusting Phase 2.
```

The pass comes from ADR 0058's economics clause: accuracy lift ≥ 0 **or**
(Sharpe > baseline **and** mean return > baseline). The ML loses on accuracy and
wins on both economics measures, so the economics clause carries it.

Two things are true and both are uncomfortable:

1. **The signature is set up to be passed by luck.** `AB_MIN_LIFT` defaults to
   `0.0`. Because the economics clause covers the losing case, the accuracy
   clause is **vacuous**: every comparison ends in either "accuracy carried it"
   or "economics carried it". A run that loses on accuracy *and* economics still
   fails, but the gate has no threshold that distinguishes a real accuracy edge
   from a rounding artefact in the other direction.

2. **The economics that carry it were costless.** They no longer are: OD-05
   charged 2.5 bps and Gate M still passes (2.889 vs 2.720). That is a real
   improvement in the measurement and it does **not** rescue the strategy — the
   ledger behind Gate D charges the same 2.5 bps and reports 0.684 against a 1.0
   gate. Two measurements, same cost, opposite conclusions, because they measure
   different models and different return conventions. The gap between them is the
   thing nobody has yet explained, and it is the most valuable open question in
   this document.

**OD-05, decided 2026-11-14:** charge a cost inside `ab_baseline`. Done —
`cost_bps` threads through `run_ab`, `ml/ab_baseline.py --cost-bps` exposes it,
and Gate M passes `AB_COST_BPS` (default 2.5). The pass message no longer claims
the ML "beats the rule baseline"; it names the cost charged and says the gate is
a regression guard, not evidence of edge.

This was the honest change even though it risked a red gate. It did not flip
Gate M, which is worth stating plainly rather than as a relief: charging a spread
moved the ML from 3.03 to 2.889 and the rule from 2.86 to 2.720, so the
*ordering* was never an artefact of costless accounting. What remains unexplained
is not Gate M's verdict — it is why a costed ML-vs-rule comparison shows a +0.17
Sharpe edge while the costed ledger for the served model shows 0.684 against
1.0. Different model, different target, different return convention; and that
last one is a real candidate for a defect.

---

## What a promotion would actually require

All three, simultaneously, on the same bytes:

| Gate | Requirement | Current | Met |
|---|---|---|---|
| Base rate | accuracy > same-window always-majority **and** AUC lower bound > 0.5 | 0.534 vs 0.5578; no AUC bound exists | ✗ |
| Sharpe | ledger Sharpe ≥ 1.0 with SE reported | 0.6841 (SE 0.0404) | ✗ |
| Evidence kind | ledger must record **realised** trades | reconstruction | ✗ |
| Freshness | artifact ≤ 30 days old | 143 days | ✗ |

A retrain clears freshness and still fails the base rate — see the section above.
There is no ordering of these four gates in which this feature set reaches
production.

62 configurations have been scored and **0 pass**. That is the finding, not a
configuration to keep tuning.

---

## Where the Gate M / Gate D gap actually comes from

OD-05 assumed the gap was mainly the missing cost. Charging it moved Gate M from
3.03 to 2.889 and the rule from 2.86 to 2.720, so that was wrong. This section is
what chasing it found — including a hypothesis of mine that measurement destroyed.

| cause | size | verdict |
|---|---|---|
| annualisation convention | 1.587x | **a real inconsistency, unfixed** |
| horizon: 1 bar vs 5 bars | **none** | investigated, **not a cause** |
| remaining | ~1.28x | unexplained |

### OD-06, decided 2026-11-14: keep factor 10

The two conventions are 1.587x apart and the difference **decides promotion**:

| factor | Sharpe for the shipped ledger | verdict at 1.0 |
|---|---|---|
| 10 (the gate's) | 0.6822 | **fail** |
| sqrt(252) (Gate M's) | 1.0830 | **pass** |
| sqrt(6240/5) | 2.4102 | pass |

Owner decision: keep factor 10 and keep the 1.0 threshold. The factor is arbitrary
in the sense that it is not derived from the data; it is not arbitrary in that the
threshold was calibrated against it, and moving one without the other is how a
gate is quietly loosened. Standardising on sqrt(252) would have promoted this
model by changing the units — the model did not change.

Locked by `tests/unit/test_the_annualisation_convention_cannot_change_silently.py`,
which fails if the factor, the threshold, or the relationship between them moves.

### Defect — two annualisation conventions for one concept

Gate M multiplies by `sqrt(252)`. The ledger multiplies by a hardcoded `10`
(`ml/verify_model.py` rejects any other value outright). Ratio **1.587x**,
entirely from convention, in two gates that OD-05 made comparable.

`validate_trade_evidence` hard-rejects any factor but 10. OD-06 chose to keep it
(above). Gate M keeps sqrt(252) because it is a regression guard, not the
promotion gate, and a guard's job is to notice change relative to itself.

### The horizon mismatch is real, and it does not matter — measured

`scripts/reconstruct_trade_evidence.py` builds each row from

```python
forward = np.log(raw["close"].shift(-1) / raw["close"])
```

A **one-bar** forward return, while the registry records `horizon: 5` for the
model whose probabilities fill that ledger. Verified against the CSV rather than
inferred: the ledger's `raw_return` correlates **0.9999** with a recomputed 1-bar
return and **0.39** with a 5-bar return. The ledger has no `horizon` field, so
nothing could have caught the mismatch. That is a genuine defect in labelling.

I then predicted it would be **material**: a 1-bar Sharpe should understate a
5-bar Sharpe by roughly √5, and 0.6841 × √5 = **1.5297**, against the superseded
registry figure of **1.52**. That coincidence looked like the whole story — the
"leakage-contaminated" 1.52 might have been a correct number measured over the
horizon the model actually predicts.

**It was wrong, and rebuilding the ledger is what proved it:**

| forward horizon | n | mean | std | Sharpe (factor 10) | gate |
|---|---|---|---|---|---|
| 1 bar | 756 | +0.00094467 | 0.01380892 | **0.6841** | fail |
| 3 bars | 754 | +0.00098651 | 0.02262772 | 0.4360 | fail |
| **5 bars** | 752 | +0.00195414 | 0.02864300 | **0.6822** | fail |
| 10 bars | 747 | +0.00095189 | 0.03924308 | 0.2426 | fail |

At horizon 5 the Sharpe is **0.6822** — indistinguishable from the 0.6841 the
1-bar construction reports. The reason is arithmetic: both the mean and the
standard deviation scale by ~2.07 going from 1 bar to 5, so `mean/std` is
invariant. √H scaling applies to the *standard deviation* of a sum of
independent increments; it does not divide a mean, and the mean here grows with
the horizon too. The √5 "explanation" was a numerological coincidence between a
wrong factor and a similar-looking number, and I would have recorded it as a
finding if I had not rebuilt the ledger.

Two things follow, and the second is the one worth keeping:

1. The 1.52 is **not** rehabilitated. The horizon defect does not produce it. It
   remains disowned, and the coincidence with √5 × 0.684 was arithmetic noise.
2. **Gate D's 0.684 is robust to the horizon question.** That was not knowable
   before: the ledger's horizon was wrong, and a wrong input made the verdict
   unauditable even when the verdict was right. It is now audited, and the
   conclusion survives — the model does not clear the gate at any horizon from 1
   to 10.

The horizon labelling is still a defect worth fixing (a reader cannot tell what a
row means), but it is **not** the explanation for the gap, and an earlier version
of this section said it was.

### SOLVED — the gap is a model that cannot classify

After charging the same cost and correcting the annualisation, one question
remained: why does Gate M still show a +0.17 costed Sharpe edge over the rule
while the ledger shows 0.68 against a 1.0 gate?

`ml/prediction_health.py` answered it on the first run:

```
prediction health: DEGENERATE — n=756 up_share=0.970 p05/50/95=0.551/0.551/0.553
distinct=15 — 97.0% of predictions are 'up'
```

**Gate M's ML arm emits "up" for 97% of out-of-sample bars.** Its costed Sharpe of
2.889 is the base rate held long, not a forecast. Its -1.2pp accuracy "loss" is
arithmetic, not a finding. Gate M had been passing on the economics of a model
whose output does not depend on its input.

Root cause (`docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md`):
`CalibratedClassifierCV(method="isotonic", cv=3)` averages three isotonic maps,
and one of them fitted a floor of **0.500** — it could not emit a value below 0.5.
With three equal-weight folds, one such fold floors the ensemble above the
decision boundary for nearly every input. Raw XGBoost on identical features
spreads normally (54.7% up, range 0.061–0.929).

So there is no gap left to explain. There were two measurements, and one of them
was of an object that is not a classifier. Gate M now refuses on prediction health
before it evaluates any economics, and it fails on the committed data.

### The mystery that remains

Correcting the annualisation accounts for 1.587x of the 4.22x. The rest is the
expected difference between two different models fitted to two different targets
with two different return conventions — Gate M trains fresh and labels its own
target; the ledger reads a committed sidecar. That is a legitimate explanation
and it is **not yet established** that it is the whole of the remainder.

## Would retraining help? Measured 2026-11-14 — no.

`MODEL-166-DAYS-OLD` is 143 days past a 30-day limit, and the obvious repair is to
train a fresh artifact. The committed CSV ends **2026-10-30**, only 15 days old,
so freshness is available. I ran the actual trainer rather than assuming:

```
python3 ml/train_advanced.py --years 8 --no-macro
```

| measure | result |
|---|---|
| OOS accuracy | **0.5531** |
| always-majority on the same window | **0.5531** |
| AUC 95% CI | **[0.5, 0.5158]** |
| walk-forward accuracy | 0.478 ± 0.046 |
| final holdout accuracy / AUC | 0.451 / 0.489 |
| OOS AUC | 0.507 |
| Sharpe SE gate | BLOCKED (n=508 < 600) |

The new model scores **exactly** the base rate — 0.5531 against 0.5531 — with an
AUC confidence bound whose lower edge is exactly 0.5, and the trainer reported
the reason in its own words: *"model predicts up on 1.0 of bars"*. It has
degenerated to predicting a constant. A constant predictor scores the majority
class by construction, which is why the two figures are identical to four decimal
places, and accuracy below chance in most folds is what a constant does when the
majority class flips.

So retraining would clear the freshness gate and fail the base-rate gate, and it
would do so for the **most decisive reason available**: it would produce a model
that is not a model. `MODEL-166-DAYS-OLD` is therefore not "stale but fixable by
retraining". It is stale, and retraining on the current feature set produces
something that cannot be promoted for a much more fundamental reason.

This is the strongest single piece of evidence in this document, and it is worth
being explicit that it cost one command and twenty minutes to obtain. The finding
had been carried as an owner decision about a limit for several passes.

## The single sentence

The served model does not beat a constant "up" prediction on clean data, its
cost-adjusted Sharpe is 0.68 against a 1.0 gate, its evidence is a reconstruction
rather than a record of fills, and its artifact is 143 days old — so it is
labelled paper-only, it cannot size live risk, and Gate M's 3.03 is a costless
measurement of a different model that must not be quoted as evidence of edge.
