# Real public market data

Everything in this directory is **real, downloaded, licensed public data**. None
of it was generated, interpolated or filled. The loader refuses a series that
fails the plausibility gate rather than repairing it, and a day with too few
observations is absent rather than synthesised.

The large files are **not committed** (see `.gitignore`): the tick archive alone
is 573 MB and the intraday CSVs are tens of megabytes of data anyone can
re-download. What is committed is this record, the loader that reads the files,
and the small derived feature tables that training actually consumes.

## Sources

| File | Source | Licence | Span | Rows |
|---|---|---|---|---|
| `XAUUSD_lbma_daily.csv` | [unbalancedparentheses/forex-centuries](https://github.com/unbalancedparentheses/forex-centuries) → `data/sources/lbma/lbma_gold_daily.csv` | Repo MIT; underlying series is the **LBMA gold PM fix** (public benchmark) | 1968-04-01 → 2026-02-25 | 14,544 |
| `XAUUSD_1m.csv` | [getdata-finance/xauusd-1m-ohlcv-metals-historical-data](https://github.com/getdata-finance/xauusd-1m-ohlcv-metals-historical-data) | MIT | 2026-03-26 → 2026-09-25 | 179,662 |
| `XAUUSD_3m.csv` | same repo | MIT | same | 60,001 |
| `XAUUSD_5m.csv` | same repo | MIT | same | 35,954 |
| `XAUUSD_daily_2026.csv` | [Touhid-HZ/xauusd-tick-data-2026](https://github.com/Touhid-HZ/xauusd-tick-data-2026) → that repository's own daily-data folder | MIT | 2026 (267 days) | 267 |
| `ticks/*.csv.gz` | [Touhid-HZ/xauusd-tick-data-2026](https://github.com/Touhid-HZ/xauusd-tick-data-2026) → that repository's own tick-data folder | MIT | 5 sample weeks, 2026 | 8,194,856 ticks |

### Why LBMA is the training reference

It is the longest history available under a clear licence — 58 years — and it
is a published benchmark rather than a broker's export. The owner selected it
over a longer OHLC file whose repository declares no licence at all; provenance
is part of the deliverable, so an unlicensed file cannot be the committed
reference no matter how convenient its columns are.

**It is close-only.** The LBMA publishes one official price per day: there is
no open, high or low to recover. See "Close-only series" below for what that
changes and what it does not.

## Re-downloading

`raw.githubusercontent.com` is not reachable from this sandbox, so files are
fetched through the GitHub contents API with the raw media type:

```bash
fetch() {  # fetch <owner/repo> <path> <out>
  curl -sSL --fail -H "Accept: application/vnd.github.raw" \
    "https://api.github.com/repos/$1/contents/$2" -o "$3"
}

fetch unbalancedparentheses/forex-centuries \
      data/sources/lbma/lbma_gold_daily.csv data/real/XAUUSD_lbma_daily.csv

fetch getdata-finance/xauusd-1m-ohlcv-metals-historical-data \
      XAUUSD_1m.csv data/real/XAUUSD_1m.csv   # check the repo's actual path first

# Tick weeks — w01, w10, w20, w30, w40 are the five sampled here.
mkdir -p data/real/ticks
for w in 01 10 20 30 40; do
  fetch Touhid-HZ/xauusd-tick-data-2026 \
        "data/tick/XAUUSD_2026_w${w}.csv.gz" "data/real/ticks/w${w}.csv.gz"
done
```

Then rebuild the derived table:

```bash
python ml/tick_features.py "data/real/ticks/*.csv.gz" \
       -o data/real/xauusd_tick_features.csv
```

## Close-only series

`XAUUSD_lbma_daily.csv` has a single `gold_pm_usd` column. Two things follow,
and both were live defects before they were fixed:

1. **The loader fills `open`/`high`/`low` with the fix.** With one observation
   per day, `open == high == low == close` *is* what was measured. The flag is
   passed to the plausibility gate so it knows the 100% flat-bar rate is the
   representation, not a manufactured gap-fill. `close_only_source=True` is
   never inferred — a frame that merely looks close-only is exactly the
   contamination the gate exists to catch.

2. **The direction label changes.** The standard label is
   `(close[t+h] − open[t+h]) / open[t+h]`, entered at the next bar's open. On a
   close-only series that is zero on every row, so every bar is class 0, the
   model scores 100% accuracy against a single class, and only its F1 of 0.0
   hints that it learned nothing. For these sources the entry becomes the
   close-to-close straddle mid. Covered by
   `tests/unit/test_close_only_series_training.py`, which fails on the old
   labelling.

## Derived tables

`xauusd_tick_features.csv` — 30 daily rows built from 8,194,856 ticks by
`ml/tick_features.py`. These are **measured** microstructure quantities, not
the OHLC proxies in `ml/advanced_features.py::add_microstructure_features`:

| Column | Meaning | Median |
|---|---|---|
| `spread_bps` | quoted spread, basis points | 1.53 |
| `spread_p90_bps` | expensive tail of the spread | 1.91 |
| `tick_imbalance` | (ask vol − bid vol) / total | 0.0013 |
| `up_tick_ratio` | share of ticks where mid rose | 0.4975 |
| `microprice_bias` | size-weighted mid vs mid, bps | −0.0008 |
| `realised_vol_bps` | tick-return volatility | 0.240 |
| `ticks_per_min` | arrival intensity | 223 |

Its `.provenance.json` records which files and how many tick rows went in.

## Verification done on arrival

- `XAUUSD_1m.csv`: 179,662 rows, 0 duplicate timestamps, 0 rows with
  `high < low`, close range 3911.56–4966.78.
- `XAUUSD_lbma_daily.csv`: 14,544 rows after dropping non-positive closes,
  0 single-bar moves above 20% (largest 13.3%), 1968-04-01 → 2026-02-25.
- Tick files: crossed and non-positive quotes dropped and counted, not averaged.
  Median quoted spread 1.3–1.7 bps across the sampled weeks.

## What this data does *not* establish

A higher OOS accuracy is not a trading edge. The measured results — see
`docs/ai/DATA_AND_MODELS.md` — are small: 53–55% directional accuracy against a
50% null, with the strongest binomial p-value at 0.0025. Those are honest
numbers on real data, and they remain far from the evidence a live-capital
decision needs. The gate for that is unchanged: trade-level backtest, ≥600
trades, SE ≤ 0.10, plus 30 days of paper trading.
