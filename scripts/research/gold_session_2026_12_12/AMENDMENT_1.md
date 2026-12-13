# AMENDMENT 1 to the gold overnight versus US-hours pre-registration (2026-12-13)

Status: **AMENDMENT, written and committed before any session return was computed.** It changes the
data source (section 1 of `PREREG.md`) and the start of the sample, adds a conservative rule for the
trial count, and nothing else. `PREREG.md` itself is not edited; its sha256 stays
`a352a5a4621ac3a4727bccaf8f97ecd6c549eb030641c712b4273d0311758693`, and the runner records the
sha256 of this file next to it in every ledger entry (`amendment_sha256`).

**Who decided.** The agent running this study, under the owner's standing instruction of 2026-12-13
to start the queued research tasks while away. The owner did not approve this source change in their
own words. If the owner rejects it, the run's result is void and must be reported as such; the
ledger entries stay (an append-only ledger counts every trial that was run).

**No gold data was opened to write this file.** The session that wrote it has not read any XAUUSD
bar. The input file is described below from the record of the 21-asset study
(`docs/ai/research/QUANT_UNIVERSE21_2026-11-30.md`, amendment of 2026-12-13), not from looking at it.

## 1. Why

* The approved Dukascopy XAUUSD H1 export named in `PREREG.md` section 1 (raw sha256
  `79d4f0ff…902e23`) is not in this clone. It was removed from git by owner decision and lives in the
  owner's local data directory.
* `datafeed.dukascopy.com` returned HTTP 429 and then connection resets to the 21-asset study on
  2026-12-13, and is refused by this session's network policy. The native feed cannot be fetched.
* Under section 1 as written, every trial would be UNMEASURED with no other source substituted. This
  amendment substitutes a source explicitly, before any result exists, instead of running a test that
  can only return UNMEASURED.

## 2. Replacement source

* **File:** hourly **bid** bars of XAUUSD built from the Hugging Face copy of Dukascopy ticks,
  `Henrik404/dukascopy-ticks` @ `5b39dfc0a8f0eb7196bf092807aba9a15912d54a` (README licence "unknown":
  **NEEDS REVIEW**, Dukascopy's terms apply). This is **the same file** the 21-asset trend study used,
  as recorded there: 50,392 rows, 2016-01-03 to 2024-07-09, csv sha256 beginning `15fee08a14f83f47`.
  The ticks at and after 2024-07-10 were dropped at parse when the file was built.
* **Location:** `data/approved_sources/raw/XAUUSD_H1_raw.csv`, read only through
  `ml.benchmark.data.load_h1("XAUUSD")` with its default `end` (section 0 of `PREREG.md` is unchanged).
  The file stays out of git.
* **Integrity check (replaces the hash check in `PREREG.md` section 1):** before any session return is
  computed, the runner requires (a) the sha256 of the file's bytes to begin with `15fee08a14f83f47`,
  (b) 50,392 rows read, (c) every timestamp on a whole UTC hour, (d) no bar at or after the seal. If any
  check fails, the runner **stops before computing any return**, writes nothing to the ledger and
  reports what failed. That is not a run. If the 21-asset build hashed its file some other way, the
  check is corrected in a disclosed commit and only then is the study run. No other source (in
  particular no OANDA mirror) may be substituted without a further amendment.
* **Price side:** bid. This answers the "unknown side" note in section 1; returns are still
  open-to-open on the same side, and costs are still charged separately (section 4 unchanged).
* **Timestamps:** assumed bar-open UTC, as `load_h1` treats every approved file. The build script was
  not committed, so the bar-label convention is **not verified**; the runner checks that bars sit on
  whole hours but cannot prove they are labelled by their open. A bar labelled by its close would
  shift every session by one hour.
* **Bars exist only where ticks exist.** An hour with no tick has no bar, so the missing-bar rule of
  section 2 (skip the session, flat, no cost) applies to it unchanged.

## 3. Sample

* Starts with the first NY trading date that has a complete NIGHT session on or after **2016-01-04**
  (Monday; its NIGHT starts Sunday 2016-01-03 18:00 NY), instead of "after 2015-01-02".
* Ends as in `PREREG.md`: the last date whose DAY session ends before the seal; any session whose exit
  bar falls on or after 2024-07-10 00:00 UTC is dropped.

## 4. Power, restated for the shorter sample

Same assumptions as `PREREG.md` section 6 (session standard deviation about 0.7% per date), about
**2,150** scored dates instead of 2,350: standard error about 0.7% / sqrt(2,150) = **1.5 bp**; minimum
detectable net mean at 80% power, Holm worst case alpha 0.05/3, about (2.13 + 0.84) x 1.5 = **4.5 bp
per date**. The test is slightly weaker than declared; the consequences declared in section 6 (a
non-pass is not evidence of absence) stand.

## 5. Trial count for the deflated Sharpe (made stricter, not looser)

The Gate M ledger is committed per branch, and the branches have diverged (on 2026-12-13 this branch
holds 72 records, another holds 78). Condition 2 of the pass rule therefore uses the **lower** of two
DSRs, each computed on the trial's own daily net returns at the primary cost:

1. N and the trial-Sharpe variance from this branch's ledger after T1-T3 are appended (the rule in
   `PREREG.md` section 5);
2. N and the variance from the union of distinct configurations across the ledgers of this branch,
   `main` and every fetched `claude/project-thread-*` branch, after T1-T3 are added.

Both values are reported. Nothing else in the pass rule changes.

## 6. Prior exposure of this data, disclosed

* The same hourly file entered the 21-asset trend study (U1-U4) as daily closes; that study reported
  a metals-sleeve Sharpe, not any intraday or session return.
* `scripts/research/gold_vol_2026_12_06/` built 1-minute aggregates from the same tick copy as a
  cross-check for daily realised variance; it reported no session returns.
* The 2026-12-06 hourly study (`scripts/research/gold_model_2026_12_06/`) used another export and is
  already cited in `PREREG.md` section 9.
* None of these computed NIGHT or DAY returns as defined in section 2, and the rules, costs and pass
  conditions were fixed on 2026-12-12 before this file existed.

## 7. Unchanged

Sections 0, 2, 3, 4, 5 (except the trial-count rule above), 6 (except the restated power), 7, 8 and 9
of `PREREG.md`. One run only. Ledger lane `gold-session-2026-12-12`, trials T1-T3.
