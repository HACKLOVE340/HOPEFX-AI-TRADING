# Round 5: universe, B5 rerun, trend-signal ML lane (2026-11-30)

Status: **PRE-REGISTRATION** for B5b, committed before it runs. Rules unchanged (development data only,
before 2024-07-10; Gate M ledger; gates unchanged).

## 1. Universe sources checked (licence first)

| host / source | terms as read | result |
|---|---|---|
| huggingface.co `bunqi/OANDA_*` CFD mirrors: SPX500, US2000, DE30, UK100, EU50, US 2Y/10Y/30Y T-note/bond, WTI, Brent, natgas, copper | no licence on any card; OANDA-derived; covered by the owner's named HF trading-mirror exception (HF mirrors only) | H1 fetched, months before 2024-07 only, pinned revisions, `.cache/hf-data/MANIFEST_universe.json` |
| fred.stlouisfed.org (rate and index series) | non-commercial terms (round 3) | not used |
| stooq.com, query1.finance.yahoo.com | not reachable through the proxy (round 2); Yahoo's terms forbid redistribution | not used |
| www.cboe.com (VIX) | personal non-commercial use only (round 4) | refused |
| www.gold.org, www.spdrgoldshares.com | personal non-commercial use only | refused |
| CME DataMine, ICE, Refinitiv/LSEG, Bloomberg (paid continuous futures) | not opened: no host allowed; prices are by quotation | owner decision |

## 2. B5b — the equal-risk combination, rerun as a NEW trial

- **Defect:** B5 divided each component by a trailing std that is 0 during warm-up, giving inf.
- **Fix:** `ml.benchmark.premia.combine_equal_risk` gives a component with zero or undefined trailing
  std no weight that day. The test `test_equal_risk_combination_survives_flat_warm_up` was written
  first and failed before the fix: the function did not exist, and the old formula produces inf on
  the same input.
- **Spec:** components A1 (TSMOM12), A2 (MACD) and B3 (XSMOM12), exactly as in the premia run, on
  the same 9-symbol development portfolio. Each is scaled by its lagged 252-day std (min 126),
  then averaged.
- **Metric:** mean daily return > 0 (date-block bootstrap). It is a family of one, so Holm = raw p.
  DSR uses the ledger-wide N.
- **Ledger:** B5 stays in the ledger as recorded (UNMEASURED, nothing appended). B5b is a new trial id.

## 3. Trend-signal ML lane (artifacts only; no training until the owner's gates are recorded)

Pipeline directory: `research/trend_lane/ml_pipeline/`.

- **Target:** the next-month vol-normalised return of each asset (continuous).
- **Features:** vol-normalised past returns over 1, 3, 6 and 12 months, and the three Baz MACD
  signals at month end.
- **Model output:** a continuous signal, sized ×40%/σ̂, judged on costed portfolio Sharpe over
  horizons of 1, 3, 6 and 12 months.

The ml-pipeline hook reads `ml_pipeline/PIPELINE.md`, not this directory. The coordinator should
decide how the hook is pointed at it before any training here.

---

## Results

**Commit-order note.** The fix, its test and this pre-registration were committed inside
`c2012dc42`. Another session working in the same worktree committed my staged changes along with
its own T0/T0b runner. They still went in before the B5b run. My own commit raced and failed with
"cannot lock ref".

**B5b** (runner `429589fcd`, one run):

| trial | Sharpe (ann.) | max DD | PSR | p (= Holm) | DSR (N = 60) | verdict |
|---|---:|---:|---:|---:|---:|---|
| B5b equal-risk A1+A2+B3 | 0.05 | −1.38 | 0.57 | 0.42 | 0.002 | FAIL |

Component Sharpes on the same run: A1 0.23, A2 0.44, B3 0.26. The combination is **worse than
every component**. That is unusual for an equal-risk blend, so treat it as **unverified and possibly a
defect**. A likely cause is that scaling each stream by its lagged trailing std acts as per-stream vol
timing, which A3 already showed hurts on this universe. It was not investigated further, to avoid a
post-hoc rerun.

**Universe:** H1 for 12 new mirrors (`.cache/hf-data/MANIFEST_universe.json`, 111 MB total cache).
**Trend lane artifacts:** `research/trend_lane/ml_pipeline/` (profile, 6 figures, record, rationale).
