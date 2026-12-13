# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Test Configuration
Pytest fixtures and test utilities
"""

import importlib
import logging
import os
import tempfile
import uuid

# git exports GIT_DIR / GIT_INDEX_FILE (and friends) to a hook, and `scripts/pre_commit_coverage.py`
# starts pytest from one. GIT_DIR wins over `cwd`, so a test that runs `git init` / `git add -A` /
# `git commit` in a temp directory would act on the REAL repository (a worktree index was emptied this
# way). Scrub them now, before any test module or fixture is imported, so subprocesses inherit a clean
# environment too. The list comes from `git rev-parse --local-env-vars`; see scripts/git_env.py.
from scripts.git_env import scrub_os_environ as _scrub_git_environ

_scrub_git_environ()

# Set test environment before any app module is imported.
# APP_ENV=test makes startup_validator skip production-only checks
# (DB_HOST, REDIS_URL, CONFIG_ENCRYPTION_KEY, etc.) so the app can
# be imported in CI without a full infrastructure stack.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault(
    "SECURITY_JWT_SECRET",
    "test-only-jwt-secret-key-minimum-32-chars!!",
)
# Disable the startup gate so tests don't receive 503 before app_state.initialized.
os.environ.setdefault("STARTUP_GATE", "false")
# The measured hybrid retrieval layer loads ~130 MB of ONNX and embeds the corpus when its
# weights are cached; suites assert the BM25 path unless a test opts in (ai/assistant/hybrid.py).
os.environ.setdefault("ASSISTANT_HYBRID_RETRIEVAL", "false")
os.environ.setdefault("GUARD_INJECTION_MODEL", "false")
# CI's test environment exports these two (`.github/workflows/ci.yml`,
# `tests.yml` and `slow-tests.yml` all set the same values), and the TOTP
# persistence paths refuse to store a secret without them — correctly, because a
# plaintext TOTP secret is a second factor anyone with a database read can
# bypass. Without the default, three nodes fail on any machine that is not CI:
# they were measuring the shell, not the code. `setdefault`, so a test that
# wants the key absent still gets that — several call
# `monkeypatch.delenv(..., raising=False)` and assert the refusal.
os.environ.setdefault(
    "CONFIG_ENCRYPTION_KEY",
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
)
os.environ.setdefault("CONFIG_SALT", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
# Raise WS rate limits so the test suite (which opens many connections) is
# not blocked by the per-IP concurrent/rate caps.
os.environ.setdefault("WS_MAX_CONNECTIONS_PER_IP", "200")
os.environ.setdefault("WS_MAX_CONNECTIONS_PER_MINUTE", "500")
# The PositionManager's unresolved-state marker is a file (it records that Redis
# is stale, so it cannot live in Redis). Keep test runs out of the tree's data/.
_UNRESOLVED_MARKER_DIR = tempfile.mkdtemp(prefix="hopefx-test-unresolved-")
os.environ.setdefault("HOPEFX_POSITION_UNRESOLVED_PATH", os.path.join(_UNRESOLVED_MARKER_DIR, "session.json"))

from datetime import datetime, timezone

UTC = timezone.utc

import pytest

# Register shared fixture modules — makes db_engine, async_db_session, db_user,
# db_trade, db_signal, and repository fixtures available to all test modules
# without explicit imports.
pytest_plugins = ["tests.fixtures.db"]

# Import core components for testing
from brokers import PaperTradingBroker
from data.real_time_price_engine import OHLCV, Tick
from risk.manager import RiskConfig, RiskManager
from strategies.manager import StrategyManager


# event_loop fixture removed: pytest-asyncio >= 0.23 manages the loop
# automatically when asyncio_mode = "auto" is set in pytest.ini.
# Defining a custom event_loop fixture here caused DeprecationWarnings and
# could interfere with loop teardown between async tests.


@pytest.fixture(scope="session", autouse=True)
def _git_environment_is_scrubbed():
    """Re-scrub for the session: a plugin or an earlier import may have set a locator again."""
    _scrub_git_environ()
    yield


_CANONICAL_JWT_SECRET = os.environ.get(
    "SECURITY_JWT_SECRET",
    "test-only-jwt-secret-key-minimum-32-chars!!",
)


@pytest.fixture(autouse=True)
def _restore_env():
    """
    Snapshot and restore the **entire** environment around every test.

    This used to restore a hardcoded list of seven keys while its docstring
    claimed it "prevents test-ordering pollution from tests that mutate env
    vars". Everything outside that list leaked.

    The failure that exposed it: ``core/main_loop.py`` calls ``load_dotenv()``
    inside ``MainLoop.run()``, so a test exercising the main loop injected the
    developer's ``.env`` into ``os.environ`` for the rest of the session. That
    file sets ``PAPER_RAISE_ON_STALE=true``, and ``PaperTradingBroker`` reads it
    once in ``__init__`` — so every broker built afterwards refused every fill
    with ``StalePriceError``:

        pytest tests/unit/test_trading_auth.py                  -> 36 passed
        pytest tests/unit/test_core_main_loop.py \
               tests/unit/test_trading_auth.py                  -> 5 failed

    An allowlist can only cover the pollution someone already found. Snapshotting
    the whole mapping costs one dict copy per test and covers the pollution
    nobody has found yet — including anything a future ``.env`` gains.

    ``.env`` being gitignored made it worse: CI has no such file and stayed
    green, so the same commit passed remotely and failed locally, which reads as
    a broken machine rather than a leaking test.
    """
    snapshot = dict(os.environ)
    # A valid JWT secret must be present going in: several modules read it at
    # import time and a short one fails validation rather than defaulting.
    os.environ.setdefault("SECURITY_JWT_SECRET", _CANONICAL_JWT_SECRET)
    # A fresh marker path per test, so one test's unresolved position state is
    # never restored by another's PositionManager.
    os.environ["HOPEFX_POSITION_UNRESOLVED_PATH"] = os.path.join(_UNRESOLVED_MARKER_DIR, f"{uuid.uuid4().hex}.json")
    try:
        yield
    finally:
        # Restore exactly: put back what was there, drop what was added.
        # os.environ.clear() then update() would work, but mutating in place
        # keeps any os.environ reference a test is holding valid.
        for key in list(os.environ):
            if key not in snapshot:
                del os.environ[key]
        for key, value in snapshot.items():
            if os.environ.get(key) != value:
                os.environ[key] = value
        # Guarantee a usable JWT secret afterwards regardless of what the
        # snapshot held — an invalid one breaks every subsequent auth test with
        # an error that points nowhere near the test that caused it.
        if len(os.environ.get("SECURITY_JWT_SECRET", "")) < 32:
            os.environ["SECURITY_JWT_SECRET"] = _CANONICAL_JWT_SECRET
        for _alias in ("JWT_SECRET_KEY", "JWT_SECRET"):
            if 0 < len(os.environ.get(_alias, "")) < 32:
                os.environ.pop(_alias, None)


@pytest.fixture(autouse=True)
def _restore_known_secret_registry():
    """Leave the output guardrail's known-secret registry as it was found.

    ``_KNOWN`` in ``ai.guardrails.output`` is process-global by design: app
    startup arms it from the environment (``init_env`` →
    ``register_deployment_secrets``), and tests boot the app constantly. This
    session's environment deliberately contains key-shaped strings —
    ``CONFIG_ENCRYPTION_KEY`` is 64 ``a`` characters — so one app boot poisons
    every LATER experience-store append whose payload happens to carry a
    matching fixture id, and the refusal surfaces in a file that never touched
    the guardrail. The registry is a global like the broadcaster registry or
    the environment itself: snapshot before, restore after, so a test that
    arms it affects only its own assertions.
    """
    import ai.guardrails.output as _guardrail_output

    known = dict(_guardrail_output._KNOWN)
    try:
        yield
    finally:
        _guardrail_output._KNOWN.clear()
        _guardrail_output._KNOWN.update(known)


@pytest.fixture(autouse=True)
def _forget_local_model_probe():
    """Each test measures the local model server for itself.

    ``ai.local_model`` keeps one readiness measurement for a few seconds so a
    chat turn does not probe Ollama dozens of times. Within one pytest process
    that would carry a test's patched answer into the next test.
    """
    import ai.local_model as _local_model

    _local_model.reset_probe_cache()
    try:
        yield
    finally:
        _local_model.reset_probe_cache()


@pytest.fixture(scope="module", autouse=True)
def _restore_app_lifespan_globals_per_module():
    """Undo what a MODULE-scoped app boot leaves in the process.

    The function-scoped restore above cannot see a lifespan run by a
    ``scope="module"`` ``TestClient`` fixture: pytest sets that fixture up before
    it and tears it down after it, so the "before" it snapshots is already
    polluted and the shutdown happens when it is gone. Hosted run 47319785208
    measured two such leaks from ``tests/integration/test_authority_ladder_routes.py``
    (reproduced locally 2026-12-04; ``tests/unit/test_order_contamination_pairs.py``):

    * lifespan shutdown closes the AI gateway's shared HTTP transport pool for
      the rest of the process, so every later gateway call fails as
      ``adapter_error`` / HTTP 502;
    * startup binds ``app_state.db_session_factory`` to the database, which makes
      the calibration record and the device operation ledger durable across
      tests, so a fresh test reads another test's rows.

    The guardrail's known-secret registry is restored here too, for the same
    module-scope reason. An autouse module fixture declared in this conftest is
    set up before the test module's own module fixtures and torn down after them,
    so it restores the state the module found. Production runs one lifespan per
    process; nothing here changes runtime behaviour.
    """
    import ai.gateway.adapters as _gateway_adapters
    import ai.guardrails.output as _guardrail_output
    from core.app_state import app_state as _app_state

    pool = _gateway_adapters._HTTP_CLIENT_POOL
    pool_was_open = not (pool._closed or pool._draining)
    db_session_factory = getattr(_app_state, "db_session_factory", None)
    known = dict(_guardrail_output._KNOWN)
    try:
        yield
    finally:
        _guardrail_output._KNOWN.clear()
        _guardrail_output._KNOWN.update(known)
        _app_state.db_session_factory = db_session_factory
        if pool_was_open and (pool._closed or pool._draining):
            try:
                pool.start()
            except RuntimeError:  # an abandoned stream is still draining
                logging.getLogger(__name__).warning("AI gateway HTTP pool left closed by this module", exc_info=True)


@pytest.fixture(scope="session", autouse=True)
def _sweep_this_runs_redis_keys():
    """Delete the Redis keys this test run created, when it finishes.

    PaperTradingBroker persists orders and positions to Redis. Under a test run
    every namespace it builds is prefixed with ``pytest:<run token>:`` so the
    run's keys are identifiable as a group — this removes them afterwards.

    Without it the shared Redis fills with dead state: 424 orphaned key sets had
    accumulated from the previous auto-isolating UUID namespaces, which stopped
    tests sharing state but cleaned nothing up. Worse, before that isolation was
    applied to explicit namespaces at all, keys like
    ``hopefx:user:bob:positions:XAUUSD`` persisted between runs and made a
    user-isolation regression test fail against its own stale position.

    Never raises: no Redis, wrong password, or a sweep failure must not fail a
    test run that has otherwise passed.
    """
    yield
    try:
        import redis as _redis

        from brokers.paper_trading import PaperTradingBroker

        if PaperTradingBroker._TEST_RUN_TOKEN is None:  # no broker was ever constructed
            return
        client = _redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            decode_responses=True,
            socket_connect_timeout=2,
        )
        # Every token this run used, not just the last: the scope rotates per
        # test, so matching one token would leave every earlier test's keys.
        pattern = f"*{PaperTradingBroker.TEST_NAMESPACE_PREFIX}*"
        removed = 0
        for key in client.scan_iter(match=pattern, count=500):
            removed += client.delete(key)
        if removed:
            logging.getLogger(__name__).info("Swept %d Redis keys from this test run", removed)
    except Exception:  # nosec B110 - cleanup is best-effort by design
        logging.getLogger(__name__).debug("Redis sweep skipped", exc_info=True)


@pytest.fixture(autouse=True)
def _execution_journal_in_tmp(tmp_path, monkeypatch):
    """Every test's durable execution journal is a private SQLite `orders` table.

    `finance/order_journal.py` writes the platform database's `orders`
    table through `SessionLocal`. In a test that would be whatever database the
    process happens to point at, shared between tests; a private file per test
    keeps one test's intents out of the next and the shared DB untouched.
    """
    if not os.getenv("HOPEFX_EXECUTION_JOURNAL_URL"):
        monkeypatch.setenv("HOPEFX_EXECUTION_JOURNAL_URL", f"sqlite:///{tmp_path / 'execution_journal.sqlite3'}")
    yield


@pytest.fixture(autouse=True)
def _clear_the_order_intent_journal():
    """Leave no unresolved order intent behind for the next test.

    `TradeExecutor._refuse_if_unresolved_intent` refuses a replacement order while
    an earlier intent is unresolved. That is correct in production, where a human
    reconciles against the broker, and wrong as an inheritance between tests: as
    soon as any test wires the app's real store into the process-global
    `position_manager` singleton (anything that runs `init_position_manager`), the
    first test that journals an intent leaves *every later test in the process*
    unable to place an order, with

        Unresolved order hopefx-…; reconcile with the broker before a replacement entry

    Measured 2026-10-13: `pytest audit-2026-10/loop_probe_first.py tests/unit/test_crash_recovery.py`
    failed 7 of 19 this way (and 11 of 19 in the full suite) while the same file
    passed alone. The session sweeper below does not cover this: it removes the
    `pytest:<run token>:` namespaces the paper broker builds, and the position
    manager's journal is not in one of those.

    Best-effort and never raises, exactly like the session sweeper: no Redis, no
    store, or a failed sweep must not fail a run that has otherwise passed.
    """

    def _clear() -> None:
        try:
            import redis as _redis

            from execution.position_manager import position_manager as _pm

            store = getattr(_pm, "_redis_store", None)
            index = getattr(store, "_order_index", None)
            prefix = getattr(store, "_order_prefix", None)
            # A test may have replaced the store with a mock; only real key names count.
            if not isinstance(index, str) or not isinstance(prefix, str):
                return
            client = _redis.from_url(
                os.getenv("REDIS_URL", "redis://localhost:6379/0"),
                decode_responses=True,
                socket_connect_timeout=2,
            )
            order_ids = client.smembers(index) or set()
            keys = [f"{prefix}{order_id}" for order_id in order_ids]
            keys.append(index)
            client.delete(*keys)
        except Exception:  # nosec B110 - cleanup is best-effort by design
            logging.getLogger(__name__).debug("Order-intent sweep skipped", exc_info=True)

    # Both sides, deliberately. Before: an intent left by an interrupted or
    # pre-fix run must not decide this run's first assertion — measured, one test
    # failed on exactly that on the first run after the sweep was added. After:
    # what this test wrote must not decide the next one.
    _clear()
    yield
    _clear()


@pytest.fixture(autouse=True)
def _reset_account_registry():
    """
    Drop the process-wide per-user broker cache around every test.

    ``core/account_registry.py`` caches one ``PaperTradingBroker`` per user in a
    module-level singleton, and a broker reads its configuration **once, in
    __init__**. So restoring ``os.environ`` after a test does not undo a broker
    that already captured a polluted value: a broker built while
    ``PAPER_RAISE_ON_STALE`` was set keeps refusing every fill with
    ``StalePriceError`` for the rest of the session, from a cache no later test
    can see.

    The same cache also carries balances, open positions and order history
    between tests, which is its own quiet source of order-dependent failures.

    ``reset_account_registry()`` has existed all along with the docstring "For
    tests and shutdown". Nothing called it.
    """
    from brokers.paper_trading import PaperTradingBroker
    from core.account_registry import reset_account_registry

    # A fresh Redis namespace scope per test. Dropping the in-memory registry is
    # not enough on its own: the next broker for the same user reloads the same
    # keys from Redis, so two tests in one run would still share a book.
    PaperTradingBroker._new_test_run_token()
    reset_account_registry()
    try:
        yield
    finally:
        reset_account_registry()


@pytest.fixture(autouse=True)
def _reset_global_kill_switch():
    """
    Reset the global kill switch singleton after every test.

    Tests that activate the kill switch (e.g. drawdown breach tests) write
    a flag file to disk.  Without cleanup, subsequent tests that expect the
    kill switch to be inactive fail because the persisted state is restored
    on the next KillSwitch instantiation.
    """
    yield
    # Teardown: deactivate and remove flag/state files from the global instance
    try:
        from pathlib import Path

        flag = Path(__file__).parent.parent / "kill_switch.flag"
        state = flag.with_suffix(".state.json")
        for f in (flag, state):
            if f.exists():
                f.unlink(missing_ok=True)
        # Reset the in-memory singleton if already imported
        import sys

        ks_mod = sys.modules.get("kill_switch")
        if ks_mod is not None:
            ks = getattr(ks_mod, "kill_switch", None)
            if ks is not None and callable(getattr(ks, "_deactivate_internal", None)):
                ks._deactivate_internal()
            elif ks is not None:
                ks._active = False
                ks._reason = ""
        app_mod = sys.modules.get("app")
        if app_mod is not None:
            ks = getattr(app_mod, "kill_switch", None)
            if ks is not None:
                ks._active = False
                ks._reason = ""
    except Exception:
        ...  # nosec B110


@pytest.fixture
async def paper_broker():
    """Create paper trading broker for tests"""
    broker = PaperTradingBroker(initial_balance=100000.0, commission_per_lot=3.5)
    await broker.connect()
    yield broker
    await broker.disconnect()


@pytest.fixture
def risk_manager(tmp_path):
    """Create risk manager for tests with isolated halt state."""
    return RiskManager(
        RiskConfig(max_position_size_pct=0.02, max_drawdown_pct=0.10),
        halt_state_file=tmp_path / "halt_state.json",
    )


@pytest.fixture
def strategy_manager():
    """Create strategy manager for tests"""
    return StrategyManager()


@pytest.fixture
def sample_tick():
    """Create sample price tick"""
    return Tick(
        symbol="EURUSD",
        timestamp=datetime.now(UTC).timestamp(),
        bid=1.0850,
        ask=1.0852,
        mid=1.0851,
        volume=1000,
    )


@pytest.fixture
def sample_ohlcv():
    """Create sample OHLCV data"""
    return [
        OHLCV(
            timestamp=datetime.now(UTC).timestamp() - i * 3600,
            open=1.0800 + i * 0.001,
            high=1.0810 + i * 0.001,
            low=1.0790 + i * 0.001,
            close=1.0805 + i * 0.001,
            volume=1000 + i * 100,
        )
        for i in range(100, 0, -1)  # 100 hours of data, oldest first
    ]


@pytest.fixture
def mock_brain_config():
    """Brain configuration for testing"""
    return {
        "max_decision_history": 100,
        "regime_check_interval": 60,
        "circuit_breaker_threshold": 3,
    }


class _AsyncCallable:
    """
    Real async callable for tests that need to inject an awaitable function.

    Tracks call count and arguments without using unittest.mock.
    Use this only when you need to inject a coroutine function into a component
    under test — prefer real implementations (PaperTradingBroker, etc.) instead.
    """

    def __init__(self, return_value=None):
        self.return_value = return_value
        self.call_count = 0
        self.calls: list = []

    async def __call__(self, *args, **kwargs):
        self.call_count += 1
        self.calls.append((args, kwargs))
        return self.return_value


# Backward-compatible alias — existing tests that reference AsyncMock from
# conftest get the real async callable, not unittest.mock.AsyncMock.
AsyncMock = _AsyncCallable


# Test data generators
def generate_price_series(start: float, volatility: float, n: int = 100) -> list:
    """Generate synthetic price series"""
    import numpy as np

    prices = [start]
    for _ in range(n - 1):
        change = np.random.normal(0, volatility)
        prices.append(prices[-1] * (1 + change))
    return prices


def generate_ohlcv_from_close(closes: list) -> list:
    """Generate OHLCV from close prices"""
    import numpy as np

    ohlcv = []
    for i, close in enumerate(closes):
        high = close * (1 + abs(np.random.normal(0, 0.001)))
        low = close * (1 - abs(np.random.normal(0, 0.001)))
        open_price = closes[i - 1] if i > 0 else close

        ohlcv.append(
            OHLCV(
                timestamp=datetime.now(UTC).timestamp() - (len(closes) - i) * 3600,
                open=open_price,
                high=high,
                low=low,
                close=close,
                volume=np.random.randint(1000, 10000),
            )
        )

    return ohlcv


# ── CI speed flag ────────────────────────────────────────────────────────────
# Set HOPEFX_CI=1 so ml/train_advanced.py uses minimal estimators in tests.

os.environ.setdefault("HOPEFX_CI", "1")


# ── WebSocket limiter isolation ───────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_ws_limiter_state():
    """Clear the in-process WS connection limiter counters before every test.

    The limiter singleton accumulates open-connection counts when TestClient
    WS sessions close without triggering the handler's finally/release path.
    Clearing the counters prevents rate-limit rejections from polluting
    subsequent tests.
    """
    try:
        import rate_limiting.websocket_limiter as _wsl

        lim = _wsl.get_ws_limiter()
        lim._open_conns.clear()
        lim._rate_window.clear()
    except Exception:
        pass
    yield
    try:
        import rate_limiting.websocket_limiter as _wsl

        lim = _wsl.get_ws_limiter()
        lim._open_conns.clear()
        lim._rate_window.clear()
    except Exception:
        pass


# ── HTTP rate-limiter isolation ───────────────────────────────────────────────


#: A sync client on the rate limiter's own Redis, built once per process. ``False`` once a
#: connection attempt has failed, so a machine without Redis pays for one attempt, not one per test.
_RL_REDIS_CLIENT = None


def _clear_redis_rate_limit_windows() -> None:
    """Delete the rate limiter's sliding windows from its Redis, when that Redis answers.

    With Redis reachable (hosted CI runs a ``redis:7`` service on every shard),
    ``rate_limiting.advanced._redis_is_allowed`` keeps its windows there, not in
    ``_fallback_limiter``, so clearing only the in-process windows left one shared
    per-IP bucket for the whole shard. Measured on hosted CI, 2026-12-13 (shard 4): a
    shard that had already sent its 120 anonymous requests answered 429 to
    ``test_record_routes_resolve.py`` and ``test_profiles_relation_routes.py``, whose
    claims are about a 401 and a stats body. Only keys under the limiter's own
    ``KEY_PREFIX`` are removed.
    """
    global _RL_REDIS_CLIENT
    if _RL_REDIS_CLIENT is False:
        return
    try:
        if _RL_REDIS_CLIENT is None:
            import redis as _redis_lib

            from rate_limiting.advanced import REDIS_URL as _RL_URL
            from redis_url import redis_url_with_password

            client = _redis_lib.Redis.from_url(
                redis_url_with_password(_RL_URL),
                socket_connect_timeout=0.3,
                socket_timeout=0.5,
                retry_on_error=[],
                retry=None,
            )
            client.ping()
            _RL_REDIS_CLIENT = client
        from rate_limiting.advanced import KEY_PREFIX as _RL_PREFIX

        keys = list(_RL_REDIS_CLIENT.scan_iter(match=f"{_RL_PREFIX}*", count=500))
        if keys:
            _RL_REDIS_CLIENT.delete(*keys)
    except Exception:  # no Redis, or the limiter is not installed: nothing shared to clear
        _RL_REDIS_CLIENT = False


@pytest.fixture(autouse=True)
def _reset_http_rate_limiter_state():
    """Clear the HTTP rate-limit windows before and after every test.

    Same hazard the WebSocket fixture above already handles, for the other half of
    the limiter: with Redis unreachable — any contributor without a local Redis —
    `advanced.is_allowed` falls back to `_fallback_limiter`, whose counters
    are process-global and keyed by client IP. `TestClient` is always the same IP,
    so the whole session shares one 120-per-minute bucket, and whichever test file
    happens to be the one that fills it does not merely fail itself: every later
    request in the run is answered 429. With Redis reachable (hosted CI), the same
    bucket lives in Redis, so its windows are cleared there too
    (`_clear_redis_rate_limit_windows`).

    Measured, not theorised. Adding three route test files (~130 requests) turned
    `tests/integration` from 598 passed into 21 failed: 18 of my own tests, and 3
    in `test_record_routes_resolve.py`, which asserts that an anonymous reader is
    refused and was getting 429 instead of 401. One file's request volume was
    deciding the verdict of the whole directory — and only in one direction, since
    a suite that passes while the previous file stays under a budget is a stopwatch,
    not a check.

    Clearing per test cannot hide a real limit: a test that wants to see the
    limiter trip still accumulates its own 121 requests inside its own run.
    """
    try:
        from rate_limiting.advanced import _fallback_limiter

        _fallback_limiter._windows.clear()
    except Exception:  # pragma: no cover - the limiter is optional in a slim install
        pass
    _clear_redis_rate_limit_windows()
    yield
    try:
        from rate_limiting.advanced import _fallback_limiter

        _fallback_limiter._windows.clear()
    except Exception:
        pass
    _clear_redis_rate_limit_windows()


# ── Kill switch isolation ─────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_kill_switch():
    """
    Reset the module-level KillSwitch singleton before every test.

    Without this, a test that activates the kill switch pollutes all
    subsequent tests that import the same singleton.
    """
    try:
        from kill_switch import kill_switch as _ks

        _ks.reset_for_testing()
    except Exception:
        ...  # nosec B110
    yield
    # Also reset after the test in case it activated the switch
    try:
        from kill_switch import kill_switch as _ks

        _ks.reset_for_testing()
    except Exception:
        ...  # nosec B110


# ── Additional fixtures required by root-level tests ─────────────────────────


@pytest.fixture
def test_config():
    """Generic test configuration dict."""
    return {
        "initial_balance": 100_000.0,
        "commission_per_lot": 3.5,
        "max_position_size_pct": 0.02,
        "max_drawdown_pct": 0.10,
        "environment": "testing",
    }


@pytest.fixture
async def mock_broker():
    """Real PaperTradingBroker used as the shared broker fixture in unit tests.

    Uses PaperTradingBroker so tests exercise real order-placement, position
    tracking, and account-info logic without requiring live broker credentials.
    """
    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=3.5)
    await broker.connect()
    yield broker
    await broker.disconnect()


@pytest.fixture
def temp_dir():
    """Temporary directory, cleaned up after the test."""
    with tempfile.TemporaryDirectory() as d:
        yield d


@pytest.fixture(autouse=True)
def _reset_circuit_breakers():
    """
    Reset all service circuit breakers to CLOSED state before every test.

    Circuit breakers are module-level singletons. Without this fixture a test
    that triggers broker/Redis/DB failures would leave the breaker OPEN and
    cause unrelated tests to fail with 'circuit breaker OPEN' errors.
    """
    try:
        from resilience.service_circuit_breakers import (
            redis_breaker,
            broker_breaker,
            ml_breaker,
            db_breaker,
        )

        for breaker in (redis_breaker, broker_breaker, ml_breaker, db_breaker):
            breaker.force_close()
    except Exception:  # nosec B110 — non-fatal if module unavailable
        pass
    yield
    # No teardown needed — next test's setup will reset again


@pytest.fixture(autouse=True)
def _reopen_gateway_http_pool():
    """Reopen the AI gateway's process-wide HTTP pool before each test.

    ``app.py``'s lifespan shutdown calls ``close_http_clients()``. A test that ran
    the lifespan left the pool closed, and a later test that reached a provider
    without a lifespan of its own failed every leg with ``adapter_error``
    (test_a_closed_gateway_pool_does_not_leak_into_the_next_test.py).
    ``start_http_clients()`` is what a new lifespan calls: it only reopens a fully
    drained pool, and it refuses while a request is in flight.
    """
    try:
        from ai.gateway.adapters import start_http_clients

        start_http_clients()
    except Exception:  # nosec B110 — non-fatal if the module is unavailable or mid-shutdown
        pass
    yield


@pytest.fixture
def mock_strategy():
    """
    Factory fixture returning a callable that produces concrete BaseStrategy
    instances for unit tests.

    Usage::

        def test_something(mock_strategy):
            strategy = mock_strategy()          # default name "MockStrategy"
            strategy2 = mock_strategy("Foo")    # custom name
    """
    from strategies.base import BaseStrategy, StrategyConfig

    def _factory(name: str = "MockStrategy", symbol: str = "EUR_USD"):
        config = StrategyConfig(
            name=name,
            symbol=symbol,
            timeframe="1H",
            parameters={},
        )

        class _MockStrategy(BaseStrategy):
            def analyze(self, data):
                return {}

            def generate_signal(self, analysis):
                return None

        return _MockStrategy(config_or_name=config)

    return _factory


@pytest.fixture
def sample_market_data():
    """Multi-asset OHLCV dict for portfolio tests."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(42)
    dates = pd.date_range("2023-01-01", periods=252, freq="B")
    data = {}
    for sym, base in [
        ("XAUUSD", 1900),
        ("EURUSD", 1.08),
        ("GBPUSD", 1.25),
        ("USDJPY", 130),
    ]:
        closes = base * np.cumprod(1 + rng.normal(0.0002, 0.01, 252))
        data[sym] = pd.DataFrame(
            {
                "open": closes * (1 + rng.uniform(-0.002, 0.002, 252)),
                "high": closes * (1 + rng.uniform(0, 0.005, 252)),
                "low": closes * (1 - rng.uniform(0, 0.005, 252)),
                "close": closes,
                "volume": rng.integers(5000, 50000, 252),
            },
            index=dates,
        )
    return data


# ── Auth-coverage fixture ─────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def app():
    """
    Session-scoped fixture that returns the live FastAPI application instance.

    Used by test_auth_coverage.py to iterate every registered route and assert
    that all mutating endpoints carry an auth dependency.  Session-scoped so
    the app is imported once per test session — importing it is expensive
    (registers all routers, wires all dependencies).

    Skips automatically if the app cannot be imported in the current
    environment (e.g. missing optional C-extensions in a minimal CI image).
    The skip is surfaced as a single ``pytest.skip`` rather than N individual
    test failures, keeping the CI output clean.

    Environment requirements
    ------------------------
    The following env vars must be set before this fixture is used.  They are
    set by the module-level ``os.environ.setdefault`` calls at the top of this
    conftest, so they are always present when running via ``pytest tests/``:

      APP_ENV=test
      SECURITY_JWT_SECRET=<>=32 chars>
      STARTUP_GATE=false
      CSRF_PROTECTION=false  (set by test_auth_coverage.py before import)
    """
    try:
        from app import app as _fastapi_app

        return _fastapi_app
    except Exception as exc:
        pytest.skip(
            f"app fixture: FastAPI app could not be imported — {exc}\n"
            "Install the full requirements-ci.txt to run auth-coverage tests."
        )


# ─────────────────────────────────────────────────────────────────────────────
# A test must never rewrite a checksum-verified model artifact
# ─────────────────────────────────────────────────────────────────────────────
#
# `tests/unit/test_coverage_boost_ml_misc.py::test_oos_eval_returns_dict` called
# `ml.train_with_macro.oos_eval` without redirecting its module-level
# `MODEL_DIR`, and `oos_eval` dumps the model it trains. Every run of this suite
# therefore overwrote the committed `ml/saved_models/xgb_macro_oos.pkl`.
#
# Nothing caught it for the same reason nothing ever catches this shape: on
# Python 3.11 the retrained bytes are IDENTICAL to the committed ones, so the
# working tree stayed clean and `test_model_provenance_ratchet.py` passed. The
# ratchet was never exercised. On 3.12 — the interpreter the Dockerfile runs —
# the bytes differ, the recorded sha256 stops matching, and
# `ml/__init__.py::_verify_checksum` is fail-closed in production: the platform
# refuses to load that model. A green suite was producing an unloadable model.
#
# The guarded set is exactly the manifest, because that is exactly the set whose
# sha256 production enforces. Writing a NEW file into the model directory stays
# allowed — `test_ml_online_learner.py` must do that to exercise the
# permitted-directory check in `SklearnOnlineLearner.load`, and it removes it.
#
# SCOPE, stated rather than implied: this wraps `joblib.dump` and
# `pathlib.Path.open`, which is what the two writers in this suite use. It does
# NOT wrap the `open` builtin, `np.save`, `shutil.copy` or `torch.save`. It is a
# guard against the defect that happened, not a proof that no write can occur.


def _hopefx_guarded_model_artifacts() -> frozenset:
    """Absolute paths of the artifacts whose sha256 production enforces."""
    import json
    import pathlib

    manifest = pathlib.Path(__file__).resolve().parent.parent / "ml" / "saved_models" / "model_checksums.json"
    try:
        names = json.loads(manifest.read_text(encoding="utf-8"))
    except Exception:
        return frozenset()
    base = manifest.parent
    return frozenset((base / name).resolve() for name in names)


@pytest.fixture(autouse=True, scope="session")
def _refuse_to_rewrite_committed_models():
    import pathlib as _pathlib

    guarded = _hopefx_guarded_model_artifacts()
    if not guarded:
        yield
        return

    def _refuse(target) -> None:
        # One writer is deliberate and has earned an exemption:
        # `tests/unit/test_ml_training_pipeline.py::_preserve_saved_models`
        # snapshots EVERY file in the directory and writes the originals back,
        # because `ml/train_advanced.py`'s MODEL_DIR is hardcoded and making it
        # honour ML_MODEL_DIR would send a production retrain somewhere
        # `ml/advanced_predictor.py` does not read from. The exemption is an
        # explicit, greppable env var rather than a path allowlist, so it covers
        # only the window the fixture holds it open for.
        if os.environ.get("HOPEFX_TEST_ALLOW_MODEL_REWRITE") == "1":
            return
        try:
            resolved = _pathlib.Path(target).resolve()
        except Exception:
            return
        if resolved in guarded:
            raise AssertionError(
                f"a test tried to overwrite the checksum-verified model artifact {resolved}.\n"
                "Its sha256 is recorded in ml/saved_models/model_checksums.json and "
                "ml/__init__.py::_verify_checksum is fail-closed in production, so rewriting "
                "it makes the platform refuse to load the model.\n"
                "Redirect the writer instead — e.g. monkeypatch.setattr(twm, 'MODEL_DIR', tmp_path)."
            )

    joblib = importlib.import_module("joblib")

    _orig_dump = joblib.dump
    _orig_open = _pathlib.Path.open

    def _guarded_dump(value, filename, *args, **kwargs):
        _refuse(filename)
        return _orig_dump(value, filename, *args, **kwargs)

    def _guarded_open(self, mode="r", *args, **kwargs):
        if any(flag in mode for flag in ("w", "a", "x", "+")):
            _refuse(self)
        return _orig_open(self, mode, *args, **kwargs)

    joblib.dump = _guarded_dump
    _pathlib.Path.open = _guarded_open
    try:
        yield
    finally:
        joblib.dump = _orig_dump
        _pathlib.Path.open = _orig_open


# ─────────────────────────────────────────────────────────────────────────────
# A test must never write the repository's unconfirmed-fill trace
# ─────────────────────────────────────────────────────────────────────────────
#
# `finance.fill_posting.unconfirmed_fill_path()` defaults to the cwd-relative
# `var/state/unconfirmed_fills.jsonl`: the repository's own file when pytest runs
# from the root. That file is the one durable record of a fill the venue executed
# and the books could not record, and reconciliation (`read_unconfirmed_fills`,
# `ReconciliationService.find_unresolved_fills`) reads every line of it as a REAL
# unrecorded fill. Several suites reach the writer's failure path; each one that
# did not redirect the path appended a line there, so running the tests planted
# fills an operator would then chase against a venue statement.
#
# So every test gets its own trace file, set through the environment so that a
# subprocess the test starts inherits it too. The guard below compares the
# repository's file before and after each test, rather than wrapping the writer:
# the writer swallows every exception from its own write (it must, because it
# runs after the venue filled), so an error raised at the write would be logged
# and lost, and the test would pass.


def _hopefx_real_unconfirmed_trace_paths() -> list:
    """The trace files a test must not change: the repository's, and the cwd default."""
    import pathlib

    relative = pathlib.Path("var") / "state" / "unconfirmed_fills.jsonl"
    repo = pathlib.Path(__file__).resolve().parent.parent
    return sorted({(repo / relative).resolve(), (pathlib.Path.cwd() / relative).resolve()})


def _hopefx_trace_fingerprints(paths) -> dict:
    out = {}
    for path in paths:
        try:
            st = os.stat(path)
        except FileNotFoundError:
            out[str(path)] = None
            continue
        out[str(path)] = (st.st_size, st.st_mtime_ns)
    return out


def _hopefx_check_unconfirmed_trace_unchanged(before: dict) -> None:
    after = _hopefx_trace_fingerprints(before)
    changed = [path for path, fingerprint in before.items() if after[path] != fingerprint]
    if changed:
        pytest.fail(
            "this test changed the real unconfirmed-fill trace "
            + ", ".join(changed)
            + ".\nReconciliation reads every line of that file as a fill the venue executed "
            "and the books did not record, so a test line there is a planted discrepancy.\n"
            "Leave HOPEFX_UNCONFIRMED_FILLS_PATH as tests/conftest.py set it, or point it at "
            "tmp_path; do not delete it or point HOPEFX_STATE_DIR at the repository.",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def _hopefx_unconfirmed_trace_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("unconfirmed_fills")


@pytest.fixture(autouse=True)
def _redirect_the_unconfirmed_fill_trace(monkeypatch, _hopefx_unconfirmed_trace_dir):
    """One trace file per test, outside the repository; fail a test that writes the real one."""
    import uuid

    before = _hopefx_trace_fingerprints(_hopefx_real_unconfirmed_trace_paths())
    monkeypatch.setenv(
        "HOPEFX_UNCONFIRMED_FILLS_PATH",
        str(_hopefx_unconfirmed_trace_dir / f"{uuid.uuid4().hex}.jsonl"),
    )
    yield
    _hopefx_check_unconfirmed_trace_unchanged(before)


# Same env-var redirect, ahead of the durable SUBMISSION_UNKNOWN latch (F0-04J
# follow-up) another lane is landing.
#
# fdebdc0d1 made an exception after order submission a recorded SUBMISSION_UNKNOWN
# state, but the latch is per-process only ("Not covered" in that commit). The
# writer that makes it durable across a restart does not exist yet, so there is
# no real default path to fingerprint and guard the way
# HOPEFX_UNCONFIRMED_FILLS_PATH is guarded above -- that guard belongs with the
# writer, once it exists, not here. This just reserves the env var so a test run
# never has two tests, or a test and the real process, racing on one path once
# that writer lands.


@pytest.fixture(scope="session")
def _hopefx_submission_unknown_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("submission_unknown")


@pytest.fixture(autouse=True)
def _redirect_the_submission_unknown_latch(monkeypatch, _hopefx_submission_unknown_dir):
    """One latch file per test, outside the repository."""
    import uuid

    monkeypatch.setenv(
        "HOPEFX_SUBMISSION_UNKNOWN_PATH",
        str(_hopefx_submission_unknown_dir / f"{uuid.uuid4().hex}.jsonl"),
    )


# Opt-in: refuse ANY write into runtime state a test has no business creating
# ─────────────────────────────────────────────────────────────────────────────
#
# The guard above protects the manifest files. It does not stop a test from
# starting a real training job: until 2026-11-23, `tests/unit/test_superadmin.py`
# POSTed `/api/superadmin/ml/retrain/xgboost` with the real
# `ops/training_job_runner` behind it (commit d1b9458ab wired the route), so a
# run created `instance/training_jobs.sqlite3`, a job directory under
# `instance/training_jobs/` and a background thread running
# `scripts/retrain_horizon5.py`. The two tests failed on the status code, but
# the job had already been started by then.
#
# Same mechanism as `_refuse_to_rewrite_committed_models`, widened from the
# manifest files to two path PREFIXES, and wider in what it wraps, because the
# job runner writes through calls the manifest guard does not see:
# `sqlite3.connect`, `Path.mkdir` (via `os.mkdir`) and the `open` builtin. A
# refused write raises AND is recorded and failed again at teardown: the retrain
# route catches `Exception` from the runner and answers 503, and the job thread
# logs and swallows, so an exception alone would be absorbed exactly where it
# matters.
#
# Opt in by requesting the fixture (or `pytest.mark.usefixtures`). It is not
# autouse: `test_ml_online_learner.py` legitimately writes a new file into
# `ml/saved_models/` and removes it.
#
# SCOPE: it does not wrap `np.save`, `shutil`, `torch.save` or a child process's
# own writes. A process started by a test is outside it, which is why the
# retrain tests also fake `start_job_thread` rather than rely on this alone.

_HOPEFX_REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent

#: String prefixes, so `instance/training_jobs` also covers the sibling
#: `instance/training_jobs.sqlite3` (and its `-wal`/`-shm` files) that the
#: runner keeps beside the artifact directory.
HOPEFX_RUNTIME_STATE_PREFIXES = (
    str(_HOPEFX_REPO_ROOT / "instance" / "training_jobs"),
    str(_HOPEFX_REPO_ROOT / "ml" / "saved_models"),
)


def _hopefx_runtime_state_target(target) -> str | None:
    """The resolved path if `target` is under a guarded prefix, else None."""
    import pathlib as _pathlib

    if target is None or isinstance(target, int):
        return None
    try:
        raw = os.fspath(target)
    except TypeError:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode(errors="replace")
    if not raw or raw == ":memory:" or raw.startswith("file:"):
        return None
    try:
        resolved = str(_pathlib.Path(raw).resolve())
    except Exception:
        return None
    for prefix in HOPEFX_RUNTIME_STATE_PREFIXES:
        if resolved.startswith(prefix):
            return resolved
    return None


@pytest.fixture
def refuse_runtime_state_writes():
    """Fail the test if it writes under `instance/training_jobs*` or `ml/saved_models/`."""
    import builtins
    import pathlib as _pathlib
    import sqlite3

    violations: list[str] = []

    def _refuse(target, how: str) -> None:
        resolved = _hopefx_runtime_state_target(target)
        if resolved is None:
            return
        violations.append(f"{how}: {resolved}")
        raise AssertionError(
            f"a test tried to write runtime state ({how} {resolved}). Point the writer at "
            "tmp_path, or fake it: a test must not create a training job or write into "
            "ml/saved_models/."
        )

    def _writes(mode) -> bool:
        return isinstance(mode, str) and any(flag in mode for flag in ("w", "a", "x", "+"))

    joblib = importlib.import_module("joblib")
    orig = {
        "open": builtins.open,
        "path_open": _pathlib.Path.open,
        "mkdir": os.mkdir,
        "connect": sqlite3.connect,
        "dump": joblib.dump,
    }

    def _open(file, mode="r", *args, **kwargs):
        if _writes(mode):
            _refuse(file, "open")
        return orig["open"](file, mode, *args, **kwargs)

    def _path_open(self, mode="r", *args, **kwargs):
        if _writes(mode):
            _refuse(self, "Path.open")
        return orig["path_open"](self, mode, *args, **kwargs)

    def _mkdir(path, *args, **kwargs):
        # `mkdir(exist_ok=True)` on a directory that is already there creates
        # nothing (os.mkdir raises FileExistsError, which Path.mkdir absorbs), so
        # only a directory that would be NEW is a write.
        if not os.path.isdir(path):
            _refuse(path, "mkdir")
        return orig["mkdir"](path, *args, **kwargs)

    def _connect(database, *args, **kwargs):
        _refuse(database, "sqlite3.connect")
        return orig["connect"](database, *args, **kwargs)

    def _dump(value, filename, *args, **kwargs):
        _refuse(filename, "joblib.dump")
        return orig["dump"](value, filename, *args, **kwargs)

    builtins.open = _open
    _pathlib.Path.open = _path_open
    os.mkdir = _mkdir
    sqlite3.connect = _connect
    joblib.dump = _dump
    try:
        yield violations
    finally:
        builtins.open = orig["open"]
        _pathlib.Path.open = orig["path_open"]
        os.mkdir = orig["mkdir"]
        sqlite3.connect = orig["connect"]
        joblib.dump = orig["dump"]
    assert not violations, "writes into runtime state were attempted: " + "; ".join(violations)


# Modules that exercise the REAL database-backed ledger bind their own database.
_REAL_TOTP_LEDGER_FILES = frozenset(
    {"test_totp_step_is_single_use_across_workers.py", "test_totp_code_is_single_use.py"}
)


@pytest.fixture(autouse=True)
def _reset_totp_step_ledger(request, monkeypatch):
    """TOTP time steps are single-use per user (auth/totp_replay.py).

    Tests reuse user ids and run inside one 30-second step, so the ledger is
    cleared around each test. Without this, one test's accepted code would be
    refused in the next. The shared (database) half of the ledger fails closed when
    its table is absent, so tests that do not bind a database get an in-memory
    stand-in; the files in ``_REAL_TOTP_LEDGER_FILES`` use the real one.
    """
    from auth import totp_replay
    from auth.totp_replay import reset_for_tests

    if request.node.fspath.basename not in _REAL_TOTP_LEDGER_FILES:
        seen: set[tuple[str, int]] = set()

        def _in_memory(user_id: str, step: int, now_step: int) -> bool:
            key = (user_id, step)
            if key in seen:
                return False
            seen.add(key)
            return True

        monkeypatch.setattr(totp_replay, "_claim_shared", _in_memory)
    reset_for_tests()
    yield
    reset_for_tests()


@pytest.fixture
def paper_broker_in_memory(monkeypatch):
    """Keep every PaperTradingBroker built in this test off Redis.

    With Redis reachable, each paper operation reloads the account from Redis
    (``brokers.paper_trading._consistent_account``), so a test that writes
    ``broker.positions[...]`` directly loses it on the first operation. Pointing
    REDIS_URL at a closed port makes the broker fall back to in-memory state.
    Opt in with ``pytestmark = pytest.mark.usefixtures("paper_broker_in_memory")``.
    """
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    yield
