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
