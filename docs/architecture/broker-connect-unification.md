# Broker Connect unification — audit and design

Status: **design only, 2026-11-30.** No money-path code was changed by this document.

Owner directive, 2026-11-30, in the owner's words: *"OANDA is not the only
executor that we have, why is it this broker alone? ... I want you to be
referring to all brokers, anyone I can provide ... I want to remove the brokers
from env file, it should be in app connect alone."*

That gives two requirements:

1. **Broker-agnostic.** Every adapter under `brokers/` is an equal, for
   execution and for market data and candle history.
2. **One credential source.** Broker credentials come only from the in-app
   Connect flow (per user, encrypted at rest), never from `.env`.

Every figure below was measured on `verify/batch1` with `grep`/reading code on
2026-11-30. The figures are a snapshot; re-run the commands in §7 before you
act on them.

---

## (a) Adapters and what they support

`brokers/factory.py::BrokerFactory._ensure_registered` registers these. The
interface is `brokers/base.py::BaseBroker`: `connect`, `place_order`,
`cancel_order`, `get_order`, `get_positions`, `close_position`,
`get_account_info`, and **`get_market_data(symbol, timeframe, limit)`, which
returns OHLCV bars**. That last method is already the candle interface §(e)
needs. Many adapters override it **synchronously**
(`# type: ignore[override]`), so callers cannot treat it as one contract today.

| Adapter (module :: class) | Orders / cancel / close | Positions | Candles / history | Streaming |
|---|---|---|---|---|
| `paper_trading` :: `PaperTradingBroker` | yes | yes | `get_market_data` gives synthetic bars only, and **raises under APP_ENV=production** | price feed injected (`set_price_feed`), not a venue stream |
| `oanda` :: `OANDAConnector` / `OANDABroker` (`AsyncOANDAConnector`) | yes | yes | `get_candles`, `get_ohlcv` (REST v3) | `stream_prices` |
| `oanda_broker` :: `OandaBroker` | yes | yes | `get_ohlcv_candles` | `get_tick` only |
| `oanda_stream` | yes | yes | `get_candles` | `stream_prices` |
| `mt5` :: `MT5Connector` | yes | yes | `get_market_data` (copy_rates) | no |
| `mt5_broker` :: `MT5Broker` (async) | yes | yes | async `get_market_data` | `get_tick` polling |
| `mt5_bridge`, `mt5_zmq_bridge` (EA bridge, `brokers/mql5/HopeFX_ZMQ_EA.mq5`) | close/cancel only | — | — | ZMQ tick callback |
| `ibkr_connector` :: `IBKRConnector` | yes | yes | `get_market_data` | `subscribe_ticks` |
| `ibkr` | yes | — | `get_ohlcv` (reqHistoricalData) | `stream_prices`, `subscribe_ticks` |
| `interactive_brokers` :: `InteractiveBrokersConnector` (fallback) | yes | yes | `get_market_data` | no |
| `ibkr_broker` :: `IBKRBroker` | yes | yes | no | `get_tick` |
| `ibkr_fix_bridge` :: `IBKRFIXBridge` (FIX 4.4) | place only | — | — | — |
| `alpaca` :: `AlpacaConnector` | yes | yes | `get_market_data` (bars) | no (`get_quote` only) |
| `binance` :: `BinanceConnector` | yes | yes | `get_market_data` (klines) | websocket code present |
| `bybit_connector` :: `ByBitConnector` | yes | yes | **no** | no |
| `ccxt_connector` :: `CCXTConnector` | yes | yes | `get_market_data` (fetch_ohlcv) | no (`get_ticker`) |
| `cme_comex` :: `CMEComexConnector` (FIX, IBKR fallback) | yes | yes | no | FIX session |
| `cpp_shim_connector` :: `CPPShimConnector` | yes | yes | no | no |
| `prop_firms/ftmo`, `topstep`, `the5ers`, `myforexfunds` | via underlying venue | — | `get_trade_history` only | no |
| `smart_router` (`brokers/`), `manager` | routers over the above, not venues | | | |

Findings:

* **The chart path never asks a broker for candles.** `GET /api/trading/ohlcv`
  (`api/trading.py::get_ohlcv`) reads: price engine → live tick bars → bundled
  CSV history → yfinance → 503. `data/real_time_price_engine.py::get_ohlcv`
  reads its WebSocket buffer → REST feed → simulated → yfinance → paper
  synthetic bars. A connected OANDA, MT5, IBKR, Binance or Alpaca account's
  history is never used, which is why XAUUSD has no 1h bars without a feed
  (see the CLAUDE.md gotcha "Why do the terminals show flat candles").
* ML training reads `ml/cached_series` (committed CSVs). `api/ml.py`,
  `api/advanced_trading.py` and `core/signal_engine.py` call
  `broker.get_market_data` on the shared broker. That is the paper broker by
  default, so these paths get synthetic bars in development and a refusal in
  production.
* ByBit, CME, the C++ shim and the prop-firm wrappers have no candle method.

## (b) Credentials read from the environment, and OANDA hard-coding

**343 distinct (file, variable) references** to broker-prefixed variables
outside `tests/` (`OANDA_*`, `MT5_*`, `IBKR_*`, `IB_*`, `BINANCE_*`, `ALPACA_*`,
`BYBIT_*`, `CCXT_*`, `FTMO_*`, `TOPSTEP_*`, `CME_*`). Most are behaviour flags.
The **credential-bearing** ones, by file count:

| Variable | Files |
|---|---:|
| `OANDA_API_KEY` | 35 |
| `OANDA_ACCOUNT_ID` | 32 |
| `OANDA_TOKEN` / `OANDA_ACCESS_TOKEN` / `OANDA_API_TOKEN` / `BROKER_OANDA_TOKEN` | 12 / 7 / 5 / several |
| `MT5_LOGIN` / `MT5_PASSWORD` / `MT5_SERVER` | 7 / 6 / 6 |
| `IBKR_HOST` / `IBKR_PORT` / `IBKR_CLIENT_ID` / `IBKR_ACCOUNT` / `IBKR_FIX_PASSWORD` | 9 / 10 / 7 / 4 / 2 |
| `BYBIT_API_KEY` / `BYBIT_API_SECRET` | 5 / 5 |
| `BINANCE_API_KEY` / `BINANCE_SECRET` | 3 / 2 |
| `FTMO_API_KEY` / `FTMO_SECRET_KEY` / `FTMO_API_SECRET`, `TOPSTEP_API_KEY` | 3 / 2 / 2, 2 |
| `CME_FIX_USERNAME` / `CME_FIX_PASSWORD` / `CME_ACCOUNT` | 2 / 2 / 3 |

Files that read the most credentials: `scripts/bootstrap_dev.py` (19),
`core/startup_factories.py` (15), `config/startup_validator.py` (8),
`config/settings.py` (6), `brokers/oanda.py` (5), `brokers/manager.py` (5),
`hopefx_engine.py`, `execution/paper_runner.py`, `execution/fix_router.py`,
`data/scheduler.py`, `deployment/helm_chart.py`, `brokers/oanda_paper_clock.py`
(4 each). `.env.example` carries 72 broker lines.

**The OANDA token has at least six spellings** (`OANDA_API_KEY`, `OANDA_TOKEN`,
`OANDA_ACCESS_TOKEN`, `OANDA_API_TOKEN`, `BROKER_OANDA_TOKEN`,
`OANDA_API_SECRET`). That is the same defect class as `ENV-EXAMPLE-DEAD-KNOBS`:
a deployment can set one spelling and a reader can look for another.

**Places where OANDA is the default or the only choice:**

| Where | What |
|---|---|
| `run.py:115` | `--broker` defaults to `DEFAULT_BROKER` or **`"oanda"`** |
| `hopefx_engine.py:163, 332` | broker is `"oanda"` if `OANDA_API_KEY` is set, otherwise paper. No other venue can be selected this way |
| `execution/execution.py:79` | `BROKER_PRIMARY` defaults to **`"oanda"`** |
| `execution/fix_router.py` (`_OandaFallback`, 78–160, 693+) | the only REST fallback after FIX is OANDA. `MainLoop` and `PaperRunner` route through it |
| `execution/paper_runner.py:50, 123` | live price polling needs OANDA credentials: "There is no offline fallback" |
| `core/startup_factories.py::init_broker` (2070–2130) | only MT5, OANDA and paper are wired from env. Alpaca, Binance, IBKR, ByBit, CCXT and CME cannot be the deployment broker through this path |
| `core/live_trading_gate.py:145, 149, 537` | live/practice venue checks exist **only for OANDA**. Another venue has no practice-vs-live check |
| `brokers/oanda_paper_clock.py`, `api/broker.py` `/paper-clock`, `/stamp-oanda` | the 30-day paper run is OANDA-only |
| `api/broker.py::test_broker_connection` | tests `paper`, `oanda`, `alpaca` only |
| `frontend/src/pages/settings/BrokerSection.tsx` `BROKER_OPTIONS` | offers Paper, OANDA, Alpaca only |
| `execution/hopefx_engine.py:652` | an XAU special case for OANDA |
| Docs | OANDA env setup in `DEPLOYMENT.md`, `README.md`, `docs/QUICKSTART.md`, `docs/SETUP_GUIDE.md`, `docs/ONBOARDING.md`, `docs/oanda_paper_trading_setup.md`, `docs/live_trading_gate.md`, `docs/TROUBLESHOOTING.md`, `docs/DEBUGGING.md` and others |

## (c) The in-app Connect flow that exists today

* **UI:** `frontend/src/pages/settings/BrokerSection.tsx` has a type picker
  (paper/oanda/alpaca), API key, account id and a practice flag. "Test" calls
  `POST /api/broker/test-connection`, then "Save" calls
  `POST /api/settings/broker`. The superadmin page
  `frontend/src/pages/superadmin/BrokerManagementSection.tsx` shows deployment
  broker health (the `broker_connections` table), not user credentials.
* **Test:** `api/broker.py::test_broker_connection` calls OANDA or Alpaca with
  the submitted key and stores nothing.
* **Storage:** `api/settings_extended.py::save_broker_settings` writes the
  whole body, **API key included, as plaintext JSON** in
  `database.models.Configuration.config_value` (a `Text` column, key
  `broker:<user_id>`, `environment="production"`). When the database is
  unavailable it falls back to a process-global dict, `_store`. A DB failure
  is logged at DEBUG. `GET` returns only `api_key_set` and the last four
  characters. **The secret is not encrypted at rest.**
* **Encryption that exists but is not used for this:**
  `database/encryption.py::EncryptedString` (AES-256-GCM, key
  `DB_ENCRYPTION_KEY`) is used for `totp_secret`. It **falls back to plaintext
  when the key is absent**, which is not acceptable for broker secrets.
* **Nothing reads the saved settings to trade.** Per-user accounts
  (`core/account_registry.py`) are always `PaperTradingBroker`. The deployment
  broker comes from env (`core/startup_factories.py::init_broker`). When
  `BROKER_TYPE` is a single-account venue, every user resolves to the shared
  broker (`isolated=False`). So the Connect page saves a key that no execution
  path uses.

## (d) Migration plan: Connect as the single credential source

### Target model

* New table **`broker_credentials`**: `id`, `user_id` (FK, indexed),
  `broker_type` (must be a registered factory name), `label`, `environment`
  (`practice|live`), `account_ref`, **`secret_blob`** (an envelope-encrypted
  JSON of the adapter's credential fields), `key_version`, `status`
  (`untested|verified|revoked|failed`), `last_verified_at`, `created_at`,
  `revoked_at`. One Alembic migration (the schema-migration ratchet requires
  one).
* A per-adapter credential schema: each adapter declares
  `credential_fields()`, for example OANDA `{token, account_id}`, MT5
  `{login, password, server}`, IBKR `{host, port, client_id, account}`,
  Binance/ByBit/Alpaca `{api_key, api_secret}`, CCXT `{exchange_id, api_key,
  secret, password?}`. The API validates against it. The frontend renders the
  form from `GET /api/broker/types`, so it offers every registered adapter and
  `BROKER_OPTIONS` disappears.
* `BrokerFactory.create_broker(name, config)` already takes a config dict.
  Adapters must read credentials **only from that config** and never fall back
  to `os.getenv`.
* `AccountRegistry.resolve(user_id)` returns the user's connected broker built
  from their verified credential. With none connected it returns their paper
  account, as today. The shared single-account fallback (`isolated=False`) is
  removed for user requests.

### Phases

1. **Store securely (no behaviour change).** Add the table, a
   `BrokerCredentialStore` and encryption (§security). Move
   `/api/settings/broker` onto it, migrate the existing plaintext rows
   (encrypt them, then delete the `Configuration` rows), and remove the
   in-memory `_store` fallback for secrets (refuse with 503 instead).
2. **Test every adapter.** `POST /api/broker/test-connection` dispatches
   through the factory for any registered type: connect, `get_account_info`,
   disconnect, with a timeout. A verified result sets `status=verified`.
3. **Per-user execution, paper first.** `AccountRegistry` builds the user's
   connected adapter. Every existing gate stays and applies per account: risk
   manager, kill switch, the order-confirmation readers
   (`brokers/cancel_outcome.py`), the Idempotency-Key rule and the live gate.
   Live venues stay refused until the live gate passes.
   `core/live_trading_gate.py` gains a venue-environment check **for every
   adapter**, not only OANDA.
4. **Remove env credentials.** Delete the credential variables from
   `.env.example`, `bootstrap_dev.py`, `bootstrap_env.py`, `gen_env.sh` and
   the helm chart. `config/startup_validator.py` **refuses to start** when a
   legacy broker-credential variable is present, naming it and the Connect
   page. That way a stale `.env` cannot silently keep working. Collapse the six
   OANDA token spellings into nothing. Update every document listed in §(b).
5. **Remove OANDA-only paths.** `_OandaFallback` becomes "the account's own
   adapter, or refuse". `run.py` and `hopefx_engine.py` lose their OANDA
   default. The paper clock is either generalised per account or retired
   (owner question Q5).

### Deployment-level services with no user (engine, `MainLoop`, `PaperRunner`, scheduler)

These run without a request, so "the user's Connect" has no meaning there
today. The design: a **service account** is a platform user (for example
`svc:engine`) whose broker is connected through the same Connect flow by a
superadmin with fresh 2FA. The service resolves its credential through
`BrokerCredentialStore.for_service("engine")`, which reads a
superadmin-designated binding (`service_bindings`: service name → credential
id, audited). With no binding the service **runs on paper or refuses to
start**. It never reads `.env`. The `MainLoop` router that today has no REST
venue but OANDA takes its fallback adapter from the binding, or refuses.
Owner question Q1 decides whether this exists at all.

### Security requirements

* **Encryption at rest, fail-closed.** Envelope encryption: a data key per row,
  wrapped by a key-encryption key (`BROKER_CREDENTIAL_KEK`, or a KMS). Unlike
  `EncryptedString` there is **no plaintext fallback**: with no key, save and
  load refuse (503) and startup in production refuses. A `key_version` column
  supports rotation, with a re-wrap job.
* **Never logged, never returned.** Secrets never appear in logs, exceptions,
  audit details, `/health`, the error-detail middleware or API responses. Only
  `broker_type`, `label`, `environment`, a masked `account_ref` and a last-4
  are returned. A test injects a sentinel secret and asserts it appears in no
  captured log line or response body.
* **Per-user isolation.** Every read is keyed by the authenticated `sub`. No
  route takes a user id for a credential. Superadmins can see metadata and can
  revoke, but cannot decrypt another user's secret. The service-account
  binding is the only cross-boundary read, and it is audited.
* **Decryption scoped to use.** Decrypt only inside adapter construction, keep
  the plaintext in adapter memory only, and never put it in `app_state`,
  Redis or a cached dict.
* **Revocation.** `DELETE` sets `revoked_at`, disconnects any live adapter for
  that user and drops it from `AccountRegistry`. Orders in flight follow the
  existing outcome-unknown rules.
* **Live credentials.** Saving an `environment=live` credential needs a fresh
  2FA step-up. It enables nothing by itself: the live gate and
  `LIVE_TRADING_ENABLED` still apply.
* **Audit.** Create, verify, revoke and service-binding changes are recorded
  with actor, broker type and outcome. Secrets are never recorded.
* **Threat model.** Run the `threat-modelling` skill on the new trust boundary
  (user secret → platform → venue) before phase 3.

### Test plan (test-first; each test fails on the current tree)

1. `POST /api/settings/broker` stores no plaintext: read the raw DB row and
   assert the secret bytes are absent. Today this **fails**, because the
   secret is in `config_value`.
2. With no KEK, save is refused with 503 (no plaintext fallback, no in-memory
   `_store`).
3. User B cannot read, test, use or revoke user A's credential (route matrix
   rows, plus `scripts/route_auth_matrix.py --check` shows 0 weaker).
4. Sentinel-secret log and response scan across save, test, failure and
   revoke.
5. `GET /api/broker/types` lists every factory-registered adapter, and the
   frontend form renders from it (vitest).
6. `test-connection` works for each registered type against a fake adapter
   (parametrised over `BrokerFactory.list_brokers()`), so a new adapter cannot
   be left out.
7. `AccountRegistry.resolve` returns the user's connected adapter. A revoked
   credential falls back to paper. A failed construction refuses and never
   falls back to the shared broker.
8. An AST/grep ratchet: no `os.getenv`/`os.environ` read of a broker
   credential name outside `config/startup_validator.py`'s refusal list. It
   starts at today's count and may only fall.
9. Startup refuses with a legacy credential variable present (phase 4).
10. The live gate refuses a practice/live mismatch for every adapter, not only
    OANDA.
11. A service with no binding runs on paper or refuses. It never reads `.env`.

## (e) A broker-agnostic candle/history provider

```python
class CandleSource(Protocol):
    name: str                       # e.g. "oanda:user-123", "binance:svc:engine", "bundled", "yfinance"
    async def supports(self, symbol: str, timeframe: str) -> bool: ...
    async def candles(self, symbol: str, timeframe: str, limit: int,
                      end: datetime | None = None) -> CandleResult: ...

@dataclass(frozen=True)
class CandleResult:
    bars: list[OHLCV]               # validated, ascending, no duplicates
    source: str                     # which source produced them
    instrument: str                 # the venue's instrument actually served
    as_of: datetime                 # last bar close
    refused: str | None = None      # why nothing was served
```

* **`BrokerCandleSource(adapter)`** wraps any adapter's `get_market_data`
  (normalised to async, symbol mapped through `utils.symbol.canonical` and the
  adapter's own mapping). The paper broker is **not** a candle source, because
  its bars are synthetic.
* **`CandleRouter`** is built per request from the caller's connected,
  verified credentials (charts) or from the service binding (ML, signal
  engine). It also holds the non-broker sources that exist today: live tick
  bars, bundled history and yfinance. Order: the caller's connected brokers
  that `supports()` the pair, ranked by owner policy (Q6), then tick bars,
  then bundled, then yfinance, then **refuse** (503 naming what to connect).
  It never substitutes a different instrument, keeping the existing rule
  against serving `GC=F` as spot.
* `api/trading.py::get_ohlcv` and `data/real_time_price_engine.py::get_ohlcv`
  call the router, and every response carries `source`. `api/ml.py`,
  `api/advanced_trading.py` and `core/signal_engine.py` stop calling the
  shared broker's `get_market_data` directly.
* **ML provenance:** training datasets record `source` and `instrument` per
  bar range, so a model trained on one venue's XAU feed is not silently
  evaluated on another's. Mixing sources within a series is refused unless
  the owner allows it (Q7).
* Adapters without history (ByBit, CME, C++ shim, prop-firm wrappers)
  `supports()` nothing until they implement it. They are listed, never faked.
* Tests: a parametrised contract test over every adapter's `get_market_data`
  through `BrokerCandleSource` with a fake transport (ascending, validated
  OHLC, the right instrument); router ordering; refusal; and "no instrument
  substitution".

---

## Decisions only the owner can make

**Q1. Deployment services with no user (engine, `MainLoop`, `PaperRunner`, scheduler).**
(a) a superadmin-bound service account connected through Connect;
(b) these services are paper-only, and real venues trade only through per-user accounts;
(c) keep a separate, encrypted operator secret store for services only.
*Recommendation: (a). It honours "Connect alone" and keeps one store. Fall back to (b) until it is built.*

**Q2. What happens to existing `.env` broker credentials at cut-over.**
(a) startup refuses while any is present;
(b) a one-time importer turns them into the service account's Connect credential, then refuses;
(c) warn only.
*Recommendation: (b) then (a). (c) leaves a dead control that looks live.*

**Q3. Key management for credential encryption.**
(a) an env-provided KEK (`BROKER_CREDENTIAL_KEK`), fail-closed;
(b) a cloud KMS / Vault;
(c) reuse `DB_ENCRYPTION_KEY`.
*Recommendation: (a) now with `key_version` so (b) can follow. Not (c): that key has a plaintext fallback, and it shares a blast radius with TOTP secrets.*

**Q4. How many connections a user may have.**
(a) one active broker per user;
(b) several, with one designated for execution;
(c) several, with a venue chosen per order.
*Recommendation: (b). Several give candle history; one executes. (c) multiplies the risk surface.*

**Q5. The OANDA 30-day paper clock (`brokers/oanda_paper_clock.py`, `/paper-clock`, `/stamp-oanda`).**
(a) generalise it per connected account and venue;
(b) retire it;
(c) keep it OANDA-only.
*Recommendation: (a). It is the live-readiness evidence, and it should not depend on the venue.*

**Q6. Candle source priority when several are available.**
(a) the execution venue first;
(b) a fixed owner-ranked list per instrument;
(c) the freshest source wins.
*Recommendation: (a). Charts and ML should see the prices the account trades at.*

**Q7. May ML training series mix candle sources?**
(a) never, one source per dataset;
(b) allowed with per-range provenance;
(c) allowed silently.
*Recommendation: (a) for promotion-eligible runs, and (b) for research only.*

**Q8. Which adapters are supported for live use.**
(a) all registered adapters, once each passes the contract tests and a practice-venue run;
(b) an owner-approved list (for example OANDA, MT5, IBKR, Binance, Alpaca), with the rest paper or research only;
(c) all, immediately.
*Recommendation: (b), widened by (a)'s evidence. No adapter has had a practice-venue run recorded here.*

**Q9. Live credentials.**
(a) a fresh 2FA step-up to save, and the live gate to use;
(b) the same as practice.
*Recommendation: (a).*

**Q10. The existing plaintext rows in `configurations` (`broker:<user_id>`).**
(a) encrypt them in place through a migration, then delete the originals;
(b) delete them and ask users to reconnect;
(c) leave them.
*Recommendation: (b) if few or none exist in production (nothing uses them to trade), otherwise (a). Never (c): it is a plaintext secret store.*

## §7 Re-measure

```bash
grep -rnoE '(OANDA|MT5|IBKR|BINANCE|ALPACA|BYBIT|CCXT|FTMO|TOPSTEP|CME|IB)_[A-Z_]+' \
  --include=*.py --exclude-dir=tests . | awk -F: '{print $1" "$3}' | sort -u | wc -l
grep -n 'oanda' run.py hopefx_engine.py execution/execution.py core/startup_factories.py
grep -n 'config_value\|_store\[' api/settings_extended.py
```
