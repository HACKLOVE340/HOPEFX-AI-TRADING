# GBPUSD confirmation trial C1, and the round-4 source checks (2026-11-30)

Status: **PRE-REGISTRATION** of one trial, committed before it runs.

## C1 — GBPUSD direction, frozen round-3 specification

- **Unit:** GBPUSD only. **Data:** bunqi OANDA H1 mirror (round-2 manifest), Treasury
  nominal/real curves and CFTC COT (round-3 `SHA256SUMS`), every bar before 2024-07-10.
- **Features (frozen, R3a):** `h1_ret1, h1_ret4, ret_1, lrv_d, lrv_w, range_d, close_loc,
  gsr_d1, gsr_d5, y2_d1, y2_d5, y10_d1, y10_d5, slope_d1, slope_d5, real10_d1, real10_d5,
  be10_d1, be10_d5, cot_net, cot_d1, cot_d4, cot_missing`.
- **Label:** next-day close > today's close. **Model:** `ml.benchmark.models` logistic
  (C = 0.1), fixed. **Folds:** `BenchmarkSpec()` defaults. **Cost:** 2.5 bps round trip.
- **Code:** `ml/benchmark/research.py` at commit `21557668f` (unchanged since), run through
  `scripts/quant_research_r3.py --confirm GBPUSD`.
- **Pass rule (unchanged):** skill check AND p < 0.05 (a family of one, so Holm = raw p) AND
  DSR > 0.95 with N = every distinct trial in the ledger (49 once C1 is appended).

**This is not independent confirmation.** The same development data produced the
hypothesis: R2a and R3a picked GBPUSD out of 18 trials each. The code and data are
deterministic, so C1 will reproduce R3a_GBPUSD exactly (raw p = 0.051). Its only purpose is
to record a frozen, hashed specification and to count the look once more in the ledger. A
"pass" here would prove nothing; a fail settles that the dev data cannot confirm it.

### How a true out-of-sample test can be run without opening the frozen split

1. **Paper-forward:** run the frozen C1 spec daily on live data from 2026-12-01, with no
   changes. Score after a pre-set horizon of at least 500 trading days. At C1's measured margin
   (accuracy 0.526 vs 0.508), 2,000+ days are needed for a 95% bootstrap bound to clear the base
   rate, so expect years, not months. Use the same gates, with the DSR's N being the ledger's.
2. **New data after today:** score the same frozen spec on bars dated after 2026-11-30 once
   they exist. This is equivalent to (1) but done in batch.
3. The frozen 2024-07-10+ split is opened only by the owner (Gate C), once, for the final
   candidate, never for this exploration.

## Round-4 source checks (terms read before any fetch)

| source | what the terms say | fetched |
|---|---|---|
| ticks.ex2archive.com (Exness tick archive) | the archive host serves files, but the terms on www.exness.com sit behind a Cloudflare browser challenge (HTTP 403, "Just a moment…") on /legal/, /tickhistory/ and /terms-and-conditions/. **Terms could not be read** | no; no spread or cost study was run |
| cdn-api.cboe.com VIX_History.csv | the file is reachable, but the Cboe terms pages are on www.cboe.com, which is not allowed (no tunnel). **Terms could not be read** | no (one probe response was received and discarded, not stored) |
| api.spdrgoldshares.com GLD | the endpoint returns a bar-list PDF, not holdings history. The site's terms say "personal, non-commercial use" only, with no copying, distributing or derivative works without written permission | **refused** |

There is therefore no VIX, GLD or Exness round. TimesFM-2.5 peer: still no TimesFM commit on
`origin/claude/brave-hamilton-f9ih9s`, so it is NOT_RUN.

---

## Result (run at `24f65383e`; `research.py` unchanged since `21557668f`)

| trial | n | acc | majority | AUC 95% low | skill | p (= Holm) | DSR (N = 49) | verdict |
|---|---:|---:|---:|---:|---|---:|---:|---|
| C1_GBPUSD | 4,212 | 0.526 | 0.508 | 0.508 | pass | 0.0512 | 0.006 | **FAIL** |

As predicted, this reproduces R3a_GBPUSD exactly. Even as a family of one, it misses p < 0.05,
and the deflated Sharpe of its costed sign strategy is about zero. GBPUSD has no confirmable edge
on development data. The frozen spec above is the one to run paper-forward if the owner wants
the out-of-sample test.
