# HOPEFX data path + vendor re-rank (2026-12-04). Read-only research. Not legal advice.
Source tree: git origin/claude/brave-hamilton-f9ih9s (read via git show/grep; nothing executed). Vendor terms read via Firecrawl scrape; pages cached 2026-12-02/03 by Firecrawl, so terms may have changed since.

## PART 1 - the real data path today

### Price (live) path
- docs/architecture/DATA_PATH.md: MarketDataOrchestrator -> GoldFeedManager (goldapi, metalpriceapi, metals_api, metals_dev, commodity_api: spot-gold REST pollers, keys required) + MultiSourceTickFeed (config/multi_source_feed.yaml: twelve_data -> alpha_vantage -> yfinance, 2s poll) -> data_layer.quotes.get_market_quote. No key = `available:false` + reason code, never an invented price.
- core/startup_factories.py:2540-2640 init_price_engine: NuclearStreamer (Finnhub/TwelveData/Polygon WS, ONE symbol only = first of SIGNAL_ENGINE_SYMBOLS) only if FINNHUB_API_KEY/TWELVE_API_KEY/POLYGON_API_KEY set; plus RealTimePriceEngine REST fallback. Docstring says "OANDA is never used as a price source" (but see broker flags below).
- data/real_time_price_engine.py:172,415 default to Coinbase Exchange WS/REST (crypto only; :461 prefixes). BUT startup passes websocket_url/rest_url as "" (startup_factories ~2624) so `config.get(key, default)` returns "" not the Coinbase default -> Coinbase path appears inert unless WS_PRICE_FEED_URL/REST_PRICE_FEED_URL are set. INFERRED from reading, not executed.
- real_time_price_engine.get_ohlcv docstring (~985-1030): falls to a SIMULATED feed (labelled source="simulated") when no real source and watchdog started it, then yfinance only if config declares a ticker, then paper-broker synthetic bars.
- Per symbol (config/multi_source_feed.yaml):
  - XAUUSD: yfinance_ticker "" (deliberate; Yahoo delisted, GC=F is futures); alpha_vantage "XAU/USD", twelve_data "XAU/USD". data_layer/feeds/gold/yahoo.py is a stub that raises ("unsupported_instrument"). So XAUUSD live = the 5 gold REST pollers and/or Twelve Data/Alpha Vantage, ALL key-gated, free tiers.
  - EURUSD/GBPUSD/USDJPY/USDCHF/AUDUSD/USDCAD/NZDUSD: yfinance tickers set (EURUSD=X, JPY=X ...) as keyless fallback; twelve_data/alpha_vantage primary if keyed.
  - BTCUSD/ETHUSD: yfinance BTC-USD/ETH-USD, twelve_data BTC/USD, alpha_vantage BTC; plus (inert-by-default, see above) Coinbase.
  - Indices NDX/DJI: yfinance ^NDX/^DJI, twelve_data NDX/DJI.
- ADR 0023 (accepted 2026-10-28): order flow/tick-level endpoints REFUSE symbols with no ingested ticks until an owner-chosen tick source exists. No tick source is subscribed.

### History path
- /api/trading/ohlcv (api/trading.py ~6157-6600): live engine -> bundled approved exports (data/approved_sources/ohlcv {SYM}_{H1,H4,D1,W1,MN1,Q1}.csv.gz, `source:"bundled_history", historical_only:true, as_of`) -> yfinance -> XAUUSD D/W bundled 40y CSV -> 503 naming what would work. Sub-hourly (1m/5m/15m/30m) REFUSED with available_timeframes. Resampling daily to "intraday" is declared fabrication.
- docs/ai/DATA_PLAN_MULTI_SYMBOL.md section 0 (owner decision 2026-11-30): Dukascopy exports (EURUSD,GBPUSD,USDJPY,USDCHF,AUDUSD,XAUUSD H1/D1) are LOCAL-ONLY, git rm --cached (97 files), history not rewritten. Without local copy ml.cached_series refuses the 5 FX pairs (ml/cached_series.py:94-105 LOCAL_ONLY_HINT), scripts/measure_symbol_data.py reports UNMEASURED, and chart route says "all real data sources unavailable". XAUUSD's hourly chart history WAS the Dukascopy export, so it is gone until another feed serves it (doc line ~39).
- What IS in git for history: data/approved_sources/ohlcv BTCUSD/ETHUSD H1..Q1 (Coinbase Exchange, committed; manifest says source "Coinbase Exchange"); data/frozen/XAUUSD_40Y_frozen.csv (daily, 2000-2026, clean-since 2020-01-01); data/real/multi/*.csv (close-only FRED/LBMA style: AUD,EUR,GBP,NZD,CAD,CHF,JPY, XAG, BTC) - close-only => refused for training (CLOSE_ONLY); data/real/README.md lists (gitignored/not committed) XAUUSD_1m/3m/5m.csv (getdata-finance GitHub repo, "MIT", 2026-03-26..2026-09-25, 179,662 M1 rows), LBMA daily 1968-2026 (close-only), Touhid-HZ tick sample weeks 2026 (8.19M ticks). Upstream provenance of those GitHub M1/tick files is unstated (a MIT repo licence does not establish rights to the underlying quotes) -> UNREAD/lawyer item.
- data/research/XAUUSD_D1_oanda_84701973ca.csv(.provenance.json): OANDA v20 candles collected by a third-party GitHub Action repo (user1-2-3-4/oanda-data-collector) - broker-sourced history via a third party.
- Unmeasured/refused: XAGUSD, NZDUSD, USDCAD (close-only), indices (no history on disk), all sub-hourly, order flow (ADR 0023), UNMEASURED FX pairs when local Dukascopy copy absent, XAUUSD intraday.

### Where XAUUSD intraday stands
- Live: only via key-gated spot-gold REST pollers / Twelve Data / Alpha Vantage free tiers (poll 2s - will exhaust free quotas; unmeasured here). No tick source (ADR 0023).
- History finer than daily: none committed. Bundled XAUUSD H1 = Dukascopy, now local-only/personal-non-commercial. Free-tier stopgap only.

### BROKER-AS-DATA-SOURCE flags (owner rule: brokers are EXECUTION ONLY) - file:line on the branch
1. data/scheduler.py:12 "Primary source: OANDA practice REST API" for M1..M OHLCV; :72-93 OANDA URLs/env; :184 _fetch_oanda; started via core/startup_factories.py:839 `ds = DataScheduler()`. Fallback yfinance (:291).
2. data/market_ingest.py:16 "Connects to OANDA ... for live XAUUSD ticks", :63 INGEST_EXCHANGE default "oanda", :287-295 OANDA REST polling; instantiated at core/main_loop.py:76 `self._ingest = MarketIngest()`.
3. scripts/backfill_h1.py:13,27-28,142-176 backfills H1 from OANDA practice; ALSO "Falls back to yfinance (GC=F proxy)" (:28) - contradicts CLAUDE.md "do not put a yfinance ticker back" and the no-futures-for-spot rule.
4. data_feed/engine.py:13,284,463-468,547-557 and data_feed/mt5_backup.py:7: MT5 demo account as last-resort price source (fallback_order goldapi, metalpriceapi, mt5_demo). market_data/mt5_live_feed.py, market_data/ibkr_feed.py: broker-side feeds (market_data/ is "broker-side feeds" by ADR 0013).
5. docs/ai/DATA_PLAN_MULTI_SYMBOL.md:20-21,39,91-99: names "OANDA practice feed first" as THE commercial source for live data and history of every FX pair/XAU/XAG/indices. This is now contradicted by the owner's new rule and should be rewritten.
6. ml/cached_series.py:98-103 and :117 (hint strings "the commercial source is the OANDA practice feed"); api/trading.py:6198 error hint "Configure a live data feed (GOLDAPI_IO_KEY, OANDA_API_KEY, etc.)"; docs/LIVE_DATA_SETUP.md table row "OANDA_API_TOKEN ... live broker prices + execution" and its verify step.
7. Internal inconsistency: core/startup_factories.py:2540 docstring "OANDA is never used as a price source" vs items 1-2 above.
8. OANDA practice-account data licence text itself remains unread (earlier session) - and moot if brokers are dropped as data sources.

### Free/stopgap vs licensed; restrictions (as read)
- yfinance: unofficial scrape of Yahoo; Yahoo ToS not read here; XAUUSD absent; futures/ETF proxies refused by design. Stopgap.
- Twelve Data / Alpha Vantage: free tiers; Twelve Data ToS 2.3(l) "Use Free Tier data for commercial purposes" barred; 16.2 delete all Data within 30 days of termination; 2.3(g) cache beyond Documentation timeframes barred (timeframes NOT found - docs index page has no cache clause; unread).
- Gold REST pollers (goldapi etc.), Finnhub/Polygon WS: key-gated; terms unread in this task (Polygon=Massive: ML training barred unless expressly permitted - prior finding).
- Dukascopy: personal non-commercial, no databases (prior finding) - local-only.
- Coinbase: see Part 2; NEW: market data terms BAR ML training. Directly affects the committed BTCUSD/ETHUSD exports used as ML inputs.
- LBMA fix, FRED: public benchmarks, close-only/daily.

## PART 2 - minute/tick vendor re-rank (owner constraints: SPOT XAUUSD; KEEP data permanently; owner-only now, convertible later; ML train/backtest allowed; multi-asset FX+gold+BTC/ETH)

### New terms read this session (exact quotes)
KIBOT (https://www.kibot.com/license.html, buy page https://www.kibot.com/buy.html; vendor Oricsoft)
- Grant: "non-exclusive, non-transferable, revocable license"; "The Licensee warrants that he will not resell or redistribute the Data or the Software."; "The Data is for the Licensee's own internal use only."; two computers; "The Licensee may copy the Data and Software for archival purposes".
- AI/ML: "The Licensee may process the Licensee's own copy of the Data with AI tools and services, on the Licensee's computers or in the cloud ... Notwithstanding the definition of Data, aggregate results derived from the Data, such as statistics and backtest summaries, may be shared, and models and trading strategies built from the Data may be used to trade."
- Retention: "Data already delivered to the Licensee is his to keep permanently. The end of an update period, the cancellation or lapse of a subscription, and the termination of this License do not require the Licensee to delete Data he has already downloaded ... The restrictions on resale, redistribution, rental, and transfer continue to apply to it."
- Termination: "terminate automatically if the Licensee fails to comply with the limitations".
- Buy page: "A one-time purchase gives you the full history immediately, with daily updates for the first 45 days, then free quarterly updates at 3, 6, and 9 months. Download access lasts one year from your last purchase, and files you download are yours to keep."
- Coverage/price (one-time, per package): Forex "Top 25 FX pairs" 1-minute $210, 1min+bid/ask $300, (30m $60, 15m $90, 5m $150); "Ten major FX pairs" 1-minute $140, 1min+bid/ask $200, tick+bid/ask $440. "One-minute bars back to 2009, tick and bid/ask data back to 28 September 2009, XAUUSD tick and bid/ask from July 2013" (Top 25). RESOLVED (https://www.kibot.com/historical-data/top-25-forex-pairs-1-minute-intraday-data.html, 25 instruments, exchange "Interbank"): "XAUUSD | Gold (spot) / US Dollar | Interbank | 2014-01-02" and "XAGUSD | Silver (spot) | 2014-01-01"; the 23 FX pairs (incl. EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, USDCAD, NZDUSD) start 2009-01-02. 1-minute package $210 bundles 30/15/5-min; 1min+bid/ask $300; tick+bid/ask $650. So XAUUSD M1 = spot, only ~2014 onward (~12.9y), not 2003/2009 as for FX. Forex is Bid/Ask feed, volume = tick count only. No crypto offered (not seen). Bundle $990 one-time, 38,100 instruments, 1 year download access.
- Caveat: the "Use with AI tools" paragraph and the "keep permanently" paragraph look like recent additions (Firecrawl cache 2026-12-03). Archive a dated copy (print/PDF) of license.html at purchase time; get written confirmation by email. Source of Kibot's forex data (which banks/venue) not stated in what I read -> UNREAD.
- Personal vs professional: the licence does not distinguish; it says "own internal use only". Whether a company/commercial-trading owner is covered by "internal use" = lawyer question.

COINBASE MARKET DATA TERMS (https://www.coinbase.com/legal/market_data, "Last updated: August 7, 2026") - READABLE via Firecrawl
- Grant 02: "nonexclusive, nontransferable, non-sublicensable, revocable, limited license, solely for you and/or the officers and employees of your entity ... exclusively for you or your entity's personal or research purposes and may not be used to build an application intended for use by end users other than for you or your officers/employees."
- 03(5) EXACT: "Use any Market Data to, or permit or authorize any third party to, in whole or in part, develop, train, fine-tune, teach, validate, benchmark, or otherwise improve any artificial intelligence or machine learning model, algorithm, chatbot, agent, or other automated system, whether generative or non-generative, or for any other purpose related to the research, development, or operation of artificial intelligence technologies."
- 03(2): no redistribution/display of Market Data or "Derived Works" outside your organization; 03(3)/(4): no benchmarks/indexes/valuations from Market Data ("Derived Works includes combinations").
- 05: "Coinbase may from time to time, without notice ... withdraw, suspend, or change the Market Data or your access"; 06 terms changeable unilaterally. No retention/deletion clause in the text read (silent on storage after termination).
- Docs say the public Exchange market-data APIs are governed by this document (docs.cdp.coinbase.com Exchange welcome page). => Coinbase candles are NOT usable for ML training/validation/benchmarking under these terms. Applies to the already-committed data/approved_sources BTCUSD/ETHUSD exports if they were obtained via the Exchange API (manifest source "Coinbase Exchange"; fetch script scripts/fetch_approved_market_exports.py COINBASE_SYMBOLS). Whether the Aug-2026 clause applied when they were fetched (2026-11-02, after) = yes, fetched after the update date. Lawyer item. This is a repo risk to flag now regardless of vendor choice.
- Coinbase Institutional sells "ready-to-use historical datasets" and lists redistribution partners (Kaiko, CoinMetrics, CCData, Architect, Digital Asset Research): terms for those datasets UNREAD.

TWELVE DATA (raw/twelve.md, re-read clauses; the docs 'permitted timeframes' page NOT found)
- 2.2(a) "Access, receive, process, and store Data solely for Internal Use (or as otherwise permitted by your Subscription Tier or add-ons)"; 2.2(c) "Create Derived Data that cannot be reverse-engineered to recreate the original Data"; 2.3(g) "Store or cache Data beyond permitted timeframes specified in the Documentation" (timeframes: UNREAD, the https://twelvedata.com/docs index has no such text); 2.3(l) "Use Free Tier data for commercial purposes"; 6.2 "Customer retains rights to Derived Data created in compliance with this Agreement."
- 16.1 "Customer may retain Data only: (a) For duration permitted by subscription"; 16.2 "Upon termination or expiration: (a) All Data must be deleted within 30 days (b) Certification of deletion required if requested". => RENTAL. No ML clause found by keyword. Covers XAU/USD (site shows 1min..monthly) - M1 history depth UNREAD.

HISTDATA.COM (free; https://www.histdata.com/f-a-q/, /download-free-forex-data/)
- Coverage: XAU/USD, XAU/AUD, XAU/CHF, XAU/EUR, XAU/GBP, XAG/USD, EUR/USD, GBP/USD, USD/JPY, USD/CHF, AUD/USD, USD/CAD, NZD/USD + many crosses, WTI, BCO, indices. NO crypto. "We can only deliver you time ordered Tick and M1 (1 minute) data", zip per pair/year/month, bar prices "based on the tick Bid price", EST no-DST. Volume removed.
- Licence: NO licence/terms text found; /terms-of-service/ is 404. FAQ only: "Since it's free data, you'll not get from us any kind of warranty or certification. Use the data at your own will and risk." and "(we're not selling the data!!!)" re FTP fee ($27 PayPal for FTP/SFTP). Data origin (which feed) not stated. Latest post seen: Nov 2022 (update posts) - current coverage end date for XAUUSD UNVERIFIED. => rights UNREAD = unlicensed-by-silence; do not rely on it for anything beyond personal research without a written answer.

TRUEFX (https://www.truefx.com/, /truefx-historical-downloads-2/)
- "As a technology company, we can offer you historical tick-by-tick market data, at zero cost to you" after free registration; "16+ major currency pairs, top-of-book, tick-by-tick"; prices from Integral OCX; crypto from Mint Exchange (paid only). Terms shown only at registration -> UNREAD (third-party article fxmacrodata.com confirms terms not public). XAUUSD in the free archive: UNVERIFIED (page says "FX and metals prices" for the stream, but the free archive file list is behind login). Live stream $4,950/mo Professional - irrelevant.

TICK DATA LLC (https://www.tickdata.com/product/historical-forex-data/)
- "historical intraday spot Forex data is available from May 1, 2008"; "Over 2,000 spot Forex data pairs"; tick bid/ask + prebuilt 1-minute bars (built from Bid side); "95+ contributors"; ASCII files; "Subscription updates available". Pricing and licence NOT public (form: "Institution, Academic, or Individual?"): UNREAD. Whether XAUUSD spot is in the pair list: UNREAD (list is an xlsx download). Likely the highest-quality option; price likely much higher than Kibot (unknown).

TICKSTORY / MARKETDATA HUB / dukascopy-node: all are downloaders of DUKASCOPY data. MarketData Hub: "We sell software, not the data ... your machine fetches it directly from Dukascopy Bank SA ... Your use of the retrieved data is subject to the source's terms." Therefore they inherit Dukascopy's personal-non-commercial / no-database terms; they do NOT solve the licence. (Dukascopy XAUUSD ticks from 2003-05-05, daily from 1999-06-03; but licence unchanged.)

FINNHUB (pricing page): Forex and crypto candles are marked "Premium"; pricing page lists Free vs "All-In-One $3500/month" with "License: Personal Use. Terms apply". ToS text UNREAD; XAUUSD coverage UNREAD; far too expensive for the goal. EODHD (https://eodhd.com/financial-apis/terms-conditions): Intraday forex+crypto 1-minute "since 2009" on the EOD+Intraday plan (EUR 29.99/mo; "Type of Usage: Personal use"); terms page read = personal vs professional definition, NON-REFUNDABLE; NO clauses on storage/ML/redistribution on that page (they may be in another document: UNREAD). XAUUSD coverage under forex/commodities UNVERIFIED (commodities listed "Metals ... beta"). Rental/subscription; retention after cancel UNREAD.

KAIKO / CCDATA / CoinMetrics: institutional; pricing-and-contracts page exists but contract text UNREAD; no sign of individual perpetual download. CRYPTODATADOWNLOAD: search returned nothing about its site/licence - UNREAD.

### Carry-forward findings (earlier session, unchanged): Tiingo Power allows predictive-model training but demands deletion of all data incl. backups on cancel (rental); Massive/Polygon bars ML training unless expressly permitted; Binance Vision CC BY-NC-SA 4.0 and forbids live proprietary execution; Dukascopy personal non-commercial, bars databases; Databento futures only; FirstRate no XAUUSD, terms 404; OANDA = broker, dropped.

### RANKING

(a) XAUUSD spot minute data, owner constraints (keep forever + ML ok + owner-only):
1. KIBOT - the only vendor read this session whose own licence text (i) lets you KEEP downloaded data permanently after cancel/lapse, (ii) expressly allows ML/AI processing and "models and trading strategies built from the Data may be used to trade", (iii) is a one-time purchase (not rental). XAUUSD included in Top-25 FX package (tick/bid-ask from 2013-07; M1 bars start date for XAU UNREAD). Cost: ~$210 (1-min) / $300 (1-min + bid/ask) for the package. Gaps: forex quote provenance unstated; no crypto; "own internal use only" wording vs company use; recent-looking clause wording. Action: buy decision for owner only; first get written confirmation from Kibot of (1) XAUUSD M1 bar start date and that it is SPOT XAU/USD not futures, (2) data feed origin, (3) that the Top-25 package incl. XAUUSD, (4) that an owner-run trading platform (and later a company) is "internal use".
2. TICK DATA LLC - institutional-grade, spot FX since 2008, 1-minute bars; licence/pricing unknown (quote needed); XAUUSD presence unverified; delivery = downloaded ASCII files (perpetual-ness UNREAD).
3. HistData (free) - has XAUUSD M1+tick; no licence text found; only for non-critical research until written clearance.
4. Tiingo Power (ML ok, but must delete on cancel), Twelve Data (rental, delete in 30 days, free tier no commercial).
Out: Dukascopy and its wrappers (Tickstory, MarketData Hub, dukascopy-node) for the permanence/commercial goal; Databento (no spot); Massive (ML barred); Finnhub ($3,500/mo); FirstRate (no XAU).

(b) Multi-asset (FX majors + gold + BTC/ETH):
- FX + gold: Kibot (one vendor, one-time) is the best fit; HistData/TrueFX as free supplementary, licence-unread.
- BTC/ETH: NO vendor read this session offers perpetual + ML-OK crypto. Coinbase Exchange API terms BAR ML training (03(5)); Binance Vision is NC + no live proprietary execution; Tiingo crypto = rental (depth unread); Kaiko/CoinMetrics institutional, unread; Kibot has no crypto. So the likely answer is a SEPARATE crypto vendor or a lawyer-cleared reading of Binance Vision (personal research only), and treating the committed Coinbase-derived BTC/ETH files as ML-unsafe until cleared.

### Hidden costs / gotchas
- Kibot: download access lasts ONE year from last purchase (download all files within it; "files you download are yours to keep"); updates only for 45 days then quarterly (3/6/9 months) unless a subscription ($14 EOD plan up to Premium) - so live-forward M1 needs a separate live feed anyway; bid/ask feed with tick-count volume only; two-computer limit (cloud ML counted separately by the AI clause); bar prices are quote-based, not trades.
- Any historical file source gives HISTORY, not a live price: the platform still needs a licensed live XAUUSD source (today: key-gated free-tier pollers, 2s poll, will hit quotas; ADR 0023 refuses tick-level analytics).
- Backtest on bid-side bars (HistData/Tick Data M1 are Bid-built) understates buy-side costs; need spread model (ml/backtesting costs).
- Dukascopy files already in the repo history (not rewritten) = latent exposure; Coinbase files already committed = latent ML-terms exposure.
- Switching vendor changes bar construction/timezone (HistData EST no DST; Kibot timezone not read) -> re-run clean-window/quality contract (ml/cached_series, scripts/measure_symbol_data.py).
- Retroactive professional reclassification (Massive) and exchange fees (Twelve Data) exist for rental vendors.

### Questions only a lawyer can answer
1. Is an owner-run algorithmic trading platform that executes real orders "own internal use only" (Kibot) / "personal or research purposes" (Coinbase) / non-professional (EODHD) - and does that change if the owner later incorporates or serves users? Does a licence covering "the Licensee" transfer to a new company?
2. Do Kibot's "keep permanently" and "AI tools" paragraphs bind them if the page is later edited (version retention; archive dated copies and get email confirmation)?
3. Does Coinbase 03(5) reach already-fetched, already-committed BTC/ETH Exchange candles used for ML, and any models already trained on them? Remedy (retrain without, delete, seek written consent)?
4. Does a trained model/weights count as "Derived Data/Derived Works" that survives deletion obligations (Tiingo/Twelve Data) - needed if a rental vendor is chosen.
5. HistData/TrueFX: does silence on licence mean no licence? Can they be used at all for training? Same for GitHub-hosted XAUUSD M1/tick files (getdata-finance, Touhid-HZ) whose upstream quote source is not stated.
6. Dukascopy files already in git history and in dev clones: remediation (history rewrite vs leave), given "personal non-commercial" + "no database" terms.
7. Is bid/ask quote data from an OTC FX venue subject to any redistribution rule when the platform shows charts to other users later (display vs internal)?
8. Binance Vision CC BY-NC-SA 4.0 vs ML training and any later productisation (ShareAlike on derivatives).

### Unread / unverified list (never inferred)
OANDA licence; Twelve Data docs "permitted timeframes"; Tick Data licence+pricing+XAUUSD pair list; TrueFX registration terms and XAUUSD in free archive; HistData any licence and current XAUUSD end date; Finnhub ToS; EODHD storage/ML/redistribution clauses and XAUUSD coverage; Kaiko/CoinMetrics/CCData contract; CryptoDataDownload; Kibot forex source, XAUUSD M1 start date, timezone; Massive FX/XAU coverage; Coinbase Institutional historical dataset licence; Yahoo ToS; gold REST pollers' ToS.
