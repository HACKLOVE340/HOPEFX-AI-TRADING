# PRE-REGISTRATION: gold FOMC and CPI sizing on hourly bars (new trials H1, H2), 2026-12-13

Research only. Same limits as `PREREG.md` in this directory: nothing is registered, promoted or
switched on, and no risk setting changes. **Not run.** Order: this file is committed first, then the
runner (`run_h1_gold.py`), then one run, then results below the separator. The sha256 of this file
goes into every ledger entry the run makes.

## Why this exists, and what was already seen

The daily study in `PREREG.md` (trials T1-T4, run once on 2026-12-13) found that the gold daily file's
bars do not line up with 14:00 ET: gold looked calmer on FOMC bars (sd ratio 0.67) than on the bar after
(1.51). T1 and T2 were therefore flagged invalid. **The author of this file has seen those daily
results**, including T2's positive ΔSR (+0.13, Holm p 0.25). The event windows below are fixed by the
release times, not by any of those results, and no hourly gold bar has been opened to write this file.
These are new trials: they are appended to the ledger and count toward N, whatever their result.

Owner instruction: run research without asking (standing instruction, 2026-12-13); the owner's yes on
the voice call covers the Fed and CPI sizing test.

## 0. Sealed window

Bars are read only through `ml.benchmark.data.load_h1("XAUUSD")` with its default `end`, which cuts
at 2024-07-10 00:00 UTC before anything else. The runner never passes `end` or
`owner_gate_c_approval`. Any date whose bars would reach the seal is dropped.

## 1. Data

* The hourly **bid** XAUUSD file the 2026-12-13 session test used
  (`scripts/research/gold_session_2026_12_12/AMENDMENT_1.md`): built from the Hugging Face copy of
  Dukascopy ticks, `Henrik404/dukascopy-ticks` @ `5b39dfc0…` (licence **NEEDS REVIEW**), at
  `data/approved_sources/raw/XAUUSD_H1_raw.csv`, outside git.
* **Integrity checks before anything else:** file sha256 begins `15fee08a14f83f47`; 50,392 rows read;
  every timestamp on a whole UTC hour; no bar at or after the seal. Any failure: the runner stops,
  writes nothing to the ledger, and that is not a run.
* This file is **not in this clone**. If the runner cannot find it, it stops with that reason.
* Timestamps are treated as bar-open UTC and converted to New York time per date.

## 2. Alignment gate (volatility only; decides whether the trials can run at all)

Run after the integrity checks and **before any strategy return is computed**. Uses only absolute
one-bar returns |log(close/open)| on the event dates in `events.json` (sha256 `84d07f7b…`):

* **CPI:** the median |r| of the bar stamped 08:00 NY on CPI dates must be **at least 2.0 times** the
  median |r| of the bar stamped 07:00 NY on the same dates. (CPI is released at 08:30 ET, inside the
  08:00 bar if bars are stamped at their open, inside the 09:00 bar if stamped at their close.)
* **FOMC:** the median |r| of the bar stamped 14:00 NY on FOMC dates must be **at least 2.0 times**
  that of the bar stamped 13:00 NY. (The statement is released at 14:00 ET.)

If either check fails, the file's hours do not line up with the release times: **both trials are
UNMEASURED, nothing is appended to the ledger, and no shifted version is tried.** The two ratios are
reported either way.

## 3. Daily books and rules

For each NY trading date D from 2016-01-04 to the last date before the seal:

* **Base B (long 1 unit):** log(close of the 16:00 NY bar on D / close of the 16:00 NY bar on the
  previous trading date), as in that session test's buy-and-hold (Amendment 2 there). A date missing
  either bar is dropped.
* **Event windows on D:** CPI window = open of the 08:00 NY bar to close of the 09:00 NY bar; FOMC window
  = open of the 14:00 NY bar to close of the 15:00 NY bar (it covers the 14:30 press conference).
  w = log(window close / window open). A window with any of its bars missing is skipped (no change,
  no cost).
* **FLAT (trial H1):** daily return = B − w for each window on D (exposure 0 during the window).
* **DOUBLE (trial H2):** daily return = B + w for each window on D (exposure 2 during the window).
* **Costs:** each window taken costs one round trip of one unit, charged on D: primary **4.1 bp**
  (ADR 0077, paper simulator's measured cost, not a real venue), stress **6.0 bp**. A date with both a
  CPI and an FOMC window pays two.

## 4. Tests and pass rule (family of 2; same as `PREREG.md` section 4)

* ΔSR = annualised Sharpe (×sqrt(252)) of the sized daily series minus base B's, over the same dates.
* One-sided p from a paired moving-block bootstrap over dates: block 20, 2,000 resamples, seed 42,
  p = (1 + #{ΔSR* <= 0}) / 2001. Holm over H1-H2.
* DSR (`ml.validation.selection_bias.deflated_sharpe`, autocorrelation adjusted) on the sized series at
  the primary cost, N and trial-Sharpe variance from the union of distinct ledger configurations on this
  branch and every fetched `origin/*` branch after this run appends H1-H2.

Pass (all five, per trial): (1) Holm p < 0.05; (2) DSR > 0.95; (3) at 6 bp, ΔSR > 0 with raw p < 0.05;
(4) ΔSR > 0 in both halves split at the median date; (5) maximum drawdown of cumulative net log return
no deeper than base B's. A pass is "propose to owner" on development data only, not an edge or a switch.

## 5. Power

About 165 CPI and FOMC windows. With a two-hour event-window sd of about 0.5% (assumed), the standard
error of the mean window return is about 4 bp; detecting it at Holm alpha 0.025 and 80% power needs a
mean window return near (1.96 + 0.84) × 4 ≈ **11 bp** above or below zero, net of the 4.1 bp cost.
A non-pass is not evidence that no effect exists.

## 6. Invalid if

A bar at or after the seal is used; anything above the separator changes after the run; a second run
is reported instead of the first; windows, rules, costs or tests change after a strategy return is seen.

---

## Results

Run once on 2026-12-13 at 22:06 UTC from commit 37b016fb, in the session that holds the hourly file
(commit ce14bb43). Full numbers are in RESULTS_H1_GOLD.json; nothing above the separator changed.

**Both trials FAIL.** No condition of the pass rule is met by either.

Input: the approved hourly file (sha256 15fee08a…, 50,392 rows), first bar 2016-01-03 23:00 UTC, last
bar 2024-07-09 23:00 UTC; no bar at or after the seal. 2,132 trading dates and 167 event windows.

Alignment gate: passed. The CPI 08:00 NY bar's median move is 30.8 bp against 6.9 bp for the 07:00 bar
(4.45x, n = 100); the FOMC 14:00 NY bar's is 46.4 bp against 6.4 bp for the 13:00 bar (7.21x, n = 67).
Both clear the 2.0x threshold, so the hourly file does line up with the release times.

| | H1 FLAT | H2 DOUBLE |
|---|---|---|
| Sharpe, base (annualised) | 0.67 | 0.67 |
| Sharpe, sized, 4.1 bp | 0.45 | 0.73 |
| ΔSR at 4.1 bp (95% CI) | −0.22 (−0.37 to −0.06) | +0.06 (−0.08 to +0.20) |
| raw p / Holm p | 0.997 / 0.997 | 0.199 / 0.398 |
| ΔSR at 6.0 bp stress (p) | −0.25 (0.999) | +0.04 (0.313) |
| ΔSR gross, no cost (p) | −0.16 (0.980) | +0.11 (0.053) |
| ΔSR first half / second half | −0.11 / −0.32 | −0.05 / +0.16 |
| Max drawdown sized / base | −35.2% / −24.0% | −24.1% / −24.0% |
| Deflated Sharpe (N) | 0.12 (82) | 0.36 (82) |

Reading. Gold does move hard in the release hour (the gate), and on dates with a window the window return averages
+12.5 bp, so stepping out (H1) gives up return and Sharpe in both halves. Doubling exposure (H2) adds
a small Sharpe gain that is not distinguishable from zero after costs, reverses sign between halves,
and makes drawdown slightly deeper (−24.14% against −24.03%), so it fails conditions 1 to 5.

Trial count. The run counted N = 82 distinct trials across the branches its clone had fetched (74 on
this branch). A fetch of every branch on GitHub at 22:15 UTC counts 92. The deflated Sharpe falls as
N rises, so the 82-trial figures above overstate both trials; the verdicts cannot change. Both trials
are appended to the Gate M ledger (chain verifies) and count toward N from here on.

Nothing is registered, promoted or enabled, and no risk setting changes.
