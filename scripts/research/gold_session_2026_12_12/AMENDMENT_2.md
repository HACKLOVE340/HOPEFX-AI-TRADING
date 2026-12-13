# AMENDMENT 2 to the gold overnight versus US-hours pre-registration (2026-12-13)

Status: **AMENDMENT, written and committed before any session return was computed**, after
Amendment 1 and before the runner was run on real data. Same author and authority as Amendment 1.
`PREREG.md` and `AMENDMENT_1.md` are not edited; the runner records the sha256 of this file too.

**No gold data was opened to write this file.** The problem below was found by running the
runner on synthetic bars and from row-count arithmetic on the 21-asset study's record.

## 1. The problem

`PREREG.md` section 2 exits the DAY session (and marks buy-and-hold) at "the open of the bar stamped
17:00 NY". Spot gold stops trading for its daily break from 17:00 to 18:00 New York time, so a
tick-built hourly file has **no bar stamped 17:00 NY** on most days. The record of the input file
agrees: XAUUSD has 50,392 hourly rows from 2016-01-03 to 2024-07-09, about 2,750 fewer than EURUSD
(53,149) over the same span, which is about one missing hour per trading day. Under the missing-bar
rule, almost every DAY session would be skipped, so R-B would trade only its NIGHT leg and R-C would
barely trade. That would test something other than what was registered.

## 2. The change

* **DAY exit and the buy-and-hold mark:** the **close of the bar stamped 16:00 NY** (the last price
  before the 17:00 NY break) instead of the open of the 17:00 NY bar. Every other session time is
  unchanged: NIGHT entry is the open of the 18:00 NY bar, NIGHT exit and DAY entry are the open of the
  08:00 NY bar, the ASIA/EUROPE split is at the open of the 03:00 NY bar. The missing-bar rule is
  unchanged: if the 16:00 NY bar is missing, the DAY session is skipped.
* All prices are bid (Amendment 1), so mixing a bar close at 16:59 with bar opens does not mix sides.

## 3. New checks, from timestamps only, before any return is computed

1. **Break hour.** Over weekdays in the sample, the runner counts, for each New York clock hour, how
   many dates have no bar stamped at that hour. If the hour with the most missing bars is **not
   17:00 NY**, the runner stops before any return: the break hour or the bar-label convention (open
   versus close) is not what this amendment assumes, and a further amendment is needed.
2. **Coverage.** If more than **25%** of the scored dates skip their NIGHT session, or more than 25%
   skip their DAY session, every trial is reported **UNMEASURED** (p = 1 in Holm) instead of being
   scored on a thin, possibly biased subset. The ledger is still appended for trials that have
   returns, as the ledger counts trials run.

## 4. Unchanged

Everything else in `PREREG.md` and `AMENDMENT_1.md`: rules, costs (4.1 bp per round trip primary,
6.0 bp stress), tests, the five pass conditions, the lower-of-two DSR rule, one run only.
