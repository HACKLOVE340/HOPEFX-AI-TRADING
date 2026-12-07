# XAUUSD flat bars in the frozen file (2026-11-29)

Owner item 3: where do the 5–7% open==close bars in `data/frozen/XAUUSD_40Y_frozen.csv`
(2021–2024) come from? Measured with `ml.cached_series.load_cached_daily("XAUUSD")`
against the Dukascopy D1 export in `data/approved_sources/`.

| Measurement (2021-01-01 to 2024-12-31) | Value |
|---|---:|
| Bars | 1,005 |
| open == close | 66 |
| of which fully flat (open == high == low == close) | 51 |
| Dukascopy has a real OHLC bar on the same date | 66 of 66 |
| Median abs(close − Dukascopy close), flat bars | 3.86 |
| Median abs(close − Dukascopy close), normal bars | 2.66 |
| Flat bars whose close equals the previous close | 1.5% |
| Flat bars per year 2020–2026 | 4, 11, 13, 14, 13, 6, 2 |
| Flat bars 2000–2007 (outside the training window) | 44–117 a year |

**Finding.** The flat bars are close-only fills: the close is a real print (it
tracks the spot close as normal bars do, and is not a repeat of the previous
close), but the bar carries no open/high/low. The frozen manifest already warned of
"manufactured gap-fill" flat bars and kept them on purpose (`keep_flat_bars`). The
remaining 15 open==close bars have a range and are treated as genuine dojis.

**Remedy (exclude, not repair).** `load_cached_daily(..., exclude_flat=True)` drops
open==high==low==close bars and counts them in `flat_dropped`. The direction trainer
and the RL trainer ask for it. The frozen file is not rewritten (its sha256 still
matches its manifest; a test checks this). It is not repaired from Dukascopy because
that is a different source, and mixing two sources inside one bar would be worse
than dropping it. Effect on the h=1 XAUUSD base rate from 2020: 0.5453 → 0.5437.
The pinned XAUUSD h=1 dataset sha changed deliberately (`5ec222e5cdee04dd`, 1,040 rows).
XAUUSD keeps its 2020 start (owner decision).
