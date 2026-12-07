# Data validation: gold (XAUUSD) daily realized variance, 2026-12-06

Research only. **Both licences: NEEDS REVIEW.** By owner decision (2026-12-06) nothing trained on
these data may be registered, promoted, approved, activated or written into `ml/saved_models` or any
registry. Numbers below come from `validation.json` and `.cache/gold-vol/build_meta.json`.

## Provenance (pinned)

| Source | Repo @ commit | What was fetched | Licence |
|---|---|---|---|
| OANDA M1 (primary) | `bunqi/OANDA_XAUUSD_Gold` @ `aeec698ea5214c9a7dcfd8b47767cafade68e1b2` (same commit as the previous study) | folder `1/` (M1), the 221 monthly chunks that START before 2024-07-10 plus their `.pod` files: 442 files, 152.3 MB | none declared, no README: **NEEDS REVIEW** (OANDA terms apply) |
| Dukascopy ticks (cross-check only) | `Henrik404/dukascopy-ticks` @ `5b39dfc0a8f0eb7196bf092807aba9a15912d54a` | `data/XAUUSD/XAUUSD_2016-01` .. `2024-07`: 103 monthly files, 2.98 GB of ticks, **streamed one month at a time**, aggregated to 1-minute last mid / tick count / mean spread, raw ticks deleted. Kept: 69 MB | README `license: unknown`: **NEEDS REVIEW** (Dukascopy terms apply) |
| TTM weights | `ibm-granite/granite-timeseries-ttm-r2` branch `512-48-ft-r2.1` @ `b972f0c22190b7502764526004d16e2b4ed39e8c`; `model.safetensors` sha256 `b3cbaf0a…74f0b2d` | 3.8 MB | Apache-2.0 |

Not used: OANDA `5S/` (1.14 GB; M1 was sufficient), `5/`, `60/`, `D/`. Dukascopy months after 2024-07 were
not downloaded. TTM-r3 exists (`ibm-granite/granite-timeseries-ttm-r3` @ `ea17cfd2…`, Apache-2.0, 2026-07-02)
but was not used (PREREG section 2).

Content hashes (sha256 over file names and bytes, from `vol_data._sha_files`): OANDA M1 parquet set
`bf00dfb8a3e230eded493dd5ffa348a51c763df99a6ffb65187260d35683796c`; Dukascopy 1-minute aggregate set
`52d3d03411bd7dbfd7ad81b2e7febd69472c5029dc8ec536844e7b3396ac815b`. Cleaned daily frames:
OANDA `e56b6649f5c6b1fc6041c7f1cf4dd498254f142523b74b51e5eeb2bc9375672a`, Dukascopy
`20efad5acea32d3b4ab48ff99be117afdf7bfb2a7a2d471167c33b39712dbb4e`.

## Sealed window (2024-07-10 00:00 UTC)

* OANDA: 6,372,273 M1 rows read, 22,013 at/after the seal dropped at parse, 6,350,260 kept; 0 duplicates.
* Dukascopy: ticks at/after the seal were dropped right after parsing, **before** the 1-minute aggregate
  was written (2024-07: 5,651,582 ticks read, 1,497,403 kept).
* The session labelled 2024-07-10 (cut to 3 hours by the seal) is dropped. Last session in both
  cleaned frames: **2024-07-09**. Nothing in this study reads, scores or reports the sealed window.
* Hygiene note: the downloaded OANDA chunk `2024-07-01_to_2024-07-31.parquet` sits unmodified in the
  gitignored cache and contains sealed rows; it is only read through `vol_data.load_oanda_m1`, which cuts them.

## Construction

Sessions: a session labelled D holds 5-minute marks with end time in (D-1 21:00, D 21:00] UTC (the
previous study's D1 alignment). OANDA's daily break moves with New York time (verified: 21:00-22:00 UTC in
July, 22:00-23:00 UTC in January; Sunday open 22:00/23:00 UTC), so in winter the break falls inside the
session. Gap returns are therefore detected by elapsed time (>15 minutes between 5-minute marks), not by
the session edge. `rv_total = rv + gap2`, i.e. the session's close-to-close variance.

Weekend-keyed stubs (the Friday 21:00-22:00 UTC winter hour, keyed Saturday) are dropped as in the
previous study; their returns are therefore not in any session.

## Coverage and missing data

| | OANDA 2010-01-04..2024-07-09 | Dukascopy 2016-01-04..2024-07-09 |
|---|---|---|
| Sessions built | 4,204 | 2,346 |
| Weekend stubs dropped | 443 | 144 |
| Dropped for coverage < 80% of 264 intraday 5-min returns | 17 (holidays, mostly 2010-2012) | 4 |
| Kept | **3,744** | **2,198** |
| Missing 1-min bars per weekday session vs nominal (23 h Tue-Fri, 22 h Mon): median / p90 / p99 | 9 / 76 / 249 | 0 / 4 / 182 |
| Sessions missing > 60 minutes | 13.5% | 3.6% |
| Gap share of total variance | 2.0% | 2.3% |

OANDA M1 has more missing minutes than the Dukascopy aggregate (probably minutes without a price update;
UNVERIFIED). On the 5-minute grid this matters little (next table).

## Cross-check: OANDA vs Dukascopy, 2,197 common sessions 2016-01-04..2024-07-09

| Measure | corr (log) | corr (level) | mean ratio OANDA/Duka | median daily ratio | slope log-on-log |
|---|---|---|---|---|---|
| rv_total | **0.9984** | 0.9962 | **1.0008** | 1.0026 | 0.993 |
| rv (intraday) | 0.9992 | 0.9971 | 0.9985 | 1.0022 | 0.991 |
| bpv | 0.9986 | 0.9956 | 0.9968 | 1.0029 | 0.988 |
| gap2 | 0.737 | 0.921 | 1.099 | 1.024 | 0.749 |
| r_cc (daily return) | 0.9994 | | | | |

By year, the log-rv_total correlation is 0.989 (2022, lowest) to 0.9999 (2024) and the mean ratio 0.983 to
1.019. One Dukascopy session has no OANDA counterpart and no OANDA session in 2016-2024 is missing from
Dukascopy. Conclusion: **the two independent feeds give the same daily realized variance to within about
1-2% per year with no systematic bias**, so the RV target is not an artefact of one vendor. The gap
component is noisier across vendors (different weekend/break reference quotes) but is only about 2% of the variance.

## What this does not verify

* Licences and redistribution terms of both datasets (NEEDS REVIEW); what the `.pod` "VERIFIED" flag checks.
* Both feeds are quote-based (OANDA mid-derived candles, Dukascopy bid/ask mid), not exchange trades.
  5-minute sampling limits but does not remove microstructure noise; no noise-robust estimator was used.
* Post-2024-07-09 data quality (sealed, not examined).
