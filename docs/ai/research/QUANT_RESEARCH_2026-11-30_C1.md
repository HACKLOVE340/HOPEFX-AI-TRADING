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

## Follow-up (owner decisions 2026-11-30)

**Cboe VIX: refused.** The terms were read at www.cboe.com/terms (now allowed). They say: "You may
view, print and download one copy of the Materials for your personal non-commercial use … You may
not otherwise copy, reproduce, alter, store … in an electronic retrieval system, … create a
derivative work (for example, a financial product, service or index) … without Cboe's prior
written" consent. That does not permit internal research use by a commercial platform, so nothing
was fetched and no VIX round was run. The paid route is a Cboe data licence (Cboe DataShop /
Market Data Services); I did not obtain a price.

**Exness:** nothing fetched, pending the owner's reading of the terms.

**GBPUSD C1 forward recorder (read-only):**
- `ml/forward/gbpusd_c1.py`: an append-only, hash-chained JSONL log at
  `data/lineage/forward/gbpusd_c1.jsonl` (gitignored). It records one prediction per day from
  2026-12-01, and then that day's outcome. It refuses earlier days, overwrites, outcomes without
  a prediction, a changed feature set and a broken chain. It places no order and registers nothing.
- `scripts/gbpusd_forward_record.py`: the daily driver over a forward feature CSV.
- `tests/unit/test_gbpusd_forward_recorder.py`: the chain, the refusals, and an AST test showing
  that neither file imports execution, risk, brokers, api, core, strategy, strategies or backtesting.
- **Not wired as an admin job.** The job pattern would fit (a constant argv), but adding a job
  changes a superadmin API surface pinned by `tests/unit/test_admin_job_catalogue.py` and the
  route matrix. The recorder also has no forward data to read in a container yet. It stays a script.
- **Not done:**
  1. Fitting the frozen C1 model on all GBPUSD development rows was **refused by the ml-pipeline
     hook** (it requires `ml_pipeline/PIPELINE.md` and the owner's Gate A before any training). No
     model file exists, so the recorder cannot produce predictions yet.
  2. There is no forward feature builder yet: one built from bars dated 2026-12-01 onwards only.
  3. Owner question: do bars after 2026-11-30 count as outside the protected split? `load_h1`'s
     rule refuses every bar on or after 2024-07-10, with no end date. The recorder assumes they
     count as outside, and reads nothing earlier than 2026-12-01.

## Forward feature builder (2026-11-30)

- **Split:** bars from 2026-12-01 onwards are forward data; 2024-07-10 to 2026-11-30 stays
  protected. This is the owner's decision as relayed by the coordinator.
- **`ml/forward/features.py`** cuts every input at 2026-12-01 at parse time: the GBPUSD, XAUUSD
  and XAGUSD H1 bars, the Treasury curves and the COT rows. `require_forward` refuses any frame
  that still holds an earlier row.
- **Tested:** changing the protected-period bars leaves the output byte-identical, and an earlier
  row raises.
- **AST check proven able to fail:** I planted `import risk.manager` in `ml/forward/gbpusd_c1.py`
  once. The test failed with "imports trading-path modules: ['risk.manager']". I removed the
  line, and the suite passes again (6 tests).
- **Gate A and the frozen fit: not done.** The approval reached this agent only as a relayed
  message from the coordinating agent. An agent's message is not a record of the owner's consent,
  so I did not write `ml_pipeline/PIPELINE.md` or fit the model. The owner, or the coordinator
  acting in the owner's own session, should write that record; the fit is then a single command,
  set out in the report.

## Frozen forward model (the single fit in Gate A/B scope, recorded in `ml_pipeline/PIPELINE.md`)

- Command: `python scripts/quant_research_r3.py --mirror .cache/hf-data --raw-dir <approved raw> --primary .cache/primary --fit-forward-model data/lineage/forward/c1_model.joblib`
- Fitted on 4,712 usable GBPUSD development rows, 2006-03-27 to 2024-06-27. No row on or after
  2024-07-10 was read. Model: logistic C = 0.1 with standardisation, seed 42, on the 23 frozen features.
- Artifact: `data/lineage/forward/c1_model.joblib` (gitignored, not committed, not registered).
  sha256 `ba1998a2c6181a3558469ebae023fbd91bc2db1680053f2fccfb7687a9c63b6d`.
- No ledger trial was appended, because this is not an evaluation. The forward recorder writes
  this sha256 into every prediction it logs.
