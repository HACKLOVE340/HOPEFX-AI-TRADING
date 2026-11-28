# Data depth by symbol, 2026-11-24

Measured from the committed files by a read-only script. **Nothing was fetched or generated in this run:** the session's egress policy refused every approved-source host (HTTP CONNECT 403), so the seven missing symbols are UNMEASURED, not zero and not estimated. Machine-readable form: `data-depth-2026-11-24.json`.

Scope (owner decision): all 15 symbols in `api/auth.py::DEFAULT_ALLOWED_SYMBOLS`, H1 and D1 first; M1/M5 for the most liquid symbols later.

| Symbol | H1 bars | H1 span | H1 gap | D1 bars | D1 span | D1 gap | Quality flags |
|---|---|---|---|---|---|---|---|
| XAUUSD | 70,062 | 2015-01-01 to 2026-10-30 | 5.40% | 8,191 | 1999-06-03 to 2026-10-30 | 2.45% | H1: zero_range_bars=90 |
| XAGUSD | UNMEASURED | - | - | UNMEASURED | - | - | close-only 1968-01-02..2026-02-25, 14,688 valid of 14,707, 485 weekdays absent |
| XPTUSD | UNMEASURED | - | - | UNMEASURED | - | - | none flagged |
| EURUSD | 73,758 | 2015-01-01 to 2026-10-30 | 0.96% | 14,579 | 1974-01-02 to 2026-10-30 | 3.11% | H1: zero_range_bars=1 |
| GBPUSD | 73,755 | 2015-01-01 to 2026-10-30 | 0.97% | 11,493 | 1986-02-10 to 2026-10-30 | 3.33% | H1: zero_range_bars=1 |
| USDJPY | 73,758 | 2015-01-01 to 2026-10-30 | 0.96% | 11,792 | 1986-02-10 to 2026-10-30 | 0.52% | H1: zero_range_bars=1 |
| USDCHF | 73,750 | 2015-01-01 to 2026-10-30 | 0.97% | 11,721 | 1986-02-10 to 2026-10-30 | 1.20% | H1: zero_range_bars=2 |
| AUDUSD | 73,757 | 2015-01-01 to 2026-10-30 | 0.96% | 9,988 | 1993-01-04 to 2026-10-30 | 0.52% | none flagged |
| USDCAD | UNMEASURED | - | - | UNMEASURED | - | - | close-only 1971-01-04..2025-12-31, 13,797 valid of 14,348, 551 weekdays absent |
| NZDUSD | UNMEASURED | - | - | UNMEASURED | - | - | close-only 1971-01-04..2025-12-31, 13,775 valid of 14,348, 573 weekdays absent |
| BTCUSD | 98,876 | 2015-07-20 to 2026-11-01 | 0.06% | 4,123 | 2015-07-20 to 2026-11-01 | 0.00% | H1: zero_range_bars=4 |
| ETHUSD | 91,467 | 2016-05-18 to 2026-11-01 | 0.23% | 3,818 | 2016-05-18 to 2026-11-01 | 0.05% | H1: zero_range_bars=81 |
| USOIL | UNMEASURED | - | - | UNMEASURED | - | - | none flagged |
| NAS100 | UNMEASURED | - | - | UNMEASURED | - | - | none flagged |
| US30 | UNMEASURED | - | - | UNMEASURED | - | - | none flagged |

## Reading the table

* Source of every measured row: `data/approved_sources/ohlcv/*.csv.gz` (Dukascopy for FX and gold, Coinbase Exchange for BTC and ETH). All 16 H1/D1 sha256 values match `manifest.json` (re-hashed now). The manifest records source, source symbol, raw sha256 and the source-reference page, but **no licence field**.
* Gap % is missing bars against an estimated trading calendar (weekday hours, or weekdays for D1), so market holidays count as gaps. It is a coverage estimate only. Notable single gaps: GBPUSD D1 has a 120-day hole (1998-06-01 to 1998-09-29); XAUUSD D1 has a 13-day hole (2000-04-14 to 2000-04-27). Neither was filled.
* `zero_range_bars` (high == low) are real flat bars at illiquid hours (XAUUSD 90, ETHUSD 81), reported, not removed. Manifest notes 122 source-invalid XAUUSD D1 rows were dropped by the fetcher, not repaired.
* `ml.cached_series.CLEAN_SINCE` names only XAUUSD (2020-01-01); no clean-since window is defined for any other symbol, so training on the older FX history has no recorded repair boundary.
* XAGUSD, USDCAD and NZDUSD have **close-only** daily series in `data/real/multi/` (no open, high or low, so no H1 and no true D1 OHLC). USDCAD and NZDUSD are FRED H.10 noon buying rates; the XAGUSD file is a silver price series whose provenance is not recorded in `data/real/README.md` (the README documents gold only). Those two FRED series stop at 2025-12-31 and the silver series at 2026-02-25.
* XPTUSD, USOIL, NAS100, US30: no file of any kind in the repository.

## Egress test

Five hosts tried with one small request each through the agent proxy (no TLS bypass): `datafeed.dukascopy.com`, `api.exchange.coinbase.com`, `fred.stlouisfed.org`, `query1.finance.yahoo.com`, `stooq.com`. All returned `CONNECT tunnel failed, response 403`. The owner must allow the needed hosts in the environment's network settings; this run changed nothing.

## Follow-up, same day: Dukascopy egress approved — still nothing fetched

The owner approved `datafeed.dukascopy.com` on this environment's allowlist after the test above. Re-tested with the repository's own client code, not a bare guess:

* **Reachable, with real data, through the tunnel.** `data_layer.replay.dukascopy.DukascopyFetcher` against `https://datafeed.dukascopy.com/datafeed/{SYMBOL}/{YYYY}/{MM}/{DD}/{HH}h_ticks.bi5` returned genuine LZMA-compressed tick bi5 blobs (confirmed by direct `curl` and by decoding through the fetcher) for `XAUUSD`, `USDCAD` and `NZDUSD`. The class's `aiohttp.ClientSession` does not pass `trust_env=True`, so it bypasses this sandbox's proxy by default (`Name or service not known`) — not a repository defect, a sandbox-specific gap, reported here rather than patched.
* **`XAGUSD` not confirmed either way.** Every attempt (about a dozen, spaced out, including one after a 90 s wait) returned Dukascopy's own `429 {"error": "Too Many Requests. For instructions, see: https://wiki.dukascopy.com/en/development/data-export/"}` — a real rate-limit response from Dukascopy itself, not the agent proxy. Status: **undetermined**, not "unsupported."
* **`XPTUSD` got two genuine `404 Not Found` (nginx) responses**, at the same hourly path that worked for other symbols, on two different years (2024, 2025) — after clearing two 429s first. Suggestive that Dukascopy does not serve this symbol under this exact path/code, but not proven against an authoritative instrument list (see below). Status: **undetermined**.
* **`USOIL`, `NAS100`, `US30` were never probed.** Dukascopy's commodity/index CFD codes are known not to follow the plain-currency-pair convention used by `DUKA_SYMBOLS` (e.g. likely index codes such as `USA30IDX`/`USATECHIDX` and separate commodity codes for crude), so guessing a code and reading a 404 as "does not exist" would be unreliable. Stopped rather than guess.
* **No data was fetched into the repository.** The approved pipeline, `scripts/fetch_approved_market_exports.py::run_dukascopy`, shells out to `npx --yes dukascopy-node`, and that command was refused by this session's permission system (classified `[Undermining Oversight]`) before it could run. This blocks Task 2 (XAGUSD/USDCAD/NZDUSD H1+D1 fetch with manifest/provenance) entirely in this session — not a Dukascopy or network problem. Using the lower-level `DukascopyFetcher` directly to write files by hand was deliberately not done: it bypasses the approved pipeline's symbol table, decimal-factor and provenance conventions, and risks exactly the kind of improvised schema the owner's correction register already warns against.
* **A price-scale anomaly, not acted on:** `DukascopyFetcher._decode_bi5`/`fetch_ohlcv` divides every instrument's raw tick value by the single constant `_PRICE_FACTOR = 100_000`. For XAUUSD on 2024-01-02 this produced mid prices of ~20.6, two orders of magnitude below the real ~2,060 gold price that day — the committed `XAUUSD` D1 row for the same date should be checked against this. If real, the same fixed divisor would also mis-scale `XAGUSD` (and any newly added symbol) rather than simply failing closed. Not fixed here — reported for the owner/next session, since it is outside this task's scope and the fetcher's tested path (via `fetch_ticks`) also raised a `tz`-aware `ValueError` on a timezone-aware `datetime` input, a usage/API-contract issue worth tightening before this class is used to produce committed data.
* **Licence/schema:** the manifest (`data/approved_sources/manifest.json`) records source, source symbol, raw sha256 and the source-reference page at the per-export level — no licence field exists anywhere in the schema, not only at the top level. Adding one is a schema change and an owner decision, not something done here.
* **Owner decisions needed:** (1) permission for this session (or a successor) to run `npx dukascopy-node`, which is also unpinned to a version; (2) whether Dukascopy's documented rate-limit terms (the 429 body links `https://wiki.dukascopy.com/en/development/data-export/`) are compatible with how this platform intends to pull history, i.e. a licensing/ToS question, not just a technical one; (3) the real Dukascopy instrument codes (if any) for platinum, crude oil, NAS100 and US30 — not established here; (4) `CLEAN_SINCE` boundaries for XAGUSD/USDCAD/NZDUSD once real OHLC history exists — no evidence was gathered to set one, so none is proposed.
