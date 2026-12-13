# PRE-REGISTRATION: gold (XAUUSD) overnight versus US-hours session test, 2026-12-12

Research only. Nothing here may be registered, promoted, approved or activated, or written into
`ml/saved_models` or any registry. No gate, threshold, kill switch or registry changes. This study
has **not been run**. The order is fixed: this file is committed first; a runner is written and
committed second; the runner is run once; results are appended below a separator, and nothing
above the separator changes afterwards. The sha256 of this file is recorded in every ledger entry
the run makes (`prereg_sha256`).

**No data was opened to write this file.** The source file named in section 1 is not in this clone
(it was removed from git by owner decision and lives in the owner's local data directory). Nothing
in sections 1-7 was chosen after looking at gold session returns. The hypothesis comes from the
literature in section 9, not from this repository's data.

## 0. Sealed window

The frozen test window starting **2024-07-10 00:00 UTC stays sealed.** All bars are read only
through `ml.benchmark.data.load_h1("XAUUSD")` with its default `end`, which cuts at
`FROZEN_TEST_START` before anything else touches the frame. The runner must not pass `end` or
`owner_gate_c_approval`. Any session whose exit bar falls on or after the seal is dropped. **No
result here comes from the sealed window, and this study does not open it.**

## 1. Data

* **Source:** the approved Dukascopy XAUUSD H1 export (`data/approved_sources/manifest.json`, entry
  `XAUUSD` / `H1`), read from `data/approved_sources/raw/XAUUSD_H1_raw.csv`.
* **Integrity check, before any return is computed:** the sha256 of the raw file must equal the
  manifest's `raw_sha256` `79d4f0ff54487bdc619d44f3d73e72b441646d957200402dfae564b66a902e23`. If it
  differs, or the file is missing, **every trial is UNMEASURED** (p = 1), the reason is recorded, and
  no other source is substituted. The run records `H1Bars.sha256` of the bars actually returned.
* **Timestamps:** bar-open, UTC (as `load_h1` returns them). Session boundaries in section 2 are in
  New York local time (`America/New_York`, so US daylight-saving changes are followed) and converted
  to UTC per date.
* **Price side:** the export does not say whether its bars are bid, ask or mid. Returns are
  open-to-open on the same side, so a constant spread cancels; a spread that changes by hour does
  not, which is why section 4 charges costs and stresses them.
* **No other source is used in any trial.** The `bunqi/OANDA_XAUUSD_Gold` mirror (licence NEEDS
  REVIEW) is not used.
* **Sample:** NY trading dates D from the first date with a complete night session after
  2015-01-02 to the last date whose day session ends before the seal (expected 2024-07-09; the night
  session that starts 2024-07-09 18:00 NY ends after the seal and is dropped).

## 2. Sessions (fixed now)

For each NY trading date D (Monday to Friday):

| name | entry | exit | notes |
|---|---|---|---|
| **NIGHT(D)** | open of the bar stamped 18:00 NY on the previous trading evening (Sunday 18:00 NY for a Monday) | open of the bar stamped 08:00 NY on D | covers Asia and Europe |
| **DAY(D)** | open of the bar stamped 08:00 NY on D | open of the bar stamped 17:00 NY on D | US hours, as in the 2026 session note cited in section 9 |
| (excluded) | 17:00 NY | 18:00 NY | daily break and rollover hour, where spreads are widest; never held |

* Session return: r = log(exit price / entry price).
* **Missing bar rule:** if the bar stamped exactly at an entry or exit time is missing, that session
  is **skipped** (flat, no cost charged). The count of skipped sessions is reported per session type.
  No bar is interpolated or shifted.
* No position is ever held through the 17:00 NY rollover or over a weekend, so no financing (swap)
  is charged.
* Holidays: a date with no bars is simply absent. A shortened session is used only if both its
  entry and exit bars exist.

## 3. Rules (no fitting, no parameters chosen from data)

| ID | rule | position per session | units traded per date |
|---|---|---|---|
| **R-A** | long NIGHT, flat DAY | +1 in NIGHT, 0 in DAY | 2 (enter and exit once) |
| **R-B** | long NIGHT, short DAY | +1 in NIGHT, -1 in DAY | 4 (in +1, switch to -1, out) |
| **R-C** | flat NIGHT, short DAY | 0 in NIGHT, -1 in DAY | 2 |

Daily P&L of a rule on date D = sum of (position x session return) over that date's sessions, minus
costs (section 4). A skipped session contributes 0 return and 0 cost; if one leg of R-B is skipped,
the other leg is still traded as a stand-alone round trip.

Reported baselines (not trials): **buy-and-hold** (position +1 always, close-to-close at 17:00 NY,
no cost), and the gross (zero-cost) version of each rule.

## 4. Costs

* **Primary cost: 4.1 bp per round trip** (2.05 bp per unit of absolute position change). Source: the
  paper broker's measured cost, `ml/saved_models/paper_evidence.json`,
  `summary.measured_cost_bps_per_trade` = 4.106 bp per opened-and-closed trade, fill against mid,
  82 trades, recorded 2026-11-18. This is a simulator's slippage model, not a real venue, and the
  study says so wherever a net figure is reported. Per date: R-A 4.1 bp, R-B 8.2 bp, R-C 4.1 bp.
* **Stress cost: 6.0 bp per round trip** (3.0 bp per unit). Per date: R-A 6.0 bp, R-B 12.0 bp, R-C 6.0 bp.
* Also reported (descriptive): each rule's **break-even cost**, the per-round-trip cost at which its
  mean net daily return is zero.
* Real spreads by hour are unmeasured. A pass here is not a claim about any venue's costs.

## 5. Trials and tests (family of 3)

| ID | H1 (one-sided) | test series |
|---|---|---|
| **T1** | R-A earns a positive mean daily return net of the primary cost | daily net returns of R-A |
| **T2** | R-B earns a positive mean daily return net of the primary cost | daily net returns of R-B |
| **T3** | R-C earns a positive mean daily return net of the primary cost | daily net returns of R-C |

* **p-value:** `ml.validation.block_bootstrap.date_block_bootstrap` of the mean daily net return,
  block 20 dates, 2,000 resamples, seed 42, one-sided (H0: mean <= 0).
* **Multiple testing:** `ml.validation.multiple_testing.holm_adjust` over T1-T3. A trial recorded
  UNMEASURED enters Holm with p = 1.
* **Deflated Sharpe:** `ml.validation.trial_ledger.ledger_dsr` on
  `docs/audit/evidence/gate_m_trials.jsonl`, N = every distinct trial in the ledger after this run
  appends T1-T3 (`trial_ledger.append`, config-hash dedup), computed on the trial's own daily net
  returns.

### Pass rule (all five, per trial; fixed now)

1. Holm-adjusted p < 0.05 in the family of 3, at the **primary** cost;
2. DSR > 0.95 with the ledger-wide N, at the primary cost;
3. at the **stress** cost (6 bp), the mean daily net return is still positive and its raw one-sided
   bootstrap p is < 0.05 (no Holm on this check; it is a robustness condition, not a new trial);
4. the mean daily net return at the primary cost is positive in **both halves** of the sample,
   split at the median date of the scored dates;
5. the annualised net Sharpe (x sqrt(252)) at the primary cost is **higher than buy-and-hold's**
   over the same dates. Reported with its difference; no separate test.

A trial that meets all five is a **"propose to owner"** result on development data, not an edge.
Confirmation needs either the sealed window (Gate C, the owner's decision, not this study's) or a
forward window declared in advance (data after 2026-12-12). A pass also does not satisfy Gate M,
which is a separate check on a model and is unchanged by this study.

## 6. Power, stated before any data is read

Assumptions (not measured on this data): standard deviation of a single gold session return of
about 0.7% per date, about 2,350 scored dates, little serial correlation.

* Standard error of a mean daily return: about 0.7% / sqrt(2,350) = **1.4 bp**.
* Minimum detectable **net** mean at 80% power, one-sided, Holm worst case alpha = 0.05/3:
  (2.13 + 0.84) x 1.4 = **about 4.2 bp per date**.
* So R-A must earn about **8.3 bp per date gross** (4.1 bp cost + 4.2 bp) to have an 80% chance of
  passing condition 1, which is about 21% a year. R-B pays 8.2 bp a date and its daily return has about twice the variance of one
  session, so it needs a NIGHT-minus-DAY spread of about 14 bp per date (8.2 bp cost + about 6 bp).

**This is a demanding test.** If the true overnight drift is a few bp a day, as is plausible, the
study is likely to fail condition 1 even if the effect is real. Consequences, declared now: a
non-pass is **not** evidence that the session effect does not exist; results are reported as effect
sizes with 95% bootstrap intervals, and only an interval whose upper end lies below a stated size
counts as evidence against that size. The runner recomputes this power figure from the realised
session standard deviation and reports it next to the results; that recomputation does not change
any rule above.

## 7. Descriptive outputs (no test, no pass/fail, not in the Holm family)

* Gross mean, standard deviation and 95% bootstrap interval of NIGHT and DAY returns, and of
  NIGHT minus DAY.
* Split of NIGHT into ASIA (18:00 NY to 03:00 NY) and EUROPE (03:00 NY to 08:00 NY), gross only.
* By calendar year: gross NIGHT and DAY means, and the net P&L of each rule.
* **By volatility regime** (the link to the planned volatility-regime study): each date is put in a
  tercile of trailing 22-date close-to-close realised volatility known at the date's 18:00 NY entry,
  with tercile cut-offs from an expanding window of past values only (first 252 dates are burn-in
  and are not assigned). Gross NIGHT and DAY means per tercile. Descriptive only; no tercile is
  chosen or tested.
* Skipped-session counts, turnover, maximum drawdown and 97.5% expected shortfall of each rule.

Any idea taken from these outputs (for example "trade only in high volatility") is a **new**
hypothesis that needs its own pre-registration and data it was not drawn from.

## 8. What would make the result invalid

* The raw-file hash differs from the manifest (all trials UNMEASURED, section 1).
* Any bar at or after 2024-07-10 00:00 UTC enters any computation.
* Any change above the separator after the run, or a second run whose results are reported instead
  of the first. A crash before results are written may be fixed and re-run; it must be disclosed,
  and every number from a partial run must be shown to match the full run.
* Session times, rules, costs, tests or pass conditions changed after any session return was seen.

## 9. Literature behind the hypothesis

* Blose, Gondhalekar and Kort (2018), "Overnight versus day returns in gold and gold related
  assets", Journal of Economics and Finance 42(3), 526-549. Abstract read at source on 2026-12-12
  (RePEc record): positive overnight and negative daytime returns in COMEX front-month futures, the
  London fix, gold miners and gold funds; the authors report it survives transaction costs. Full
  text not read.
* FOREX.com / StoneX market note, "Gold Outlook: Asia Buys the Dip, US Hammers the Rip",
  2026-11-15, read at source on 2026-12-12: on hourly data, 2026 year to date Asia +3.4%, Europe
  -0.9%, US hours -28.1%. This is a broker's commentary on data inside the sealed window. It
  motivated nothing in sections 1-8 beyond the choice of the US-hours window, and it is not evidence.
* Prior repository results that bound expectations: the 2026-12-06 H1 study found a one-bar reversal
  that is statistically real and loses money at 2 bp per unit of turnover
  (`scripts/research/gold_model_2026_12_06/RESULTS.md`). This study trades two to four units a day,
  not one per hour.

---

## Results

Not run. Results are appended below this line by the run, and nothing above the separator changes.

### Run of 2026-12-13 (commit f714fcca, `run_session_test.py`, PREREG + AMENDMENT_1 + AMENDMENT_2)

Run once, by the owner's main cloud session, on the hourly bid file named in Amendment 1. Every
integrity check passed before any return was computed: file sha256 `15fee08a14f83f477ba478da…`,
50,392 rows, last bar 2024-07-09 23:00 UTC (sealed window untouched), most-missing NY hour 17:00
(1,736 of the weekday dates). 2,198 scored dates, 2016-01-04 to 2024-07-09; NIGHT skipped on 0.05% and
DAY on 3.0% of dates, so the coverage rule did not trigger. No trades; nothing registered or promoted.

| trial | rule | net bp/date at 4.1 bp | gross bp/date | Holm p | DSR (used) | net at 6 bp | Sharpe (ann., net) | break-even bp/RT | units/date | verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| T1 | R-A long NIGHT | +0.10 | +4.20 | 1.00 | 0.011 | -1.80 | 0.03 | 4.20 | 2.00 | FAIL |
| T2 | R-B long NIGHT, short DAY | -2.11 | +5.96 | 1.00 | 0.0002 | -5.86 | -0.39 | 3.03 | 3.94 | FAIL |
| T3 | R-C short DAY | -2.29 | +1.81 | 1.00 | 0.0001 | -4.19 | -0.53 | 1.81 | 2.00 | FAIL |

All five pass conditions fail for all three trials. Buy-and-hold over the same span: +3.2 bp/date, Sharpe 0.58.

Descriptive, gross: NIGHT +4.2 bp/date (95% CI 2.0 to 6.0), DAY -1.8 bp (-4.8 to +0.9), NIGHT minus DAY
+6.0 bp (2.7 to 9.2). The overnight premium is present in this sample but no larger than the 4.1 bp round
trip, so costs erase it. Realised session sd 61.8 bp; minimum detectable net mean at 80% power 3.9 bp/date.

Trial count: the run appended T1-T3 (ledger chain verifies, 75 distinct trials on this branch). The run's
cross-branch check saw only this branch (union N 75) because the other branches were not fetched in that
session. Rechecked afterwards from summary moments with every fetched branch (union N 86): DSR 0.003,
0.00003 and 0.00001, lower still. The verdict does not depend on it.
