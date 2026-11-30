# Quant research lane, round 3 — primary macro sources, M1 volatility (2026-11-30)

Status: **PRE-REGISTRATION**, committed before any round-3 trial is scored. Rules as in
`QUANT_RESEARCH_2026-11-30.md` and `_R2.md` (development data only, before 2024-07-10; purged
walk-forward; cleared models; 2.5 bps round trip; Gate M ledger; pass = skill check AND Holm < 0.05
over this family AND DSR > 0.95).

## Sources (owner allowed the hosts 2026-11-30; all to gitignored `.cache/primary/`, sha256 in `SHA256SUMS`)

| source | terms as read | fetched | use |
|---|---|---|---|
| home.treasury.gov daily real par yield curve 2003–2024 and nominal curve 2003–2024 (CSV per year) | no copyright or reuse restriction found on the pages opened; federal work (17 U.S.C. 105, legal basis not read on site) | yes | 10y real yield; 10y breakeven = nominal 10y − real 10y |
| www.cftc.gov legacy futures-only COT `deacotYYYY.zip` 2006–2024 | same; federal work | yes (needed a browser-style User-Agent; an empty one got 403) | non-commercial net position / open interest per symbol's own contract |
| FRED / ALFRED (DFII10, T10YIE, vintages) | FRED terms of use: "non-commercial, educational, and personal uses", commercial use "subject to additional restrictions", no data mining or scraping | **no** — owner decision | — |
| www.gold.org (WGC reserves) | "save, display or print … only for your personal, non-commercial use"; no scraping or copying | **no** — refused | — |
| cdn.cboe.com VIX_History.csv | redirects to **cdn-api.cboe.com** (not allowed) | no | — |
| www.spdrgoldshares.com GLD archive | redirects to **api.spdrgoldshares.com** (not allowed) | no | — |
| www.ishares.com IAU | product page HTML only; holdings history not offered as a file there; BlackRock terms not read | no | — |
| data.imf.org | 403 Access Denied (Akamai) | no | — |

Point-in-time: Treasury daily yields are market closes and are not revised, so no vintage is
needed; they are lagged one trading day. COT positions are "as of" Tuesday and released Friday;
each report is usable from the as-of date + 4 calendar days.

## Family R3 (declared before scoring)

Units: the 8 symbols and POOLED. bunqi H1/M1 mirror bars as in round 2.

**R3a — direction with macro (9 trials, logistic, next-day sign):** round-2 features
(intraday, gold/silver ratio, nominal 2y/10y/slope changes) plus 10y real-yield change (1d, 5d),
10y breakeven change (1d, 5d), and own-contract COT: non-commercial net / open interest and
its 1- and 4-report change, sign-flipped for USDJPY and USDCHF (CME quotes JPY and CHF futures
against USD). Contracts: gold 088691, EUR 099741, GBP 096742, JPY 097741, CHF 092741, AUD 232741,
BTC 133741 (from 2018), ETH 146021 (from 2021); before a contract exists the COT columns are 0
with an indicator column `cot_missing`.

**R3b — sizing by a HAR forecast fit on M1 realised variance (9 trials):** daily RV from 5-minute
log returns built from M1 closes (replaces H1 RV in HAR). Long sized target/σ̂ clipped to [0, 3]
vs unsized; metric = Sharpe difference by date-block bootstrap. **Pooled-sizing fix:** POOLED is
the per-date equal-weight mean over whichever symbols have a forecast that day (no inner join).
Diagnostic (not a trial): out-of-fold MSE of HAR-M1 vs HAR-H1 against next-day log RV built from M1.

TimesFM-2.5 weight-0 peer: NOT_RUN unless a TimesFM commit is on brave-hamilton at run time.
