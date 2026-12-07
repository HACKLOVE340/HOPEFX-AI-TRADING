# Edge diagnosis, 2026-12-04

> **Development rows only (before 2024-07-10).** Nothing here was trained or registered, no gate
> was changed, and Gate M stays RED (owner decision 2026-12-04, MASTER_OUTSTANDING §A28.1). This
> is a diagnosis of why no direction model has an edge and what to try next. It makes no profit
> claim. Binding owner decisions for this report: directive 66 (Gate C closed until a
> pre-registered candidate exists), directive 67 (volatility first; direction only as a
> pre-registered experiment), §A28.7 (no data source decided; brokers execution-only).

**Evidence.** `docs/audit/evidence/edge-diagnosis-2026-12-04.json`, produced by
`python scripts/edge_diagnosis.py --out <file>` from (a) the committed benchmark run
`ml-benchmark-direction-2026-11-29.json` (126 trials, `frozen_test_read: false`, every OOS window
ends 2024-07-08) and (b) the committed BTCUSD/ETHUSD H1 history loaded with the frozen-split cutoff.
`pytest --noconftest tests/unit/test_edge_diagnosis.py`.

**Disclosure carried forward.** The RL results of 2026-11-08 (numpy PPO, seeds 0/1/2: -6.34%,
+3.66%, +0.01%) were scored inside the frozen split (disclosed 2026-11-29). They are not evidence
of anything here and are not used.

## 1. Power: what the direction tests could have detected

Per unit, the OOS sample is about 1,900 days (FX, XAUUSD), 2,400-2,700 (crypto) and 17,860 pooled.
At h=5 the labels overlap, so the effective sample is about n/5. The smallest accuracy gain over the
always-majority floor detectable with 80% power at one-sided alpha 0.05 (`ai/evals/eval_power.py`,
normal approximation):

| Unit | n (h=1) | Detectable gain h=1 | with Holm over 36 | Detectable gain h=5 | with Holm |
|---|---:|---:|---:|---:|---:|
| one FX symbol or XAUUSD | ~1,920 | 2.8 pts | 4.4 pts | 6.3 pts | 9.7 pts |
| BTCUSD | 2,722 | 2.4 pts | 3.7 pts | 5.3 pts | 8.2 pts |
| POOLED | 17,860 | 0.9 pts | 1.4 pts | 2.1 pts | 3.2 pts |

A daily direction edge, if one exists, is plausibly 1-2 points of hit rate. **Per symbol, the
current design cannot see an edge that small; only the pooled unit at h=1 can.** At h=5 even the
pooled test needs about 3 points. These are optimistic (normal approximation, no serial correlation
beyond the label overlap).

What was observed: no direction trial passes. 29 of 36 candidates are *below* the majority
baseline, 6 above and 1 equal. **The one unit with enough power was tested and found nothing:**
POOLED h=1 logistic 0.5086 and HGB 0.5098 against a majority rate of 0.5158 (both below it, both
FAIL). So with the current features there is no pooled 1-2 point daily edge to find either.
Two correlated results are above the floor on one symbol: ETHUSD h=1 logistic 0.5367 vs 0.5147
(AUC 95% lower bound 0.522) and HGB 0.5301 (lower bound 0.507). Both FAIL for two reasons recorded
in the evidence: the bootstrap CI of the accuracy improvement includes 0, and Holm p = 1. Selected
after the fact from 36, they are not a candidate.

## 2. Target choice: volatility is predictable here, direction is not

HAR beats persistence for volatility on **every** unit at both horizons (18 of 18 PASS after Holm),
with R² relative to persistence of 0.29-0.40 at h=1 and 0.47-0.60 at h=5 (e.g. XAUUSD 0.40 / 0.56,
BTCUSD 0.29 / 0.49, POOLED 0.32 / 0.51). Regime and adverse-move targets pass nowhere. Direction
passes nowhere. This matches directive 67: the measured, usable target is volatility, for sizing
and risk, not direction.

## 3. Information content of daily returns (BTCUSD, ETHUSD, development rows)

| | BTCUSD (3,271 days, 2015-07-21 to 2024-07-09) | ETHUSD (2,958 days, 2016-05-25 to 2024-07-09) |
|---|---|---|
| ACF of returns, lags 1-5 | -0.053, 0.040, 0.010, 0.012, 0.030 | -0.048, 0.043, 0.018, 0.019, 0.023 |
| 95% noise band | ±0.034 | ±0.036 |
| Ljung-Box Q(10), returns (5% critical 18.3) | 23.9 | 28.8 |
| ACF of \|returns\|, lags 1-5 | 0.20, 0.15, 0.13, 0.17, 0.17 | 0.23, 0.18, 0.17, 0.18, 0.16 |
| Ljung-Box Q(10), \|returns\| | 734 | 720 |

Returns carry a small, statistically detectable linear dependence (lag-1 reversal of about 5%), but
it is about 30 times weaker, by Q, than the dependence in absolute returns. The data say the same as
§2: magnitude is forecastable, sign barely. A lag-1 autocorrelation of -0.05 is worth roughly a 1.6
point hit-rate edge at best (arcsine rule: P = 0.5 + arcsin(0.05)/π ≈ 0.516) before costs. FX and
XAUUSD were not measured here (their history is local-only Dukascopy data, which this report did not
read); that cell is **unmeasured**.

## 4. Costs and meta-labelling

A ±1 daily call with hit rate p on returns of mean size m earns (2p-1)·m before a round-trip cost c,
so it breaks even at p = 0.5 + c/(2m). Measured m: BTCUSD 2.45%, ETHUSD 3.44% per day. For
**assumed** round-trip costs (not measured costs of any venue):

| Assumed cost | BTCUSD break-even hit rate | ETHUSD |
|---:|---:|---:|
| 2 bps | 0.504 | 0.503 |
| 5 bps | 0.510 | 0.507 |
| 10 bps | 0.520 | 0.515 |

Crypto's large daily moves make costs small relative to m. For gold and FX, m is several times
smaller, so the break-even rises accordingly; with no measured m or cost for them here, their
break-even is **unmeasured**.

**Meta-labelling** (a secondary model deciding whether to act on a primary signal) only helps when
the primary signal has some edge to filter. No primary direction signal has one (§1), so
meta-labelling is premature for direction. The place it can work now is sizing: the HAR volatility
forecast already has measured skill (§2) and can scale exposure without any direction claim.

## 5. Ranked experiment plan (pre-registered criteria; nothing here is approved to run)

Each item names its trial count so the multiple-testing family is fixed before anything runs. All
run on development rows unless marked **needs owner approval (Gate C)**. Directive 66: the frozen
split is given once, to one named candidate whose criteria were written first.

1. **Volatility-targeted sizing (directive 67, first).** Candidate: HAR h=1 forecast scaling a
   fixed-risk position; baseline: fixed size and EWMA. Trials: 8 symbols + pooled = 9, one
   candidate. Success: VaR-exception rate within the Kupiec 95% band AND lower realised-vol error
   (QLIKE) than EWMA, Holm over 9. Development rows only; then the single best becomes the Gate C
   candidate — **its frozen-split evaluation needs owner approval (Gate C)**.
2. **Pooled direction at h=1 with NEW information, pre-registered.** The pooled h=1 test with the
   existing features has already run and failed (§1), so repeating it is not an experiment. Only a
   change of information qualifies: e.g. the volatility forecast and cross-asset features as
   inputs. Trials: 1 model, pooled only. Success: accuracy above the always-majority floor by more
   than 1.4 points AND AUC 95% lower bound above 0.5, purged walk-forward on development rows.
   **Its development rows are the ones already used for the 2026-11-29 run; a clean test needs the
   frozen split, so its evaluation needs owner approval (Gate C)**, and per directive 66 only one
   candidate gets it.
3. **ETHUSD h=1 replication.** No unused development window remains (the benchmark OOS already runs
   to 2024-07-08), so it can only be replicated on the frozen split or on new data after it.
   **Needs owner approval (Gate C)**; it competes with items 1 and 2 for the single Gate C use, and
   should not win it, being selected after the fact.
4. **Lower-timeframe information test.** Blocked: needs the licensed minute/tick source the owner
   has not chosen (§A28.2, §A28.7). No trials until a source is decided; then Ljung-Box and ACF as
   in §3 at H1 before any model.
5. **Measured costs per venue.** Needed before any direction claim for gold or FX; blocked on the
   execution venue's cost data (brokers are execution-only; this is execution cost, not data).

Not proposed: more model classes on per-symbol direction (cannot detect the plausible edge size),
RL policies (the only results were frozen-split leaks), and any weakening of Gate M.

## Not verified

* The power figures are normal approximations; the correlation between candidates in one family
  is ignored.
* FX and XAUUSD information content and costs: unmeasured (§3, §4).
* The 2026-11-29 benchmark run is taken as recorded; it was re-run for BTC/ETH only on 2026-12-04
  (feature set v2, see `ML_BENCHMARK.md`), where only volatility numbers moved.
