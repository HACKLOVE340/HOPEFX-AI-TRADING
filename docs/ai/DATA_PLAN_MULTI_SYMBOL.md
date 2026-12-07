# Multi-symbol data plan (2026-11-29)

Owner rule (2026-11-29): data and ML plans are **multi-symbol**. XAUUSD stays
first-class; the universe also covers the FX majors, XAGUSD, and indices and
crypto wherever a licensed or usable feed exists. Each symbol has its own
data-quality record, skill ledger entry, walk-forward result and promotion
decision.

Every figure below was measured by running code, not by reading files:
`python scripts/measure_symbol_data.py` →
[`docs/audit/evidence/symbol-data-quality-2026-11-29.json`](../audit/evidence/symbol-data-quality-2026-11-29.json).
The script is the source of truth; this table is a snapshot of its output.

## 0. Dukascopy data is local-only (owner decision 2026-11-30)

> **Owner correction 2026-12-04:** brokers, OANDA included, are for **execution only**: not a data, feed or streaming source. The commercial data source is **undecided**; a licensed multi-asset (FX + gold + crypto) minute/tick source is wanted and is being shortlisted (MASTER_OUTSTANDING §A28, decision 7). The OANDA-first wording below is kept as the record of the earlier plan and is struck or annotated, not deleted.

Dukascopy's Terms of Use (read 2026-11-30, `www.dukascopy.com/swiss/english/legal-pages/terms-of-use/`)
license a download "ONLY for your own personal, non-commercial use" and forbid
redistribution without Dukascopy's prior written consent. So:

- ~~**The commercial source is the OANDA practice feed first**, for live data and,
  through its candles, for history.~~ *(Superseded 2026-12-04: brokers are execution-only; the data source is undecided.)* Dukascopy is not a commercial source for this
  platform.
- Every Dukascopy price file is **out of git going forward**: the AUDUSD, EURUSD,
  GBPUSD, USDCHF, USDJPY and XAUUSD exports under `data/approved_sources/ohlcv/`
  and `raw/`, `XAUUSD_D1_training.csv`, and the `dukascopy/ohlcv` and `raw`
  trees under `data/fresh_holdout/` (97 files, `git rm --cached`, listed in
  `.gitignore`). The manifests and validation summaries (hashes and counts, no
  prices) stay committed. **Git history was not rewritten**; that is a separate
  owner decision.
- A developer may keep a local copy for development only, at the same paths
  (gitignored), regenerated with `python scripts/fetch_approved_market_exports.py`.
- Without that copy: `ml.cached_series.load_cached_daily` refuses the five FX
  pairs with a message naming the restore command and the licence;
  `scripts/measure_symbol_data.py` reports them UNMEASURED; the ML benchmark
  already reports missing history as UNMEASURED; the chart-history route answers
  "all real data sources unavailable" instead of drawing bars. XAUUSD's daily
  training file is the frozen 40Y artifact, which is not Dukascopy, so it is
  unaffected. Its hourly chart history was the Dukascopy export, so that history
  is gone too until the OANDA feed serves it.
- Tests that need the local copy skip with the restore instruction when it is
  absent (`tests/unit/_local_market_data.py`); the absent state itself is
  tested by `tests/unit/test_dukascopy_data_is_not_committed.py`.
- The figures in §1 were measured with the local copy present; they are not
  reproducible from a clean clone without it.
- **Coinbase** (BTCUSD, ETHUSD): its terms are behind a bot challenge and have
  not been read; the owner will read them in a browser. Existing files stay as
  they are, and **no new Coinbase data is committed** until then.

## 1. Universe and what is on disk

Bars are counted as `ml.cached_series.load_cached_daily` serves them, i.e. after
off-session bars are dropped (§3). "Years failing" lists the latest complete years
that fail the clean-window rule; the clean window starts after the last of them.

| Symbol | Daily file served | Session | Bars | Span | Off-session dropped | OHLC violations | Clean since | Years failing (latest six) |
|---|---|---|---:|---|---:|---:|---|---|
| AUDUSD | `data/approved_sources/ohlcv/AUDUSD_D1.csv.gz` | weekday | 8,779 | 1993-01-04 → 2026-10-30 | 1,209 | 0 | **2003-01-01** (rule: 2003-01-01) | 2000, 2002 |
| BTCUSD | `data/approved_sources/ohlcv/BTCUSD_D1.csv.gz` | seven_day | 4,123 | 2015-07-20 → 2026-11-01 | 0 | 0 | **2016-01-01** (rule: 2016-01-01) | 2015 |
| ETHUSD | `data/approved_sources/ohlcv/ETHUSD_D1.csv.gz` | seven_day | 3,818 | 2016-05-18 → 2026-11-01 | 0 | 0 | **2017-01-01** (rule: 2017-01-01) | 2016 |
| EURUSD | `data/approved_sources/ohlcv/EURUSD_D1.csv.gz` | weekday | 13,355 | 1974-01-02 → 2026-10-30 | 1,224 | 0 | **2001-01-01** (rule: 2001-01-01) | 1983, 1984, 1985, 1986, 1999, 2000 |
| GBPUSD | `data/approved_sources/ohlcv/GBPUSD_D1.csv.gz` | weekday | 10,271 | 1986-02-10 → 2026-10-30 | 1,222 | 0 | **2001-01-01** (rule: 2001-01-01) | 1986, 1989, 1998, 1999, 2000 |
| USDCHF | `data/approved_sources/ohlcv/USDCHF_D1.csv.gz` | weekday | 10,497 | 1986-02-10 → 2026-10-30 | 1,224 | 0 | **2001-01-01** (rule: 2001-01-01) | 1986, 1998, 1999, 2000 |
| USDJPY | `data/approved_sources/ohlcv/USDJPY_D1.csv.gz` | weekday | 10,570 | 1986-02-10 → 2026-10-30 | 1,222 | 0 | **1990-01-01** (rule: 1990-01-01) | 1986, 1989 |
| XAUUSD | `data/frozen/XAUUSD_40Y_frozen.csv` | weekday | 6,571 | 2000-08-30 → 2026-10-30 | 0 | 0 | **2020-01-01** (rule: 2025-01-01) | 2018, 2019, 2021, 2022, 2023, 2024 |
| XAGUSD | — | — | — | — | — | — | UNMEASURED | data/real/multi/XAG_USD.csv is the LBMA silver fix, close-only; an OHLC feed (OANDA practice XAG_USD) is needed |
| NZDUSD | — | — | — | — | — | — | UNMEASURED | data/real/multi/NZD_USD.csv is a close-only FRED-style series; no OHLC on disk |
| USDCAD | — | — | — | — | — | — | UNMEASURED | data/real/multi/USD_CAD.csv is a close-only FRED-style series; no OHLC on disk |
| INDICES | — | — | — | — | — | — | UNMEASURED | no index history on disk (US500/NAS100/DE40); needs a licensed feed |

Notes from the measurement:

- **XAUUSD** keeps its recorded window, 2020-01-01. Its training file is the
  frozen 40Y artifact. Under the same rule, 2021–2024 fail on the open==close
  share: 5.2 % (2022) and 7.5 % (2024) of bars have open == close. That agrees
  with the frozen manifest's residual warning about manufactured gap-fill bars.
  Narrowing XAUUSD's window is the owner's decision, not this plan's.
- **EURUSD** before 1987 is open == close on every bar: a close-only fill, not
  OHLC. It is also not the euro before 1999. The rule puts it at 2001.
- Every FX export from Dukascopy carries a Sunday-open stub bar each week from
  2003, at about a quarter of a weekday's range. Those bars are dropped, about
  1,220 per pair (§3).
- **XAGUSD, NZDUSD and USDCAD** have only close-only series on disk
  (`data/real/multi/`: the LBMA silver fix, and FRED-style `DEX*` columns).
  **No index history is on disk.** These stay UNMEASURED: no OHLC is invented
  for them.

## 2. Sources: live first from the broker, history from a named licensed source

> **Owner correction 2026-12-04:** brokers, OANDA included, are for **execution only**: not a data, feed or streaming source. The commercial data source is **undecided**; a licensed multi-asset (FX + gold + crypto) minute/tick source is wanted and is being shortlisted (MASTER_OUTSTANDING §A28, decision 7). The OANDA-first wording below is kept as the record of the earlier plan and is struck or annotated, not deleted.

| Symbol | Live (first) | History on disk | Licence status |
|---|---|---|---|
| XAUUSD | OANDA practice `XAU_USD` | frozen 40Y (committed); the Dukascopy export is local-only (§0) | frozen file as recorded in `data/frozen/XAUUSD_40Y_frozen.manifest.json`; Dukascopy: personal, non-commercial only |
| EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD | OANDA practice `EUR_USD` … (commercial source, first) | Dukascopy D1, local-only (§0) | Dukascopy terms read 2026-11-30: personal, non-commercial use only, no redistribution; history must come from OANDA practice candles |
| NZDUSD, USDCAD | OANDA practice `NZD_USD`, `USD_CAD` | close-only only | an OHLC history source is needed; OANDA practice candles first (Dukascopy is not usable commercially) |
| XAGUSD | OANDA practice `XAG_USD` | LBMA silver fix, close-only | an OHLC source is needed before any model |
| BTCUSD, ETHUSD | an exchange feed (Coinbase). OANDA crypto availability depends on the region and is not verified | Coinbase Exchange D1, `data/approved_sources/` | terms unread (bot challenge); owner to read in a browser; no new Coinbase data committed until then |
| Indices (US500, NAS100, DE40) | OANDA practice CFDs, where the account offers them | none | needs a licensed history source; UNMEASURED |

*(Superseded 2026-12-04, owner: brokers are execution-only, so this paragraph no longer describes the plan; no feed is wired.)* ~~The OANDA practice feed is the first live source because the broker path is
already wired (`data_layer.feeds`, the OANDA adapters). Its candles also
become the reconciliation reference for each historical file. Nothing in this
plan switches a live feed on or touches the order path.~~

**Contract specs (Batch 1, D7).** The versioned per-symbol instrument spec has
not landed on this branch (searched on 2026-11-29). Until it does, the ML side
needs only these read-only fields from it: `symbol`, `session`
(`weekday` / `seven_day`), `pip_size`, `contract_size`, `quote_ccy`, and
`spec_version`. Today `session` is `ml.cached_series.SEVEN_DAY_MARKETS`.
TODO(D7): read `session` from the instrument spec once it lands, and record
`spec_version` in each walk-forward run.

## 3. Per-symbol data-quality contract

A symbol may train only when its series, as served, satisfies all of the
following. The checks live in `ml/cached_series.py` and
`scripts/measure_symbol_data.py`.

1. **OHLC present.** It has an open, high, low and close column. A close-only
   series is refused (`CLOSE_ONLY`), never filled.
2. **No contradictions.** `IntegrityReport.clean`: 0 high<low, 0 high below the
   body, 0 low above the body, 0 non-finite prices. `DirectionDataset.from_cached`
   refuses otherwise.
3. **Session.** A weekday market carries no Saturday or Sunday bar. These are
   dropped and the count is recorded in `CachedSeries.off_session_dropped`. This
   is the rule the frozen XAUUSD file applied.
4. **Clean window.** Every complete year from `CLEAN_SINCE[symbol]` onward
   passes the rule: open==close share ≤ 5 %, ≥ 240 bars (≥ 360 for a seven-day
   market), no gap > 4 days (> 2 for seven-day), and 0 violations. The EURUSD
   date is floored at 1999. A test holds `CLEAN_SINCE` equal to the evidence
   file. `clean_since(symbol)` raises for an unknown symbol instead of lending it
   gold's date.
5. **Frozen test split.** No bar on or after `ml.benchmark.data.FROZEN_TEST_START`
   (2024-07-10) reaches `DirectionDataset.from_cached` for any symbol, XAUUSD
   included (owner decision 2026-11-29), until the owner approves Gate C.
6. **Freshness.** `CachedSeries.is_stale_beyond(budget)` is checked by
   whichever consumer uses the series. All on-disk daily files end between
   2026-10-30 and 2026-11-01, so every one is older than the 3-day default.

## 4. Storage layout

```
data/approved_sources/raw/<SYM>_<TF>_raw.csv       as fetched (sha256 in manifest.json)
data/approved_sources/ohlcv/<SYM>_<TF>.csv.gz      normalised export (sha256 + validation in manifest.json)
data/frozen/<SYM>_<...>_frozen.csv + .manifest.json  cleaned training artifact, steps recorded
data/real/                                         licensed close-only and tick material (README.md)
docs/audit/evidence/symbol-data-quality-<date>.json  per-symbol quality record (this plan)
```

The rule for a new symbol: put it in `approved_sources` with a manifest row,
register it in `ml.cached_series.DEFAULT_FILES`, re-run
`scripts/measure_symbol_data.py`, and copy the measured date into `CLEAN_SINCE`.
The test fails until that date matches the evidence.

## 5. Retrain cadence (proposed; owner to confirm)

- **Data refresh:** weekly per symbol from the broker feed. Re-run the quality
  record after each refresh, and refuse a refresh that fails §3.
- **Measurement:** monthly, run `python scripts/ml_benchmark.py` (every symbol,
  every declared target) and the per-symbol component-skill measurement.
- **Promotion:** never on a schedule. A model is a candidate only when it passes
  `ml.oos_skill.skill_over_base_rate_check` (or the regression gate) on its own
  symbol after the family correction. It then needs a human approver who is not
  the proposer. A no-skill result is recorded and nothing is registered.

## 6. Per-symbol ML state (2026-11-29)

See `docs/audit/evidence/ml-benchmark-prior.json`, measured 2026-11-24. That
run covers development rows only, before 2024-07-10. It was **not re-run** for
this plan.

- **Volatility (h=1):** HAR beats persistence on every one of the 8 symbols
  (PASS), and ridge and HGB beat HAR on none.
- **Regime and adverse move:** no candidate beats its best baseline on any symbol.
- **Strategy components (measured 2026-11-29):** 0 of 77 strategy-symbol pairs pass
  on the 7 non-XAUUSD symbols
  ([`component-skill-per-symbol-2026-11-29.md`](../audit/evidence/component-skill-per-symbol-2026-11-29.md)).
  Every weight is 0, and a symbol with no ledger file also weighs 0
  (`ml.component_skill.ledger_for`).
- **Direction:** ~~**NOT_RUN** on every symbol. Training direction models is
  outside the owner-approved scope.~~ *Corrected 2026-12-04 against the committed
  evidence:* `docs/audit/evidence/ml-benchmark-direction-2026-11-29.json` records
  36 direction trials **run and FAIL** (counts PASS 18 / FAIL 108 / NOT_RUN 0 of
  126; `trained_scope` includes direction; `frozen_test_read: false`), after the
  owner's 2026-11-29 approval added direction to `APPROVED_TRAINING_SCOPE`
  (commit 4460634a3). Owner decision 2026-12-04 (§A28, decision 10): volatility
  first; direction only as a pre-registered experiment within that scope.

**Disclosure (2026-11-29).** The RL results recorded on 2026-11-08 (numpy PPO,
holdout 2024-11-15 to 2026-10-30: -6.34%, +3.66%, +0.01% for seeds 0/1/2) were
scored inside the frozen test split. `ml/trainers/rl_policy.py::development_candles`
now stops before 2024-07-10, so those figures are a disclosure, not a result.
