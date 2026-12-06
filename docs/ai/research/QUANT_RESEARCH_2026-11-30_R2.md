# Quant research lane, round 2 — data gaps and intraday features (2026-11-30)

Status: **PRE-REGISTRATION**, committed before any round-2 trial is scored. Results are appended
below. Rules are those of `QUANT_RESEARCH_2026-11-30.md` (development data only, every bar before
2024-07-10; purged walk-forward; cleared models; 2.5 bps round-trip cost; Gate M ledger; pass =
skill check AND Holm < 0.05 over this whole family AND DSR > 0.95).

## Data fetched (all to gitignored `.cache/hf-data/`, nothing committed or uploaded)

| source | licence as read | use |
|---|---|---|
| `bunqi/OANDA_<SYM>` HF mirrors, H1 (`60/`) and M1 (`1/`) monthly parquet, 8 symbols + XAGUSD + US 10Y T-Note CFD, pinned revisions, files from months starting before 2024-07-01 only | no licence on the card; OANDA-derived. Used under the owner's named HF trading-mirror exception (2026-11-30) | intraday features, silver, cross-source check |
| `factanker/factanker-us-treasury-yields` @ d88df189 | CC0 1.0 (card); US Treasury par yields, public domain | 2y/10y nominal yields |
| `Farmaanaa/global_vix_volatility_index_daily` @ 26560483 | card says CC-BY-4.0, but its source is Yahoo Finance (Cboe), whose terms do not permit redistribution — a derived set inherits its parent's terms | **quarantined, not used**; owner decision |

Per-file sha256, repo and revision: `.cache/hf-data/MANIFEST.json`.

## Family R2 (declared before scoring)

Units: each of the 8 symbols and POOLED (standardised by symbol). Decision once per UTC day
at the last H1 bar of the day (bunqi H1, timestamps UTC).

**R2a — intraday direction (9 trials, logistic):** features = H1-derived: returns over the last
1, 4, 24 H1 bars; H1 realised vol over 24 and 120 bars; last-24h range / close; last-24h close
location in its range; plus cross-asset/macro known at t: 1-day and 5-day change in gold/silver
log ratio (bunqi XAUUSD/XAGUSD), 1-day and 5-day change of the US 2y and 10y par yields and of
the 10y−2y slope, **lagged one trading day** (Treasury publishes after the close).
Label = close 24 H1 bars ahead > close now. Horizon passed to the purge = 1 day.
Baseline = majority class OOS. Strategy = sign position held one day.

**R2b — vol-forecast sizing (9 trials):** HAR on daily RV built from bunqi H1 (OOF), long
position sized target/σ̂ clipped to [0, 3] (target = expanding median of past σ̂), against the
same position unsized; metric = difference of daily Sharpe (block bootstrap). POOLED = equal-
weight average of the 8 sized vs unsized daily returns. TimesFM-2.5 as a weight-0 peer:
**NOT_RUN** (no TimesFM commit on brave-hamilton at registration).

**Quality checks (reported, not trials):** per symbol H1 gaps > 3 h on weekdays, flat bars,
|return| > 10σ spikes, and agreement of daily closes with the committed Dukascopy/Coinbase H1
(median abs. log difference, share of days > 0.5%).

## Declared NOT_RUN / not fetched

- FRED/ALFRED vintages, Treasury.gov, CFTC, Cboe, SPDR/iShares, IMF, WGC, Dukascopy, HistData,
  Yahoo, Stooq: every host returned no tunnel (HTTP 000) through the proxy on 2026-11-30.
  Hosts to allow: fred.stlouisfed.org, alfred.stlouisfed.org, api.stlouisfed.org,
  home.treasury.gov, www.cftc.gov, publicreporting.cftc.gov, cdn.cboe.com, www.spdrgoldshares.com,
  www.ishares.com, data.imf.org, www.gold.org.
- Real yields / breakevens: no clean source reachable (Treasury par real yields are on
  home.treasury.gov; FRED DFII10/T10YIE). NOT_RUN.
- COT: `Chainticks/cftc-cot` (CC-BY) covers 2026 only, after the cutoff: not useful; not fetched.
- FX rate differentials beyond US yields, central-bank policy, crypto on-chain and funding:
  no licensed source found on reachable hosts. UNMEASURED per symbol.
- Point-in-time vintages: none available; the one-day lag on Treasury yields is the only guard.

---

## Results (single run, code `36c219033`, after the pre-registration commit `0641e28ed`)

Full output: `.cache/hf-data/quant-research-r2.json` (gitignored; full H1 digests per symbol).
The mirror's July 2024 file was not fetched (it straddles the cutoff), so dev data ends 2024-06-30.

### Data quality (bunqi H1 vs committed Dukascopy / Coinbase H1, daily closes)

| symbol | H1 rows | from | weekday gaps >3 h | flat bars | >10σ spikes | overlap days | median abs log diff | days >0.5% apart |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| XAUUSD | 111,630 | 2006-03 | 116 | 1,369 | 36 | 2,447 | 0.00012 | 0.0% |
| EURUSD | 124,798 | 2002-05 | 579 | 2,002 | 62 | 2,461 | 0.00002 | 0.0% |
| GBPUSD | 124,588 | 2002-05 | 578 | 1,956 | 46 | 2,461 | 0.00005 | 0.0% |
| USDJPY | 124,699 | 2002-05 | 577 | 1,966 | 62 | 2,461 | 0.00003 | 0.0% |
| USDCHF | 124,603 | 2002-05 | 578 | 1,906 | 68 | 2,461 | 0.00008 | 0.08% |
| AUDUSD | 124,615 | 2002-05 | 580 | 1,991 | 58 | 2,461 | 0.00008 | 0.04% |
| BTCUSD | 56,522 | 2016-01 | 126 | 1,805 | 36 | 2,037 | 0.00032 | 8.9% |
| ETHUSD | 26,976 | 2020-01 | 119 | 50 | 17 | 965 | 0.00033 | 31.1% |

FX and gold agree with Dukascopy to a few hundredths of a percent. The crypto mirrors (OANDA CFD)
disagree with Coinbase on 9% (BTC) and 31% (ETH) of days by more than 0.5% — different venue and
session close; treat them as a different instrument, not a substitute. Gaps and flat bars are
mostly holiday/low-liquidity hours (not repaired).

### R2a — intraday + macro direction (logistic, next-day sign)

| unit | n | acc | majority | AUC (95% low) | skill rule | p | Holm | DSR | verdict |
|---|---:|---:|---:|---:|---|---:|---:|---:|---|
| XAUUSD | 4,207 | 0.512 | 0.525 | 0.502 (0.484) | fail | 0.99 | 1.0 | 0.002 | FAIL |
| EURUSD | 4,211 | 0.498 | 0.501 | 0.496 (0.479) | fail | 0.70 | 1.0 | 0.000 | FAIL |
| GBPUSD | 4,212 | 0.521 | 0.508 | 0.530 (0.513) | **pass** | 0.093 | 1.0 | 0.035 | FAIL |
| USDJPY | 4,212 | 0.513 | 0.519 | 0.518 (0.500) | fail | 0.72 | 1.0 | 0.000 | FAIL |
| USDCHF | 4,212 | 0.505 | 0.510 | 0.510 (0.492) | fail | 0.70 | 1.0 | 0.009 | FAIL |
| AUDUSD | 4,212 | 0.503 | 0.512 | 0.504 (0.487) | fail | 0.94 | 1.0 | 0.000 | FAIL |
| BTCUSD | 1,313 | 0.500 | 0.508 | 0.506 (0.475) | fail | 0.81 | 1.0 | 0.17 | FAIL |
| ETHUSD | 454 | 0.487 | 0.504 | 0.512 (0.467) | fail | 0.72 | 1.0 | 0.12 | FAIL |
| POOLED | 28,035 | 0.515 | 0.512 | 0.516 (0.508) | **pass** | 0.13 | 1.0 | 0.000 | FAIL |

### R2b — HAR vol-forecast sizing vs unsized long (daily Sharpe, costed)

| unit | sized | unsized | p | Holm | DSR | verdict |
|---|---:|---:|---:|---:|---:|---|
| XAUUSD | 0.0255 | 0.0207 | 0.16 | 1.0 | 0.15 | FAIL |
| EURUSD | −0.0090 | −0.0078 | 0.60 | 1.0 | 0.000 | FAIL |
| GBPUSD | −0.0168 | −0.0157 | 0.58 | 1.0 | 0.000 | FAIL |
| USDJPY | 0.0104 | 0.0107 | 0.52 | 1.0 | 0.016 | FAIL |
| USDCHF | −0.0179 | −0.0107 | 0.94 | 1.0 | 0.000 | FAIL |
| AUDUSD | −0.0084 | −0.0044 | 0.77 | 1.0 | 0.000 | FAIL |
| BTCUSD | 0.0233 | 0.0317 | 0.78 | 1.0 | 0.25 | FAIL |
| ETHUSD | 0.0522 | 0.0569 | 0.64 | 1.0 | 0.58 | FAIL |
| POOLED | 0.0631 | 0.0623 | 0.47 | 1.0 | 0.67 | FAIL |
| TimesFM-2.5 peer | — | — | — | — | — | NOT_RUN (no TimesFM commit) |

Design flaw disclosed: R2b_POOLED kept only dates where all 8 symbols have a forecast, so ETH's
short history cut it to 440 days.

Ledger: chain verifies; 30 distinct trials (12 before + 18 here); best ledger DSR 0.67 < 0.95.

## Verdict, round 2

**Still no edge.** 0 of 18 pass. For the first time two direction models clear the base-rate
skill check (GBPUSD: 0.521 vs 0.508, AUC lower bound 0.513; POOLED: 0.515 vs 0.512, lower bound
0.508). Neither survives the bootstrap (p = 0.09 and 0.13 before correction), Holm (1.0) or the
DSR (≈0). With 18 trials in this family, one or two skill passes at this margin are what chance
predicts. Vol sizing helps gold slightly again (0.021 → 0.026), as in round 1, and hurts or does
nothing elsewhere. Nothing is proposed to the owner.
