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

---

## Results (single run, code `21557668f`, after the pre-registration commit `9fee9d2ee`)

Output: `.cache/hf-data/quant-research-r3.json` (gitignored). **Defect, disclosed:** the round-3
runner's default output path still named the round-2 file, so it overwrote
`.cache/hf-data/quant-research-r2.json`. Round-2 numbers survive in `_R2.md` and in the ledger;
round 2's full JSON (per-symbol quality details) is lost and was not regenerated, because a rerun
under the changed `research.py` hash would add duplicate trials to the ledger. Fixed afterwards
(default path only; no trial affected).

### R3a — direction with real yields, breakevens and COT (logistic, next-day sign)

| unit | n | acc | majority | AUC (95% low) | skill rule | p | Holm | DSR | verdict |
|---|---:|---:|---:|---:|---|---:|---:|---:|---|
| XAUUSD | 4,207 | 0.510 | 0.525 | 0.498 (0.480) | fail | 0.99 | 1.0 | 0.000 | FAIL |
| EURUSD | 4,211 | 0.498 | 0.501 | 0.501 (0.484) | fail | 0.68 | 1.0 | 0.000 | FAIL |
| GBPUSD | 4,212 | 0.526 | 0.508 | 0.526 (0.508) | **pass** | 0.051 | 0.92 | 0.006 | FAIL |
| USDJPY | 4,212 | 0.526 | 0.519 | 0.520 (0.503) | **pass** | 0.23 | 1.0 | 0.006 | FAIL |
| USDCHF | 4,212 | 0.508 | 0.510 | 0.509 (0.491) | fail | 0.58 | 1.0 | 0.002 | FAIL |
| AUDUSD | 4,212 | 0.498 | 0.512 | 0.499 (0.481) | fail | 0.97 | 1.0 | 0.000 | FAIL |
| BTCUSD | 1,313 | 0.513 | 0.508 | 0.518 (0.486) | fail | 0.39 | 1.0 | 0.41 | FAIL |
| ETHUSD | 454 | 0.478 | 0.504 | 0.485 (0.434) | fail | 0.80 | 1.0 | 0.013 | FAIL |
| POOLED | 28,035 | 0.514 | 0.512 | 0.512 (0.504) | **pass** | 0.22 | 1.0 | 0.000 | FAIL |

### R3b — sizing by HAR on M1 realised variance (daily Sharpe, costed)

| unit | sized | unsized | p | Holm | DSR | verdict |
|---|---:|---:|---:|---:|---:|---|
| XAUUSD | 0.0248 | 0.0207 | 0.21 | 1.0 | 0.06 | FAIL |
| EURUSD | −0.0095 | −0.0078 | 0.63 | 1.0 | 0.000 | FAIL |
| GBPUSD | −0.0168 | −0.0157 | 0.58 | 1.0 | 0.000 | FAIL |
| USDJPY | 0.0102 | 0.0107 | 0.54 | 1.0 | 0.004 | FAIL |
| USDCHF | −0.0185 | −0.0107 | 0.95 | 1.0 | 0.000 | FAIL |
| AUDUSD | −0.0090 | −0.0044 | 0.80 | 1.0 | 0.000 | FAIL |
| BTCUSD | 0.0230 | 0.0317 | 0.80 | 1.0 | 0.17 | FAIL |
| ETHUSD | 0.0531 | 0.0569 | 0.63 | 1.0 | 0.53 | FAIL |
| POOLED (fixed: per-date mean over available symbols) | 0.0021 | 0.0073 | 0.77 | 1.0 | 0.002 | FAIL |
| TimesFM-2.5 peer | — | — | — | — | — | NOT_RUN (still no TimesFM commit on brave-hamilton) |

Diagnostic, OOF MSE of next-day log RV (M1 target): HAR-M1 beats HAR-H1 on every symbol
(e.g. XAU 0.254 vs 0.282, GBP 0.197 vs 0.263, BTC 0.580 vs 0.676). **Caveat:** HAR-H1 was fit to
H1-based RV, whose level differs from M1 RV, so part of this gap is level bias, not skill.
M1 bars do sharpen the volatility forecast; the sharper forecast did not change the sizing result.

Ledger: chain verifies, 48 distinct trials (30 before + 18 here); best ledger DSR 0.61 < 0.95.

## Verdict, round 3

**No edge.** 0 of 18 pass. Real yields, breakevens and COT did not help gold (accuracy 0.510 vs
0.525). GBPUSD clears the skill rule again (0.526 vs 0.508, raw p 0.051), as it did in round 2,
but Holm (0.92) and DSR (0.006) fail. It is the closest thing to a signal in 48 trials. It is
worth one owner-approved, pre-registered GBPUSD-only follow-up, not a promotion. Nothing is
proposed for registration.
