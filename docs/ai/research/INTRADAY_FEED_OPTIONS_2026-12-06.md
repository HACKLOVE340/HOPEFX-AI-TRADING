# Licensed intraday XAUUSD feed options (research, 2026-12-06)

## Method and limits (read first)
- Direct fetching of provider pages (developer.oanda.com, databento.com, polygon.io, twelvedata.com) FAILED: hosts not in this session's allowed network list. Facts below come from web-search result snippets that quote provider pages/blogs; each is labelled with the URL. Anything not seen is UNVERIFIED. Prices change: confirm on the live pricing page before purchase.
- No project/person identifiers were sent to any service.

## What already exists in the repo (/home/user/w-stripe)
- OANDA: brokers/oanda_stream.py (REST execution + historical candles; live streaming deliberately forbidden, raises StreamingForbiddenError); brokers/oanda_ws.py is a tombstone. Live prices are meant to come from data_feed/nuclear_streamer.py (Finnhub wss, symbol OANDA:XAU_USD, etc.).
- data_feed/sources/twelve_data.py (REST /price, /quote; free-tier assumptions) and alpha_vantage.py, yfinance_source.py; data_layer/feeds/gold/{goldapi,metals_api,metals_dev,metalpriceapi,commodity_api,yahoo}.py (spot snapshots, not 1-min history).
- POLYGON_API_KEY is referenced in data_feed/multi_source_feed.py (a key slot only; no dedicated adapter file found).
- IBKR: brokers/ibkr*.py, ibkr_fix_bridge.py, cme_comex.py (execution/FIX). MT5 adapters exist.
- NO adapter found for: Dukascopy, Databento, Tiingo, TrueFX, FXCM data, LSEG, Bloomberg.

## Comparison
| Provider | Spot vs futures | Granularity | History | Live type | Price/month | Key licence points | API | Repo adapter |
|---|---|---|---|---|---|---|---|---|
| OANDA v20 | Spot XAU_USD CFD (OANDA quotes) | candles S5..M1+ ; streaming ticks | M1 candles back years (depth UNVERIFIED; per-request cap UNVERIFIED, third parties cite 5000) | Broker streaming, execution-venue-consistent | Free with account (account funding rules apply) | API licence per OANDA entity; narrow permitted-use lists (e.g. own trading); no redistribution without written permission | REST + streaming | Candles/exec yes; streaming blocked by design |
| IBKR | COMEX GC futures (spot gold CFD availability UNVERIFIED) | ticks / bars via TWS API | Limited intraday history per request (UNVERIFIED) | Real-time with exchange subscription; per-quote snapshots $0.03 COMEX/NYMEX | Subscription; pro vs non-pro classes (businesses generally Professional) | Exchange-data rules; redistribution forbidden | TWS/Gateway API, FIX | Execution/FIX yes; market-data use UNVERIFIED |
| Databento | CME GC futures (GLBX.MDP3) | tick/MBO/1m | Historical pay-as-you-go from ~$0.50/GB (futures page) | Live via subscription, normalised feed | CME plan $199/mo from 2026-06-22 (tiers $199/$1,750/$4,500 listed) | Commercial users need CME licence; fees $973/exchange + per-user; API redistribution needs ILA and $2,170 distribution fee (2026 table; older figures conflict) | Python/REST/live gateway | None |
| Polygon.io / Massive | Forex incl. metals (XAUUSD coverage UNVERIFIED) | quotes, per-sec/per-min aggs | UNVERIFIED (one snippet: Jan 2021 to Aug 2025 range) | Websocket wss://socket.massive.com/forex; real-time from Currencies Starter | Starter $49 (real-time); Business higher (UNVERIFIED) | Commercial terms UNVERIFIED; minute websocket aggs on Business | REST + WS | Key slot only |
| Twelve Data | Spot XAU/USD (UNVERIFIED on page) | 1m+ | Deep (UNVERIFIED) | WebSocket needs Pro+ | Grow $79 / Pro $229 listed (some sources say from $29/$99) | Individual plans personal/internal only; companies need Business plan; redistribution needs separate agreement | REST + WS | Yes (REST price/quote only) |
| Alpha Vantage | FX_INTRADAY, GOLD_SILVER_SPOT (page not confirmed) | 1m+ | UNVERIFIED | Polling, not stream | Free 25 req/day; premium $49.99-$249.99 (aggregators; others cite $999-$1,999) | Free licence personal non-commercial; commercial requires written agreement | REST | Yes |
| Dukascopy | Spot XAUUSD | tick and bars | From 2003-05 per user reports (UNVERIFIED officially) | Historical download; live via JForex/FIX accounts | Free | Terms NOT retrieved: commercial reuse UNVERIFIED | Historical export, JForex | None |
| FXCM | Spot XAUUSD (REST candles coverage UNVERIFIED) | M1 candles | UNVERIFIED | Socket REST stream | Free with account | Terms UNVERIFIED; REST enablement via api@fxcm.com | Socket REST / ForexConnect | None |
| TrueFX | 15 major FX pairs; gold NOT confirmed | tick | From 2009 | Free web feed | Free | Terms UNVERIFIED | Download / feed | None |
| Tiingo | Forex; XAUUSD UNVERIFIED | up to 1 min | 3+ years (from Jan 2020), 140+ pairs | REST + WS | Free / Power $30 / Commercial $50 | Free and Power "Internal Use Only"; Commercial tier terms cut off (UNVERIFIED) | REST + WS | None |
| LSEG / Bloomberg | Spot and futures, all | tick | Decades | Enterprise feeds | No published price; terminal seats ~$2k-$32k/user/yr (third-party), B-PIPE/real-time feeds negotiated, plausibly five to six figures/yr | Negotiated enterprise licences | Proprietary APIs | None |

## Source URLs
- OANDA: https://developer.oanda.com/rest-live-v20/instrument-ep ; https://www.oanda.com/assets/documents/230/OC_-_API_License_Agreement_2021-04-06.pdf ; https://www.oanda.com/assets/documents/383/OEM_OANDA_API_Licence_v2_11.2020.pdf ; https://legal.oanda.com/oc/api_license_agreement_oc/en
- IBKR: https://investors.interactivebrokers.com/en/pricing/market-data-pricing.php?menu=B ; https://ibkb.interactivebrokers.com/tag/market-data
- Databento: https://databento.com/blog/updates-to-subscription-pricing ; https://databento.com/blog/introducing-new-cme-pricing-plans ; https://databento.com/legal/exchange-data-policy ; https://databento.com/legal/exchange-data-policy/cme-non-professional.md ; https://databento.com/futures ; https://databento.com/datasets/GLBX.MDP3/futures/GC
- Massive/Polygon: https://massive.com/docs/websocket/forex/quotes ; https://massive.com/blog/real-time-forex-data-plans
- Twelve Data: https://twelvedata.com/pricing.md ; https://support.twelvedata.com/en/articles/5332349-commercial-and-personal-usage ; https://twelvedata.com/pricing-business.md
- Alpha Vantage: https://alphavantage.co/premium ; https://alphavantage.co/terms_of_service
- Dukascopy: https://www.dukascopy.com/swiss/english/marketwatch/historical/?p=DFT ; https://www.dukascopy.com/europe/english/about/ournews/-dbl182596/
- FXCM: https://www.fxcm.com/za/algorithmic-trading/market-data/ ; https://fxcm-api.readthedocs.io/en/latest/restapi.html
- TrueFX: https://forexsb.com/wiki/fsb/manual/truefx_data (third party); https://finextra.com/pressarticle/30001/integral-launches-truefx-for-interbank-forex-access
- Tiingo: https://api.tiingo.com/products/forex-api
- Bloomberg/LSEG: https://www.bloomberg.com/professional/?p=3404 (no price) ; third-party estimates only

## Redistribution note
Storing data and computing features/risk internally is "internal use" for most vendors; showing prices to end users or exposing an API/charts is display/redistribution and is separately licensed (CME needs ILA + distribution fee; Twelve Data, Alpha Vantage, OANDA require separate written agreement). Decide this before choosing.

## Recommendation
1. OANDA v20 (primary; matches execution venue): free, spot XAUUSD, M1/S5 candles and streaming, adapter partly present. Caveats: licence limits use to own trading/internal; redistribution needs written permission; confirm candle depth/limits and that internal storage plus ML feature computation is allowed under the API licence of the contracting OANDA entity. Repo currently forbids streaming in brokers/, so add a data-layer streaming client (data_feed/) rather than reviving oanda_ws.
2. Databento CME GC futures (licensed, institutional-grade history for backtests): $199/mo plan, tick/1m history, clear commercial licence path, but it is futures (roll, basis vs spot, different session) and CME professional/commercial fees apply; redistribution costs extra. Use to train/validate; needs a new adapter.
3. Dukascopy historical (free, spot, tick from ~2003) as a research/backfill supplement only, after getting written terms confirming commercial use; or Massive Currencies Starter/Business ($49+) as a vendor-licensed spot alternative once XAUUSD coverage and commercial terms are confirmed on its pricing page. Twelve Data Business plan is the fallback because an adapter exists.
Trade-off: broker feeds are free and consistent with fills but contractually narrow; vendor feeds cost money but give explicit data licences. Training data should be a single consistent source (spot vs futures differ).
