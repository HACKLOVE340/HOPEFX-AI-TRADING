# Data validation — Hugging Face XAUUSD datasets

Run: `PYTHONPATH=. python scripts/research/gold_model_2026_12_06/validate_data.py` (output
`validation.json`, every number below is from it). Rule declared in PREREG.md §1
before the run. Reference = committed `XAUUSD_40Y_frozen` via `ml.cached_series`,
2020-01-01..2024-07-09 (1,090 days). Every source was cut at 2024-07-10 (frozen test
split, Gate C not approved) before anything was computed.

Thresholds: median |close diff| <= 0.15%, >= 90% of days within 0.5%, coverage >= 90%,
OHLC violations < 0.5% of bars.

## Inventory

| dataset (repo @ revision) | licence | timeframe used | pre-cutoff span | rows read / dropped at cutoff / dupes |
|---|---|---|---|---|
| bunqi/OANDA_XAUUSD_Gold @ aeec698ea5214c9a7dcfd8b47767cafade68e1b2 (full file range 2006-03..2026-12) | none on card — **NEEDS REVIEW** (OANDA data terms) | H1 (`60/`, 250 monthly parquet) | 2006-03-19 .. 2024-07-09 | 126,030 / 14,241 / 0 |
| vichetkao/xauusd_dataset_2026 @ 72e87ef64dbdf592ccd7adc169a60ca620b0dce4 (2009-03..2026-09) | `other`/mixed (HistData terms, CC BY 4.0, broker terms) — **NEEDS REVIEW** | H1 reference bars | 2009-03-15 .. 2024-07-09 | 100,861 / 8,884 / 0 |
| ZombitX64/xauusd-gold-price-historical-data-2004-2025 @ ff6469dc91bad67f3ceea3f1b5e3df1224f26ba7 (2004-06..2025) | none; re-upload of a Kaggle set — **NEEDS REVIEW** | 1h jsonl | 2004-06-11 .. 2024-07-09 | 121,823 / 5,165 / 0 |
| alshahri/xauusd-h1-bid-2019-01-01-2023-05-30 @ ce6ca77cbfd61691b512dcf7a22badcba9bbd095 (2019-01..2023-05) | `other`; looks like a Dukascopy bid export (non-commercial) — **NEEDS REVIEW** | H1 | 2019-01-01 .. 2023-05-29 | 15,642 / 0 / 0 |
| JonusNattapong/xauusd-dataset @ b514ff412d0149dd4533475cbffb71311d35e10f `XAUUSD_data.csv` | card says MIT | D1 | 2000-01-03 .. 2024-06-28 | 3,238 / 0 / 0 |
| JonusNattapong/xauusd-dataset @ b514ff412d0149dd4533475cbffb71311d35e10f `XAUUSD_full_dataset.csv` | card says MIT | D1 | 2000-08-30 .. 2024-07-09 | 6,312 / 328 / 0 |

Not downloaded (screened only): fokan/xauusd-2009-2026 (HistData M1, 397 MB, no
licence; already inside vichetkao's reference bars), the 1m/5m files of ZombitX64
(649 MB), vichetkao's M1 (103 MB), the many `*-2004-2025` mirrors of the same Kaggle
set, tick sets.

## Agreement with the reference (2020-01-01..2024-07-09)

Median |diff| % / share within 0.5%, for each declared day boundary. **Deviation:** the session label convention (`shift0` = start date, `shift1` = end date) was also searched and was not pre-declared; at the declared `00:00UTC|shift0` alone every verdict is the same (PREREG Addendum A.6). the session label
is the date of the session's end (`shift1`) or start (`shift0`).

| dataset | 00:00UTC s0 | 21:00UTC s1 | 22:00UTC s1 | 17:00NY s1 | best | coverage | OHLC viol. | verdict |
|---|---|---|---|---|---|---|---|---|
| OANDA | 0.145 / 0.904 | **0.127 / 0.908** | 0.130 / 0.910 | 0.130 / 0.910 | 21:00UTC s1 | 100% | 0 | **PASS** |
| vichetkao | 0.142 / 0.905 | **0.122 / 0.905** | 0.123 / 0.908 | 0.123 / 0.908 | 21:00UTC s1 | 100% | 0 | **PASS** |
| ZombitX64 (clock read as UTC) | 0.129 / 0.913 | **0.076 / 0.969** | 0.108 / 0.935 | 0.091 / 0.959 | 21:00UTC s1 | 100% | 0 | **PASS** |
| alshahri | 0.145 / 0.900 | 0.128 / 0.880 | 0.127 / 0.888 | 0.127 / 0.888 | 22:00UTC s1 | **47%** | 0 | REJECT (coverage, w05) |
| Jonus `XAUUSD_data.csv` | — | — | — | — | by date: **25.9% / 0.0** | 54% | **15.4%** | REJECT — not recorded data (13-decimal prices, 500 impossible bars) |
| Jonus `XAUUSD_full_dataset.csv` | — | — | — | — | by date: 0.000 / 1.000 | 100% | **7.4%** (441) | REJECT — a copy of the committed raw source (same 441 impossible bars); not independent |

The OANDA/vichetkao pass is close to the line on `w05` (90.8% vs 90%): the residual
~0.12% is a close-time convention mismatch (no candidate boundary is exactly the
reference's), not bad bars — the two independent H1 sources agree with EACH OTHER at
0.023% (below).

## Pre-2020 (cross-source, 2010-01-01..2019-12-31, OANDA D1 at 22:00UTC as anchor)

| pair | best alignment | median | within 0.5% | coverage |
|---|---|---|---|---|
| OANDA ~ vichetkao (HistData-based, independent) | 22:00UTC s0 | 0.023% | 100.0% | 96.3% |
| OANDA ~ ZombitX64 as UTC | 22:00UTC s0 | 0.073% | 97.7% | 99.6% |
| OANDA ~ ZombitX64 as Europe/Athens | 22:00UTC s0 | 0.027% | 99.9% | 95.8% |
| vichetkao ~ ZombitX64 | 22:00UTC s0 | 0.077% | 97.5% | 99.9% |

So 2010-2019 OANDA history is admitted (two independent sources agree). ZombitX64's
clock is broker time (Europe/Athens), undocumented on its card.

## Integrity findings

* OANDA 2011 holds 987 Saturday/Sunday H1 bars, 99.8%/75% flat with volume 1
  (weekend stub ticks). Dropped by the off-session rule (PREREG Addendum A.3).
  25 gaps > 72 h in the OANDA H1 series (holidays/feed gaps), 27 in vichetkao, 55 in ZombitX64.
* No OHLC violations, duplicates or non-positive prices in any accepted source.

## Decision

Primary source (declared order): **bunqi/OANDA**, H1, from **2010-01-01** (validated
window), D1 built from it at 21:00 UTC session end. Accepted for validation only:
vichetkao, ZombitX64. Rejected: alshahri, both JonusNattapong files. **Every accepted
dataset's licence needs review before any non-research use.**
