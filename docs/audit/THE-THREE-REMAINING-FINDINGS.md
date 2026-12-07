# The three remaining open findings: what each needs, and who can supply it

*Written 2026-11-18. Every figure below was measured on this tree, not read from
another document. This exists because "OPEN 3" had been sitting in a list next to
ordinary defects, where it reads as neglect — and none of the three is neglect.*

## The short version

| finding | blocked on | can a commit close it? |
|---|---|---|
| `CI-GATES-NEVER-RAN` | a machine for jobs to run on, and an account state | **No** |
| `GATES-UNOBSERVED` (gate D) | ≥600 executed trades | **No** — but it is *correct* |
| `F240` | wall clock + a live gold feed (mechanism now works: F260/F261) | **No** |

None of these is "unfixed". Two are *decided and working as intended*, and one is
*started and unmet by design*. Collapsing that into a green tick would be the
failure, not the fix.

---

## 1. `CI-GATES-NEVER-RAN` — no runner is ever assigned

**Measured this turn.** Run `44361290444` (`Tests`): 25 jobs, **0 steps executed,
0 jobs with a `runner_name`**. Every workflow triggers correctly on this branch —
a malformed workflow creates no run at all — so the failure is between queueing
and "Set up job".

GitHub's own annotation on the failing check run, read 2026-11-14:

> *"The job was not started because recent account payments have failed or your
> spending limit needs to be increased. Please check the 'Billing & plans'
> section in your settings."*

**CORRECTED 2026-11-19 — a GitHub-hosted runner is NOT the fix here.** The obvious
suggestion was "switch the gates from the self-hosted label to `ubuntu-latest` and
GitHub's free minutes will run them". Measured, and it is wrong:

```
job labels   : ["ubuntu-latest"]        <- already GitHub-hosted
runner_name  : (empty)
steps        : []
annotation   : "The job was not started because recent account payments have
                failed or your spending limit needs to be increased. Please check
                the 'Billing & plans' section in your settings."
```

The failing `Tests` workflow (run `44479870951`, the `Tests` workflow, not
`gates-self-hosted.yml`) already requests `ubuntu-latest` and still never starts.
Its jobs are refused at allocation, before any runner is chosen. The repository is
**private**, so hosted minutes are billable, and the account is billing-blocked.

That matters because it rules out the one workaround worth trying. It is still
true that `gates-self-hosted.yml` wants the `hopefx` label and would queue without
a runner — but that is a second, separate blocker behind the first. Neither is
reachable from a commit.

**Why no commit can close it.** The repository can only decide *what* should run
and *where* it may run. It cannot supply the machine or the payment method.
`docs/runbooks/ci-self-hosted-runner.md` is the pre-written path: it provisions a
self-hosted runner with labels `self-hosted,linux,x64,hopefx`, and
`scripts/ci/runner_preflight.py` checks a candidate box against the runbook's
minimums first — because a 2 vCPU box accepts the job and then times out ninety
minutes later looking like flaky tests.

**What actually helps in the meantime, and is already done.** The gates are the
repository's definition of done, so they were all executed locally:
`python3 scripts/ci/gate_sweep.py` runs every gate and records the result in
`artifacts/gate_sweep_latest.json`, and a probe refuses a STALE sweep by digesting
the gate sources. That is 19 of 21 runnable gates passing, on the record, without
a runner. It is a substitute for the *signal*, not for CI. (Re-measured 2026-11-28 on the merged
tree: trunk's `gate_sweep.py` counts three more gates than the 18 this sentence was written
against, and the sole red one was then gate D. Corrected 2026-12-06: the committed sweep
records a second red gate. The red gates are `gate_d_model_accuracy` and `gate_m_ml_edge`,
and both are red by verdict, not by defect: gate D for the reasons in section 2, gate M because
no model beats the rule baseline on development data — ML accuracy 0.503 against 0.508, Sharpe
-0.03 against 0.50 — which `docs/ai/HANDOVER_2026-12-04.md` section 4.1 records as the correct
answer. Neither gate is to be moved without an ADR. Hosted CI, once it ran, failed the two tests
that still said gate D was the only red one; the tests and this paragraph were corrected, not
the gates.)

**How you close it:** attach a payment method, or register the self-hosted runner.
Then re-measure — `tests/unit/test_the_open_items_need_the_world_not_a_patch.py`
will **fail** and tell you to close this finding. That is by design.

---

## 2. `GATES-UNOBSERVED` — gate D is red, and that is the correct answer

This one is the most important to get right, because the obvious "fix" is to make
it green and that would be a serious regression.

**Gate D's own output, quoted:**

```
[1] active model 'xgb_horizon5_v3' has sharpe_gate_passed=False (sharpe=0.6822, n_trades=752)
[2] active model 'xgb_horizon5_v3' Sharpe=0.6822 < required 1.0
[3] trade evidence is a 'reconstructed_from_oos_probabilities', not a record of
    realised trades. A derivation from the model's own evaluation cannot qualify it
    for live trading, however well its arithmetic reconciles — reconciliation proves
    the ledger is self-consistent, not that anything was executed.
```

**Cause [1] and [2] are already decided.** Owner decision **OD-06 (2026-11-14)**
chose to keep the annualisation factor at 10 and keep the 1.0 threshold:

| convention | Sharpe on this ledger | verdict |
|---|---|---|
| factor 10 (OD-06, current) | **0.6822** | fails 1.0 |
| √252 | 1.0830 | passes |

The convention alone flips the model from unpromotable to promotable **without
the model changing**. OD-06 refused that on the grounds that moving the units and
the threshold separately is how a gate is quietly loosened. That decision is
locked by `tests/unit/test_the_annualisation_convention_cannot_change_silently.py`,
which fails if the factor, the threshold, or their relationship moves, and which
also asserts the two conventions still disagree here — if the model's edge ever
grows enough that both agree, that test fails and says the document must be
updated rather than keep citing OD-06.

So **cause [1]/[2] is not a bug and must not be "fixed".** Gate D's Sharpe
requirement is working exactly as the owner specified.

**Cause [3] cannot be fixed by deriving harder.** It is really the same wall as
F240, and the current evidence file shows how hard the wall is:

```
evidence_kind   : reconstructed_from_oos_probabilities
return_source   : XAUUSD_40Y.csv          <- the historic CSV, not fills
summary.n_trades: 752
note            : RECONSTRUCTION, NOT A RECORD OF FILLS. No order was ever placed.
```

The gate's refusal is precise and correct: a derivation from the model's own
evaluation cannot qualify it for live trading. Producing a *better* derivation
would not help — the gate does not accept any derivation.

**What would turn it green:** ≥600 rows in `trade_evidence.json` with
`evidence_kind: realized_paper_trades`, written by the forward campaign, carrying
this kind of edge. That is F240.

---

## 2b. What the campaign CAN now do (2026-11-19)

The mechanism is complete and measured; only elapsed time and a feed key are
missing. In this cycle the campaign gained, and had pinned by test:

| capability | finding | evidence |
|---|---|---|
| reads a real feed, distinguishing "no key" from "key failed" | F260 | 10 tests |
| turns a bar into a closed trade (it never did) | F261 | 12 tests |
| survives years: atomic state, `--forever`, SIGTERM | F262 | 14 tests |
| exports Gate D's schema and cannot self-certify | F263 | 21 tests |
| single instance, no stale bars, fills cross the spread | F264 | 16 tests |
| end-to-end execution path through a connected broker | F265 | 17 tests |
| records its evidence plane, refuses an unproven one | F268 | 21 tests |

Measured end to end: 22 bars → 3 trades, each held exactly 5 bars, exported, and
consumed by `ml.verify_model.validate_trade_evidence`, which refused them on
`n_trades=3 < required 600` — a refusal on sample size, not on shape. That is the
integration working. With 620 synthetic *state* rows the gate reached its Sharpe
test and refused at 0.6335 while the campaign's own counts were met, and
`qualifies_release` correctly read **False**.

The campaign cannot say "qualified" any more unless the gate says so first.

## 3. `F240` — the forward-paper campaign has observed nothing

**Measured:** 0 trades, 0.000 days. The requirement is 600 trades **and** 30 days.

**CORRECTED 2026-11-18.** When this document was first written the campaign could not
collect evidence in *any* amount of time, and that was a defect, not a world state.
Two P0/P1 findings were hiding behind the "blocked on time" explanation:

- **F260** — `fetch_last_closed_bar` called `manager.get_current_price()`, a method
  `GoldFeedManager` has never had. A bare `except Exception` reported the resulting
  `AttributeError` as "no live feed answered", i.e. as *your missing subscription*.
- **F261** — the campaign appended accepted bars to `observations` and **never wrote
  to `state["trades"]`**. There was no scoring step, no entry and no exit, so
  `trades_recorded` was pinned at 0 for ever.

Both are fixed and pinned by 22 tests. The campaign now reads real OHLCV bars and
turns them into closed trades. So the claim below is now true *and* the mechanism
to satisfy it works — which it did not before.

**Why no commit can close it.** "Prospective" is not a property of the code, it is
a property of the *elapsed time*. The runner is built so it cannot manufacture
evidence — verified by test and by source:

- it refuses a bar not newer than the last one it saw, a bar dated in the future,
  and a bar predating the campaign start;
- with no live feed it records **nothing** rather than borrowing the frozen CSV;
- its day count comes from wall clock, not bar count, so 5,000 bars in two days
  still reports two days.

I could write a script that emits 600 rows. Every invariant above would still
pass, and the result would be worthless, because the number would be a property
of the script rather than of a market observed forward.

**What you need to do, and it is one command.** Full runbook:
`docs/runbooks/forward-paper-campaign.md`.

```bash
export GOLDAPI_IO_KEY='<your key>'      # or any of the five accepted providers

# Prove the feed answers BEFORE starting.
python3 scripts/run_forward_paper_campaign.py --once --dry-run

# Start it. 30s day count, 600 trades, from wall clock.
nohup python3 scripts/run_forward_paper_campaign.py \
    --symbol XAUUSD --interval-seconds 900 \
    >> var/log/forward-paper.log 2>&1 &
```

The blocker in this sandbox was measured, not assumed: egress here reaches only
GitHub and PyPI, so the five feed providers are unreachable and the campaign
correctly recorded zero. On a machine with egress and a key it will collect.

**Expectation to set now, and it is a correction to an earlier figure.** The model
holds one position at a time for a 5-bar horizon, so a daily campaign produces at
most one closed trade per 5 bars — roughly 6 a month, not one a day. 600 trades is
therefore on the order of **8 years of daily bars**, not the 1.5–2 years quoted
earlier in this document. The 30-day condition is met long before the trade count.

Measured on a 22-bar fixture after the F261 fix: 22 bars observed, 3 trades opened
and closed, each held exactly 5 bars — consistent with the 1-in-5 bound.

That is a much worse number than this document first implied, and it is the real
cost of the evidence bar. If it makes the bar look unreachable, that is the honest
conclusion and it is recorded as `EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA`.

---

## What is deliberately *not* done here

- **The gates were not made green by weakening them.** No threshold lowered, no
  derivation substituted, no gate silenced.
- **OD-06 was not reversed.** It is an owner decision and gate D depends on it.
- **No synthetic trade rows were generated.** The one thing that would "close"
  F240 and gate D is also the one thing that would make both meaningless.

## The one decision that is genuinely yours

Not whether to close these — two of them can't be closed and one is already
correct. It is whether to **start the campaign**, which requires a gold-feed key
and a machine that stays up. Everything else is written and waiting for it.

If you want a different evidence bar — fewer trades, or accepting reconstructed
evidence — that is a legitimate owner call, but it should be made explicitly and
recorded as a decision, the way OD-06 was, rather than arrived at by editing a
number until a gate goes green.

---

## Appendix: how a probe lies, and the three ways it happened here

The correction register's probes decide whether a finding is fixed by reading the
target source. That makes them measurements, and measurements fail in specific
ways. Three distinct failures cost real time in this work:

**1. A probe whose own text forbids the action it demands.**
`_p_csv_audit` returned OPEN while the raw dataset failed its audit — but the same
entry documented that the raw file *must not be repaired in place*, so the freeze
stays reproducible. The probe demanded the one action its rationale forbade. It
was re-pointed at the file that actually trains.

**2. A probe that can only be satisfied by a harmful change.**
The F61 probe matched `AsyncOANDAConnector = OANDABroker` and reported PARTIAL
whenever the alias existed. The only way to reach FIXED was to delete the alias —
which `core/startup_factories.py` imports by name, so "fixing" the finding would
break startup.

**3. A probe that looks for a message the source *splits across string literals*.**
Python wraps long messages over adjacent literals, so a sentence like
`"no venue proof is attached"` never appears as one substring in the file that
raises it, even when the guard is present. Three probes were wrong this way in one
session — F268, F269, and an earlier one — each reporting OPEN against a module
that already refused the thing.

The rule that follows: **assert the condition that decides behaviour, not the
wording of the message it raises.** An `if` expression is a fact. A sentence is a
copy of a fact that drifts.

F271 is the register checking itself for pattern 3. It scans its own probe bodies
for the known split sentences — and keeps the list at module level specifically
because a probe that listed them would match its own list, which happened first.

---

## Appendix: how a probe lies, and the three ways it happened here

The correction register's probes decide whether a finding is fixed by reading the
target source. That makes them measurements, and measurements fail in specific
ways. Three distinct failures cost real time in this work:

**1. A probe whose own text forbids the action it demands.**
`_p_csv_audit` returned OPEN while the raw dataset failed its audit — but the same
entry documented that the raw file must not be repaired in place, so the freeze
stays reproducible. The probe demanded the one action its rationale forbade. It
was re-pointed at the file that actually trains.

**2. A probe that can only be satisfied by a harmful change.**
The F61 probe matched `AsyncOANDAConnector = OANDABroker` and reported PARTIAL
whenever the alias existed. The only way to reach FIXED was to delete the alias —
which `core/startup_factories.py` imports by name, so "fixing" the finding would
break startup.

**3. A probe that looks for a message the source splits across literals.**
Python wraps long messages over adjacent string literals, so a sentence like
`"no venue proof is attached"` never appears as one substring in the file that
raises it, even when the guard is present. Three probes were wrong this way in one
session — F268, F269, and an earlier one — each reporting OPEN against a module
that already refused the thing.

The rule that follows: **assert the condition that decides behaviour, not the
wording of the message it raises.** An `if` expression is a fact. A sentence is a
copy of a fact that drifts.

F271 is the register checking itself for pattern 3. It scans its own probe bodies
for the known split sentences, and keeps that list at module level specifically
because a probe listing them would match its own list — which happened on the
first attempt.

**4. A probe that passes by absence.**
`_function_source` returns an empty string when the named function is not in the
file — the correct contract, because a probe should report what it could not read.
But `_p_f260` scoped to `fetch_last_closed_bar` and then asserted that two banned
tokens were absent from the result. After F269 deleted that dead function, the
result was empty; an empty string contains neither token; the guard reported clean.
It would have gone on reporting clean forever, and the rule it guards — the forward
campaign must never read the frozen CSV — would have had no check at all.

The rule that follows: **a scoped search must distinguish "nothing banned found"
from "nothing searched".** These are different facts, and only one of them is good
news. Every probe in this register that scopes to a named function now returns OPEN
when the source comes back empty.

Note that pattern 4 is what pattern 3 becomes once the code moves. A probe that
pins a message breaks when the message is reworded; a probe that pins a function
breaks when the function is deleted. Both fail loudly *if* their own subject still
exists, and both pass silently when it does not.
