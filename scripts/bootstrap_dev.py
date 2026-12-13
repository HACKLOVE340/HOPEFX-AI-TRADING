#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/bootstrap_dev.py
========================
One-shot dev bootstrap: generates .env from the template below and seeds the
three default users (superadmin / admin / trader).

It does NOT read .env.example, despite what these lines said until 2026-09-19.
The template here is a hand-maintained subset: 203 keys against that file's 942.
The difference is deliberate -- most of the remainder are tunables with a
working default in code, and writing them all out buries the settings that
matter. What must be here is every secret whose ABSENCE silently disables a
control rather than refusing. `DB_ENCRYPTION_KEY` was the counterexample that
prompted this note: it was missing, so User.totp_secret was stored in plaintext
on every machine this script set up.

`tests/unit/test_bootstrap_generates_every_fail_open_secret.py` holds that line,
including which secrets must NOT be generated because their absence fails
closed.

Run once before starting the server:
    python scripts/bootstrap_dev.py

Or let app.py call it automatically when APP_ENV=development and .env is absent.

What it does (idempotent — safe to re-run)
------------------------------------------
1. Generates .env with cryptographically-random values for every secret,
   token, password, and key in the template below.
2. Creates the SQLite database schema.
3. Seeds three users:
     superadmin@hopefx.io  ->  role=superadmin  ->  /superadmin
     admin@hopefx.io       ->  role=admin        ->  /admin
     trader@hopefx.io      ->  role=trader        ->  /dashboard
4. Saves the AI egress policy with ``llm_local_only: false`` when none is saved
   yet, so hosted models answer on a fresh clone once a key is in .env (§A22).
   Development only: refused under any other APP_ENV, never overwrites a saved
   policy, and the production generators do not do this.
"""

from __future__ import annotations

import base64
import os
import platform
import re
import secrets
import subprocess  # nosec B404 — runs `pre-commit install`, fixed args
import sys
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

ENV_PATH = ROOT / ".env"
DB_PATH = ROOT / "hopefx.db"

_DB_URL_PATH = DB_PATH.as_posix() if platform.system() == "Windows" else str(DB_PATH)

# ── Seed user config ──────────────────────────────────────────────────────────
DEFAULT_SUPERADMIN_EMAIL = "superadmin@hopefx.io"
DEFAULT_SUPERADMIN_USERNAME = "superadmin"
_SUPERADMIN_PASSWORD_KEY = "BOOTSTRAP_SUPERADMIN_PASSWORD"  # nosec B105  # noqa: S105

DEFAULT_ADMIN_EMAIL = "admin@hopefx.io"
DEFAULT_ADMIN_USERNAME = "admin"
_ADMIN_PASSWORD_KEY = "BOOTSTRAP_ADMIN_PASSWORD"  # nosec B105  # noqa: S105

DEFAULT_TRADER_EMAIL = "trader@hopefx.io"
DEFAULT_TRADER_USERNAME = "trader"
_TRADER_PASSWORD_KEY = "BOOTSTRAP_TRADER_PASSWORD"  # nosec B105  # noqa: S105


# ── Secret generators ─────────────────────────────────────────────────────────
def _hex(n: int = 32) -> str:
    return secrets.token_hex(n)


def _urlsafe(n: int = 32) -> str:
    return secrets.token_urlsafe(n)


def _aes256_key() -> str:
    """A key that base64-urlsafe-decodes to exactly 32 bytes, with its padding.

    ``token_urlsafe(32)`` is 43 characters with no ``=`` padding, and
    ``base64.urlsafe_b64decode`` rejects that ("Incorrect padding"), so the
    application refused to start on a fresh clone. security/key_manager.py
    decodes HOPEFX_MASTER_KEY this way. Same helper as scripts/bootstrap_env.py.
    """
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def _password(n: int = 16) -> str:
    return secrets.token_urlsafe(n)


# Every value this file writes is read by four parsers: python-dotenv (the app),
# Docker Compose, bash `source` (start.sh, scripts/start_prod.sh) and start.ps1's
# own loader. A value made only of these characters means the same thing to all
# four unquoted. The generated secrets always are; the one value derived from
# the machine -- the repository path inside DATABASE_URL -- often is not
# (`C:/Users/John Smith/...`, `.../OneDrive - Company/...`).
_UNQUOTED_SAFE = re.compile(r"[A-Za-z0-9_@%+=:,./-]*")


def _env_value(value: str) -> str:
    """Return *value* as it must appear after ``KEY=`` to survive every reader.

    Unchanged when it needs no quoting, so the common case is byte-identical to
    what every launcher has always read. Otherwise single quotes, which all four
    parsers treat as literal; double quotes when the value holds an apostrophe
    and none of the characters a double-quoted value would expand or escape.
    """
    if _UNQUOTED_SAFE.fullmatch(value):
        return value
    if "'" not in value and "\n" not in value:
        return f"'{value}'"
    if not any(ch in value for ch in '"$`\\\n'):
        return f'"{value}"'
    raise ValueError(
        f"cannot write {value!r} to .env so that python-dotenv, Docker Compose, bash and "
        "PowerShell all read it the same way. Move the repository to a path without "
        "quotes, '$', backticks or backslashes, or set DATABASE_URL yourself."
    )


def _unquote(value: str) -> str:
    """Strip one pair of matching surrounding quotes, as python-dotenv does."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def _generate_env() -> bool:
    """
    Write .env with generated secrets for every secret in the template below.
    Returns True if the file was created, False if .env already exists.

    Note the False case is a no-op, not a merge: an existing .env is never
    updated, so a key added to the template after a machine was bootstrapped
    never reaches it. Regenerate with `rm .env && python scripts/bootstrap_dev.py`.
    """
    if ENV_PATH.exists():
        return False

    superadmin_pw = _password(16)
    admin_pw = _password(16)
    trader_pw = _password(16)

    content = f"""\
# Auto-generated by scripts/bootstrap_dev.py -- DO NOT COMMIT
# Regenerate: delete this file and run:  python scripts/bootstrap_dev.py

# -- Application ---------------------------------------------------------------
APP_ENV=development
APP_BASE_URL=http://localhost:8000
HOPEFX_DOMAIN=localhost

API_HOST=0.0.0.0
API_PORT=8000

# -- Security ------------------------------------------------------------------
SECURITY_JWT_SECRET={_hex(32)}
CONFIG_ENCRYPTION_KEY={_urlsafe(36)}
HOPEFX_KILL_SWITCH_TOKEN={_hex(32)}
CONFIG_SALT={_hex(16)}
SECRET_KEY={_hex(32)}
JWT_SECRET={_hex(32)}
JWT_SECRET_KEY={_hex(32)}
LICENSE_SECRET={_hex(32)}
HOPEFX_ENCRYPTION_KEY={_urlsafe(32)}
# Field-level encryption for User.totp_secret (the second-factor seed).
# MUST decode to exactly 32 bytes -- database/encryption.py::_load_key rejects
# any other length and returns None, and a None key stores the column as
# PLAINTEXT with no error and no log line. token_urlsafe(32) is 43 characters
# that decode to 32 bytes, which is what that loader expects.
DB_ENCRYPTION_KEY={_urlsafe(32)}
HOPEFX_MASTER_KEY={_aes256_key()}
WHITELABEL_KEY_HASH_SECRET={_hex(32)}
AUTH_TOKEN={_urlsafe(24)}
API_KEY={_urlsafe(24)}

ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
AUTH_RATE_LIMIT_REQUESTS=10
AUTH_RATE_LIMIT_WINDOW_SECONDS=60

# -- Bootstrap credentials (generated once -- never commit this file) ----------
# superadmin: full platform control -- logs in at /superadmin
{_SUPERADMIN_PASSWORD_KEY}={superadmin_pw}
# admin: operational admin -- logs in at /admin
{_ADMIN_PASSWORD_KEY}={admin_pw}
# trader: order placement and position management -- logs in at /dashboard
{_TRADER_PASSWORD_KEY}={trader_pw}

# -- Database (SQLite for dev) -------------------------------------------------
DATABASE_URL={_env_value(f"sqlite:///{_DB_URL_PATH}")}
POSTGRES_USER=hopefx
POSTGRES_PASSWORD={_password(20)}
POSTGRES_DB=hopefx
DB_HOST=localhost
DB_PASSWORD={_password(20)}

# -- Redis (optional in dev -- app degrades gracefully without it) -------------
REDIS_URL=redis://localhost:6379/0
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_PASSWORD={_password(20)}
IS_FORCE_TLS=false
REDIS_FORCE_TLS=false
REDIS_TLS_SKIP_VERIFY=false
REDIS_TLS_CA_CERT=
REDIS_TLS_CLIENT_CERT=
REDIS_TLS_CLIENT_KEY=

# -- CORS ----------------------------------------------------------------------
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8000

# -- Broker (paper trading -- no real credentials needed) ---------------------
BROKER_TYPE=paper
REQUIRE_EMAIL_VERIFICATION=false

# -- Risk management defaults -------------------------------------------------
RISK_MAX_POSITION_SIZE_PCT=0.02
RISK_MAX_DRAWDOWN_PCT=0.10
RISK_MAX_DAILY_LOSS_PCT=0.05
INITIAL_BALANCE=100000

# -- Signal engine ------------------------------------------------------------
SIGNAL_ENGINE_AUTO_TRADE=false
ML_MIN_TRADE_PROB=0.58

# -- News blackout window (minutes around high-impact events) -----------------
NEWS_BLACKOUT_BEFORE_MIN=5
NEWS_BLACKOUT_AFTER_MIN=5

# -- FIX protocol (leave blank for paper trading) -----------------------------
FIX_CONFIG_FILE=fix.cfg
FIX_SENDER_COMP_ID=
FIX_TARGET_COMP_ID=

# -- OANDA --------------------------------------------------------------------
OANDA_API_KEY=
OANDA_ACCOUNT_ID=
OANDA_ENVIRONMENT=practice
OANDA_ACCESS_TOKEN=
OANDA_API_SECRET=
OANDA_API_TOKEN=
OANDA_MAX_RETRIES=3
# Broker-agnostic paper-run gate evidence (any broker; see config/feature_flags.py).
# Set PAPER_RUN_START_UTC when a paper run begins; PAPER_FILL_COUNT after it ends.
PAPER_RUN_START_UTC=
PAPER_FILL_COUNT=0
OANDA_PAPER_FILL_COUNT=0
OANDA_PAPER_STAMP_PATH=data/oanda_paper_stamp.json
OANDA_PRACTICE=true
OANDA_REGION=us
OANDA_RETRY_BACKOFF_S=2.0
OANDA_TIMEOUT_S=10
OANDA_ENV=practice
OANDA_INSTRUMENTS=XAU_USD,EUR_USD,GBP_USD,USD_JPY
BROKER_OANDA_TOKEN=

# -- MT5 ----------------------------------------------------------------------
MT5_LOGIN=
MT5_PASSWORD=
MT5_SERVER=
MT5_PATH=
MT5_SIGNAL_DIR=data/mt5_signals

# -- cTrader ------------------------------------------------------------------
CTRADER_CLIENT_SECRET=

# -- Bybit --------------------------------------------------------------------
BYBIT_API_KEY={_urlsafe(20)}
BYBIT_API_SECRET={_urlsafe(32)}
BYBIT_SANDBOX=true
BYBIT_DEFAULT_TYPE=linear

# -- IBKR ---------------------------------------------------------------------
IBKR_FIX_PASSWORD={_password(16)}

# -- CME FIX ------------------------------------------------------------------
CME_ENABLED=false
CME_FIX_HOST=127.0.0.1
CME_FIX_PORT=9876
CME_FIX_SENDER_ID=HOPEFX
CME_FIX_TARGET_ID=CME
CME_FIX_USERNAME=
CME_FIX_PASSWORD=
CME_FIX_CONFIG_FILE=fix.cfg
CME_ACCOUNT=
CME_IBKR_FALLBACK=true
CME_PAPER_FALLBACK=true
CME_DEFAULT_CONTRACTS=1
CME_LATENCY_WARN_MS=50
FIX_PASSWORD={_password(16)}

# -- Market data APIs (leave blank -- app uses paper/fallback without them) ---
FINNHUB_API_KEY=
TWELVE_API_KEY=
POLYGON_API_KEY=
ALPHA_VANTAGE_KEY=
ALPHA_VANTAGE_API_KEY=
FMP_API_KEY=
FRED_API_KEY=
FRED_CACHE_PATH=data/macro/fred_cache.json
NEWSDATA_IO_KEY=
NEWSAPI_ORG_KEY=
NEWSAPI_AI_KEY=
REFINITIV_API_KEY=
REFINITIV_API_SECRET=
# World Monitor — open-source geopolitical map dashboard (https://worldmonitor.app)
# GitHub: https://github.com/koala73/worldmonitor
#
# World Monitor public REST API — no key required for web access.
# Reference: https://worldmonitor.app/docs/api-reference
# Set WORLDMONITOR_API_URL only when running a self-hosted instance.
WORLDMONITOR_API_URL=
EXCHANGE_RATE_API_KEY=
FIXER_API_KEY=

# -- Metals / Commodity APIs --------------------------------------------------
GOLDAPI_IO_KEY=
METALS_DEV_KEY=
METALS_API_KEY=
METALPRICEAPI_KEY=
COMMODITY_PRICE_API_KEY=

# -- Geopolitical / Threat Intel ----------------------------------------------
FLASHPOINT_API_KEY=
FLASHPOINT_API_URL=https://api.flashpoint.io/v1/iocs

# -- AI / LLM -----------------------------------------------------------------
OPENAI_API_KEY=
OPENAI_MODEL=o4-mini
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-4-5

# -- Email --------------------------------------------------------------------
SENDGRID_API_KEY=
SENDGRID_WEBHOOK_PUBLIC_KEY=
SENDGRID_WEBHOOK_VERIFY=false
FROM_EMAIL=noreply@hopefx.io
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_USE_TLS=true
SMTP_FROM=noreply@hopefx.ai
SMTP_TO=
SMTP_USERNAME=
SMTP_USE_TLS=true

# -- Payments -----------------------------------------------------------------
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_PUBLISHABLE_KEY=
STRIPE_PRICE_PROFESSIONAL=price_{_urlsafe(12)}
STRIPE_PRICE_ELITE_MONTHLY=price_{_urlsafe(12)}
STRIPE_PRICE_ELITE_ANNUAL=price_{_urlsafe(12)}
STRIPE_PRICE_ENTERPRISE=price_{_urlsafe(12)}
STRIPE_PRICE_ENTERPRISE_ANNUAL=price_{_urlsafe(12)}
STRIPE_PRICE_ENTERPRISE_MONTHLY=price_{_urlsafe(12)}
STRIPE_PRICE_PROFESSIONAL_ANNUAL=price_{_urlsafe(12)}
STRIPE_PRICE_PROFESSIONAL_MONTHLY=price_{_urlsafe(12)}
STRIPE_PRICE_STARTER_ANNUAL=price_{_urlsafe(12)}
STRIPE_PRICE_STARTER_MONTHLY=price_{_urlsafe(12)}
CRYPTO_WEBHOOK_SECRET={_hex(32)}
CRYPTO_WEBHOOK_VERIFY=true
FLUTTERWAVE_SECRET_KEY=
FLUTTERWAVE_PUBLIC_KEY=
FLUTTERWAVE_WEBHOOK_HASH=
PAYSTACK_SECRET_KEY=

# -- Monitoring / Observability -----------------------------------------------
SENTRY_DSN=
SENTRY_ENVIRONMENT=development
SENTRY_RELEASE=
SENTRY_TRACES_SAMPLE_RATE=0.1
SENTRY_PROFILES_SAMPLE_RATE=0.1
GRAFANA_ADMIN_PASSWORD={_password(16)}

# -- Alerting -----------------------------------------------------------------
ALERTMANAGER_TELEGRAM_BOT_TOKEN=
ALERTMANAGER_TELEGRAM_CHAT_ID=0
ALERTMANAGER_SMTP_FROM=alerts@hopefx.io
ALERTMANAGER_SMTP_TO=
ALERTMANAGER_SMTP_HOST=localhost:587
ALERTMANAGER_SMTP_USERNAME=
ALERTMANAGER_SMTP_PASSWORD=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
TELEGRAM_ALLOWED_IDS=

# -- Prop Firm APIs -----------------------------------------------------------
FTMO_API_KEY=
FTMO_API_SECRET=
FTMO_SECRET_KEY=
MYFOREXFUNDS_API_KEY=
TOPSTEP_API_KEY=

# -- Crypto custody -----------------------------------------------------------
BINANCE_API_KEY=
BINANCE_SECRET=
BITGO_ACCESS_TOKEN=
FIREBLOCKS_API_KEY=
FIREBLOCKS_API_SECRET=
BLOCKCYPHER_TOKEN=
BITCOIN_WIF_PRIVATE_KEY=

# -- KYC / Compliance ---------------------------------------------------------
ONFIDO_API_TOKEN=
ONFIDO_WEBHOOK_TOKEN=
SUMSUB_APP_TOKEN=
SUMSUB_SECRET_KEY=
DTCC_GTR_API_KEY=
ESMA_API_KEY=

# -- Webhooks -----------------------------------------------------------------
TRADINGVIEW_WEBHOOK_SECRET={_hex(32)}

# -- Cloud / Infrastructure ---------------------------------------------------
VAULT_TOKEN=
AZURE_CLIENT_SECRET=
GITHUB_TOKEN=
FIREBASE_SERVER_KEY=
CAT_API_KEY=

# -- Lineage / Audit ----------------------------------------------------------
LINEAGE_DB_URL=

# -- Frontend (Vite) ----------------------------------------------------------
VITE_API_URL=
VITE_WS_URL=
VITE_NUCLEAR_WS_URL=

# -- Kill switch --------------------------------------------------------------
HOPEFX_KILL_SWITCH=0
"""

    # newline="\n": without it, text mode writes os.linesep, so on Windows every
    # line ends CRLF and bash `source .env` keeps a "\r" on every value
    # (API_PORT=$'8000\r'). LF is read correctly by every consumer on every OS.
    ENV_PATH.write_text(content, encoding="utf-8", newline="\n")
    try:
        ENV_PATH.chmod(0o600)
    except (NotImplementedError, OSError) as exc:
        # chmod is not supported on Windows (NotImplementedError) and may fail
        # on some network filesystems (OSError). The file is still written; the
        # permission restriction is best-effort on non-POSIX systems.
        logger.debug(".env chmod(0o600) skipped: %s", exc)
    return True


def _load_env() -> None:
    """Load .env into os.environ (idempotent)."""
    os.environ.setdefault("APP_ENV", "development")
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{_DB_URL_PATH}")
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_PATH, override=False)
    except ImportError:
        for _line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = _line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), _unquote(v.strip()))
    os.environ.setdefault("SECURITY_JWT_SECRET", secrets.token_urlsafe(48))


def _make_engine():
    from sqlalchemy import create_engine

    from database.dsn import sync_database_url

    db_url = sync_database_url(os.environ.get("DATABASE_URL", f"sqlite:///{DB_PATH}"))
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    return create_engine(db_url, connect_args=connect_args)


def _seed_user(
    email: str,
    username: str,
    password: str,
    role_value: str,
    *,
    kyc_status: str | None = None,
) -> None:
    """Upsert a development user. Creates tables if needed.

    ``kyc_status`` is opt-in so seeded non-trading users retain the normal
    unverified default while the paper-trading fixture can exercise orders.
    """
    import uuid
    from sqlalchemy.orm import sessionmaker
    from auth.service import hash_password
    from database.models import Base, KYCRecord
    from database.user_models import User, UserStatus

    engine = _make_engine()
    Base.metadata.create_all(engine, checkfirst=True)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        existing = session.query(User).filter_by(email=email).first()
        if existing:
            changed = False
            if existing.role != role_value:
                existing.role = role_value  # type: ignore[assignment]
                changed = True
            if kyc_status is not None and existing.kyc_status != kyc_status:
                existing.kyc_status = kyc_status  # type: ignore[assignment]
                changed = True
            # Resync password in case .env was regenerated with a new value
            from auth.service import verify_password as _vp

            if not _vp(password, existing.hashed_password):  # type: ignore[arg-type]
                existing.hashed_password = hash_password(password)  # type: ignore[assignment]
                existing.status = "active"  # type: ignore[assignment]
                existing.is_email_verified = True  # type: ignore[assignment]
                changed = True
            if kyc_status is not None:
                kyc_record = session.query(KYCRecord).filter_by(user_id=existing.id).first()
                if kyc_record is None:
                    session.add(KYCRecord(user_id=existing.id, status=kyc_status))
                    changed = True
                elif kyc_record.status != kyc_status:
                    kyc_record.status = kyc_status  # type: ignore[assignment]
                    changed = True
            if changed:
                session.commit()
            return
        user = User(
            id=str(uuid.uuid4()),
            email=email,
            username=username,
            hashed_password=hash_password(password),
            role=role_value,
            status=UserStatus.ACTIVE.value,
            is_email_verified=True,
            kyc_status=kyc_status or "unverified",
        )
        session.add(user)
        if kyc_status is not None:
            session.add(KYCRecord(user_id=user.id, status=kyc_status))
        session.commit()
    finally:
        session.close()


def _seed_superadmin() -> str:
    _load_env()
    from database.user_models import UserRole

    password = os.environ.get(_SUPERADMIN_PASSWORD_KEY, "").strip()
    if not password:
        raise RuntimeError(f"{_SUPERADMIN_PASSWORD_KEY} not set in .env")
    _seed_user(DEFAULT_SUPERADMIN_EMAIL, DEFAULT_SUPERADMIN_USERNAME, password, UserRole.SUPERADMIN.value)
    return password


def _seed_admin() -> str:
    _load_env()
    from database.user_models import UserRole

    password = os.environ.get(_ADMIN_PASSWORD_KEY, "").strip()
    if not password:
        raise RuntimeError(f"{_ADMIN_PASSWORD_KEY} not set in .env")
    _seed_user(DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_USERNAME, password, UserRole.ADMIN.value)
    return password


def _seed_trader() -> str:
    _load_env()
    from database.user_models import UserRole

    password = os.environ.get(_TRADER_PASSWORD_KEY, "").strip()
    if not password:
        raise RuntimeError(f"{_TRADER_PASSWORD_KEY} not set in .env")
    _seed_user(
        DEFAULT_TRADER_EMAIL,
        DEFAULT_TRADER_USERNAME,
        password,
        UserRole.TRADER.value,
        kyc_status="approved",
    )
    return password


#: APP_ENV values under which this DEVELOPMENT script may open AI egress. The
#: list is closed on purpose: an unrecognised value (``production``, ``prod``,
#: ``staging``, a typo) is refused, because the cost of refusing wrongly is one
#: superadmin save and the cost of allowing wrongly is unattended paid egress.
_EGRESS_SEED_ENVS = frozenset({"development", "dev", "local", "test", "testing"})

#: Recorded as the row's ``changed_by`` and the audit entry's actor. The config
#: KEY is deliberately not duplicated here: it is imported from
#: ``api/superadmin/platform.py`` at call time, so a rename cannot leave the seed
#: writing a row ``ai/gateway/chain.py::_read_saved_policy`` never reads.
_EGRESS_SEED_ACTOR = "bootstrap_dev"


def seed_ai_egress_policy(verbose: bool = True) -> str:
    """Save ``llm_local_only: false`` on a fresh DEVELOPMENT database (§A22).

    The gateway fails closed: with no saved platform configuration every model
    role resolves to the local Ollama leg, whatever API keys are set. That
    stays — it is what keeps a production deployment from egressing prompts to
    a paid vendor until a person decides it should. On a developer's own
    machine the same rule meant a key in ``.env`` did nothing until the
    developer found Platform Configuration and saved it, so the owner decided
    (2026-10-02) that THIS script — and only this script — saves the first
    policy. ``bootstrap_env.py``, ``gen_env.sh`` and ``bootstrap_prod.py`` do
    not, and ``test_dev_bootstrap_seeds_the_egress_policy.py`` holds both.

    Returns one of:

    * ``"seeded"``  — no policy was saved; one allowing hosted models now is.
    * ``"kept"``    — a policy already exists (an operator's "local only" or an
      earlier seed). It is never overwritten: re-running a bootstrap must not
      undo a privacy choice.
    * ``"refused"`` — ``APP_ENV`` is not a development value.
    * ``"failed"``  — the database could not be read or written. Nothing was
      saved, so the gateway stays local-only; the reason is logged.

    Writing goes through ``core.config_store.ConfigStore.set`` with the same
    serialisation ``api/superadmin/platform.py::_save_platform_config`` uses, so
    the row is indistinguishable from a superadmin's save except for
    ``changed_by="bootstrap_dev"`` — the record that an installer, not a
    person, made this decision. Only ``llm_local_only`` is stored; every other
    platform setting keeps following the code defaults.
    """
    import json

    _load_env()
    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    if app_env not in _EGRESS_SEED_ENVS:
        logger.warning(
            "  AI egress policy NOT seeded: APP_ENV=%s is not a development environment. "
            "A superadmin must save Platform Configuration to allow hosted models.",
            app_env,
        )
        return "refused"

    try:
        from sqlalchemy.orm import sessionmaker

        from api.superadmin.platform import _PLATFORM_CONFIG_KEY
        from core.config_store import ConfigStore
        from database.models import Base

        engine = _make_engine()
        Base.metadata.create_all(engine, checkfirst=True)
        factory = sessionmaker(bind=engine)

        class _BootstrapConfigStore(ConfigStore):
            """The shared store, bound to this script's engine.

            ``ConfigStore._db_session`` reads ``app_state.db_session_factory``,
            which exists only inside a running app; a bootstrap has none.
            """

            def _db_session(self):
                return factory()

        store = _BootstrapConfigStore()
        raw, available = store.read_with_status(_PLATFORM_CONFIG_KEY)
        if not available:
            logger.warning("  AI egress policy NOT seeded: the database could not be read.")
            return "failed"
        if raw is not None:
            if verbose:
                logger.info("  AI egress policy already saved  ->  left unchanged")
            return "kept"
        if not store.set(_PLATFORM_CONFIG_KEY, json.dumps({"llm_local_only": False}), changed_by=_EGRESS_SEED_ACTOR):
            logger.warning("  AI egress policy NOT seeded: the database write failed.")
            return "failed"
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("  AI egress policy NOT seeded: %s", exc)
        return "failed"

    # Audit trail, best effort (the writer never blocks on a DB error itself).
    try:
        from api.superadmin._shared import _log_superadmin_action

        _log_superadmin_action(_EGRESS_SEED_ACTOR, "seed_ai_egress_policy", "llm_local_only=false (development)")
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.debug("egress seed audit entry skipped: %s", exc)

    if verbose:
        has_key = any(
            os.environ.get(k, "").strip()
            for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY")
        )
        logger.info(
            "  AI egress policy seeded (development)  ->  hosted models %s",
            "allowed and a key is set" if has_key else "allowed; set an API key in .env to use one",
        )
    return "seeded"


#: APP_ENV values under which this script may enrol a TOTP secret for the seeded
#: superadmin and print it. Narrower than the egress list: ``test``/``testing`` are
#: left out because nothing a test environment does should print a live secret.
_TOTP_ENROL_ENVS = frozenset({"development", "dev", "local"})


def enrol_dev_superadmin_totp(verbose: bool = True) -> str:
    """Enrol TOTP for the seeded DEVELOPMENT superadmin and print the secret once.

    Owner decision 2026-11-23: no environment or flag lets an account without an
    enrolled, verified second factor through ``require_superadmin_2fa``. The
    development exception (``AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA``) is gone, so the
    seeded superadmin needs a real factor before any Super Admin route answers.
    This gives it one through the same service calls ``POST /api/auth/2fa/setup``
    and ``/2fa/confirm`` make (``AuthService.setup_2fa`` / ``confirm_2fa``), so
    the secret is stored encrypted exactly as an enrolment over HTTP stores it.

    The secret is PRINTED to this process's stdout, once, and written nowhere
    else: not to ``.env``, not to the logger (``app.py`` routes this script's
    logging into the server log on a first run, so the call there does not enrol).

    Returns one of:

    * ``"enrolled"`` — a secret was created, confirmed and printed;
    * ``"already_enrolled"`` — the account has TOTP on; nothing changed, nothing printed;
    * ``"refused"`` — ``APP_ENV`` is not a development value; nothing changed;
    * ``"missing"`` — no seeded superadmin to enrol;
    * ``"failed"`` — the service refused (e.g. no ``CONFIG_ENCRYPTION_KEY``).
    """
    _load_env()
    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    if app_env not in _TOTP_ENROL_ENVS:
        if verbose:
            logger.warning("  Superadmin TOTP NOT enrolled: APP_ENV=%s is not a development environment.", app_env)
        return "refused"

    from sqlalchemy.orm import sessionmaker

    from auth.service import AuthService
    from database.user_models import User

    session_factory = sessionmaker(bind=_make_engine())
    with session_factory() as session:
        user = session.query(User).filter_by(email=DEFAULT_SUPERADMIN_EMAIL).first()
        if user is None:
            return "missing"
        user_id, enrolled = str(user.id), bool(user.totp_enabled)

    if enrolled:
        if verbose:
            logger.info(
                "  Superadmin TOTP already enrolled  ->  sign in with the code from your "
                "authenticator. Lost it? Delete the development database and re-run this script."
            )
        return "already_enrolled"

    service = AuthService(session_factory)
    ok, uri, secret = service.setup_2fa(user_id)
    if not ok or not secret:
        if verbose:
            logger.warning("  Superadmin TOTP NOT enrolled: %s", uri)
        return "failed"

    import pyotp

    confirmed, message = service.confirm_2fa(user_id, pyotp.TOTP(secret).now())
    if not confirmed:
        if verbose:
            logger.warning("  Superadmin TOTP NOT enrolled: %s", message)
        return "failed"

    # stdout, not the logger, and only here.
    print(
        "\n  Superadmin TOTP enrolled for the DEVELOPMENT account "
        f"{DEFAULT_SUPERADMIN_EMAIL}.\n"
        "  Add it to an authenticator app now; it is shown once and stored nowhere else in plain text.\n"
        f"    secret:      {secret}\n"
        f"    otpauth URI: {uri}\n"
        "  Sign in with the password from .env plus the current 6-digit code.\n",
        flush=True,
    )
    return "enrolled"


def build_frontend(verbose: bool = True) -> bool:
    """Build the React frontend into static/ if not already built.

    Idempotent — skips the build when static/index.html already exists.
    Returns True if the build ran (or was already present), False on failure.
    """
    import shutil
    import subprocess

    static_index = ROOT / "static" / "index.html"
    frontend_dir = ROOT / "frontend"

    if static_index.exists():
        if verbose:
            logger.info("  Frontend already built  ->  static/")
        return True

    if not (frontend_dir / "package.json").exists():
        if verbose:
            logger.warning("  frontend/package.json not found — skipping frontend build")
        return False

    npm = shutil.which("npm")
    if not npm:
        if verbose:
            logger.warning("  npm not found — skipping frontend build (install Node.js 20+)")
        return False

    if verbose:
        logger.info("  Building frontend (npm install && npm run build)...")

    try:
        # Install deps only if node_modules is absent or package-lock changed
        node_modules = frontend_dir / "node_modules"
        if not node_modules.exists():
            subprocess.run(
                [npm, "install", "--silent"],
                cwd=str(frontend_dir),
                check=True,
                timeout=300,
            )

        subprocess.run(
            [npm, "run", "build"],
            cwd=str(frontend_dir),
            check=True,
            timeout=300,
        )

        if verbose:
            logger.info("  Frontend built  ->  static/")
        return True

    except subprocess.CalledProcessError as exc:
        if verbose:
            logger.warning("  Frontend build failed (non-fatal): %s", exc)
        return False
    except subprocess.TimeoutExpired:
        if verbose:
            logger.warning("  Frontend build timed out after 5 minutes")
        return False


def install_git_hooks(verbose: bool = True) -> bool:
    """Install the pre-commit hooks, and say plainly when it could not.

    CLAUDE.md states that the ratcheted checks "run in `pre-commit`, so a
    regression blocks rather than accumulating". Nothing installed them, so on a
    fresh clone the document registry, documentation freshness, Group 4 source
    preservation, volume-index drift, gate injection evidence, stated-figure
    drift and the per-module coverage gate all protected exactly the contributor
    who remembered to run them by hand.

    Deliberately does **not** fail bootstrap. A developer without `pre-commit`
    on PATH still needs a working .env and seeded users, and a bootstrap that
    dies on an optional step is one people stop running — which would leave the
    hooks uninstalled for a second reason. It returns False and warns instead,
    because reporting success for work that did not happen is the defect this
    repository has spent the most time removing.
    """
    # Both hook types. `pre-commit install` alone installs only `pre-commit`,
    # and the change-record gate (Group 2 Ch 6) runs at `commit-msg` because the
    # `Expected-Effect:` trailer it reads does not exist yet at pre-commit time.
    # Installing one type would ship the other as a dead control on every fresh
    # clone — the defect §E20 fixed, repeated one hook type over.
    try:
        result = subprocess.run(  # nosec B603 B607 — fixed args, no shell
            [
                "pre-commit",
                "install",
                "--install-hooks",
                "--hook-type",
                "pre-commit",
                "--hook-type",
                "commit-msg",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except FileNotFoundError:
        logger.warning(
            "  pre-commit is not installed — the ratcheted checks will not run on commit. "
            "Install it with `pip install pre-commit` and re-run this script."
        )
        return False
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.warning("  Could not install git hooks: %s", exc)
        return False

    if result.returncode != 0:
        logger.warning(
            "  `pre-commit install` failed (exit %s): %s",
            result.returncode,
            (result.stderr or result.stdout or "").strip() or "no output",
        )
        return False

    if verbose:
        logger.info("  Git hooks installed  ->  the ratcheted checks now run on commit")
    return True


def bootstrap(verbose: bool = True, *, enrol_totp: bool = False) -> None:
    """Generate ``.env``, seed the development accounts, and set up the checkout.

    ``enrol_totp`` is True only when this file is run as a script (the launchers do),
    so the one-time TOTP secret goes to the developer's terminal. ``app.py``'s
    first-run call leaves it False: its output is the server log.
    """
    created = _generate_env()

    if verbose:
        logger.info("\n" + "-" * 62)
        logger.info("  HOPEFX Dev Bootstrap")
        logger.info("-" * 62)
        if created:
            logger.info("  Generated .env  ->  %s", ENV_PATH)
        else:
            logger.info("  .env already exists  ->  %s", ENV_PATH)

    for seed_fn, label, email, _username, redirect in [
        (_seed_superadmin, "Superadmin", DEFAULT_SUPERADMIN_EMAIL, DEFAULT_SUPERADMIN_USERNAME, "/superadmin"),
        (_seed_admin, "Admin", DEFAULT_ADMIN_EMAIL, DEFAULT_ADMIN_USERNAME, "/admin"),
        (_seed_trader, "Trader", DEFAULT_TRADER_EMAIL, DEFAULT_TRADER_USERNAME, "/dashboard"),
    ]:
        try:
            seed_fn()
            if verbose:
                logger.info("  %s seeded  (%s  ->  %s)", label, email, redirect)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if verbose:
                logger.warning("  %s seed skipped: %s", label, exc)

    if enrol_totp:
        try:
            enrol_dev_superadmin_totp(verbose=verbose)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            if verbose:
                logger.warning("  Superadmin TOTP NOT enrolled: %s", exc)
    elif verbose:
        logger.info(
            "  Super Admin routes need TOTP. If the superadmin has none yet, run "
            "`python scripts/bootstrap_dev.py` in a terminal to enrol it."
        )

    seed_ai_egress_policy(verbose=verbose)

    install_git_hooks(verbose=verbose)

    build_frontend(verbose=verbose)

    if verbose:
        logger.info("-" * 62)
        logger.info("  Start the server:  python app.py")
        logger.info("  Login at:          http://localhost:8000/login")
        logger.info("-" * 62 + "\n")


def _parse_args(argv: list[str] | None = None) -> None:
    """Accept no options; `--help` prints usage and exits before anything is written.

    The script ignored its arguments until 2026-12-13, so `--help` ran the whole
    bootstrap. argparse exits 0 on --help and 2 on an unknown flag, both before
    `bootstrap()` is reached.
    """
    import argparse

    argparse.ArgumentParser(
        prog="bootstrap_dev.py",
        description=(
            "One-shot development bootstrap: writes .env (if absent), seeds the dev "
            "users and installs the git hooks. Idempotent. Takes no options."
        ),
    ).parse_args(argv)


if __name__ == "__main__":
    _parse_args()
    bootstrap(verbose=True, enrol_totp=True)
