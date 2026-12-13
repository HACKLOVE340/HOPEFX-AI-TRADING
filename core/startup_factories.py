# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/startup_factories.py
=========================
Component factory functions for the ComponentRegistry startup sequence.

Each factory receives the shared AppState object and returns the initialised
component (or None / True for side-effect-only factories).  They are
registered in app.py's startup_event() and executed in dependency order by
ComponentRegistry.start_all().

Keeping factories here reduces startup_event() from ~428 lines to ~60 lines.
"""

from __future__ import annotations

import asyncio

from core.task_handles import spawn
import importlib
import logging
import math
import os
import sys
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import Any, cast

from sqlalchemy import Table

import secrets as _secrets_mod
import contextlib
from utils.redaction import redact_url

logger = logging.getLogger(__name__)


# ── Environment / config ──────────────────────────────────────────────────────


_PLACEHOLDER_PREFIX = (
    "CHANGE_ME"  # healer: ignore — name of the .env template placeholder this check refuses, not a value
)
_TRUTHY = ("true", "1", "yes")


_HELD_TASKS: set[asyncio.Task[Any]] = set()  # strong refs to fire-and-forget tasks; discarded on completion


def production_env_problems(env: Mapping[str, str]) -> list[str]:
    """Return every production configuration problem, or an empty list.

    These are the checks ``security/production_config.py`` used to carry. That
    module had no caller, so they were not enforced anywhere, and the owner
    chose to port them here (decision 7, 2026-10-26). A problem here refuses
    startup in production, the same as a missing JWT secret does.

    * ``DEBUG`` must not be on.
    * ``DATABASE_URL``, when set, must not point at localhost. The production
      compose file builds it against the ``postgres`` service instead.
    * ``API_BASE_URL``, when set, must be https.
    * ``SECURITY_JWT_SECRET`` must be at least 32 characters and must not be
      the ``CHANGE_ME`` template placeholder. The legacy ``JWT_SECRET_KEY`` alias
      is not read here, because ``init_env`` reads only the canonical name.
    """
    problems: list[str] = []

    if str(env.get("DEBUG", "false")).strip().lower() in _TRUTHY:
        problems.append("DEBUG must be disabled in production")

    db_url = env.get("DATABASE_URL", "") or ""
    if db_url and ("localhost" in db_url or "127.0.0.1" in db_url):
        problems.append("DATABASE_URL points at localhost; production must use the external database host")

    api_url = env.get("API_BASE_URL", "") or ""
    if api_url and not api_url.startswith("https://"):
        problems.append("API_BASE_URL must use https in production")

    jwt_secret = (env.get("SECURITY_JWT_SECRET", "") or "").strip()
    if jwt_secret:
        if len(jwt_secret) < 32:
            problems.append(f"SECURITY_JWT_SECRET is too short ({len(jwt_secret)} characters); it needs 32 or more")
        if jwt_secret.startswith(_PLACEHOLDER_PREFIX):
            problems.append(
                "SECURITY_JWT_SECRET still holds the CHANGE_ME template placeholder; replace it"
            )  # healer: ignore — message text naming the placeholder

    return problems


async def init_env(s: Any) -> bool:
    """
    Validate environment variables and apply dev defaults where safe.

    Production behaviour (APP_ENV=production):
    - Missing SECURITY_JWT_SECRET / CONFIG_ENCRYPTION_KEY cause immediate
      sys.exit(1).  No dev fallback is injected.
    - validate_and_report() runs with strict=True, exit_on_error=True.

    Development behaviour (APP_ENV != production):
    - Cryptographically-random ephemeral secrets are generated at runtime
      with a WARNING so the app starts without a .env file.
    - These ephemeral secrets are NOT persisted — each restart generates
      new ones, which invalidates existing JWT tokens.  This is intentional:
      it prevents accidental use of a weak hardcoded secret while still
      allowing development without a .env file.
    - validate_and_report() runs with strict=False, exit_on_error=False.

    Security note: No secret values are ever stored as constants in source
    code.  Hardcoded constant secrets are visible in git history, container
    images, and memory dumps — even with nosec comments.
    """
    app_env = os.getenv("APP_ENV", "development").lower()
    is_production = app_env == "production"

    # Only warn about OPENAI_API_KEY when it is the active LLM backend.
    # When LLM_BACKEND=anthropic (the default) the OpenAI key is irrelevant.
    llm_backend = os.getenv("LLM_BACKEND", "anthropic").lower()
    if llm_backend == "openai" and not os.getenv("OPENAI_API_KEY"):
        logger.warning(
            "OPENAI_API_KEY not set — /api/chat will return 503 until configured",
        )

    # ── SECURITY_JWT_SECRET ───────────────────────────────────────────────────
    jwt_secret = os.getenv("SECURITY_JWT_SECRET", "")
    if not jwt_secret:
        if is_production:
            logger.critical(
                "STARTUP ABORTED: SECURITY_JWT_SECRET is missing in production. "
                'Generate a secret: python3 -c "import secrets; print(secrets.token_hex(32))"'
            )
            sys.exit(1)
        # Generate a cryptographically-random ephemeral secret for dev.
        # This is NEVER persisted — restart = new secret = existing tokens invalid.
        ephemeral_jwt = _secrets_mod.token_hex(32)
        os.environ["SECURITY_JWT_SECRET"] = ephemeral_jwt
        logger.info(
            "SECURITY_JWT_SECRET not set — using ephemeral random secret for this dev session. "
            "JWT tokens are invalidated on every restart. "
            "Set SECURITY_JWT_SECRET in .env before deploying to production."
        )

    # ── CONFIG_ENCRYPTION_KEY ─────────────────────────────────────────────────
    enc_key = os.getenv("CONFIG_ENCRYPTION_KEY", "")
    if not enc_key:
        if is_production:
            logger.critical(
                "STARTUP ABORTED: CONFIG_ENCRYPTION_KEY is missing in production. "
                'Generate a key: python3 -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
            sys.exit(1)
        # Generate a cryptographically-random ephemeral key for dev.
        ephemeral_enc = _secrets_mod.token_urlsafe(48)
        os.environ["CONFIG_ENCRYPTION_KEY"] = ephemeral_enc
        logger.info(
            "CONFIG_ENCRYPTION_KEY not set — using ephemeral random key for this dev session. "
            "Credentials encrypted in previous sessions cannot be decrypted after restart. "
            "Set CONFIG_ENCRYPTION_KEY in .env before deploying to production."
        )

    # ── Production hardening checks (ported from security/production_config.py) ──
    if is_production:
        problems = production_env_problems(os.environ)
        if problems:
            for problem in problems:
                logger.critical("STARTUP ABORTED: %s", problem)
            sys.exit(1)

    # ── STRIPE_SECRET_KEY ─────────────────────────────────────────────────────
    stripe_key = os.getenv("STRIPE_SECRET_KEY", "")
    stripe_webhook = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    if not stripe_key:
        logger.warning(
            "STRIPE_SECRET_KEY not set — wallet, billing, subscriptions, and payments "
            "will run in simulation mode. Set STRIPE_SECRET_KEY=sk_live_... in .env "
            "to enable real Stripe charges."
        )
    if not stripe_webhook:
        logger.warning(
            "STRIPE_WEBHOOK_SECRET not set — Stripe webhook signature verification "
            "is disabled. Set STRIPE_WEBHOOK_SECRET=whsec_... from the Stripe dashboard."
        )

    # ── SMTP ──────────────────────────────────────────────────────────────────
    smtp_host = os.getenv("SMTP_HOST", "")
    if not smtp_host:
        logger.warning(
            "SMTP_HOST not set — email notifications and SuperAdmin → Platform → "
            "Test SMTP will fail. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD "
            "in .env to enable outbound email."
        )

    # ── Safety gate: enforce invariants when a live broker is configured ─────
    # Constitutional Rule 1 (No Unauthorized Trade): the invariant system is
    # worthless in monitor mode — every check logs but always returns allowed=True.
    # Block startup if a live broker is configured without enforcement mode.
    broker_type = (os.getenv("BROKER_TYPE") or os.getenv("BROKER") or "paper").lower()
    invariant_mode = os.getenv("HOPEFX_INVARIANT_MODE", "monitor").lower()
    if broker_type != "paper" and app_env != "test" and invariant_mode != "enforce":
        msg = (
            f"STARTUP BLOCKED: BROKER_TYPE={broker_type!r} but "
            f"HOPEFX_INVARIANT_MODE={invariant_mode!r}. "
            "Set HOPEFX_INVARIANT_MODE=enforce in your environment or k8s ConfigMap "
            "before connecting a live broker. The invariant layer is in monitor mode "
            "and will allow all orders through regardless of violations."
        )
        if is_production:
            logger.critical(msg)
            sys.exit(1)
        else:
            logger.warning(msg)

    # ── Run full env validator ────────────────────────────────────────────────
    try:
        from core.env_validator import validate_and_report

        validate_and_report(
            strict=is_production,
            exit_on_error=is_production,
        )
    except Exception as exc:
        logger.warning("Env validator unavailable: %s", exc)

    # Teach the AI output guardrail this deployment's real credentials, now
    # that they are resolved in the process.
    #
    # `ai/guardrails/output.py` scans model output two ways: regex shapes for
    # credentials with a distinctive form, and exact matches against the values
    # this deployment actually holds. The second arm is the only one that can
    # catch a leaked JWT signing key, a broker password, or a system prompt
    # echoed back — none of which have a shape a regex can find.
    #
    # `register_known_secret`'s docstring has always said it is "called at
    # startup with values already in the process". Nothing called it, so the
    # registry was empty in every running process and that arm scanned against
    # nothing (F176; surfaced by scripts/capability_callers.py as `sec.secrets`
    # with no production caller). This is that call.
    #
    # Never blocks startup: a guardrail that cannot be armed is a serious
    # warning, not a reason to refuse to serve — but it is logged at ERROR
    # rather than swallowed, because a silent failure here leaves the leak
    # detection off with nobody aware of it.
    try:
        from ai.guardrails.output import register_deployment_secrets

        register_deployment_secrets()
    except Exception as exc:
        logger.error(
            "output guardrail NOT armed: deployment credentials could not be registered (%s); "
            "leaked secrets in model output will not be detected by exact match",
            exc,
        )

    return True


# ── Model registry ────────────────────────────────────────────────────────────


async def init_model_registry(s: Any) -> Any | None:
    """
    Bootstrap and verify the model registry on FastAPI startup.

    - Creates registry.json from existing artifacts if absent.
    - Verifies SHA-256 integrity of the active production model.
    - Fatal (sys.exit(1)) in production if integrity check fails.
    - Non-fatal in development — logs a warning and continues.
    """
    app_env = os.getenv("APP_ENV", "development").lower()
    is_production = app_env == "production"

    # Wire the drift gate into the risk manager.
    #
    # `risk` may not import `ml` (package_register.toml); the dependency runs the
    # other way. So the source is registered HERE, on the cold-start path that
    # already imports both, and `RiskManager.validate_trade` reads it at decision
    # time. Without this registration the manager logs "no drift source is
    # registered" and trades on an unmeasured drift state — visible, but the
    # useful behaviour needs the wiring, not the warning.
    try:
        from ml.drift_detector import get_drift_detector
        from ml.model_registry import _canonical_symbol, _entry_symbols, get_registry
        from risk.manager import register_drift_hooks

        def _serves_symbol(model: str, symbol: str) -> bool:
            """Whether the registry says *model* trades *symbol*.

            Uses the drift detector's symbol-equivalence rule rather than raw
            string equality, because one instrument legitimately carries several
            names here: the registry declares the served gold model as
            ``GC=F`` (the Yahoo ticker) while the trading layer places orders for
            ``XAU_USD``. Comparing those as strings says "a different
            instrument", so a real drift verdict on gold would never have been
            attributed to a gold order and the gate would have silently never
            fired for the one model it was built for.
            """
            entry = get_registry().entry_for_model(model)
            if not entry:
                return False
            wanted = _canonical_symbol(symbol)
            if not wanted:
                return False
            declared = _entry_symbols(entry)
            if wanted in declared:
                return True
            try:
                from ml.drift_detector import _symbols_agree

                return _symbols_agree(wanted, declared)
            except Exception:
                return False

        register_drift_hooks(detector_source=get_drift_detector, serves_symbol=_serves_symbol)
        logger.info("Drift gate wired into RiskManager.validate_trade")
    except Exception as exc:
        logger.warning(
            "Drift gate NOT wired (%s): validate_trade will trade on an unmeasured drift state and say so",
            exc,
        )

    try:
        from ml.model_registry import get_registry

        reg = get_registry()
        manifest = reg._load()

        # Bootstrap from existing artifacts if registry is empty
        if not manifest["versions"]:
            logger.info("ModelRegistry: registry.json empty — bootstrapping from advanced_oos_meta.json …")
            entry = reg.bootstrap_from_meta(name="advanced_oos_v1", promote=False)
            if entry:
                logger.info(
                    "ModelRegistry: bootstrapped '%s'  sha256=%s…  state=%s",
                    entry["name"],
                    entry["sha256"][:16],
                    entry["state"],
                )
            else:
                logger.warning("ModelRegistry: bootstrap skipped — advanced_oos.pkl not found")
            return reg

        # Verify active production model
        active = manifest.get("active_version")
        if not active:
            logger.info(
                "ModelRegistry: no active production model — all versions staging. Registered: %s",
                list(manifest["versions"].keys()),
            )
            return reg

        ok, msg = reg.verify_active()
        if ok:
            logger.info("ModelRegistry: %s", msg)
        else:
            logger.critical("ModelRegistry: INTEGRITY FAILURE — %s", msg)
            if is_production:
                sys.exit(1)
            logger.warning("ModelRegistry: integrity failure ignored in development mode")

    except Exception as exc:
        if is_production:
            logger.critical("ModelRegistry: startup check failed in production: %s — aborting.", exc)
            sys.exit(1)
        logger.warning("ModelRegistry: startup check skipped: %s", exc)
        return None

    return reg


class _ConfigDatabaseDefaults:
    """Minimal database config shim used when initialize_config() returns a dict."""

    connection_pool_size: int = 5
    max_overflow: int = 10

    def get_connection_string(self) -> str:
        url = os.getenv("DATABASE_URL", "sqlite:///hopefx.db")
        # Normalise async driver prefixes so callers that pass this URL to
        # sync create_engine don't get a QueuePool/driver mismatch error.
        if url.startswith("sqlite+aiosqlite://"):
            url = url.replace("sqlite+aiosqlite://", "sqlite://", 1)
        elif url.startswith("postgresql+asyncpg://"):
            url = url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
        return url


class _ConfigNamespace:
    """Wrap a raw config dict as an attribute-accessible namespace."""

    def __init__(self, d: dict[str, Any]) -> None:
        for k, v in d.items():
            setattr(self, k, v)
        if not hasattr(self, "environment"):
            self.environment = os.getenv("APP_ENV", "development")
        self.database = _ConfigDatabaseDefaults()
        if not hasattr(self, "api_configs"):
            self.api_configs: dict[str, Any] = {}


async def init_event_bus(s: Any) -> Any:
    """
    Connect the module-level EventBus singleton to Redis at startup.

    Previously, bus.connect() was only called lazily from individual
    subsystems (ws_live, paper_runner, market_ingest, main_loop), meaning
    the bus was in an unconnected state during the entire startup sequence.
    Connecting here ensures the bus is ready before any component publishes
    its first event, and that the degraded-mode warning fires exactly once
    at a predictable point in the startup log rather than mid-operation.

    Non-fatal: if Redis is unavailable the bus activates its in-process
    _LocalBus fallback and startup continues normally.
    """
    from core.event_bus import bus

    await bus.connect()
    return bus


async def init_key_manager(s: Any) -> Any:
    """
    Attach the root-key manager that encrypts stored credentials (vault-backed).

    Required component. When APP_ENV (or HOPEFX_ENV) is ``production``, a missing
    or weak HOPEFX_MASTER_KEY raises SecurityError and startup stops. Elsewhere a
    temporary key is used and a CRITICAL line is logged.
    """
    from security.key_manager import SecureConfigManager

    manager = SecureConfigManager()
    s.key_manager = manager.key_manager
    from core.totp_secret_codec import register_key_manager

    register_key_manager(manager.key_manager)
    return manager.key_manager


async def init_config(s: Any) -> Any:
    from config import initialize_config

    raw = initialize_config()
    cfg = _ConfigNamespace(raw) if isinstance(raw, dict) else raw
    logger.info("Configuration loaded: %s", cfg.environment)
    return cfg


def _schema_fallback_or_refuse(
    engine: Any,
    base: Any,
    exc: BaseException,
    *,
    what: str,
    current: str | None,
    head: str | None,
) -> Any:
    """A migration could not bring the schema to head. Refuse, or — in dev/test only — create_all().

    Never stamps. Stamping head here is what this replaced: a PostgreSQL database
    that reported head having run no migration, so every later upgrade was a
    no-op and the damage was permanent (runbook §6a, owner decision 2026-09-25).
    """
    from database.schema_state import RUNBOOK, SchemaRefused, SchemaState, create_all_is_schema_source
    from utils.production_guard import current_env

    env = current_env() if os.getenv("APP_ENV") is not None else f"{current_env()} (unset)"
    if not create_all_is_schema_source():
        message = (
            f"REFUSING TO START: {what}: {type(exc).__name__}: {exc} | "
            f"database revision={current or 'none'} target head={head or 'unknown'} APP_ENV={env}. "
            "The database was NOT stamped and create_all() was NOT run, so its version table "
            f"still tells the truth. Fix the migration and restart; see {RUNBOOK}."
        )
        logger.critical(message)
        engine.dispose()
        raise SchemaRefused(message) from exc

    logger.error(
        "%s: %s: %s | database revision=%s target head=%s. APP_ENV=%s allows create_all() as the "
        "schema source, so the tables are built with it. NOT stamping: the next start retries the "
        "upgrade. This schema is not what the migrations build; /ready reports schema_unverified.",
        what,
        type(exc).__name__,
        exc,
        current or "none",
        head or "unknown",
        env,
    )
    try:
        base.metadata.create_all(engine, checkfirst=True)
    except Exception as exc2:
        logger.error("create_all() also failed: %s", exc2)
    return SchemaState(verified=False, current=current, head=head, source="create_all", detail=f"{what}: {exc}")


async def _migrate_or_refuse(engine: Any, conn_str: str, base: Any) -> Any:
    """Bring the schema to Alembic head and prove it by content, or refuse to start.

    Returns the :class:`database.schema_state.SchemaState` that ``/ready`` and
    ``/health`` report. Raises :class:`database.schema_state.SchemaRefused` — a
    ``SystemExit``, so ``ComponentRegistry`` and ``startup_event`` cannot catch
    it and ``app._on_startup_task_done`` exits the process non-zero — when:

    * ``alembic upgrade head`` fails, or alembic is missing, outside
      development/test (``utils.production_guard.current_env``; unset is
      production). Development and test build with ``create_all()`` instead;
    * the version table says the head migration ran but, on PostgreSQL, the
      objects it creates are absent — the shape the old stamp-head fallback left.
    """
    from database.schema_state import RUNBOOK, SchemaRefused, SchemaState, missing_head_objects

    try:
        alembic_command = importlib.import_module("alembic.command")
        from alembic.config import Config as AlembicConfig
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
    except ImportError as exc:
        return _schema_fallback_or_refuse(engine, base, exc, what="alembic is not installed", current=None, head=None)

    alembic_cfg = AlembicConfig("alembic.ini")
    # The process has its own logging; alembic.ini's would replace it (alembic/env.py).
    alembic_cfg.attributes["configure_logger"] = False
    # Escape "%" for ConfigParser interpolation (see alembic/env.py).
    alembic_cfg.set_main_option("sqlalchemy.url", conn_str.replace("%", "%%"))
    current_rev = head_rev = None
    try:
        script = ScriptDirectory.from_config(alembic_cfg)
        head_rev = script.get_current_head()
        # Read the revision first so an at-head database skips the upgrade (avoids a
        # SQLite write-lock deadlock when database.connection already holds a conn).
        with engine.connect() as conn:
            current_rev = MigrationContext.configure(conn).get_current_revision()
        if current_rev == head_rev:
            logger.info("Database already at alembic head (%s) — skipping upgrade", current_rev)
        else:
            # alembic is synchronous I/O: keep it off the event loop.
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, lambda: alembic_command.upgrade(alembic_cfg, "head"))
            logger.info("Database migrations applied (alembic upgrade head, was=%s)", current_rev or "none")
    except Exception as exc:
        return _schema_fallback_or_refuse(
            engine, base, exc, what="alembic upgrade head failed", current=current_rev, head=head_rev
        )

    # Head by content, not only by the version table.
    try:
        with engine.connect() as conn:
            now_rev = MigrationContext.configure(conn).get_current_revision()
            missing = missing_head_objects(conn, script, now_rev)
    except Exception as exc:
        return _schema_fallback_or_refuse(
            engine, base, exc, what="the schema could not be verified", current=current_rev, head=head_rev
        )
    if now_rev != head_rev or missing:
        message = (
            f"REFUSING TO START: the database version table says {now_rev or 'none'} (head is {head_rev}) "
            f"but {', '.join(missing) or 'the schema'} "
            f"{'are' if len(missing) > 1 else 'is'} missing. It was stamped without running its "
            "migrations — the pre-2026-09-25 startup fallback did exactly this — so upgrading it "
            f"again would be a no-op. Do not re-stamp. Recover by {RUNBOOK}."
        )
        logger.critical(message)
        engine.dispose()
        raise SchemaRefused(message)
    return SchemaState(verified=True, current=now_rev, head=head_rev, source="alembic")


async def init_database(s: Any) -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.models import Base

    conn_str = s.config.database.get_connection_string()

    # Give the URL a driver the sync create_engine can open: async drivers
    # become sync ones, and a PostgreSQL URL that names no driver gets psycopg2.
    # Under SQLAlchemy 2.1 a bare postgresql:// selects psycopg 3, which is not
    # installed, so the app's main engine failed with "No module named
    # 'psycopg'" (database/dsn.py has the rule; config objects keep returning
    # DATABASE_URL as written).
    from database.dsn import sync_database_url

    conn_str = sync_database_url(conn_str)

    # Block SQLite in multi-worker deployments — concurrent OS-process writes
    # corrupt the database.  PostgreSQL is required for any production setup.
    is_sqlite = conn_str.startswith("sqlite")
    if is_sqlite:
        concurrency = int(os.getenv("WEB_CONCURRENCY", "1"))
        if concurrency > 1:
            raise RuntimeError(
                f"DATABASE_URL is SQLite but WEB_CONCURRENCY={concurrency}. "
                "SQLite cannot safely handle concurrent writes from multiple OS "
                "processes and will corrupt data. Set DATABASE_URL to a "
                "PostgreSQL connection string before starting with multiple workers."
            )
        logger.info(
            "Database is SQLite (%s) — suitable for local development only. Use PostgreSQL for production.",
            conn_str,
        )

    # ── Pool configuration ────────────────────────────────────────────────────
    # Read from DatabaseSettings (config/settings.py) so all pool knobs are
    # controlled from one place.  Env-var overrides (DB_POOL_SIZE etc.) are
    # still honoured for backwards compatibility with existing deployments.
    engine_kwargs: dict[str, Any] = {}
    if not is_sqlite:
        try:
            from config.settings import get_settings as _get_settings

            _db_cfg = _get_settings().db
            _pool_size = int(os.getenv("DB_POOL_SIZE", str(_db_cfg.pool_size)))
            _max_overflow = int(os.getenv("DB_POOL_MAX_OVERFLOW", str(_db_cfg.max_overflow)))
            _pool_timeout = float(os.getenv("DB_POOL_TIMEOUT", str(_db_cfg.pool_timeout)))
            _pool_recycle = int(os.getenv("DB_POOL_RECYCLE", str(_db_cfg.pool_recycle)))
            _pool_pre_ping = _db_cfg.pool_pre_ping
        except Exception as _cfg_err:
            logger.warning("Could not load DatabaseSettings — using legacy env-var defaults: %s", _cfg_err)
            _pool_size = int(os.getenv("DB_POOL_SIZE", "20"))
            _max_overflow = int(os.getenv("DB_POOL_MAX_OVERFLOW", "10"))
            _pool_timeout = float(os.getenv("DB_POOL_TIMEOUT", "30"))
            _pool_recycle = int(os.getenv("DB_POOL_RECYCLE", "1800"))
            _pool_pre_ping = True

        engine_kwargs["pool_size"] = _pool_size
        engine_kwargs["max_overflow"] = _max_overflow
        engine_kwargs["pool_timeout"] = _pool_timeout
        engine_kwargs["pool_recycle"] = _pool_recycle
        engine_kwargs["pool_pre_ping"] = _pool_pre_ping
        logger.info(
            "DB pool: size=%d overflow=%d timeout=%.0fs recycle=%ds pre_ping=%s",
            _pool_size,
            _max_overflow,
            _pool_timeout,
            _pool_recycle,
            _pool_pre_ping,
        )

    # ── connect_args ──────────────────────────────────────────────────────────
    # For PostgreSQL we set connect_timeout (TCP handshake) and
    # application_name (visible in pg_stat_activity for debugging).
    # statement_timeout is set as a GUC via server_settings so it applies to
    # every statement on the connection without requiring a SET command.
    # Note: asyncpg uses server_settings; psycopg2 uses options="-c ...".
    # We detect the driver from the URL scheme and build the right dict.
    if "postgresql" in conn_str:
        stmt_timeout_ms = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "30000"))
        connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
        app_name = os.getenv("DB_APPLICATION_NAME", "hopefx")

        if "asyncpg" in conn_str:
            # asyncpg driver — use server_settings dict
            engine_kwargs["connect_args"] = {
                "command_timeout": float(os.getenv("DB_COMMAND_TIMEOUT", "60")),
                "server_settings": {
                    "application_name": app_name,
                    "statement_timeout": str(stmt_timeout_ms),
                },
            }
        else:
            # psycopg2 / psycopg3 driver — use options string
            engine_kwargs["connect_args"] = {
                "connect_timeout": connect_timeout,
                "options": (f"-c statement_timeout={stmt_timeout_ms} -c application_name={app_name}"),
            }

    # SQLite: use NullPool so each call gets a fresh connection and no idle
    # connection holds the file lock while alembic runs in a thread executor.
    if is_sqlite:
        from sqlalchemy.pool import NullPool as _NullPool

        engine_kwargs["poolclass"] = _NullPool
        engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}

    engine = create_engine(conn_str, **engine_kwargs)
    s.schema_state = await _migrate_or_refuse(engine, conn_str, Base)
    s.db_engine = engine
    s.db_session_factory = sessionmaker(bind=engine)
    return engine


_REDIS_MAXMEMORY_DEFAULT = "512mb"
_REDIS_MAXMEMORY_POLICY_DEFAULT = "allkeys-lru"


def _enforce_redis_maxmemory(host: str, port: int, password: str | None = None) -> None:
    """
    Check Redis maxmemory and set a safe default if it is unlimited (0).

    A Redis instance with maxmemory=0 will consume all available RAM under
    tick-data load and trigger an OS OOM-kill, taking the kill-switch latch
    and position state with it.

    This runs synchronously at startup before the async event loop is busy.
    Failures are logged as warnings — Redis being unreachable here does not
    block startup (the MarketDataCache has its own fallback logic).
    """
    try:
        redis_module: Any = importlib.import_module("redis")
        redis_factory: Any = redis_module.Redis
        r = redis_factory(
            host=host,
            port=port,
            password=password,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        maxmemory = int(r.config_get("maxmemory").get("maxmemory", 0))
        if maxmemory == 0:
            configured = os.getenv("REDIS_MAXMEMORY", _REDIS_MAXMEMORY_DEFAULT)
            policy = os.getenv("REDIS_MAXMEMORY_POLICY", _REDIS_MAXMEMORY_POLICY_DEFAULT)
            try:
                r.config_set("maxmemory", configured)
                r.config_set("maxmemory-policy", policy)
                logger.info(
                    "Redis maxmemory was unlimited — set to %s with policy %s. "
                    "Override with REDIS_MAXMEMORY / REDIS_MAXMEMORY_POLICY env vars.",
                    configured,
                    policy,
                )
            except Exception as set_exc:
                logger.warning(
                    "Redis maxmemory is UNLIMITED and could not be set automatically "
                    "(%s). Add 'maxmemory %s' and 'maxmemory-policy %s' to your "
                    "redis.conf to prevent OOM on VPS/K8s.",
                    set_exc,
                    configured,
                    policy,
                )
        else:
            logger.debug("Redis maxmemory OK: %d bytes", maxmemory)
    except Exception as exc:
        # Redis being unreachable at startup is expected in dev/offline mode.
        # The automations.yaml Redis service sets maxmemory on start, so this
        # check is a belt-and-suspenders guard for production deployments.
        logger.info(
            "Could not check Redis maxmemory at startup (%s) — "
            "ensure Redis is running and maxmemory is configured in production.",
            exc,
        )


async def init_cache(s: Any) -> Any:
    # ── Redis URL resolution ──────────────────────────────────────────────────
    # Prefer REDIS_URL (used by get_redis() and the rest of the app) over
    # the legacy REDIS_HOST / REDIS_PORT pair so all components share the
    # same Redis instance.
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            from urllib.parse import urlparse

            _parsed = urlparse(redis_url)
            host = _parsed.hostname or "localhost"
            port = int(_parsed.port or 6379)
            password = _parsed.password or os.getenv("REDIS_PASSWORD") or None
            db = int((_parsed.path or "/0").lstrip("/") or "0")
        except Exception:
            host = os.getenv("REDIS_HOST", "localhost")
            port = int(os.getenv("REDIS_PORT", "6379"))
            password = os.getenv("REDIS_PASSWORD") or None
            db = 0
    else:
        host = os.getenv("REDIS_HOST", "localhost")
        port = int(os.getenv("REDIS_PORT", "6379"))
        password = os.getenv("REDIS_PASSWORD") or None
        db = 0

    # ── TLS params from RedisSettings ────────────────────────────────────────
    # redis-py 8.x sync client accepts ``ssl=True`` + individual ``ssl_*`` params,
    # NOT an ``ssl.SSLContext`` object. Resolve the individual params here so
    # MarketDataCache wires the same TLS policy as cache/redis_client.py.
    # Falls back gracefully when config/settings.py is unavailable.
    _tls_kwargs: dict[str, Any] = {}
    try:
        from config.settings import get_settings as _get_settings

        _redis_cfg = _get_settings().redis
        _needs_tls = _redis_cfg.force_tls or os.getenv("REDIS_URL", "").strip().startswith("rediss://")
        if _needs_tls:
            _tls_kwargs["ssl"] = True
            _tls_kwargs["ssl_cert_reqs"] = "none" if _redis_cfg.tls_skip_verify else "required"
            if _redis_cfg.tls_ca_cert:
                _tls_kwargs["ssl_ca_certs"] = _redis_cfg.tls_ca_cert
            if _redis_cfg.tls_client_cert and _redis_cfg.tls_client_key:
                _tls_kwargs["ssl_certfile"] = _redis_cfg.tls_client_cert
                _tls_kwargs["ssl_keyfile"] = _redis_cfg.tls_client_key
            logger.info(
                "Redis TLS enabled (force_tls=%s skip_verify=%s)",
                _redis_cfg.force_tls,
                _redis_cfg.tls_skip_verify,
            )
    except Exception as _tls_err:
        logger.debug("RedisSettings TLS config skipped (non-fatal): %s", _tls_err)

    # Enforce maxmemory before the cache starts writing tick data.
    # Runs in executor so the sync Redis client doesn't block the event loop.
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _enforce_redis_maxmemory, host, port, password)

    from cache import MarketDataCache

    # Pass TLS params when required; MarketDataCache forwards them to
    # redis.Redis(ssl=True, ssl_*=...) so the connection is encrypted end-to-end.
    _cache_kwargs: dict[str, Any] = dict(
        host=host,
        port=port,
        db=db,
        password=password,
        max_retries=1,
        socket_connect_timeout=1,
        enable_fallback=True,
    )
    _cache_kwargs.update(_tls_kwargs)

    cache = MarketDataCache(**_cache_kwargs)

    # ── Celery health registration ────────────────────────────────────────────
    # Wire Celery worker heartbeat registration so workers write their
    # liveness key to the same Redis instance the health probe reads from.
    try:
        from celery_app import register_celery_health

        register_celery_health(cache._redis_client)
        logger.info("Celery health registration wired to Redis cache")
    except Exception as _celery_exc:
        logger.debug("Celery health registration skipped (non-fatal): %s", _celery_exc)

    return cache


async def init_data_scheduler(s: Any) -> Any:
    from api.admin import log_activity
    from data.scheduler import DataScheduler

    ds = DataScheduler()
    t = asyncio.create_task(ds.start())
    s.background_tasks.append(t)
    s.data_scheduler = ds
    log_activity("Data scheduler started")
    return ds


async def init_ai_response_cache(s: Any) -> Any:
    """Install the process-wide model response cache.

    `install_shared_cache()` had zero production callers, so no deployment had
    one and every model call reached a provider.

    Installing it is safe only because of the policy in `ai/cache/store.py`: a
    request that does not declare `tool_state` is not cached at all. Not one
    production caller declared it when this was written, so a naive install
    would have served an hour-old market view — computed under different
    positions and a different regime — as though it were current. Silence means
    do not cache.
    """
    from ai.cache.store import ResponseCache, install_shared_cache
    from api.admin import log_activity

    ttl_s = float(os.getenv("AI_CACHE_TTL_S", "") or 300.0)
    max_entries = int(os.getenv("AI_CACHE_MAX_ENTRIES", "") or 512)
    cache = install_shared_cache(ResponseCache(ttl_s=ttl_s, max_entries=max_entries))
    s.ai_response_cache = cache
    log_activity(
        f"AI response cache installed — ttl={ttl_s:.0f}s max_entries={max_entries}; "
        "only requests declaring tool_state are cached",
    )
    return cache


async def init_ai_job_progress(s: Any) -> Any:
    """Push AI job state to the operator's screen instead of making it poll.

    The workbench polls every 900ms while anything is live. Pushing each change
    over the WebSocket already carrying prices removes both the latency floor
    and the load on a page nobody is watching.

    Polling stays the fallback: if this does not install, panels still update,
    just a little later. That is why it is required=False and why a failure here
    is a warning rather than an error.
    """
    from ai.jobs import progress
    from api.admin import log_activity
    from api.ws_live import get_live_manager

    # `get_live_manager()` — not a module-level `manager`, which does not exist.
    # The first draft of this factory imported that name; it registered fine and
    # would have raised ImportError on the first startup, because a factory that
    # is registered is not a factory that has run. The test below it now calls it.
    manager = get_live_manager()
    progress.install(send_to_user=manager.send_to_user, loop=asyncio.get_running_loop())
    log_activity("AI job progress streaming to operators over the ai_jobs channel")
    return manager


async def init_ai_agent_bus(s: Any) -> Any:
    """Give §12's agent bus its cross-worker leg.

    The bus delivers in-process on its own and needs nothing from startup to do
    that. What it cannot do alone is reach the other API workers: `API_WORKERS`
    can be greater than 1, and then a message published in worker 2 is invisible
    to a subscriber in worker 1.

    This points its fan-out at `core.event_bus`, which is already connected by
    the `event_bus` factory this one depends on.

    Receiving is demand-driven rather than global. Each operator with at least
    one local subscriber gets exactly one `AgentBus.consume` task; removing the
    last subscriber cancels it. The Redis transport therefore never needs an
    unbounded list of every operator that has ever existed, and degraded local
    fallback is protected against self-echo by process-origin metadata.
    """
    from ai.bus.agent_bus import get_agent_bus, install_redis_fanout
    from api.admin import log_activity

    bus = get_agent_bus()
    label = install_redis_fanout(bus, asyncio.get_running_loop(), receive=True)
    s.ai_agent_bus = bus
    log_activity(f"AI agent bus cross-worker transport installed — {label}")
    return bus


async def init_ai_improvement_cycle(s: Any) -> Any:
    """Start the self-improvement cycle, if an owner has turned it on.

    Owner request, 2026-09-07: the AI should always be awake to improve itself.
    "Awake" is a scheduled walk of all the code, findings filed as proposals,
    and two humans deciding — not an agent editing the repository.

    **Off unless `AI_IMPROVE_CYCLE_HOURS` is a positive number.** A
    self-improvement loop that starts itself on first deployment is a change
    nobody chose, and the mistake it protects against is a typo being read as
    "run continuously".

    **The patch generator is a SECOND switch.** `AI_IMPROVE_CYCLE_HOURS` starts
    the walk; `AI_IMPROVE_PATCHER` lets a model author candidate patches. They
    are deliberately separate, because turning the schedule on and letting a
    model write code unattended are two decisions, and one variable for both
    would re-merge them where nobody would notice. Without the second, the cycle
    walks, reports findings, files nothing, and says exactly that rather than
    reading as a clean bill.

    A generated patch gains nothing from being generated: it passes the same
    five gates in `ai/improve/proposal.py` and needs the same two approvers, one
    a superadmin.

    Runs on a background task like the awareness watchers, so a slow walk never
    delays the trading engine.
    """
    from ai.improve import cycle, patcher
    from api.admin import log_activity

    interval = cycle.interval_s()
    if interval is None:
        return {"started": False, "reason": "AI_IMPROVE_CYCLE_HOURS is not set to a positive number"}

    generator = patcher.build_patcher()

    redis = None
    try:
        from cache.redis_client import get_redis

        redis = await get_redis()
    except Exception as exc:
        logger.debug("init_ai_improvement_cycle: Redis unavailable: %s", exc)

    task = asyncio.create_task(cycle.run_forever(interval, redis=redis, patcher=generator))
    task.add_done_callback(lambda _t: None)
    s.ai_improvement_cycle = task
    log_activity(
        f"AI self-improvement cycle scheduled every {interval / 3600:.1f}h \u2014 "
        f"{'authoring patches with a model' if generator else 'reporting findings only'}, "
        f"filed for two-approver review; halt with `set {cycle.HALT_KEY} 1`"
    )
    return {"started": True, "interval_s": interval, "patcher": generator is not None, "task": task}


async def init_ai_awareness(s: Any) -> Any:
    """Start the department watchers. Spec §2's `awareness/`.

    The last of the four anatomy parts. Until this, every department was purely
    reactive — it could answer a question an operator asked and could not tell
    anyone that something had changed.

    **A watcher raises a proposal and never acts.** `ai/awareness` does not
    import the tool bus, so the unsafe thing is not expressible rather than
    merely discouraged. What lands here is a `pending` entry in the same
    approval queue a human proposal lands in.

    Runs on a background task like `init_hourly_trainer`, so a slow watcher
    never delays the trading engine. The interval is deliberately not tight: a
    watcher exists to notice a condition within a minute or two, not to poll.
    """
    from ai.awareness import watchers
    from api.admin import log_activity

    interval_s = float(os.getenv("AI_AWARENESS_INTERVAL_S", "") or 120.0)
    watchers.install_default_watchers()

    def _queue(proposal: dict[str, Any]) -> None:
        # Imported here rather than at module scope: the API package pulls in
        # most of the app, and a startup factory must not widen the import graph
        # for every consumer of this module.
        from api.safe_agent_platform import queue_observation_proposal

        queue_observation_proposal(proposal)

    watchers.set_proposal_sink(_queue)

    async def _loop() -> None:
        while True:
            try:
                await asyncio.to_thread(watchers.run_all)
            except asyncio.CancelledError:
                raise
            except Exception:
                # The loop itself must survive anything a watcher does; run_all
                # already isolates each watcher individually.
                logger.exception("AI awareness pass failed; the loop continues")
            await asyncio.sleep(interval_s)

    task = asyncio.create_task(_loop())
    s.background_tasks.append(task)
    log_activity(f"AI awareness watchers started — {len(watchers.registered())} watchers, every {interval_s:.0f}s")
    return task


async def init_durable_ai_telemetry(s: Any) -> Any:
    """Persist real AI runtime measurements so they survive restarts."""
    from ai import telemetry
    from ai.awareness import watchers
    from ai.telemetry import durable
    from ai.tools.bus import get_default_bus
    from api.admin import log_activity

    interval_s = max(15.0, float(os.getenv("AI_TELEMETRY_INTERVAL_S", "60") or 60.0))

    def _capture() -> bool:
        try:
            runner = None
            try:
                from ai.jobs.runner import get_runner

                runner = get_runner()
            except Exception as exc:
                logger.debug("job runner unavailable for the telemetry snapshot: %s", exc)
            watcher_stats = watchers.stats()
            snapshot = telemetry.snapshot(
                runner=runner,
                tool_bus=get_default_bus(),
                watcher_runs=watcher_stats["run_count"],
            )
            snapshot["watchers"] = watcher_stats
            return durable.append_snapshot(snapshot, source="background_sampler")
        except Exception:
            logger.exception("durable AI telemetry capture failed; sampler continues")
            return False

    _capture()

    async def _loop() -> None:
        while True:
            await asyncio.sleep(interval_s)
            await asyncio.to_thread(_capture)

    task = asyncio.create_task(_loop(), name="durable-ai-telemetry")
    s.background_tasks.append(task)
    s.ai_telemetry_sampler = task
    log_activity(f"Durable AI telemetry sampler started — every {interval_s:.0f}s")
    return task


class _RiskNoticeWiring:
    """What `init_ai_risk_notices` installed, so it can be taken down again."""

    def __init__(self, notice: Any, listener: Any) -> None:
        self.notice = notice
        self.listener = listener

    def close(self) -> None:
        from ai.assistant import proactive
        from risk import manager as risk_manager

        risk_manager.remove_threshold_listener(self.listener)
        proactive.set_pusher(None)
        self.notice.close()


async def init_ai_risk_notices(s: Any) -> Any:
    """Tier 3.2: the AI speaks first when the account's risk crosses a threshold.

    Wires the risk manager's threshold listeners (amber at 60% of the drawdown
    limit, and any halt) to the agent bus through a trigger that only enqueues
    (`ai/bus/risk_threshold.py`), drained into the proactive feed
    (`ai/assistant/proactive.py`) that `GET /api/chat/notices` reads, and
    pushed live on the private `alerts` WebSocket channel.

    The listener only observes: `risk.manager._emit_threshold` calls it after
    the decision and swallows anything it raises. required=False — a notice
    path failing to start must never stop the platform starting.
    """
    from ai.assistant import proactive
    from ai.bus.risk_threshold import create_risk_threshold_notice
    from risk import manager as risk_manager

    bus = getattr(s, "ai_agent_bus", None)
    if bus is None:
        logger.warning("AI risk notices not started — no agent bus on app state")
        return None

    notice = create_risk_threshold_notice(bus, proactive.post)

    def _listener(event: dict[str, Any]) -> None:
        if notice.publish(event):
            notice.drain()

    risk_manager.add_threshold_listener(_listener)

    try:
        loop = asyncio.get_running_loop()
        from api.ws_live import _manager as ws_manager

        def _push(message: dict[str, Any]) -> None:
            if loop.is_closed():
                return
            asyncio.run_coroutine_threadsafe(ws_manager.broadcast("alerts", message), loop)

        proactive.set_pusher(_push)
    except Exception:
        logger.warning("AI risk notices: no live push (they still queue for the next AI page visit)", exc_info=True)

    wiring = _RiskNoticeWiring(notice, _listener)
    s.ai_risk_notices = wiring
    logger.info("AI risk notices wired: amber and halt thresholds reach the AI surfaces unprompted")
    return wiring


async def init_shared_rl_advisory(s: Any) -> Any:
    """WP-6: assign the shared-PPO advisory hooks the signal engine reads.

    Inert unless SHARED_RL_ADVISORY_ENABLED and SHARED_RL_ADVISORY_TENANT_ID are
    set. Advisory only: the sink buffers recommendations and places no order.
    """
    from core.shared_rl_advisory_wiring import wire

    wired = wire(s)
    logger.info("Shared PPO advisory hooks %s", "wired" if wired else "not wired (disabled or no tenant)")
    return wired or None


async def init_vol_target_trimmer(s: Any) -> Any:
    """ADR 0072 D3: the reduce-only vol-target trimmer for personal paper accounts.

    Inert unless VOL_TARGET_PAPER_ENABLED and VOL_TARGET_TRIM_PAPER_ENABLED are
    both true and the process is plainly paper (TRADING_MODE=paper, no live
    switch). Also logs the sizing cap's live-looking warning (D1).
    """
    from api.vol_target_trim_runner import start_if_enabled
    from risk.vol_target import warn_if_live_looking

    warn_if_live_looking()
    task = start_if_enabled(s)
    s.vol_target_trim_task = task
    return task


async def init_vol_target_engine_feed(s: Any) -> Any:
    """ADR 0072: daily bars and the shared paper book for the engine's portfolio vol target.

    Wires providers on ``s.risk_manager``; the refresher fetches nothing while
    VOL_TARGET_PAPER_ENABLED is off. Gold keeps refusing (no fresh daily source).
    """
    from core.vol_target_engine_feed import wire

    return wire(s)


async def init_ai_triggered_tasks(s: Any) -> Any:
    """Drain reviewed agent-bus triggers into the bounded JobRunner.

    The subscriber callback still only enqueues. A separate background loop
    drains later, maps the fixed task name through a reviewed registry, and
    submits through JobRunner. No event body can supply a callable or command.
    """
    from ai.bus.health_failure import TOPIC as HEALTH_FAILURE_TOPIC
    from ai.bus.triggers import Trigger, TriggerRegistry
    from ai.jobs.priority import AgeingPriorityQueue
    from ai.jobs.runner import get_runner
    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher
    from api.admin import log_activity

    bus = getattr(s, "ai_agent_bus", None)
    if bus is None:
        log_activity("AI triggered tasks not started — no agent bus on app state")
        return None

    queue = AgeingPriorityQueue(max_queued=32)
    registry = TriggerRegistry(bus, queue)
    subscription = registry.register(
        Trigger(
            name="health-failure-review-task",
            topic=HEALTH_FAILURE_TOPIC,
            when=lambda message: message.body.get("outcome") == "failed",
            task="review-health-sweep",
            priority="secondary",
        ),
        operator="system",
    )

    def _health_review(
        payload: Mapping[str, Any],
    ) -> Callable[[Callable[[str], None]], dict[str, Any]]:
        safe_task_id = str(payload.get("task_id") or "")[:256]
        safe_message_id = str(payload.get("message_id") or "")[:256]

        def _work(report: Callable[[str], None]) -> dict[str, Any]:
            report("Reviewing the failed AI health sweep event.")
            return {
                "kind": "health_sweep_review",
                "task_id": safe_task_id,
                "message_id": safe_message_id,
                "recommendation": "Inspect the health-sweep log and affected department before taking action.",
            }

        return _work

    dispatcher = TriggeredTaskDispatcher(
        queue=queue,
        runner=get_runner(),
        tasks={
            "review-health-sweep": TriggeredTask(
                name="review-health-sweep",
                prompt="Review the failed AI health sweep.",
                build=_health_review,
            )
        },
    )
    interval_s = max(0.05, float(os.getenv("AI_TRIGGER_DRAIN_INTERVAL_S", "") or 0.25))

    async def _loop() -> None:
        try:
            while True:
                try:
                    dispatcher.drain(max_items=32)
                except Exception:
                    logger.exception("AI triggered task drain failed; the loop continues")
                await asyncio.sleep(interval_s)
        finally:
            bus.unsubscribe(subscription)

    task = asyncio.create_task(_loop())
    s.background_tasks.append(task)
    s.ai_triggered_task_dispatcher = dispatcher
    s.ai_triggered_task_registry = registry
    log_activity(f"AI event-triggered task dispatcher started — 1 reviewed task, every {interval_s:.2f}s")
    return task


async def init_ai_agent_sweep(s: Any) -> Any:
    """Schedule the agentic loop's health sweep. Spec §2's `agent/`, wired.

    `ai/agent/loop.py` was built, tested and documented, and called by nothing
    outside its own tests — while `ai/hub/capabilities.py` cited it as the
    evidence that `arch.layer_b.intelligence` is live. The registry could not
    see the gap: `verify()` asks whether the module imports and the symbol
    exists, not whether anything runs it. This factory is the caller that makes
    the claim true.

    Deterministic planner, read-only actions only, and the loop's own bounds —
    it refuses anything outside `permitted_actions(department)` before the bus
    is reached, and the bus consults the permission registry and
    `enforce_agent_action` again after that. The sweep narrows once more on top
    of both: only named health checks, never `run_tests`, `run_backtest` or
    `shadow_place_order`, all of which the registry would otherwise permit
    because every read-only handler defaults its arguments.

    Background task, like `init_ai_awareness` — a slow department must never
    delay the trading engine. The interval is deliberately loose: this notices
    a condition, it does not poll.
    """
    from ai.agent.sweep import run_orchestrated_health_sweep
    from ai.bus.health_failure import create_health_failure_notice
    from api.admin import log_activity

    bus = getattr(s, "ai_tool_bus", None)
    if bus is None:
        # No bus means the departments factory did not build one. Running a
        # sweep against nothing would report a clean pass it never measured.
        log_activity("AI agent sweep not started — no tool bus on app state")
        return None

    interval_s = float(os.getenv("AI_AGENT_SWEEP_INTERVAL_S", "") or 900.0)
    departments = [d.strip() for d in (os.getenv("AI_AGENT_SWEEP_DEPARTMENTS", "") or "system_ops").split(",")]
    departments = [d for d in departments if d]
    agent_bus = getattr(s, "ai_agent_bus", None)
    notice = create_health_failure_notice(agent_bus, log_activity) if agent_bus is not None else None
    s.ai_health_failure_notice = notice

    def _report_failure(department: str, reason: str) -> None:
        nonlocal notice
        try:
            if notice is None:
                # The sweep can start before the agent bus; keep measuring and
                # attach the notice when the bus becomes available.
                current_bus = getattr(s, "ai_agent_bus", None)
                if current_bus is not None:
                    notice = create_health_failure_notice(current_bus, log_activity)
                    s.ai_health_failure_notice = notice
            if notice is not None:
                notice.publish(department, reason)
                notice.drain()
        except Exception:
            logger.exception("AI health sweep notice refused for %s", department)

    async def _loop() -> None:
        try:
            while True:
                try:
                    current_agent_bus = getattr(s, "ai_agent_bus", None)
                    if current_agent_bus is None:
                        raise RuntimeError("agent bus unavailable")
                    report = await asyncio.to_thread(
                        run_orchestrated_health_sweep,
                        tool_bus=bus,
                        agent_bus=current_agent_bus,
                        departments=departments,
                        operator="system",
                        max_parallel=min(4, max(1, len(departments))),
                    )
                    logger.info(
                        "AI orchestrated health sweep: %s — %d succeeded, %d failed, %d blocked",
                        "completed" if report.succeeded else "stopped",
                        int(report.graph.get("succeeded", 0)),
                        int(report.graph.get("failed", 0)),
                        int(report.graph.get("blocked", 0)),
                    )
                    if not report.succeeded:
                        _report_failure("orchestrator", "stopped")
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("AI orchestrated health sweep failed; the schedule continues")
                    _report_failure("orchestrator", "raised")
                await asyncio.sleep(interval_s)
        finally:
            if notice is not None:
                notice.close()

    task = asyncio.create_task(_loop())
    s.background_tasks.append(task)
    log_activity(f"AI agent sweep started — departments={departments}, every {interval_s:.0f}s")
    return task


async def init_ai_memory(s: Any) -> Any:
    """Give department and operator-tier memory stores that outlive the process.

    Spec §2's `memory/`. Without this, everything a department observes lives in
    a process-local deque and evaporates on restart — the same defect the
    gateway audit trail had, in the layer the awareness watchers and the agentic
    loop are built on. A department that forgets every deploy cannot notice that
    a violation has happened before.

    required=False and non-fatal: a deployment with no database keeps the
    in-process memory rather than losing the departments entirely.
    `store.backend_is_durable()` reports which of the two happened.
    """
    from ai.memory import store, tiers
    from ai.memory.operator_sql_backend import SqlOperatorMemoryBackend
    from ai.memory.sql_backend import SqlMemoryBackend
    from api.admin import log_activity

    session_factory = getattr(s, "session_factory", None) or getattr(s, "db_session_factory", None)
    if session_factory is None:
        from database.connection import SessionLocal

        session_factory = SessionLocal

    if session_factory is None:
        logger.warning(
            "AI memory is process-local — no database session factory. "
            "Department observations and durable operator tiers will be lost on restart.",
        )
        return None

    store.set_backend(SqlMemoryBackend(session_factory))
    tiers.set_backend(SqlOperatorMemoryBackend(session_factory))
    log_activity(
        "AI memory bound to durable SQL stores (department + operator tiers; working memory remains turn-local)"
    )
    return session_factory


async def init_ai_budget_store(s: Any) -> Any:
    """Give the AI spend ceiling a counter that outlives the process.

    `ai/gateway/budget.py` kept the month's spend in a module global, so a
    restart reset it to $0 and each extra `API_WORKERS` process got its own full
    allowance. The configured ceiling therefore meant something different from
    what the settings form said, with nothing to indicate it.

    Installing the store is deliberately not fatal: a deployment with no Redis
    keeps the previous in-memory behaviour rather than losing the AI entirely.
    But it is reported at WARNING when absent, because "the ceiling is
    per-process" is a fact an operator needs, and `budget.store_is_shared()`
    reads it back for the health surface.
    """
    from ai.gateway import budget
    from ai.gateway.budget_store import build_from_env
    from api.admin import log_activity

    store = build_from_env()
    if store is None:
        logger.warning(
            "AI budget store not installed — no REDIS_URL, or Redis unreachable. "
            "The monthly ceiling is per-process: it resets on restart, and with "
            "API_WORKERS>1 each worker gets its own full allowance.",
        )
        return None

    budget.set_store(store)
    log_activity("AI budget ceiling bound to the shared Redis counter (survives restart, shared across workers)")
    return store


async def init_ai_eval_store(s: Any) -> Any:
    """Give the promotion gate evidence that outlives this process.

    The gate read `_EVAL_REPORT`, a module global in `api/safe_agent_platform`.
    After any restart it was None and canary promotion refused `no_eval_report`
    until somebody remembered to run the suite by hand; with `API_WORKERS>1` a
    second worker never saw the first worker's report at all. Because the gate
    is fail-closed this reads as an availability problem — which is exactly how
    it ends up "fixed" by raising the 24h staleness bound to a month.

    Not fatal when absent, for the same reason the budget store is not: a
    deployment with no Redis keeps the previous behaviour. Reported at WARNING,
    because "the gate forgets on restart" is a fact an operator needs, and
    `store.store_is_shared()` reads it back for the health surface.
    """
    from ai.evals import store
    from api.admin import log_activity

    shared = store.build_from_env()
    if shared is None:
        logger.warning(
            "AI eval report store not installed — no REDIS_URL, or Redis unreachable. "
            "The promotion gate's evidence is per-process: it is lost on restart, and "
            "with API_WORKERS>1 a worker that did not run the suite will refuse promotion.",
        )
        return None

    store.set_store(shared)
    restored = store.load()
    if restored is not None:
        log_activity(
            f"AI promotion gate restored an eval report scoring {restored.score:.2f} "
            "(the gate's own age bound still applies to it)"
        )
    else:
        log_activity("AI eval report store bound to Redis (survives restart, shared across workers)")
    return shared


async def init_ai_eval_schedule(s: Any) -> Any:
    """Run the eval suite on an interval, when a deployment has asked for one.

    OFF unless `AI_EVAL_SCHEDULE_HOURS` is set to a positive number, and it
    stays off for a zero, a negative or anything unparseable. Every case is a
    paid model call, and `ai/evals/runner.py` is right that a startup which
    quietly spends money is hard to notice and harder to stop — so an
    unconfigured deployment starts nothing, and a typo is never read as "run
    continuously".

    The loop sleeps before its first run, so a restart is not a purchase and a
    crash-looping deployment is not a bill.
    """
    from ai.evals import schedule
    from api.admin import log_activity

    interval = schedule.interval_s()
    if interval is None:
        # Not a warning: off is the default and a perfectly good choice. The
        # consequence is worth stating once, though, because it is not obvious
        # that it lands on the promotion gate.
        # Read from the gate rather than restated here: two numbers that must
        # agree are one number that will not.
        from ai.evals.gate import DEFAULT_MAX_AGE_S

        logger.info(
            "AI eval schedule is off (AI_EVAL_SCHEDULE_HOURS unset). Eval reports age out after "
            "%.0fh, after which canary promotion refuses until the suite is run by hand.",
            DEFAULT_MAX_AGE_S / 3600,
        )
        return None

    task = asyncio.create_task(schedule.run_forever(interval))
    s.background_tasks.append(task)
    log_activity(f"AI eval suite scheduled every {interval / 3600:.1f}h (each run is a paid model call)")
    return task


async def init_ai_audit_sink(s: Any) -> Any:
    """Point the gateway audit trail at the durable, tamper-evident chain.

    `ai/gateway/audit.py` retained 500 records in a Python list and its comment
    claimed "the durable sink is the config store via the control plane". No
    code wrote there. So every model call -- who made it, which vendor served
    it, what it cost -- was erased by a restart, while spec §6 promised an
    immutable, exportable, regulatory-grade trail.

    The sink is `ComplianceManager.log_ai_call`, which is already the writer for
    the `audit_log` table's hash chain. Reusing it keeps ONE sequence and ONE
    chain; a second independent writer would make `verify_integrity` report a
    violation on a log nobody had tampered with.

    required=False, because an audit sink failing to install must not stop the
    trading platform from starting -- but unlike the other optional factories,
    the failure is reported at ERROR rather than debug. A deployment running
    without a durable trail is a deployment whose compliance posture differs
    from what its documentation says, and that must not be quiet.
    `audit.durable_sink_installed()` is what the health surface reads back.
    """
    from ai.gateway import audit
    from api.admin import log_activity

    manager = getattr(s, "compliance_manager", None)
    if manager is None or not hasattr(manager, "log_ai_call"):
        logger.error(
            "AI audit sink NOT installed — no compliance manager on app state. "
            "The gateway audit trail will not survive a restart, and spec §6 "
            "export is unavailable until this is resolved.",
        )
        return None

    audit.set_durable_sink(manager.log_ai_call)
    log_activity("AI gateway audit trail bound to the durable compliance chain")
    return manager


async def init_capability_audit_writer(s: Any) -> Any:
    """Install the acknowledged capability writer through the compliance chain.

    Missing storage never gains an in-memory durability acknowledgement. This
    factory does not register an adapter or grant capability execution.
    """
    from ai.capabilities.audit import InvocationAuditWriter

    manager = getattr(s, "compliance_manager", None)
    if manager is None or not callable(getattr(manager, "log_capability_invocation", None)):
        logger.error("Capability audit writer has no acknowledged compliance sink; invocations must refuse.")
        return InvocationAuditWriter()
    return InvocationAuditWriter.from_compliance(manager)


async def init_ai_departments(s: Any) -> Any:
    """Build the Cluster A tool bus and hang it on app state.

    Spec §4. This is the factory that gives `ToolBus.invoke` and
    `invariants.enforcement.enforce_agent_action` their first production
    callers: both were built, tested and documented, and invoked by nothing.

    `live_mode` is False unless LIVE_TRADING_ENABLED says otherwise. A
    LIVE_TRADING tool is refused without it, so defaulting it on would remove
    one of the two refusals standing in front of `place_order` — the other
    being the explicit human approval the registry also demands.
    """
    from ai.departments import build_tool_bus, implemented_actions
    from ai.tools.bus import set_default_bus
    from api.admin import log_activity

    live_mode = (os.getenv("LIVE_TRADING_ENABLED", "") or "").strip().lower() in {"1", "true", "yes", "on"}
    bus = build_tool_bus(live_mode=live_mode)
    s.ai_tool_bus = bus
    set_default_bus(bus)

    log_activity(
        f"AI departments ready — {len(implemented_actions())} actions registered on the tool bus, "
        f"live_mode={live_mode}",
    )
    return bus


async def init_local_model_runtime(s: Any) -> Any:
    """Start the on-hardware inference server and warm its models.

    Owner requirement, 2026-09-06 (plan §1A.5.1): the local LLM and any other
    local models must come up with the application, so they are running on the
    VPS without anyone starting them by hand.

    Enabled only when LOCAL_MODEL_AUTOSTART=true, and even then the runtime
    refuses a tier the machine cannot hold — an oversized model does not
    degrade, it swaps the box to a standstill, and this box also executes
    orders.

    Best-effort and non-blocking, the same shape as init_hourly_trainer: the
    work runs on a background task so a model download never delays the trading
    engine, and a failure leaves the hosted model chain untouched.
    """
    from ai.local_model import autostart_enabled, get_local_model_runtime
    from api.admin import log_activity

    runtime = get_local_model_runtime()
    s.local_model_runtime = runtime

    if not autostart_enabled():
        log_activity(
            "Local model autostart disabled (LOCAL_MODEL_AUTOSTART not set). "
            "Set LOCAL_MODEL_AUTOSTART=true to run models on this machine.",
        )
        return runtime

    t = asyncio.create_task(runtime.start())
    s.background_tasks.append(t)
    log_activity(
        f"Local model runtime starting — tier={runtime.tier} models={list(runtime.models)}",
    )
    return runtime


async def init_hourly_trainer(s: Any) -> Any:
    """
    Start the hourly ML model training loop.

    Enabled only when ML_HOURLY_ENABLED=true. Runs two tiers:
      - Online update every ML_HOURLY_INTERVAL_SECONDS (default 3600)
      - Full retrain every ML_FULL_RETRAIN_HOURS (default 24)

    Best-effort — a training failure never blocks the signal engine.
    """
    from api.admin import log_activity
    from ml.hourly_trainer import get_hourly_trainer

    trainer = get_hourly_trainer()
    s.hourly_trainer = trainer

    if trainer.enabled:
        t = asyncio.create_task(trainer.start())
        s.background_tasks.append(t)
        log_activity(
            f"Hourly ML trainer started — symbols={trainer.symbols} "
            f"interval={trainer.interval_secs}s "
            f"full_retrain_every={trainer.full_retrain_hrs}h",
        )
    else:
        log_activity(
            "Hourly ML trainer disabled (ML_HOURLY_ENABLED not set). "
            "Set ML_HOURLY_ENABLED=true to enable incremental retraining.",
        )

    return trainer


async def init_websocket(s: Any, app: Any) -> Any:
    from api.admin import log_activity
    from api.ws_live import get_live_manager

    # Router is already registered by core/router_registry.py (register_routers).
    # Only wire the manager into app_state here — do not call app.include_router
    # again or the /ws/live WebSocket route is mounted twice, causing FastAPI to
    # match the wrong handler on alternate requests.
    mgr = get_live_manager()
    s.ws_manager = mgr
    log_activity("WebSocket manager wired (/ws/live)")
    # Broadcasters are started in lifespan via start_broadcasters()
    return mgr


async def init_alert_engine(s: Any, app: Any) -> Any:
    from api.admin import log_activity
    from notifications.alert_engine import AlertEngine, create_alert_router

    _smtp_to = [a.strip() for a in os.getenv("SMTP_TO", "").split(",") if a.strip()]
    cfg = {
        "smtp_host": os.getenv("SMTP_HOST", ""),
        "smtp_port": int(os.getenv("SMTP_PORT", "587")),
        "smtp_username": os.getenv("SMTP_USERNAME", ""),
        "smtp_password": os.getenv("SMTP_PASSWORD", ""),
        "smtp_from": os.getenv("SMTP_FROM", ""),
        "smtp_to": _smtp_to,
        "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID", ""),
        "discord_webhook": os.getenv("DISCORD_WEBHOOK_URL", ""),
    }
    ae = AlertEngine(config=cfg)
    app.include_router(create_alert_router(ae))
    log_activity("Alert router registered")
    return ae


async def init_order_flow(s: Any, app: Any) -> Any:
    """Register the order-flow analyzer as a startup service.

    Returns the SAME instance `core/router_registry.py` mounts. It used to build
    its own `OrderFlowAnalyzer()` and mount a second copy of the same paths with
    a plain `include_router`, while the registry mounted the module-level router
    built on the global. FastAPI resolves to the first registration, so this
    one's routes were shadowed and the object returned here — the registered
    startup service, and therefore the obvious thing to wire a tick feed to —
    could never serve a request. Measured: two trades into it, and
    `/api/orderflow/{symbol}/delta` still answered 0 (F147).

    The router is mounted through the deduped helper because the registry has
    very likely mounted these paths already; including them twice is what
    created the shadow.
    """
    from analysis.order_flow import create_order_flow_router, get_order_flow_analyzer

    from core.router_registry import _include_router_deduped

    ofa = get_order_flow_analyzer()
    _include_router_deduped(app, create_order_flow_router(ofa))
    return ofa


async def init_time_and_sales(s: Any, app: Any) -> Any:
    from data.time_and_sales import TimeAndSalesService, create_time_and_sales_router

    svc = TimeAndSalesService()
    app.include_router(create_time_and_sales_router(svc))
    return svc


async def init_market_scanner(s: Any, app: Any) -> Any:
    from analysis.market_scanner import MarketScanner, create_scanner_router

    ms = MarketScanner()
    app.include_router(create_scanner_router(ms))
    return ms


async def init_dom(s: Any, app: Any) -> Any:
    from data.depth_of_market import DepthOfMarketService, create_dom_router

    dom = DepthOfMarketService()
    app.include_router(create_dom_router(dom))
    return dom


async def init_signals_router(s: Any, app: Any) -> Any:
    from api.signals import create_signals_router

    r = create_signals_router()
    if r:
        app.include_router(r)
    return r


async def init_news_router(s: Any, app: Any) -> Any:
    from news import create_news_router

    r = create_news_router()
    if r:
        app.include_router(r)
    return r


def _ensure_user_columns(engine: Any) -> None:
    """Add columns missing from auth-related tables (users, user_sessions, login_attempts).

    Covers databases created before a migration was applied. Each ADD COLUMN is
    wrapped in its own try/except so one failure never blocks the others.
    """
    import sqlalchemy as _sa
    from database.user_models import LoginAttempt, User, UserSession

    inspector = _sa.inspect(engine)

    for model in (User, UserSession, LoginAttempt):
        table_name = model.__tablename__
        try:
            existing = {col["name"] for col in inspector.get_columns(table_name)}
        except Exception as exc:
            logger.warning("Could not inspect table '%s': %s", table_name, exc)
            continue

        missing = [col for col in model.__table__.columns if col.name not in existing]
        if not missing:
            continue

        with engine.begin() as conn:
            for col in missing:
                try:
                    col_type = col.type.compile(engine.dialect)
                    nullable = "NULL" if col.nullable else "NOT NULL"
                    default_clause = ""
                    if col.default is not None and col.default.is_scalar:
                        val = col.default.arg
                        if isinstance(val, str):
                            default_clause = f" DEFAULT '{val}'"
                        elif isinstance(val, bool):
                            default_clause = f" DEFAULT {int(val)}"
                        elif val is not None:
                            default_clause = f" DEFAULT {val}"
                    conn.execute(
                        _sa.text(
                            f'ALTER TABLE "{table_name}" ADD COLUMN "{col.name}" {col_type}{default_clause} {nullable}'
                        )
                    )
                    logger.info("%s table: added missing column '%s'", table_name, col.name)
                except Exception as exc:
                    logger.warning("Could not add column '%s.%s': %s", table_name, col.name, exc)


async def init_auth(s: Any) -> Any:
    from api.admin import log_activity
    from auth.jwt import _get_secret as _jwt_get_secret
    from auth.router import set_auth_service
    from auth.service import AuthService
    from database.user_models import LoginAttempt, User, UserSession

    # Validate JWT secret at startup — fail loud rather than returning 503
    # on the first token decode attempt.
    try:
        _jwt_get_secret()
    except RuntimeError as exc:
        raise RuntimeError(
            f"Auth service startup blocked — JWT secret invalid: {exc}. "
            "Set SECURITY_JWT_SECRET to a random string of ≥32 characters."
        ) from exc

    # Create the core auth tables. Guarded so a transient DB hiccup here cannot
    # leave the auth service unregistered (which makes every login return
    # "503 Auth service not initialised"). checkfirst=True is idempotent.
    try:
        cast(Table, User.__table__).create(s.db_engine, checkfirst=True)
        cast(Table, UserSession.__table__).create(s.db_engine, checkfirst=True)
        cast(Table, LoginAttempt.__table__).create(s.db_engine, checkfirst=True)
    except Exception as exc:
        logger.warning("Auth table creation issue (continuing — tables may already exist): %s", exc)

    # Register the auth service NOW — before the optional column-sync and
    # bootstrap steps below — so login works even if one of those fails.
    auth_service_factory: Any = AuthService
    svc = auth_service_factory(session_factory=s.db_session_factory)
    auth_service_registrar: Any = set_auth_service
    auth_service_registrar(svc)
    log_activity("Auth Service initialized")
    logger.info(
        "Auth service ready (JWT secret: %d chars, DB tables: User/UserSession/LoginAttempt)",
        len(_jwt_get_secret()),
    )

    # Add any columns present in the ORM model but missing from the live DB.
    # Non-fatal: the service is already registered above.
    try:
        _ensure_user_columns(s.db_engine)
    except Exception as exc:
        logger.warning("Auth column sync issue (non-fatal): %s", exc)

    # Ensure bootstrap users exist so superadmin/admin/trader can always log in.
    # Idempotent — skips users that already exist. Non-fatal.
    try:
        _ensure_bootstrap_users(s.db_session_factory)
    except Exception as exc:
        logger.warning("Bootstrap users seeding issue (non-fatal): %s", exc)

    # Background task: purge expired/revoked sessions daily to keep the table lean.
    async def _purge_expired_sessions() -> None:
        import asyncio as _asyncio
        from datetime import datetime as _dt, timezone as _tz

        while True:
            await _asyncio.sleep(86400)  # run once per day
            try:
                with s.db_session_factory() as _db:
                    now = _dt.now(_tz.utc)
                    deleted = (
                        _db.query(UserSession)
                        .filter((UserSession.expires_at < now) | (UserSession.is_revoked.is_(True)))
                        .delete(synchronize_session=False)
                    )
                    _db.commit()
                    logger.info("Session cleanup: removed %d expired/revoked rows", deleted)
            except Exception as _exc:
                logger.warning("Session cleanup failed (non-fatal): %s", _exc)

    t = asyncio.create_task(_purge_expired_sessions())
    s.background_tasks.append(t)

    return svc


def _ensure_bootstrap_users(session_factory: Any) -> None:
    """
    Seed superadmin / admin / trader accounts from BOOTSTRAP_* env vars if
    they are absent from the database.  Safe to call on every startup —
    existing rows are left untouched.

    "Left untouched" is now true. It was not: this function also **resynced the
    password of every existing row** whose hash did not match the env var, and set
    ``status=ACTIVE`` and ``is_email_verified=True`` while it was there. Consequences,
    all observed live on 2026-10-14:

    * ``scripts/create_superadmin.py --reset`` — the platform's own recovery path —
      printed a new password, worked, and stopped working at the **next restart** (the
      row's ``updated_at`` moved 4 s after boot, and the reset password got 401). A
      documented rotation procedure that a reboot silently reverts is worse than none.
    * ``BOOTSTRAP_*_PASSWORD`` in ``.env`` was therefore a standing root credential that
      a password rotation could not revoke: whoever could read the environment could
      log in as superadmin forever.
    * A suspended account was resurrected on every boot (``status`` reset to ACTIVE),
      and a deliberately demoted role was silently re-elevated to superadmin.

    The env var's legitimate job is to seed an account that does not exist. Adopting it
    over an existing account is an operator decision, so it now requires
    ``BOOTSTRAP_RESYNC_EXISTING=true`` — logged loudly, refused in production, and never
    implicit. Role and status are reported, not overwritten.
    """
    from database.user_models import User, UserRole, UserStatus
    from auth.jwt import hash_password
    import uuid as _uuid

    _seeds = [
        (
            os.getenv("BOOTSTRAP_SUPERADMIN_EMAIL", "superadmin@hopefx.io"),
            "superadmin",
            os.getenv("BOOTSTRAP_SUPERADMIN_PASSWORD", ""),
            UserRole.SUPERADMIN.value,
        ),
        (
            os.getenv("BOOTSTRAP_ADMIN_EMAIL", "admin@hopefx.io"),
            "admin",
            os.getenv("BOOTSTRAP_ADMIN_PASSWORD", ""),
            UserRole.ADMIN.value,
        ),
        (
            os.getenv("BOOTSTRAP_TRADER_EMAIL", "trader@hopefx.io"),
            "trader",
            os.getenv("BOOTSTRAP_TRADER_PASSWORD", ""),
            UserRole.TRADER.value,
        ),
    ]

    # Adopting the env password over an existing account is opt-in, and never in
    # production: that is the case where the environment file would outrank the
    # account's own credential and a rotation could not revoke it.
    _resync = os.getenv("BOOTSTRAP_RESYNC_EXISTING", "").strip().lower() in {"1", "true", "yes", "on"}
    _env = os.getenv("APP_ENV", "development").strip().lower()
    _is_production = _env in {"production", "prod"}

    from auth.service import verify_password as _vp

    with session_factory() as session:
        for email, username, password, role in _seeds:
            if not password:
                continue  # skip if password not configured
            existing = session.query(User).filter_by(email=email).first()
            if existing:
                if existing.role != role:
                    # Reported, not corrected. A boot-time seed overwriting an operator's
                    # role is a privilege change nobody asked for; the account keeps the
                    # role it has and the mismatch is visible in the log.
                    logger.warning(
                        "Bootstrap user %s has role %s (seed says %s) — left alone. "
                        "Change the role through the admin path if the seed is right.",
                        email,
                        existing.role,
                        role,
                    )
                if _vp(password, existing.hashed_password):
                    continue
                if not _resync:
                    # The stored password wins. This is the rotation-survives-restart
                    # rule: `create_superadmin.py --reset` must not be undone by a boot.
                    logger.warning(
                        "Bootstrap user %s: the stored password does not match %s. Keeping the "
                        "stored one — a rotation has to survive a restart. To adopt the env "
                        "value on purpose, set BOOTSTRAP_RESYNC_EXISTING=true (refused in "
                        "production); to rotate the account, use scripts/create_superadmin.py "
                        "--reset.",
                        email,
                        "BOOTSTRAP_SUPERADMIN_PASSWORD" if role == UserRole.SUPERADMIN.value else "the seed password",
                    )
                    continue
                if _is_production:
                    logger.error(
                        "Bootstrap user %s: BOOTSTRAP_RESYNC_EXISTING is set but APP_ENV=%s — "
                        "refusing to overwrite an existing account's password from the "
                        "environment. Rotate with scripts/create_superadmin.py --reset.",
                        email,
                        _env,
                    )
                    continue
                existing.hashed_password = hash_password(password)
                existing.status = UserStatus.ACTIVE.value
                existing.is_email_verified = True
                session.commit()
                logger.warning(
                    "Bootstrap user %s: password adopted from the environment at startup "
                    "(BOOTSTRAP_RESYNC_EXISTING=true). This overwrites the account's previous "
                    "credential — unset the flag to go back to rotation-survives-restart.",
                    email,
                )
                continue
            user_factory: Any = User
            user = user_factory(
                id=str(_uuid.uuid4()),
                email=email,
                username=username,
                hashed_password=hash_password(password),
                role=role,
                status=UserStatus.ACTIVE.value,
                is_email_verified=True,
            )
            session.add(user)
            session.commit()
            logger.info("Bootstrap user created: %s (role=%s)", email, role)


async def init_risk_manager(s: Any) -> Any:
    from api.admin import log_activity
    from risk.manager import RiskConfig, RiskManager

    rc = RiskConfig(
        max_position_size_pct=float(os.getenv("RISK_MAX_POSITION_SIZE_PCT", "0.02")),
        max_drawdown_pct=float(os.getenv("RISK_MAX_DRAWDOWN_PCT", "0.10")),
        daily_loss_limit_pct=float(os.getenv("RISK_MAX_DAILY_LOSS_PCT", "0.05")),
    )
    # Wire the data layer orchestrator so the risk manager reads live data
    # quality, sentiment, and macro features from the authoritative source.
    orchestrator = None
    try:
        from data_layer.orchestrator import orchestrator as _orch

        orchestrator = _orch
    except Exception as _orch_exc:
        logger.debug("init_risk_manager: orchestrator unavailable: %s", _orch_exc)

    # The superadmin risk grant lives in Redis, and `risk/` is not allowed to import `cache/`
    # (`package_register.toml`; the ownership gate fails an unregistered edge). So the store is
    # handed to the risk layer here, where both are legal, rather than reached for from inside a
    # decision. Without this line `risk_override()` answers `unwired`. With it, the resolver can
    # report a stored grant's state (live / expired / unusable) to the status page. Since the owner
    # decision of 2026-11-29 a live grant no longer changes any ceiling
    # (`RiskManager.effective_position_cap_pct`), so this registration feeds reporting only.
    try:
        from risk.manager import set_risk_override_provider

        def _risk_override_store() -> Any:
            from cache.redis_client import get_sync_redis_client

            return get_sync_redis_client()

        set_risk_override_provider(_risk_override_store)
    # A missing seam must not stop the risk manager from starting. The consequence is reported by
    # the reader itself, which answers `unwired` and leaves the configured ceiling in force.
    except Exception as _ov_exc:
        logger.warning("init_risk_manager: risk-override provider not registered: %s", _ov_exc)

    rm = RiskManager(config=rc, orchestrator=orchestrator)
    # Also update the module-level singleton so callers that import
    # risk_manager directly get the same wired instance.
    try:
        import risk.manager as _rm_mod

        _rm_mod.risk_manager = rm
    except Exception:  # nosec B110  # noqa: S110
        pass
    log_activity("Risk Manager initialized")
    return rm


def _report_fix_backend(s: Any) -> dict[str, Any] | None:
    """Record at startup which FIX backend is loaded and whether it is real.

    simplefix (in requirements.txt) is a message codec, not a venue session;
    with it, or with no library, every FIXAdapter refuses orders in
    production/live and simulates — labelled — only in development/test.
    `/health` reports the same status as `components.fix_backend`.
    """
    try:
        from execution.fix_adapter import fix_backend_status

        status = fix_backend_status()
    except Exception as exc:
        logger.warning("[BROKER] FIX backend status unavailable: %s", exc)
        return None
    s.fix_backend = status
    level = logging.INFO if status["kind"] == "real" else logging.WARNING
    logger.log(
        level,
        "[BROKER] FIX backend=%s kind=%s venue_connection=%s — %s",
        status["backend"],
        status["kind"],
        status["venue_connection"],
        status["detail"],
    )
    return status


async def init_broker(s: Any) -> Any:
    """
    Broker factory — selects the active broker based on environment variables.

    Priority order:
      1. BROKER_TYPE=mt5  (or BROKER=mt5)  AND  MT5_SERVER / MT5_LOGIN / MT5_PASSWORD set
         → MT5Connector (any MT5-compatible broker or prop firm)
      2. BROKER_TYPE=oanda  AND  BROKER_OANDA_TOKEN set
         → AsyncOANDAConnector (practice or live per OANDA_ENVIRONMENT)
         → 30-day paper trading clock starts on first successful connection
      3. BROKER_TYPE=paper  (default)
         → PaperTradingBroker (in-memory simulation)

    BROKER and BROKER_TYPE are treated as aliases — either works.
    The 30-day OANDA paper trading run clock is tracked in
    ``data/oanda_paper_start.json``.
    """
    from api.admin import log_activity

    _report_fix_backend(s)

    # Accept both BROKER_TYPE and BROKER env vars (BROKER_TYPE takes precedence).
    broker_type = (os.getenv("BROKER_TYPE") or os.getenv("BROKER") or "paper").lower()
    oanda_token = os.getenv("BROKER_OANDA_TOKEN", "") or os.getenv("OANDA_API_KEY", "")
    oanda_account = os.getenv("BROKER_OANDA_ACCOUNT", "") or os.getenv("OANDA_ACCOUNT_ID", "")
    oanda_practice = os.getenv("OANDA_ENVIRONMENT", os.getenv("BROKER_OANDA_ENVIRONMENT", "practice")) != "live"

    if broker_type == "mt5":
        mt5_broker = await _try_connect_mt5(log_activity)
        if mt5_broker is not None:
            await _publish_broker_status(broker_type="mt5", connected=True)
            _start_paper_trading_clock("mt5", practice=True)
            return mt5_broker
        logger.error(
            "[BROKER] MT5 connection failed (check MT5_SERVER / MT5_LOGIN / MT5_PASSWORD). "
            "Set FALLBACK_TO_PAPER=true to allow automatic paper-trading fallback."
        )
        if os.getenv("FALLBACK_TO_PAPER", "false").lower() not in ("1", "true", "yes"):
            raise RuntimeError(
                "Configured broker 'mt5' is unavailable and FALLBACK_TO_PAPER is not set. "
                "Fix broker credentials or set FALLBACK_TO_PAPER=true to start in paper mode."
            )
        log_activity("MT5 broker unavailable — falling back to paper trading (FALLBACK_TO_PAPER=true)")

    if broker_type == "oanda":
        if not oanda_token or not oanda_account:
            logger.error(
                "[BROKER] BROKER_TYPE=oanda but BROKER_OANDA_TOKEN / BROKER_OANDA_ACCOUNT are not set. "
                "Set FALLBACK_TO_PAPER=true to allow automatic paper-trading fallback."
            )
        else:
            broker = await _try_connect_oanda(oanda_token, oanda_account, oanda_practice, log_activity)
            if broker is not None:
                await _publish_broker_status(broker_type="oanda", connected=True)
                return broker
            logger.error(
                "[BROKER] OANDA connection failed. "
                "Set FALLBACK_TO_PAPER=true to allow automatic paper-trading fallback."
            )
        # Only auto-fall-back if operator has explicitly opted in.
        if os.getenv("FALLBACK_TO_PAPER", "false").lower() not in ("1", "true", "yes"):
            raise RuntimeError(
                "Configured broker 'oanda' is unavailable and FALLBACK_TO_PAPER is not set. "
                "Fix broker credentials or set FALLBACK_TO_PAPER=true to start in paper mode."
            )
        log_activity("OANDA broker unavailable — falling back to paper trading (FALLBACK_TO_PAPER=true)")

    # Factory-registered connectors (alpaca, binance, bybit, ccxt, ibkr, cme, …).
    # They implement BrokerConnector and gain place_market_order via the base
    # adapter, so the order router drives them uniformly.
    if broker_type not in ("paper", "mt5", "oanda"):
        factory_broker = await _try_connect_factory_broker(broker_type, log_activity)
        if factory_broker is not None:
            await _publish_broker_status(broker_type=broker_type, connected=True)
            _start_paper_trading_clock(broker_type, practice=True)
            return factory_broker
        logger.error(
            "[BROKER] '%s' connection failed. Set FALLBACK_TO_PAPER=true to allow paper fallback.",
            broker_type,
        )
        if os.getenv("FALLBACK_TO_PAPER", "false").lower() not in ("1", "true", "yes"):
            raise RuntimeError(
                f"Configured broker '{broker_type}' is unavailable and FALLBACK_TO_PAPER is not set. "
                "Fix broker credentials/SDK or set FALLBACK_TO_PAPER=true to start in paper mode."
            )
        log_activity(f"{broker_type} broker unavailable — falling back to paper trading (FALLBACK_TO_PAPER=true)")

    broker = await _connect_paper_broker(s, broker_type, oanda_token, oanda_account, log_activity)
    await _publish_broker_status(broker_type="paper", connected=True)
    _start_paper_trading_clock("paper", practice=True)
    return broker


async def _publish_broker_status(broker_type: str, connected: bool) -> None:
    """Write broker connection status to Redis so health probes can read it."""
    try:
        import json as _json
        from cache.redis_client import get_redis as _get_redis

        rc = await _get_redis()
        if rc is not None:
            payload = _json.dumps({"broker_type": broker_type, "connected": connected})
            await rc.set("broker:connection_status", payload, ex=3600)
            logger.debug("broker:connection_status published to Redis (type=%s)", broker_type)
    except Exception as _exc:
        logger.debug("_publish_broker_status failed (non-fatal): %s", _exc)


async def _try_connect_mt5(log_activity: Any) -> Any | None:
    """
    Attempt to connect to MetaTrader 5 using env vars.

    Required env vars:
        MT5_SERVER   — MT5 server address (e.g. "ICMarkets-Demo")
        MT5_LOGIN    — MT5 account number (integer)
        MT5_PASSWORD — MT5 account password

    Optional:
        MT5_TIMEOUT  — connection timeout ms (default 60000)
        MT5_PATH     — path to MT5 terminal executable

    Returns the connected MT5Connector, or None on any failure so the
    caller can fall back to the paper broker without crashing startup.
    """
    server = os.getenv("MT5_SERVER", "")
    login_str = os.getenv("MT5_LOGIN", "")
    password = os.getenv("MT5_PASSWORD", "")

    if not (server and login_str and password):
        logger.warning(
            "BROKER_TYPE=mt5 but MT5_SERVER / MT5_LOGIN / MT5_PASSWORD are not all set "
            "— falling back to paper broker. Set all three env vars to use MT5."
        )
        return None

    try:
        login = int(login_str)
    except ValueError:
        logger.error("MT5_LOGIN must be an integer (got %r) — falling back to paper broker", login_str)
        return None

    config = {
        "server": server,
        "login": login,
        "password": password,
        "timeout": int(os.getenv("MT5_TIMEOUT", "60000")),
        "path": os.getenv("MT5_PATH") or None,
    }

    try:
        from brokers.mt5 import MT5Connector

        broker = MT5Connector(config)
        if broker.connect():
            log_activity(f"MT5 broker connected (server={server} login={login})")
            logger.info("[OK] MT5 broker connected (server=%s login=%s)", server, login)
            return broker
        logger.warning("MT5 connection returned False — falling back to paper broker")
        return None
    except ImportError:
        logger.warning(
            "MetaTrader5 SDK not installed — falling back to paper broker. Install with: pip install MetaTrader5"
        )
        return None
    except Exception as exc:
        logger.warning("MT5 broker init failed (%s) — falling back to paper broker", exc)
        return None


async def _try_connect_oanda(
    token: str,
    account_id: str,
    practice: bool,
    log_activity: Any,
) -> Any | None:
    """
    Attempt to connect an AsyncOANDAConnector.

    Returns the connected broker on success, None on connection failure or
    import error (caller falls back to paper broker).
    """
    try:
        from brokers.oanda import AsyncOANDAConnector

        broker = AsyncOANDAConnector(api_key=token, account_id=account_id, practice=practice)

        # Verify the connector can actually place an order before reporting the
        # broker as ready. AsyncOANDAConnector is an alias for OANDABroker,
        # which NOW implements place_market_order (brokers/oanda.py:422) over
        # place_order — the method execution/trade_executor.py:434 calls. This
        # comment used to say it did not, which was true when the guard was
        # written and stopped being true when the adapter landed; the guard is
        # kept because it is what makes the property enforced rather than
        # believed. This configuration used to boot cleanly, log "OANDA broker
        # connected", and raise AttributeError on the first signal instead
        # (F61/F107). deployments/k8s/k8s-configmap.yaml:33-34 already sets
        # BROKER_TYPE=oanda with OANDA_PRACTICE=false.
        #
        # Refusing at startup is the whole point: a deployment that cannot trade
        # should say so while someone is watching the logs, not on the first
        # live order.
        _required = ("place_market_order", "get_account_info", "get_positions")
        _missing = [m for m in _required if not hasattr(broker, m)]
        if _missing:
            raise RuntimeError(
                f"BROKER_TYPE=oanda selected, but {type(broker).__name__} is missing "
                f"{_missing}. This deployment cannot place an order. Refusing to start "
                "rather than failing on the first signal (F61/F107)."
            )

        if not await broker.connect():
            logger.warning(
                "OANDA connection failed — falling back to paper broker. "
                "Check BROKER_OANDA_TOKEN and BROKER_OANDA_ACCOUNT.",
            )
            return None

        env_label = "practice" if practice else "LIVE"
        log_activity(f"OANDA {env_label} broker connected (account={account_id[:8]}…)")
        logger.info("OANDA %s broker connected — account=%s…", env_label, account_id[:8])
        _start_oanda_paper_clock(account_id, practice)
        return broker

    except RuntimeError:
        # The interface check above. Re-raised deliberately: silently falling back
        # to paper would mean a deployment that asked for a LIVE venue trades on
        # a simulated one and reports success, which is a worse failure than not
        # starting.
        raise
    except Exception as exc:
        logger.warning("OANDA broker init failed (%s) — falling back to paper broker.", exc)
        return None


# Maps a broker type to the env vars its BrokerConnector config expects.
_BROKER_ENV_CONFIG: dict[str, dict[str, str]] = {
    "alpaca": {"api_key": "ALPACA_API_KEY", "api_secret": "ALPACA_API_SECRET", "paper": "ALPACA_PAPER"},
    "binance": {"api_key": "BINANCE_API_KEY", "api_secret": "BINANCE_API_SECRET", "testnet": "BINANCE_TESTNET"},
    "bybit": {"api_key": "BYBIT_API_KEY", "api_secret": "BYBIT_API_SECRET", "testnet": "BYBIT_TESTNET"},
    "ccxt": {"exchange": "CCXT_EXCHANGE", "api_key": "CCXT_API_KEY", "api_secret": "CCXT_API_SECRET"},
    "ibkr": {"host": "IBKR_HOST", "port": "IBKR_PORT", "client_id": "IBKR_CLIENT_ID", "account": "IBKR_ACCOUNT"},
    "cme": {"host": "IBKR_HOST", "port": "IBKR_PORT", "client_id": "IBKR_CLIENT_ID", "account": "IBKR_ACCOUNT"},
}
_BROKER_BOOL_KEYS = frozenset({"paper", "testnet"})


def _broker_config_from_env(broker_type: str) -> dict[str, Any]:
    """Build a BrokerConnector config dict from conventional env vars."""
    cfg: dict[str, Any] = {}
    for cfg_key, env_var in _BROKER_ENV_CONFIG.get(broker_type, {}).items():
        val = os.getenv(env_var)
        if val is None:
            continue
        cfg[cfg_key] = val.lower() in ("1", "true", "yes") if cfg_key in _BROKER_BOOL_KEYS else val
    return cfg


async def _try_connect_factory_broker(broker_type: str, log_activity: Any) -> Any:
    """Instantiate + connect a BrokerFactory-registered connector (alpaca, binance,
    bybit, ccxt, ibkr, cme, …). Returns the connected broker or None on failure.

    These connectors are expected to implement BrokerConnector and inherit
    place_market_order from the base adapter, so the live order router drives
    them uniformly. That sentence used to be the only thing standing behind the
    claim, and a docstring is not a control: measured across the 22 registered
    names, 21 satisfied it and `oanda` -> `OANDAConnector` did not (its base was
    `object`) — the market-order adapter existed only on the async class, so
    this check refused every `BROKER_TYPE=oanda` deployment at startup. Fixed
    2026-11-06: `OANDAConnector` gained the adapter and `BrokerConnector` as its
    base, and all 22 registered names now satisfy the interface. The check
    stays: a future connector that cannot place an order must still be refused
    here, while someone is watching the logs, not on the first live signal
    (F61/F107).
    """
    try:
        from brokers.factory import BrokerFactory

        broker = BrokerFactory.create_broker(broker_type, config=_broker_config_from_env(broker_type))
        if broker is None:
            logger.warning("[BROKER] factory has no connector registered for '%s'", broker_type)
            return None

        _required = ("place_market_order", "get_account_info", "get_positions")
        _missing = [m for m in _required if not hasattr(broker, m)]
        if _missing:
            logger.error(
                "[BROKER] %s resolved to %s, which is missing %s. This deployment cannot "
                "place an order; refusing it rather than reporting the broker ready and "
                "raising on the first signal (F61/F107).",
                broker_type,
                type(broker).__name__,
                _missing,
            )
            return None

        connect = broker.connect()
        ok = await connect if asyncio.iscoroutine(connect) else connect
        if not ok:
            logger.warning("[BROKER] %s.connect() returned False (check credentials / SDK)", broker_type)
            return None
        log_activity(f"{broker_type} broker connected via BrokerFactory")
        logger.info("[BROKER] %s connected via BrokerFactory", broker_type)
        return broker
    except Exception as exc:
        logger.warning("[BROKER] factory connect failed for %s: %s", broker_type, exc)
        return None


def _start_paper_trading_clock(broker_type: str, account_id: str = "", practice: bool = True) -> None:
    """
    Start the 30-day paper-trading clock for the ACTIVE broker (any type).

    The live-trading gate requires a completed 30-day paper run before live
    trading is allowed — and that requirement applies to EVERY broker, not just
    OANDA. Called whenever a broker connects in practice/paper mode so the gate
    is broker-agnostic. Falls back to the legacy JSON stamp on error.
    """
    try:
        from brokers.oanda_paper_clock import get_clock

        get_clock().maybe_start(
            account_id=account_id,
            environment="practice" if practice else "live",
            broker=broker_type,
        )
    except Exception as exc:
        logger.warning("Paper-trading clock start failed (non-fatal): %s", exc)
        _stamp_oanda_paper_start(account_id, practice)


def _start_oanda_paper_clock(account_id: str, practice: bool) -> None:
    """Backward-compatible alias — OANDA path delegates to the generic clock."""
    _start_paper_trading_clock("oanda", account_id, practice)


async def _connect_paper_broker(
    s: Any,
    broker_type: str,
    oanda_token: str,
    oanda_account: str,
    log_activity: Any,
) -> Any:
    """
    Connect a PaperTradingBroker and run the OANDA PENDING account guard.

    Logs a warning when BROKER_TYPE=oanda but credentials are missing so
    operators know why the paper broker was selected.
    """
    from brokers.paper_trading import PaperTradingBroker

    balance = float(os.getenv("PAPER_TRADING_BALANCE", os.getenv("INITIAL_BALANCE", "100000")))
    broker = PaperTradingBroker(initial_balance=balance, session_factory=s.db_session_factory)
    if not await broker.connect():
        raise RuntimeError("paper broker connection refused: account restore incomplete")

    if broker_type == "oanda" and not (oanda_token and oanda_account):
        logger.warning(
            "BROKER_TYPE=oanda but BROKER_OANDA_TOKEN / BROKER_OANDA_ACCOUNT not set. "
            "Running paper broker. Set both env vars to start the 30-day OANDA run.",
        )
    else:
        logger.info("Paper trading broker connected (balance=%.2f)", balance)

    log_activity("Paper Trading Broker connected")
    _validate_oanda_account_pending(s, log_activity)
    return broker


def _validate_oanda_account_pending(s: Any, log_activity: Any) -> None:
    """
    Warn when the 30-day clock is running but no real OANDA account is connected.

    Runs regardless of broker type so the warning is always visible at startup.
    """
    try:
        from brokers.oanda_paper_clock import validate_oanda_account_at_startup

        validation = validate_oanda_account_at_startup()
        s.oanda_account_validation = validation
        for warning in validation.get("warnings", []):
            log_activity(f"⚠ OANDA: {warning}")
    except Exception as exc:
        logger.debug("OANDA account validation skipped: %s", exc)


_OANDA_PAPER_STAMP_PATH = Path("data/oanda_paper_start.json")
_OANDA_PAPER_TARGET_DAYS = 30


def _stamp_oanda_paper_start(account_id: str, practice: bool) -> None:
    """
    Write data/oanda_paper_start.json on first real OANDA connection.

    Subsequent restarts do NOT overwrite the file once a real account_id has
    been stamped — the 30-day clock keeps running from the original start time.

    If the file contains ``requires_real_account: true`` (PENDING placeholder),
    it IS overwritten so the real account prefix and live_gate_opens timestamp
    are recorded correctly while preserving the original started_utc.
    """
    import json

    _OANDA_PAPER_STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
    started_utc = _resolve_clock_start_time()
    if started_utc is None:
        return  # real account already stamped — clock is running

    from datetime import timedelta

    live_gate_opens = started_utc + timedelta(days=_OANDA_PAPER_TARGET_DAYS)
    payload = {
        "started_utc": started_utc.isoformat(),
        "target_days": _OANDA_PAPER_TARGET_DAYS,
        "account_id": account_id[:8] + "…",
        "environment": "practice" if practice else "live",
        "live_gate_opens": live_gate_opens.isoformat(),
        "requires_real_account": False,
        "note": (
            "30-day paper trading run started. "
            "Clock runs from started_utc. "
            "Do not delete this file — it tracks the run start time."
        ),
    }
    _OANDA_PAPER_STAMP_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info(
        "OANDA paper trading clock stamped — account=%s… target: 30 days from %s, gate opens %s",
        account_id[:8],
        started_utc.strftime("%Y-%m-%d %H:%M UTC"),
        live_gate_opens.strftime("%Y-%m-%d %H:%M UTC"),
    )


def _resolve_clock_start_time() -> datetime | None:
    """
    Determine the UTC start time for the 30-day paper trading clock.

    Returns:
      - None when a real account is already stamped (caller must not overwrite).
      - The original started_utc when the file is a PENDING placeholder
        (preserves the clock start so the 30-day window is not reset).
      - datetime.now(UTC) when no stamp file exists yet.
    """
    import json

    if not _OANDA_PAPER_STAMP_PATH.exists():
        return datetime.now(UTC)

    try:
        existing = json.loads(_OANDA_PAPER_STAMP_PATH.read_text(encoding="utf-8"))
    except Exception as _exc:
        logger.debug("_get_existing_stamp: cannot parse stamp file: %s", _exc)
        return datetime.now(UTC)

    if not existing.get("requires_real_account", False):
        # Real account already stamped — preserve the running clock.
        logger.info(
            "OANDA paper trading clock already running since %s (account=%s…)",
            existing.get("started_utc", "unknown"),
            existing.get("account_id", "?")[:8],
        )
        return None

    # PENDING placeholder — preserve original started_utc if parseable.
    started_str = existing.get("started_utc")
    if started_str:
        try:
            return datetime.fromisoformat(started_str)
        except Exception as exc:
            logger.debug("Suppressed exception in %s: %s", __name__, exc)
    return datetime.now(UTC)


async def init_price_engine(s: Any) -> Any:
    """
    Initialise the price engine and wire it to the broker price table.

    Primary source: NuclearStreamer (Finnhub / Twelve Data / Polygon WebSockets).
    Fallback:       RealTimePriceEngine REST polling (WS_PRICE_FEED_URL /
                    REST_PRICE_FEED_URL env vars).

    NuclearStreamer is started when at least one of FINNHUB_API_KEY,
    TWELVE_API_KEY, or POLYGON_API_KEY is set.  OANDA is never used as a
    price source.
    """
    from brokers.paper_trading import PaperTradingBroker as _PTB
    from data.real_time_price_engine import RealTimePriceEngine

    syms = [
        x.strip().upper() for x in os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAUUSD,EURUSD,GBPUSD").split(",") if x.strip()
    ]

    # ── Primary: NuclearStreamer WebSocket feed ────────────────────────────────
    has_nuclear_key = any(
        [
            os.getenv("FINNHUB_API_KEY"),
            os.getenv("TWELVE_API_KEY"),
            os.getenv("POLYGON_API_KEY"),
        ]
    )

    if has_nuclear_key:
        try:
            from data_feed import NuclearStreamer

            # NuclearStreamer streams a single symbol (XAUUSD).  For multi-symbol
            # support the REST fallback engine handles the remaining symbols.
            primary_symbol = syms[0] if syms else "XAUUSD"
            streamer = NuclearStreamer(symbol=primary_symbol)

            # Bridge: write each validated tick into the broker price table so
            # paper broker, ws_live, and signal engine all see live prices.
            broker_ref = getattr(s, "broker", None)

            class _PriceEngineBridge:
                async def on_new_price(self, price: float) -> None:
                    if broker_ref is not None and hasattr(broker_ref, "update_market_price"):
                        try:
                            broker_ref.update_market_price(primary_symbol, price)
                        except Exception as _exc:
                            logger.debug("update_market_price error: %s", _exc)

            streamer.subscribe(_PriceEngineBridge())
            # Store on app_state so nuclear_price_bridge and health checks can
            # inspect it; run() is launched as a background task.
            s.nuclear_streamer = streamer
            _t = asyncio.create_task(streamer.run(), name="nuclear_streamer")
            _HELD_TASKS.add(_t)
            _t.add_done_callback(_HELD_TASKS.discard)
            logger.info(
                "init_price_engine: NuclearStreamer started — symbol=%s finnhub=%s twelvedata=%s polygon=%s",
                primary_symbol,
                bool(os.getenv("FINNHUB_API_KEY")),
                bool(os.getenv("TWELVE_API_KEY")),
                bool(os.getenv("POLYGON_API_KEY")),
            )
        except Exception as exc:
            logger.warning(
                "init_price_engine: NuclearStreamer failed to start (non-fatal): %s",
                exc,
            )
    else:
        logger.info(
            "init_price_engine: no streaming API keys set — "
            "NuclearStreamer disabled. Set FINNHUB_API_KEY, TWELVE_API_KEY, "
            "or POLYGON_API_KEY for live WebSocket ticks."
        )

    # ── Fallback: RealTimePriceEngine REST polling ─────────────────────────────
    # Handles symbols not covered by NuclearStreamer and provides the
    # get_status() / get_last_price() interface consumed by api/broker.py.
    # The app's session factory enables durable tick storage: every tick the
    # engine handles (real or simulated — the row records its source) is
    # batch-flushed to the tick_data table instead of living only in memory.
    pe = RealTimePriceEngine(
        {
            "symbols": syms,
            "websocket_url": os.getenv("WS_PRICE_FEED_URL", ""),
            "rest_url": os.getenv("REST_PRICE_FEED_URL", ""),
        },
        session_factory=getattr(s, "db_session_factory", None),
    )
    start_price_engine: Any = pe.start
    await start_price_engine()
    if isinstance(s.broker, _PTB):
        s.broker.set_price_feed(pe)
    return pe


async def init_compliance(s: Any) -> Any:
    from compliance.compliance_manager import ComplianceManager

    return ComplianceManager(session_factory=s.db_session_factory)


async def init_prop_enforcer(s: Any) -> Any:
    """
    Initialise PropEnforcer from prop_firm_mode.json.
    Wires the KillSwitch callback so a breach immediately halts trading.
    """
    from risk.compliance.prop_enforcer import PropEnforcer

    kill_fn = None
    try:
        ks = getattr(s, "kill_switch", None)
        if ks is not None:

            def kill_fn(reason: str) -> None:  # pylint: disable=function-redefined
                ks.activate(reason)
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)

    enforcer = PropEnforcer(kill_switch_fn=kill_fn)
    # Expose on app_state so brokers and signal engine can access it
    s.prop_enforcer = enforcer
    return enforcer


async def init_aml(s: Any) -> bool:
    from compliance.aml import init_aml_gate

    init_aml_gate(session_factory=s.db_session_factory)
    return True


async def init_revenue_ledger(s: Any) -> bool:
    """Wire the creator revenue ledger to the database.

    The three creator ledger tables, the write-through and the reload all
    existed and none of them ran: ``monetization.revenue_split.revenue_engine``
    was constructed with no session factory and nothing assigned one, so every
    write returned immediately and a restart erased every creator balance.
    Without this registration the persistence is a no-op no matter how correct
    it is.
    """
    from monetization.revenue_split import init_revenue_engine

    factory = getattr(s, "db_session_factory", None)
    if factory is None:
        # Not a detail for DEBUG. Without a factory the engine reverts to the
        # in-memory mode this component exists to end, and it does so silently:
        # every write still "succeeds", and the loss only shows up as creator
        # balances that vanished at the next restart.
        logger.error(
            "Creator revenue ledger NOT persisted: no db_session_factory at startup. "
            "Creator sales, balances and payouts will be lost on restart."
        )
        return False

    init_revenue_engine(factory)
    return True


async def init_affiliate_ledger(s: Any) -> bool:
    """Wire the affiliate ledger to the database.

    Until it was wired, `AffiliateManager` kept every affiliate, referral and
    payout in module dictionaries: a restart erased what every affiliate was
    owed, and each worker held its own disjoint copy (F31/F32).
    """
    from monetization.affiliate import init_affiliate_manager

    factory = getattr(s, "db_session_factory", None)
    if factory is None:
        # Not a detail for DEBUG — see init_revenue_ledger. Without a factory
        # the manager reverts to the in-memory mode this component exists to
        # end, and it does so silently.
        logger.error(
            "Affiliate ledger NOT persisted: no db_session_factory at startup. "
            "Affiliate accounts, referrals and commissions will be lost on restart."
        )
        return False

    init_affiliate_manager(factory)
    return True


async def init_strategy_brain(s: Any) -> Any:
    from strategies.base import StrategyConfig
    from strategies.bollinger_bands import BollingerBandsStrategy
    from strategies.ma_crossover import MovingAverageCrossover
    from strategies.macd_strategy import MACDStrategy
    from strategies.rsi_strategy import RSIStrategy
    from strategies.strategy_brain import StrategyBrain

    def _cfg(name: str) -> StrategyConfig:
        return StrategyConfig(name=name, symbol="XAUUSD", timeframe="1h")

    from ml.component_skill import default_ledger

    # Votes are weighted by measured out-of-sample skill over the base rate
    # (ml/component_skill_ledger.json, scripts/measure_component_skill.py),
    # zero until a strategy passes — not by a 50% win-rate prior. The four
    # strategies stay IDLE here: live strategy signals are off until A0 is
    # fixed (MASTER_OUTSTANDING §A18), and none of them has measured skill.
    brain = StrategyBrain(skill_ledger=default_ledger())
    brain.register_strategy(MovingAverageCrossover(_cfg("MA_Crossover")))
    brain.register_strategy(RSIStrategy(_cfg("RSI")))
    brain.register_strategy(MACDStrategy(_cfg("MACD")))
    brain.register_strategy(BollingerBandsStrategy(_cfg("BB")))
    return brain


async def init_secrets_manager(s: Any) -> Any:
    """
    Start the secrets refresh background task.

    Polls Vault or AWS Secrets Manager every SECRETS_REFRESH_INTERVAL_SECONDS
    (default 300 s) and updates in-memory values without a pod restart.
    Falls back to environment variables when no backend is configured.
    """
    from core.secrets_manager import secrets

    # Register JWT rotation callback — updates the auth module's signing key
    @secrets.on_rotation
    async def _on_jwt_rotation(changed_keys: set[str]) -> None:
        if "jwt_secret_key" not in changed_keys:
            return
        new_key = secrets.get("jwt_secret_key")
        if not new_key:
            return
        try:
            import api.auth as _auth

            if hasattr(_auth, "reload_jwt_secret"):
                _auth.reload_jwt_secret(new_key)
                logger.info("SecretsManager: JWT secret rotated and reloaded")
        except Exception as exc:
            logger.warning("SecretsManager: JWT rotation callback failed: %s", exc)

    # Register DB URL rotation callback
    @secrets.on_rotation
    async def _on_db_rotation(changed_keys: set[str]) -> None:
        if "database_url" not in changed_keys and "db_password" not in changed_keys:
            return
        logger.warning(
            "SecretsManager: DB credentials rotated — existing connections will be recycled on next checkout"
        )
        try:
            if s.db_engine:
                s.db_engine.dispose()
                logger.info("SecretsManager: DB engine disposed for credential rotation")
        except Exception as exc:
            logger.warning("SecretsManager: DB engine dispose failed: %s", exc)

    task = asyncio.create_task(secrets.refresh_loop(), name="secrets_refresh")
    s.background_tasks.append(task)
    logger.info(
        "SecretsManager started (backend=%s interval=%.0fs)",
        os.getenv("SECRETS_BACKEND", "env"),
        float(os.getenv("SECRETS_REFRESH_INTERVAL_SECONDS", "300")),
    )
    return secrets


async def init_performance_monitor(s: Any) -> Any:
    """
    Start the ML model performance monitor background task.

    Compares the rolling P&L of the newly promoted model against the previous
    version over a configurable window.  Auto-reverts if the new model
    underperforms by more than ML_MONITOR_ROLLBACK_THRESH (default 20%).
    """
    from ml.performance_monitor import get_monitor

    monitor = get_monitor()
    task = asyncio.create_task(monitor.run(), name="ml_performance_monitor")
    s.background_tasks.append(task)
    logger.info("ML ModelPerformanceMonitor started (background task)")
    return monitor


async def init_outbox_relay(s: Any) -> Any:
    """
    Start the OutboxRelay background task.

    The relay polls outbox_events every OUTBOX_RELAY_INTERVAL_SECONDS and
    publishes unpublished rows to Redis pub/sub.  This guarantees at-least-once
    delivery of critical compliance events (kill switch, AML block, order fill)
    even when Redis was temporarily unavailable at the time of the state change.
    """
    from core.outbox import get_relay

    relay = get_relay()
    task = asyncio.create_task(relay.run(), name="outbox_relay")
    s.background_tasks.append(task)
    logger.info("OutboxRelay started (background task)")
    return relay


# ── Late-bound startup hooks ──────────────────────────────────────────────────
# `core` is the composition root and sits above every feature package, but the
# package register does not allow it to import `finance` (see
# package_register.toml). That rule is right: a layer that may import anything
# is not a layer, and the one edge it named was the wiring for the continuous
# broker/internal reconciliation loop.
#
# Rather than exempting that edge, `finance` registers its own startup hook here
# at import time and core calls whatever is registered. Core names the
# *capability* ("a financial integrity loop") and never the package, so the
# dependency points the way the register says it should: finance → core.
#
# The hook is registered by `finance/__init__.py`, which core reaches through
# the broker's and API's imports of finance at normal startup. Calling
# `register_startup_hook` is idempotent per name.
_STARTUP_HOOKS: dict[str, Callable[..., Any]] = {}


def register_startup_hook(name: str, factory: Callable[..., Any]) -> None:
    """Register an ``async def factory(app_state)`` under *name*.

    Idempotent: registering the same name twice keeps the last registration, so
    a module that is imported through several paths cannot grow a duplicate
    component.
    """
    if not callable(factory):
        raise TypeError(f"startup hook {name!r} must be callable")
    _STARTUP_HOOKS[name] = factory


def registered_startup_hooks() -> dict[str, Callable[..., Any]]:
    """Return a copy of the registered hooks (name -> factory)."""
    return dict(_STARTUP_HOOKS)


def _startup_hook(name: str) -> Callable[..., Any]:
    """Resolve a late-bound hook, or fail closed if nothing registered it.

    Returns a factory that raises rather than a silent no-op: a missing
    financial-integrity loop must be visible in the startup table, not inferred
    from its absence. The component is registered `required=False`, so raising
    here records a failure and lets the rest of startup proceed — which is the
    same posture the old direct import had when reconciliation was unavailable.
    """
    factory = _STARTUP_HOOKS.get(name)
    if factory is not None:
        return factory

    # Raise HERE rather than returning a coroutine that raises when awaited.
    # A coroutine that fails later would be wrapped in a task by
    # asyncio.create_task, the component would register successfully, and the
    # RuntimeError would surface only as "Task exception was never retrieved"
    # on stderr — which is precisely the silent absence this mechanism exists
    # to prevent. Raising eagerly puts the failure in the startup table.
    raise RuntimeError(
        f"startup hook {name!r} was never registered. The package that owns it "
        f"(see package_register.toml) must register it at import time."
    )


async def init_financial_integrity_loop(s: Any) -> Any:
    """Start the late-bound financial integrity loop for this process.

    Today the registered implementation is the broker/internal reconciliation
    service: each cycle records a broker snapshot and compares it against the
    risk manager's equity/balance figures using Decimal arithmetic with a
    tolerance. Discrepancies are logged at ERROR and left unresolved for
    operator action — the loop never auto-resolves financial discrepancies.

    Core owns the *schedule* (one background task on app_state, the same as
    every other loop here) and the owner package owns the *behaviour*, so this
    function contains no finance-specific logic.
    """
    import asyncio as _asyncio

    factory = _startup_hook("financial_integrity_loop")
    stop_event = _asyncio.Event()
    task = _asyncio.create_task(
        factory(s, stop_event=stop_event),
        name="financial_integrity_loop",
    )
    s.background_tasks.append(task)
    logger.info("Financial integrity loop started (owner-registered factory)")
    return task


async def init_event_store(s: Any) -> Any:
    from events.event_store import get_event_store

    es = get_event_store()
    start_event_store: Any = es.start
    await start_event_store()
    return es


async def init_position_manager(s: Any) -> Any:
    """
    Wire the module-level PositionManager singleton with a Redis client and
    restore any open positions that were persisted before the last restart.

    This closes the crash-recovery gap: without this call, a process restart
    with an open position leaves the in-memory state empty, risking duplicate
    entries or missed stop-losses on the existing position.

    Depends on 'cache' so Redis is available before we attempt to connect.
    Falls back gracefully when Redis is unreachable — positions start empty
    and a warning is logged so the operator knows to reconcile manually.
    """
    from execution.position_manager import position_manager as _pm

    # Wire a Redis async client if available.
    # Only warn when REDIS_URL is explicitly configured but unreachable —
    # absence of REDIS_URL in dev is expected and non-actionable.
    _redis_url_explicit = bool(os.getenv("REDIS_URL", "").strip())
    try:
        import redis.asyncio as aioredis  # pylint: disable=no-name-in-module

        from cache.redis_client import redis_url_for_clients
        from redis_url import redis_url_with_password

        # F-33: one source for the URL. With none configured, say so rather than
        # dialling loopback: `_redis_url_explicit` is False here, so the handler
        # below takes the "expected in dev" branch and the operator is not warned
        # about a misconfiguration they do not have.
        redis_url = redis_url_for_clients()
        if not redis_url:
            raise RuntimeError("REDIS_URL is not configured")

        def _new_async_client() -> Any:
            """A client bound to the loop that will use it.

            `position_manager` is a process-global singleton and this wiring runs
            during one loop's startup, but the loop that later calls the store is
            not necessarily the same one — a reload, a restarted worker, or a second
            loop in a thread. A `redis.asyncio` client created here carries
            connections bound to *this* loop, so reusing it from another raises
            "got Future attached to a different loop", which the trade executor
            turns into "Cannot verify prior order outcomes; replacement order
            refused" — and then refuses every order after it. Passing the factory
            lets the store re-derive a client for whichever loop is running, so the
            fail-closed refusal stays for genuine journal failures and stops being
            triggered by a loop change. Measured in the full suite: 11 failures in
            `tests/unit/test_crash_recovery.py` from exactly this.
            """
            return aioredis.from_url(
                redis_url_with_password(redis_url), decode_responses=False, socket_connect_timeout=2
            )

        redis_client = _new_async_client()
        # Inject the Redis store into the existing singleton
        from execution.redis_state import AsyncRedisStateStore

        _pm._redis = redis_client
        _pm._redis_store = AsyncRedisStateStore(redis_client, client_factory=_new_async_client)
        logger.info("PositionManager: Redis client wired (%s)", redact_url(redis_url))
    except Exception as exc:
        if _redis_url_explicit:
            logger.warning(
                "PositionManager: could not wire Redis client (%s) — "
                "positions will not survive restarts. Check REDIS_URL.",
                exc,
            )
        else:
            logger.info(
                "PositionManager: Redis not configured — position state is in-memory only "
                "(will not survive restarts). Set REDIS_URL to enable persistence."
            )

    # Restore open positions from the previous session.
    # A Timeout/ConnectionError here means Redis is not running — expected in dev.
    try:
        # Pass the broker so restored state is reconciled against what is
        # actually open. Without it Redis is authoritative, which resurrects
        # positions closed while this process was down and leaves positions
        # opened while it was down unmanaged.
        # See docs/HARDENING_BACKLOG.md S7-03.
        restored = await _pm.restore_from_redis(broker=getattr(s, "broker", None))
        if restored:
            logger.info("PositionManager: restored %d open position(s) from Redis on startup", restored)
        else:
            logger.info("PositionManager: no open positions to restore from Redis")
    except Exception as exc:
        if _redis_url_explicit:
            logger.warning(
                "PositionManager: restore_from_redis() failed at startup (%s) — "
                "starting with empty position state. Reconcile open positions manually.",
                exc,
            )
        else:
            logger.info(
                "PositionManager: restore_from_redis() skipped (Redis not configured) — "
                "starting with empty position state."
            )

    return _pm


async def init_position_tracker(s: Any) -> Any:
    from execution.position_tracker import PositionTracker

    return PositionTracker()


async def init_trade_executor(s: Any) -> Any:
    from execution.trade_executor import TradeExecutor

    # Share the PositionManager's Redis store so order intents are journalled
    # before submission. Without it, a crash between the broker ack and
    # add_position leaves a live position nothing local ever recorded — see
    # docs/HARDENING_BACKLOG.md S7-02. None in dev/paper, which may operate
    # without journalling; configured live broker mode fails closed if no
    # durable intent journal is available.
    state_store = None
    try:
        from execution.position_manager import position_manager as _pm

        state_store = getattr(_pm, "_redis_store", None)
    except Exception as exc:
        logger.warning("TradeExecutor: could not resolve the order-intent store: %s", exc)

    return TradeExecutor(
        broker=s.broker,
        risk_manager=s.risk_manager,
        position_tracker=s.position_tracker,
        state_store=state_store,
    )


async def init_hopefx_brain(s: Any) -> Any:
    """
    Initialise the canonical HOPEFXBrain (async loop, regime-aware).

    Uses brain.brain.HOPEFXBrain which has start() + dominate() for the
    continuous async decision loop. brain.hopefx_brain.HOPEFXBrain is a
    per-bar synchronous helper used by the MCC and should not be used here.
    """
    from brain.brain import HOPEFXBrain

    b = HOPEFXBrain(config={"max_decision_history": 1000, "regime_check_interval": 60, "circuit_breaker_threshold": 5})

    broker = getattr(s, "broker", None)
    price_engine = getattr(s, "price_engine", None)
    risk_manager = getattr(s, "risk_manager", None)
    strategy_manager = getattr(s, "strategy_brain", None)
    alert_engine = getattr(s, "alert_engine", None)
    position_tracker = getattr(s, "position_tracker", None)
    trade_executor = getattr(s, "trade_executor", None)

    inject_components: Any = b.inject_components
    inject_components(
        price_engine=price_engine,
        risk_manager=risk_manager,
        broker=broker,
        strategy_manager=strategy_manager,
        notification_manager=alert_engine,
        position_tracker=position_tracker,
        trade_executor=trade_executor,
    )

    start_brain: Any = b.start
    await start_brain()
    dominate: Any = b.dominate
    # The trading brain used to be a fire-and-forget task with no reference: the one
    # loop that makes every decision in the app could be garbage collected — or die of
    # any exception — with nothing logged and `logger.info("dominate() loop running")`
    # already printed above it. spawn() holds it and reports the death at ERROR.
    spawn(dominate(), name="hopefx-brain", require_loop=True)
    logger.info("HOPEFXBrain: started — dominate() loop running")
    return b


async def init_wallet(s: Any) -> Any:
    from payments.wallet import WalletManager

    wallet_manager_factory: Any = WalletManager
    return wallet_manager_factory(session_factory=s.db_session_factory)


async def init_social(s: Any) -> bool:
    from social import copy_trading_engine, leaderboard_manager, marketplace

    # Inject the live broker so copy trades actually place orders.
    # init_broker() must have run before init_social() in the startup sequence.
    broker = getattr(s, "broker", None)
    if broker is not None:
        copy_trading_engine.set_broker(broker)
    else:
        import logging as _logging

        _logging.getLogger(__name__).warning(
            "init_social: s.broker is None — copy trading will be in broker_offline mode. "
            "Ensure init_broker() runs before init_social() in the startup sequence."
        )

    s.copy_trading_engine = copy_trading_engine
    s.marketplace = marketplace
    s.leaderboard_manager = leaderboard_manager
    return True


async def init_regime_router(s: Any) -> Any:
    from strategies.manager import StrategyManager
    from strategies.regime_router import RegimeRouter

    sm = s.strategy_brain or StrategyManager(preload_defaults=True)
    return RegimeRouter(sm)


async def init_macro_store(s: Any) -> Any:
    """
    Bootstrap the MacroStore at startup using FRED as the primary source.

    Strategy (in priority order):
      1. MacroStoreBridge fetches all 9 FRED series concurrently and injects
         them directly into ml.macro_store._series.  This replaces the old
         yfinance-based macro_bootstrap CSV pipeline.
      2. If FRED is unavailable (no network, rate-limited, key missing), the
         bridge falls back to the CSV files in data/macro/ via the original
         ml.macro_bootstrap.load_into_store() path.
      3. WGC gold demand series are fetched via wgc_feed.fetch_and_inject()
         and merged into the store.  WGCFeed uses its own three/four-source
         fallback chain (JSON API → CSV download → yfinance proxy / World Bank
         CB proxy → stale cache) so this step is always attempted regardless
         of FRED availability.

    The bridge also starts a daily refresh loop at 18:00 UTC so the store
    always has fresh values before the London session.

    The MacroStore singleton is attached to app_state so signal_engine can
    call macro_store.align_to_hourly(ohlcv_df) exactly as before.
    """
    from api.admin import log_activity
    from ml.macro_store import macro_store

    # ── Primary: FRED via MacroStoreBridge (accessed through orchestrator) ──
    # Architecture rule: never import data_layer sub-modules directly.
    # The orchestrator is the single entry point for all data layer components.
    fred_loaded = 0
    # In dev/CI environments without FRED keys the bridge will time out on
    # every retry.  Cap the total wait so startup is not blocked for >60s.
    _bridge_timeout = float(os.getenv("MACRO_BRIDGE_TOTAL_TIMEOUT_S", "30.0"))
    try:
        from data_layer.orchestrator import orchestrator

        macro_store_bridge = orchestrator._macro_bridge

        await asyncio.wait_for(macro_store_bridge.start(), timeout=_bridge_timeout)
        fred_loaded = macro_store_bridge._series_loaded
        s.macro_store_bridge = macro_store_bridge
        logger.info(
            "MacroStoreBridge: %d/%d FRED series loaded into MacroStore",
            fred_loaded,
            9,
        )
    except TimeoutError:
        logger.warning(
            "MacroStoreBridge: timed out after %.0fs — falling back to CSV bootstrap",
            _bridge_timeout,
        )
    except Exception as exc:
        logger.warning(
            "MacroStoreBridge unavailable (%s) — falling back to CSV bootstrap",
            exc,
        )

    # ── Fallback: CSV bootstrap (original yfinance path) ────────────────────
    # Runs if FRED loaded fewer than 3 series (partial failure) or errored.
    if fred_loaded < 3:
        try:
            from ml.macro_bootstrap import bootstrap, load_into_store

            n_written = await asyncio.get_running_loop().run_in_executor(None, bootstrap, False)
            n_loaded = load_into_store(macro_store)
            logger.info(
                "MacroStore CSV fallback: %d series written, %d loaded",
                n_written,
                n_loaded,
            )
        except Exception as exc:
            logger.warning("MacroStore CSV fallback also failed: %s", exc)

    # ── WGC gold demand series ───────────────────────────────────────────────
    # Fetched independently of FRED — WGCFeed has its own fallback chain
    # (JSON API → CSV download → yfinance ETF proxy / World Bank CB proxy →
    # stale local cache) so this block is resilient to network failures.
    # Series injected: wgc_total_demand, wgc_investment, wgc_central_bank,
    #                  wgc_jewellery, wgc_etf_flow (and proxy variants).
    wgc_injected = 0
    _wgc_timeout = float(os.getenv("WGC_STARTUP_TIMEOUT_S", "20.0"))
    try:
        from data_layer.feeds.macro.wgc import wgc_feed

        wgc_status = await asyncio.wait_for(wgc_feed.fetch_and_inject(), timeout=_wgc_timeout)
        wgc_injected = wgc_status.get("series_injected", 0)
        logger.info(
            "WGC: %d series injected into MacroStore (fetched: %s)",
            wgc_injected,
            wgc_status.get("series_fetched", []),
        )
    except TimeoutError:
        logger.warning(
            "WGC startup download timed out after %.0fs — gold demand series unavailable",
            _wgc_timeout,
        )
    except Exception as exc:
        logger.warning("WGC startup download failed (%s) — gold demand series unavailable", exc)

    # Attach to app_state
    s.macro_store = macro_store

    n_in_store = len(getattr(macro_store, "_series", {}))
    log_activity(
        f"MacroStore initialised — {n_in_store} series loaded "
        f"({'FRED' if fred_loaded >= 3 else 'CSV fallback'}), "
        f"WGC gold demand: {wgc_injected} series, "
        "daily refresh scheduled at 18:00 UTC",
    )
    return macro_store


# ml:model:status is read by three health surfaces. It was published once, at
# startup, with ex=3600 and no refresh anywhere in the codebase — so it expired
# after an hour of uptime and every reader fell to "unknown" until the next
# restart. The TTL is now several times the refresh interval, so one missed
# refresh (a transient Redis blip) does not blank it.
_ML_STATUS_TTL = int(os.getenv("ML_STATUS_TTL_SECONDS", "900"))
_ML_STATUS_REFRESH = int(os.getenv("ML_STATUS_REFRESH_SECONDS", "300"))


async def _republish_ml_status(engine: Any) -> None:
    """Keep ml:model:status fresh for as long as the process runs."""
    import json as _json

    from cache.redis_client import get_redis as _get_redis

    while True:
        await asyncio.sleep(_ML_STATUS_REFRESH)
        try:
            rc = await _get_redis()
            if rc is None:
                continue
            health = engine.health()
            await rc.set(
                "ml:model:status",
                _json.dumps(
                    {
                        "model_available": health.get("model_available", False),
                        "model_version": health.get("model_version", "none"),
                        "calibrator": health.get("calibrator_available", False),
                        "online_learning": health.get("online_learning_enabled", False),
                    }
                ),
                ex=_ML_STATUS_TTL,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("ml:model:status refresh failed (non-fatal): %s", exc)


async def init_inference_engine(s: Any) -> Any:
    """
    Eagerly initialise the InferenceEngine singleton at startup.

    Calling get_inference_engine() here forces the module-level singleton to
    be created and its lazy loaders to warm up (predictor, calibrator).  This
    eliminates cold-start latency on the first /api/ml/predict call and makes
    /api/ml/health report real counters from the moment the server is ready.

    Dependencies: macro_store and mtf_store must be registered first so the
    engine's _get_macro_df() and _get_mtf_df() helpers find populated stores.

    Best-effort — a missing model file or import error is logged but never
    blocks startup.
    """
    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    try:
        from ml.inference_engine import get_inference_engine

        engine = get_inference_engine()
        # Warm up the predictor and calibrator lazy loaders
        warmable_engine: Any = engine
        warmable_engine._get_predictor()
        warmable_engine._load_calibrator()

        health = engine.health()
        s.inference_engine = engine

        log_activity(
            f"InferenceEngine initialised — "
            f"model_available={health['model_available']} "
            f"model_version={health['model_version']} "
            f"calibrator={health['calibrator_available']} "
            f"online_learning={health['online_learning_enabled']} "
            f"mtf_fusion={health['mtf_fusion_enabled']}"
        )

        # Publish ML status to Redis so health probes and superadmin can read it.
        try:
            import json as _json
            from cache.redis_client import get_redis as _get_redis

            _rc = await _get_redis()
            if _rc is not None:
                _payload = _json.dumps(
                    {
                        "model_available": health.get("model_available", False),
                        "model_version": health.get("model_version", "none"),
                        "calibrator": health.get("calibrator_available", False),
                        "online_learning": health.get("online_learning_enabled", False),
                    }
                )
                # TTL deliberately generous relative to the refresh interval
                # below, so a single missed refresh does not blank the key.
                await _rc.set("ml:model:status", _payload, ex=_ML_STATUS_TTL)
                logger.debug("ml:model:status published to Redis")
            else:
                logger.warning(
                    "ml:model:status not published — the async Redis client is unavailable. "
                    "Health pages reading this key will fall back to a live predictor check."
                )
        except Exception as _ml_redis_exc:
            logger.debug("ML status Redis publish failed (non-fatal): %s", _ml_redis_exc)

        # Keep it fresh. Without this the key expires and every health surface
        # that reads it reports "unknown" for the rest of the process's life.
        _refresher = asyncio.create_task(_republish_ml_status(engine), name="ml_status_refresh")
        s.background_tasks.append(_refresher)

        return engine
    except Exception as exc:
        logger.warning("InferenceEngine init failed (non-fatal): %s", exc)
        return None


async def init_mtf_store(s: Any) -> Any:
    """
    Bootstrap the MTFFusionStore at startup.

    Loads H4 and D1 OHLCV from DataScheduler CSVs (or yfinance fallback),
    computes regime features, and attaches the store to app_state so the
    signal engine can call mtf_store.align_to_h1(ohlcv_df) at inference time.

    Gate: only wired when FEATURE_MTF_FUSION=true (default: true).
    OOS accuracy must remain ≥ 65% after adding MTF features.
    """
    from api.admin import log_activity
    from config.feature_flags import flags

    if not getattr(flags, "MTF_FUSION", True):
        logger.info("MTFFusionStore: disabled by FEATURE_MTF_FUSION=false")
        return None

    try:
        from research.pipeline.mtf_fusion import MTFFusionStore

        symbol = os.getenv("DATA_SYMBOL", "XAU_USD")
        data_dir = os.getenv("DATA_DIR", "data")
        store = MTFFusionStore(symbol=symbol, data_dir=data_dir)
        await store.bootstrap()
        s.mtf_store = store
        log_activity(
            f"MTFFusionStore bootstrapped — ready={store.is_ready}",
        )
        return store
    except Exception as exc:
        logger.warning("MTFFusionStore init failed (non-fatal): %s", exc)
        return None


def _is_feature_enabled(flag_name: str, default: bool = False) -> bool:
    """
    Return the value of a feature flag from config.feature_flags.

    Returns ``default`` when the flags module is unavailable — callers treat
    unavailability as disabled (safe default for optional ML phases).
    """
    try:
        from config.feature_flags import flags

        return bool(getattr(flags, flag_name, default))
    except Exception as _exc:
        logger.debug("_get_feature_flag(%s): flags unavailable, using default=%s: %s", flag_name, default, _exc)
        return default


def _get_log_activity() -> Callable[[str], None]:
    """Return log_activity from api.admin, falling back to logger.info."""
    try:
        from api.admin import log_activity

        return cast(Callable[[str], None], log_activity)
    except Exception as _exc:
        logger.debug("_get_log_activity: api.admin unavailable, using logger.info: %s", _exc)
        return logger.info


async def init_anomaly_store(s: Any) -> Any:
    """
    Bootstrap the AnomalyWeightStore at startup (Phase 2).

    Creates the IF+LOF ensemble anomaly detector and attaches it to app_state.
    The signal engine reads it via _get_anomaly_store() on each tick.

    Gate: only wired when FEATURE_ANOMALY_WEIGHTING=true.
    Enable after 30-day OANDA paper trading run completes.
    """
    if not _is_feature_enabled("ANOMALY_WEIGHTING"):
        logger.info("AnomalyWeightStore: disabled by FEATURE_ANOMALY_WEIGHTING=false")
        return None

    log_activity = _get_log_activity()
    try:
        from research.pipeline.anomaly import AnomalyWeightStore

        store = AnomalyWeightStore(
            window_size=int(os.getenv("ANOMALY_WINDOW_SIZE", "500")),
            refit_every=int(os.getenv("ANOMALY_REFIT_EVERY", "50")),
            contamination=float(os.getenv("ANOMALY_CONTAMINATION", "0.02")),
            down_weight_factor=float(os.getenv("ANOMALY_DOWN_WEIGHT", "0.5")),
            use_lof=os.getenv("ANOMALY_USE_LOF", "true").lower() == "true",
            persist_path=os.getenv("ANOMALY_STORE_PATH", "ml/saved_models/anomaly_weight_store.pkl"),
        )
        import core.signal_engine as _se

        _se._anomaly_store = store
        s.anomaly_store = store
        log_activity(
            f"AnomalyWeightStore initialised (Phase 2) — "
            f"window={store.window_size} refit_every={store.refit_every} "
            f"warm_start={store._fitted}",
        )
        return store
    except Exception as exc:
        logger.warning("AnomalyWeightStore init failed (non-fatal): %s", exc)
        return None


async def init_online_learner_store(s: Any) -> Any:
    """
    Bootstrap the OnlineLearnerStore at startup (Phase 3).

    Creates the IncrementalXGBoost + ADWIN drift detector and attaches it to
    app_state.  The signal engine reads it via _get_online_learner_store().

    Gate: only wired when FEATURE_ONLINE_LEARNING=true.
    Enable after 90-day OANDA paper run with >= 500 fills.
    """
    if not _is_feature_enabled("ONLINE_LEARNING"):
        logger.info("OnlineLearnerStore: disabled by FEATURE_ONLINE_LEARNING=false")
        return None

    log_activity = _get_log_activity()
    try:
        from research.pipeline.online_learning import OnlineLearnerStore

        primary_w = float(os.getenv("ONLINE_PRIMARY_WEIGHT", "0.7"))
        online_w = float(os.getenv("ONLINE_ONLINE_WEIGHT", "0.3"))
        store = OnlineLearnerStore(
            primary_weight=primary_w,
            online_weight=online_w,
            min_fills=int(os.getenv("ONLINE_MIN_FILLS", "20")),
            buffer_size=int(os.getenv("ONLINE_BUFFER_SIZE", "500")),
            adaptive_weights=os.getenv("ONLINE_ADAPTIVE_WEIGHTS", "true").lower() == "true",
            use_adwin=os.getenv("ONLINE_USE_ADWIN", "true").lower() == "true",
            persist_path=os.getenv("ONLINE_LEARNER_PATH", "ml/saved_models/online_learner.pkl"),
        )
        import core.signal_engine as _se

        _se._online_learner_store = store
        s.online_learner_store = store
        log_activity(
            f"OnlineLearnerStore initialised (Phase 3) — "
            f"blend=[{primary_w:.1f}/{online_w:.1f}] "
            f"min_fills={store.min_fills} warm_start={store._ready}",
        )
        return store
    except Exception as exc:
        logger.warning("OnlineLearnerStore init failed (non-fatal): %s", exc)
        return None


async def init_deep_ensemble_store(s: Any) -> Any:
    """
    Bootstrap the DeepEnsembleStore at startup (Phase 4).

    Loads the trained DeepPredictor from disk, validates OOS gates, and
    attaches the store to app_state.  The signal engine reads it via
    _get_deep_ensemble_store().

    Gate: only wired when FEATURE_DEEP_ENSEMBLE=true AND the model file
    exists AND OOS accuracy >= 70% AND p-value < 0.001.
    """
    if not _is_feature_enabled("DEEP_ENSEMBLE"):
        logger.info("DeepEnsembleStore: disabled by FEATURE_DEEP_ENSEMBLE=false")
        return None

    log_activity = _get_log_activity()
    try:
        from research.pipeline.models_ensemble import DeepEnsembleStore

        scaler_path = os.getenv("DEEP_ENSEMBLE_SCALER_PATH", DeepEnsembleStore.DEFAULT_SCALER_PATH)
        store = DeepEnsembleStore(
            model_path=os.getenv("DEEP_ENSEMBLE_MODEL_PATH", DeepEnsembleStore.DEFAULT_MODEL_PATH),
            meta_path=os.getenv("DEEP_ENSEMBLE_META_PATH", DeepEnsembleStore.DEFAULT_META_PATH),
            oos_accuracy_gate=float(os.getenv("DEEP_ENSEMBLE_OOS_GATE", "0.70")),
            p_value_gate=float(os.getenv("DEEP_ENSEMBLE_PVAL_GATE", "0.001")),
            deep_weight=float(os.getenv("DEEP_ENSEMBLE_WEIGHT", "0.20")),
            seq_len=int(os.getenv("DEEP_ENSEMBLE_SEQ_LEN", "60")),
            scaler_path=scaler_path if Path(scaler_path).exists() else None,
        )
        activated = store.load()
        if activated:
            import core.signal_engine as _se

            _se._deep_ensemble_store = store
            s.deep_ensemble_store = store
            log_activity(
                f"DeepEnsembleStore active (Phase 4) — "
                f"OOS={store.oos_accuracy:.1%} p={store.p_value:.4f} "
                f"weight={store.deep_weight:.2f}",
            )
        else:
            log_activity(f"DeepEnsembleStore inactive (Phase 4) — {store._gate_failure_reason}")
        return store if activated else None
    except Exception as exc:
        logger.warning("DeepEnsembleStore init failed (non-fatal): %s", exc)
        return None


async def init_signal_engine(s: Any) -> Any:
    from api.admin import log_activity
    from core.signal_engine import run_signal_engine, _ML_AVAILABLE

    # Pre-flight: warn loudly if ML package is missing so operators see it in
    # startup logs rather than discovering degraded signals silently at runtime.
    if not _ML_AVAILABLE:
        logger.warning(
            "[STARTUP] ML package unavailable — signal engine will run WITHOUT ML "
            "probability enrichment.  Signals are still generated from StrategyBrain "
            "but model_version will be reported as 'none'.  "
            "Fix: ensure ml/ package imports cleanly (check PyTorch, scikit-learn, etc.)."
        )

    t = asyncio.create_task(run_signal_engine(s))
    s.background_tasks.append(t)
    # Expose the task handle on app_state so health checks and MCC can reference it
    s.signal_engine = t
    log_activity("Signal engine started")

    # Post a startup alert to Discord so the community knows the engine is live.
    # Best-effort — a missing webhook URL or network error must not block startup.
    try:
        from notifications.discord_bot import discord_signal_bot

        broker_type = os.getenv("BROKER_TYPE", "paper")
        env_label = os.getenv("APP_ENV", "development")
        spawn(
            discord_signal_bot.post_alert(
                message=(
                    f"**HOPEFX Signal Engine Online** — `{env_label}` environment\n"
                    f"Broker: `{broker_type}` | Auto-trade: `{os.getenv('SIGNAL_ENGINE_AUTO_TRADE', 'false')}`\n"
                    "Monitoring XAUUSD for consensus signals. Posts will appear here automatically."
                ),
                level="info",
                details={
                    "Symbols": os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAUUSD"),
                    "Interval": f"{os.getenv('SIGNAL_ENGINE_INTERVAL', '300')}s",
                    "Model": "advanced_oos.dc7454d8b0ca.pkl (clean-OOS acc 0.534, "
                    "below the 0.5578 always-up baseline; Sharpe gate NOT met)",
                },
            ),
            name="discord_startup_alert",
        )
    except Exception as _disc_exc:
        logger.debug("Discord startup alert skipped: %s", _disc_exc)

    return t


async def init_reconciler(s: Any) -> Any:
    from api.admin import log_activity
    from core.position_reconciler import PositionReconciler

    interval = int(os.getenv("RECONCILER_INTERVAL_SECONDS", "30"))
    r = PositionReconciler(
        session_factory=s.db_session_factory,
        broker=getattr(s, "broker", None),
        risk_manager=getattr(s, "risk_manager", None),
        ws_manager=getattr(s, "ws_manager", None),
        interval_seconds=interval,
    )
    # Exposed on app state so the awareness watcher can read orphan state without a
    # second copy of the check. Set before start so an early cycle is visible.
    s.position_reconciler = r
    await r.start()
    log_activity("Position reconciler started")
    return r


async def init_telegram_bot(s: Any) -> Any:
    from notifications.telegram_bot import init_telegram_bot

    bot: Any = init_telegram_bot(s)
    if bot:
        start_bot: Any = bot.start
        t = asyncio.create_task(start_bot())
        s.background_tasks.append(t)
        s.telegram_bot = bot
    return bot


async def init_mobile(s: Any, app: Any) -> Any:
    """Start mobile push notifications.

    This factory used to mount ``mobile/api.py::MobileAPIServer`` at
    ``/api/mobile``. That server's order route called ``broker.place_order``
    around every gate and was retired by the owner on 2026-12-07; the mount
    went with it. Mobile REST lives on the ``api/mobile.py`` router and on
    ``mobile/api_v2.py`` at ``/mobile`` (core/router_registry.py), whose
    ``POST /mobile/api/v2/orders`` is the one mobile order entry.
    """
    from mobile.push_notifications import PushNotificationManager

    s.push_notifications = PushNotificationManager()
    return s.push_notifications


async def init_hyperopt(s: Any, app: Any) -> bool:
    """Confirm the hyperopt router is mounted; do not mount a second copy.

    This factory used to call `app.include_router(create_hyperopt_router())`,
    which mounts the router's own `/hyperopt` prefix at the application root.
    That is *after* `core/page_routes.py` installed its `/{full_path:path}` SPA
    catch-all — and Starlette matches the first route that fits, so the
    catch-all wins, decides the path is server-owned (it is in the route
    table), and answers

        {"detail": "No route for GET /hyperopt/strategies"}

    while the OpenAPI schema still advertised those four paths. Measured on a
    running dev server: `GET /hyperopt/strategies` 404, `GET
    /api/hyperopt/strategies` 403 from the router's own `professional` gate.
    The mechanism is FastAPI, not HOPEFX: a 5-line repro that includes a
    router after a catch-all returns the catch-all's body and lists the path
    in its schema.

    `app.py` includes the same router at `/api/hyperopt` while the module is
    imported — before the catch-all — so that is the reachable surface and it
    is the only one. Mounting again from startup cannot produce a third, so
    this factory verifies and reports instead of duplicating. Returning False
    marks the component failed, which is what a missing hyperopt router should
    look like; returning True while mounting nothing reachable is how the dead
    paths survived review.
    """
    from backtesting.hyperopt import create_hyperopt_router  # noqa: F401  (import proves the dependency loads)

    routes = getattr(app, "routes", None)
    if not isinstance(routes, list | tuple):
        logger.warning("Hyperopt: app exposes no route table — cannot confirm the router is mounted")
        return False
    # `iter_api_routes` rather than a flat walk: on this Starlette version
    # `app.routes` holds opaque `_IncludedRouter` wrappers, so reading `.path`
    # off each entry finds almost nothing and every check built on it passes
    # vacuously. This is the same trap `core/router_registry.py` documents.
    from core.router_registry import iter_api_routes

    registered = {route.path for route in iter_api_routes(routes)}
    if "/api/hyperopt/run" in registered:
        return True
    logger.error(
        "Hyperopt router is not mounted at /api/hyperopt; app.py's include_router() "
        "did not run, so the endpoints are unreachable and must not be advertised"
    )
    return False


# ── Feature-flagged factories ─────────────────────────────────────────────────


async def init_research(s: Any, app: Any, flags: Any) -> Any:
    if not flags.RESEARCH_MODULE:
        return None
    from research import ResearchNotebookEngine, create_research_router

    e = ResearchNotebookEngine()
    app.include_router(create_research_router(e))
    return e


async def init_explainability(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate AIExplainer and attach to app_state.

    Router registration is handled by router_registry.py (EXPLAINABILITY flag).
    This factory only creates the engine so other components can reference it
    via app_state.explainer.
    """
    if not flags.EXPLAINABILITY:
        return None
    try:
        from explainability import AIExplainer

        e = AIExplainer()
        s.explainer = e
        logger.info("AIExplainer initialised")
        return e
    except Exception as exc:
        logger.warning("AIExplainer init failed (non-fatal): %s", exc)
        return None


async def init_transparency(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate ExecutionTransparencyEngine and attach to app_state.

    Router registration is handled by router_registry.py (TRANSPARENCY_REPORTS flag).
    """
    if not flags.TRANSPARENCY_REPORTS:
        return None
    try:
        from transparency import ExecutionTransparencyEngine

        e = ExecutionTransparencyEngine()
        s.transparency_engine = e
        logger.info("ExecutionTransparencyEngine initialised")
        return e
    except Exception as exc:
        logger.warning("ExecutionTransparencyEngine init failed (non-fatal): %s", exc)
        return None


async def init_teams(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate TeamManager and attach to app_state.

    Router registration is handled by router_registry.py (TEAMS_MODULE flag).
    """
    if not flags.TEAMS_MODULE:
        return None
    try:
        from teams import TeamManager

        tm = TeamManager()
        s.teams_manager = tm
        logger.info("TeamManager initialised")
        return tm
    except Exception as exc:
        logger.warning("TeamManager init failed (non-fatal): %s", exc)
        return None


async def init_nocode(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate NoCodeStrategyBuilder and attach to app_state.

    Router registration is handled by router_registry.py (NOCODE_BUILDER flag).
    """
    if not flags.NOCODE_BUILDER:
        return None
    try:
        from nocode import NoCodeStrategyBuilder

        nb = NoCodeStrategyBuilder()
        s.nocode_builder = nb
        logger.info("NoCodeStrategyBuilder initialised")
        return nb
    except Exception as exc:
        logger.warning("NoCodeStrategyBuilder init failed (non-fatal): %s", exc)
        return None


async def init_replay(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate ChartReplayEngine and attach to app_state.

    Router registration is handled by router_registry.py (REPLAY_ENGINE flag).
    """
    if not flags.REPLAY_ENGINE:
        return None
    try:
        from replay import ChartReplayEngine

        re = ChartReplayEngine()
        s.replay_engine = re
        logger.info("ChartReplayEngine initialised")
        return re
    except Exception as exc:
        logger.warning("ChartReplayEngine init failed (non-fatal): %s", exc)
        return None


async def init_ml_predictions(s: Any, app: Any, flags: Any) -> Any:
    """Instantiate TechnicalFeatureEngineer and attach to app_state.

    Router registration is handled by router_registry.py (ML_PREDICTIONS flag).
    """
    if not flags.ML_PREDICTIONS:
        return None
    try:
        from ml import TechnicalFeatureEngineer

        fe = TechnicalFeatureEngineer()
        s.ml_feature_engineer = fe
        logger.info("TechnicalFeatureEngineer initialised")
        return fe
    except Exception as exc:
        logger.warning("TechnicalFeatureEngineer init failed (non-fatal): %s", exc)
        return None


def _seconds_until_next_ewc_run(now: datetime) -> float:
    """Return delay to the next 00:05 UTC, including calendar rollover."""
    next_run = now.replace(hour=0, minute=5, second=0, microsecond=0)
    if next_run <= now:
        next_run += timedelta(days=1)
    return (next_run - now).total_seconds()


async def init_daily_online_learner(s: Any) -> Any:
    """
    Wire ml/online_learner.py into the daily startup sequence.

    Two things happen at startup:

    1. SklearnOnlineLearner singletons are pre-loaded (or created) for every
       symbol in ML_SYMBOLS.  The HourlyTrainer's _online_update() calls
       ``get_online_learner(symbol)`` each hour — pre-loading here avoids a
       cold-start delay on the first hourly tick.

    2. A daily EWC regime-adaptation loop is scheduled (runs at 00:05 UTC).
       Each day it fetches the last 500 bars per symbol and calls
       ``OnlineLearner.adapt_to_regime()`` so the neural EWC model stays
       current with the prevailing market regime without a full retrain.

    Gate: enabled when ML_HOURLY_ENABLED=true (shares the same flag as the
    HourlyTrainer so both tiers are activated together).

    Environment variables
    ---------------------
    ML_HOURLY_ENABLED        — "true" to activate (default: false)
    ML_SYMBOLS               — comma-separated symbols (default: XAU_USD)
    ONLINE_LEARNER_PERSIST   — "true" to persist learners to disk (default: true)
    ONLINE_LEARNER_DIR       — directory for persisted .pkl files
                               (default: ml/saved_models)
    """
    enabled = os.getenv("ML_HOURLY_ENABLED", "false").lower() in ("true", "1", "yes")
    if not enabled:
        logger.info(
            "DailyOnlineLearner: disabled (ML_HOURLY_ENABLED not set). "
            "Set ML_HOURLY_ENABLED=true to enable daily EWC adaptation."
        )
        return None

    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    from ml.symbol_universe import training_symbols

    symbols = training_symbols()
    persist = os.getenv("ONLINE_LEARNER_PERSIST", "true").lower() in ("true", "1")
    learner_dir = os.getenv("ONLINE_LEARNER_DIR", "ml/saved_models")

    # ── 1. Pre-load SklearnOnlineLearner singletons ───────────────────────────
    from ml.online_learner import get_online_learner

    loaded = []
    for sym in symbols:
        persist_path = f"{learner_dir}/online_learner_{sym}.pkl" if persist else None
        learner = get_online_learner(symbol=sym, persist_path=persist_path)
        loaded.append(sym)
        logger.debug(
            "DailyOnlineLearner: pre-loaded SklearnOnlineLearner for %s (fitted=%s updates=%d)",
            sym,
            learner._fitted,
            learner._update_count,
        )

    s.daily_online_learners = {sym: get_online_learner(sym) for sym in symbols}

    # ── 2. Schedule daily EWC regime-adaptation loop ──────────────────────────
    async def _daily_ewc_loop() -> None:
        """
        Runs once per day at 00:05 UTC.

        Fetches recent bars for each symbol, detects the current market
        regime (volatile / ranging / trending), and calls
        OnlineLearner.adapt_to_regime() to adjust EWC lambda and learning
        rate.  Best-effort — failures are logged but never propagate.
        """
        from datetime import datetime as _dt  # local use

        while True:
            try:
                now = _dt.now(UTC)
                # Sleep until next 00:05 UTC
                wait_secs = _seconds_until_next_ewc_run(now)
                logger.debug(
                    "DailyOnlineLearner EWC loop: next run in %.0f s",
                    wait_secs,
                )
                await asyncio.sleep(wait_secs)
            except asyncio.CancelledError:
                break

            for sym in symbols:
                try:
                    learner = get_online_learner(sym)
                    # Detect regime from recent volatility
                    regime = await _detect_regime(sym)
                    if regime and learner._fitted:
                        # adapt_to_regime requires the neural OnlineLearner;
                        # log the regime for the sklearn learner (no-op adapt)
                        logger.info(
                            "DailyOnlineLearner[%s]: detected regime=%s "
                            "(EWC adapt logged; neural model not loaded at startup)",
                            sym,
                            regime,
                        )
                    log_activity(
                        f"DailyOnlineLearner[{sym}]: daily EWC tick — "
                        f"regime={regime or 'unknown'} updates={learner._update_count}"
                    )
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    logger.warning("DailyOnlineLearner[%s] EWC tick failed: %s", sym, exc)

    async def _detect_regime(symbol: str) -> str | None:
        """
        Classify the current market regime from recent H1 bars.

        Returns 'volatile', 'ranging', or 'trending' based on the ratio of
        ATR to price range over the last 20 bars.  Returns None on error.
        """
        try:
            from pathlib import Path as _Path

            import pandas as pd

            csv_path = _Path(f"data/{symbol}_H1.csv")
            if not csv_path.exists():
                return None
            df = pd.read_csv(csv_path, parse_dates=["timestamp"])
            df.columns = [c.lower() for c in df.columns]
            df = df.tail(20)
            if len(df) < 10 or "close" not in df.columns:
                return None

            returns = df["close"].pct_change().dropna()
            vol = float(returns.std())
            price_range = float(df["close"].max() - df["close"].min())
            mid = float(df["close"].mean())
            range_pct = price_range / mid if mid > 0 else 0

            if vol > 0.005:
                return "volatile"
            if range_pct < 0.005:
                return "ranging"
            return "trending"
        except Exception as _exc:
            logger.debug("_detect_regime(%s): CSV read/calc failed: %s", symbol, _exc)
            return None

    t = asyncio.create_task(_daily_ewc_loop())
    s.background_tasks.append(t)

    log_activity(
        f"DailyOnlineLearner wired — symbols={symbols} "
        f"persist={persist} dir={learner_dir} "
        f"daily EWC loop scheduled at 00:05 UTC"
    )
    return s.daily_online_learners


# ── Registry builder ──────────────────────────────────────────────────────────
# Extracted from app.py startup_event() to keep app.py under 300 lines.


def build_component_registry(app: Any, feature_flags: Any) -> Any:
    """
    Build and return a fully-configured ComponentRegistry.

    Accepts the FastAPI *app* instance and *feature_flags* so factories that
    need them can receive them via functools.partial.  The registry is NOT
    started here — call ``await registry.start_all(app_state)`` in the
    lifespan handler.
    """
    from functools import partial

    import core.startup_factories as F
    from core.component_registry import ComponentRegistry

    registry = ComponentRegistry()

    def _app(fn: Callable[..., Any]) -> Callable[..., Any]:
        return partial(fn, app=app)

    def _app_flags(fn: Callable[..., Any]) -> Callable[..., Any]:
        return partial(fn, app=app, flags=feature_flags)

    (
        registry.register("env_check", F.init_env, required=False)
        .register("config", F.init_config, required=True, deps=["env_check"])
        .register("key_manager", F.init_key_manager, required=True, deps=["config"])
        .register("secrets", F.init_secrets_manager, required=False, deps=["config"])
        .register("database", F.init_database, required=True, deps=["config"])
        # auth_service starts immediately after the database: components run in
        # registration order once their deps are met, and every second auth
        # spends behind slower optional components (news, feeds, scanners) is a
        # second in which POST /api/auth/login returns 503 "Auth service not
        # initialised" after a restart. Users must be able to log in while the
        # rest of the platform is still warming up.
        .register("auth_service", F.init_auth, required=True, deps=["database"])
        # event_bus must connect before cache and broker so the degraded-mode
        # warning fires once at startup rather than mid-operation, and so that
        # components can publish events as soon as they initialise.
        .register("event_bus", F.init_event_bus, required=False, deps=["config"])
        .register("cache", F.init_cache, required=False, deps=["config"])
        .register("hot_standby", F.init_hot_standby, required=False, deps=["cache", "broker"])
        .register("chaos_controller", F.init_chaos_controller, required=False, deps=["config"])
        # ── Background services ───────────────────────────────────────────────
        .register("data_scheduler", F.init_data_scheduler, required=False, deps=["config"])
        .register("websocket", _app(F.init_websocket), required=False, deps=["config"])
        .register("alert_engine", _app(F.init_alert_engine), required=False, deps=["config"])
        # ── Analysis / data routers ───────────────────────────────────────────
        .register("order_flow", _app(F.init_order_flow), required=False, deps=["config"])
        .register(
            "time_and_sales",
            _app(F.init_time_and_sales),
            required=False,
            deps=["config"],
        )
        .register(
            "market_scanner",
            _app(F.init_market_scanner),
            required=False,
            deps=["config"],
        )
        .register("dom", _app(F.init_dom), required=False, deps=["config"])
        .register(
            "signals_router",
            _app(F.init_signals_router),
            required=False,
            deps=["config"],
        )
        .register("news_router", _app(F.init_news_router), required=False, deps=["config"])
        # ── Risk / trading ────────────────────────────────────────────────────
        # (auth_service is registered further up, directly after the database,
        # so login recovers as early as possible after a restart.)
        .register("risk_manager", F.init_risk_manager, required=False, deps=["config"])
        .register("broker", F.init_broker, required=False, deps=["database"])
        .register("price_engine", F.init_price_engine, required=False, deps=["broker"])
        .register("compliance_manager", F.init_compliance, required=False, deps=["database"])
        .register(
            "prop_enforcer",
            F.init_prop_enforcer,
            required=False,
            deps=["compliance_manager"],
        )
        .register("aml", F.init_aml, required=False, deps=["database"])
        .register("revenue_ledger", F.init_revenue_ledger, required=False, deps=["database"])
        .register("affiliate_ledger", F.init_affiliate_ledger, required=False, deps=["database"])
        .register("strategy_brain", F.init_strategy_brain, required=False, deps=["config"])
        .register("event_store", F.init_event_store, required=False, deps=["config"])
        .register(
            "position_manager",
            F.init_position_manager,
            required=False,
            deps=["cache", "broker"],
        )
        .register("position_tracker", F.init_position_tracker, required=False, deps=["config"])
        .register(
            "trade_executor",
            F.init_trade_executor,
            required=False,
            deps=["broker", "risk_manager", "position_tracker"],
        )
        .register(
            "brain",
            F.init_hopefx_brain,
            required=False,
            deps=[
                "price_engine",
                "risk_manager",
                "broker",
                "strategy_brain",
                "alert_engine",
                "position_tracker",
                "trade_executor",
            ],
        )
        # ── Payments / social ─────────────────────────────────────────────────
        .register("wallet_manager", F.init_wallet, required=False, deps=["database"])
        .register("social", F.init_social, required=False, deps=["config", "broker"])
        .register(
            "regime_router",
            F.init_regime_router,
            required=False,
            deps=["strategy_brain"],
        )
        # ── Macro / MTF / ML pipeline ─────────────────────────────────────────
        .register("macro_store", F.init_macro_store, required=False, deps=["config"])
        .register("mtf_store", F.init_mtf_store, required=False, deps=["data_scheduler"])
        # model_registry must run before inference_engine and signal_engine so
        # SHA-256 integrity is verified before any model artifact is loaded.
        .register(
            "model_registry",
            F.init_model_registry,
            required=False,
            deps=["config"],
        )
        .register(
            "inference_engine",
            F.init_inference_engine,
            required=False,
            deps=["macro_store", "mtf_store", "model_registry"],
        )
        .register("shared_rl_advisory", F.init_shared_rl_advisory, required=False, deps=["database"])
        .register("vol_target_trimmer", F.init_vol_target_trimmer, required=False, deps=["risk_manager", "broker"])
        .register(
            "vol_target_engine_feed", F.init_vol_target_engine_feed, required=False, deps=["risk_manager", "broker"]
        )
        .register(
            "signal_engine",
            F.init_signal_engine,
            required=False,
            deps=["risk_manager", "broker", "macro_store", "mtf_store"],
        )
        # Deep Ensemble (Phase 4) — loads LSTM/Transformer/TCN model from disk,
        # validates OOS gates, and wires into signal_engine._deep_ensemble_store.
        # Only active when FEATURE_DEEP_ENSEMBLE=true and model files exist.
        .register(
            "deep_ensemble_store",
            F.init_deep_ensemble_store,
            required=False,
            deps=["signal_engine"],
        )
        .register(
            "feature_engineer",
            F.init_feature_engineer,
            required=False,
            deps=["data_scheduler"],
        )
        .register(
            "decision_engine",
            F.init_decision_engine,
            required=False,
            deps=["strategy_brain", "risk_manager", "trade_executor", "feature_engineer"],
        )
        .register(
            "hourly_trainer",
            F.init_hourly_trainer,
            required=False,
            deps=["data_scheduler"],
        )
        # On-hardware inference (plan §1A.5.1). required=False and gated on
        # LOCAL_MODEL_AUTOSTART, so a deployment that does not want it is
        # unaffected and one that does gets it without a manual step.
        .register(
            "local_model_runtime",
            F.init_local_model_runtime,
            required=False,
            deps=["config"],
        )
        # Spec §4 Cluster A. required=False: an AI department failing to build
        # must never stop the trading platform from starting.
        .register(
            "ai_departments",
            F.init_ai_departments,
            required=False,
            deps=["config", "ai_audit_sink"],
        )
        .register(
            "ai_response_cache",
            F.init_ai_response_cache,
            required=False,
            deps=["config"],
        )
        # Spec §6 — the model-call trail has to outlive the process. Depends on
        # compliance_manager because that owns the hash chain it writes into.
        .register(
            "ai_audit_sink",
            F.init_ai_audit_sink,
            required=False,
            deps=["compliance_manager"],
        )
        .register(
            "capability_audit_writer",
            F.init_capability_audit_writer,
            required=False,
            deps=["compliance_manager"],
        )
        # The spend ceiling has to outlive the process too, and be shared
        # between workers. deps=["config"] only: it reads REDIS_URL directly
        # and must install before the first model call, not after the cache.
        .register(
            "ai_budget_store",
            F.init_ai_budget_store,
            required=False,
            deps=["config"],
        )
        # The promotion gate's evidence, so it is not lost on restart and is
        # not per-worker. Before the schedule, which files into it.
        .register(
            "ai_eval_store",
            F.init_ai_eval_store,
            required=False,
            deps=["config"],
        )
        # Off unless AI_EVAL_SCHEDULE_HOURS is set: every case is a paid model
        # call. After the budget store so the ceiling it consults is the shared
        # one rather than this worker's private copy.
        .register(
            "ai_eval_schedule",
            F.init_ai_eval_schedule,
            required=False,
            deps=["config"],
        )
        # Spec §2 memory/. Depends on database because that is where it writes.
        .register(
            "ai_memory",
            F.init_ai_memory,
            required=False,
            deps=["database"],
        )
        # Spec §2 awareness/. After memory, because every observation is
        # recorded there, and after departments, whose read handlers it
        # observes through.
        # Push job state to the screen. After ai_departments only so the
        # WebSocket manager exists; polling is the fallback if it does not.
        .register(
            "ai_job_progress",
            F.init_ai_job_progress,
            required=False,
            deps=["config"],
        )
        # Spec §12 agent-to-agent messaging. Depends on event_bus because that
        # is the transport its cross-worker leg publishes through; in-process
        # delivery works with or without this factory.
        .register(
            "ai_agent_bus",
            F.init_ai_agent_bus,
            required=False,
            deps=["event_bus"],
        )
        # Track S. Off unless AI_IMPROVE_CYCLE_HOURS is a positive number, and
        # it files proposals rather than applying anything. After ai_departments
        # because the walk it runs is the same one exposed there.
        .register(
            "ai_improvement_cycle",
            F.init_ai_improvement_cycle,
            required=False,
            deps=["config"],
        )
        .register(
            "ai_awareness",
            F.init_ai_awareness,
            required=False,
            deps=["ai_memory", "ai_departments"],
        )
        # The agentic loop's caller. required=False for the same reason as the
        # rest of Cluster A: a health sweep failing to start must never stop
        # the trading platform from starting.
        # Tier 3.2: the AI speaks first when risk crosses a threshold. After the
        # agent bus because the trigger it installs subscribes to it.
        .register(
            "ai_risk_notices",
            F.init_ai_risk_notices,
            required=False,
            deps=["ai_agent_bus"],
        )
        .register(
            "ai_triggered_tasks",
            F.init_ai_triggered_tasks,
            required=False,
            deps=["ai_agent_bus"],
        )
        .register(
            "ai_agent_sweep",
            F.init_ai_agent_sweep,
            required=False,
            deps=["ai_memory", "ai_departments", "ai_triggered_tasks"],
        )
        .register(
            "online_learner_store",
            F.init_online_learner_store,
            required=False,
            deps=["signal_engine", "hourly_trainer"],
        )
        .register(
            "daily_online_learner",
            F.init_daily_online_learner,
            required=False,
            deps=["hourly_trainer"],
        )
        .register("outbox_relay", F.init_outbox_relay, required=False, deps=["database"])
        .register(
            "financial_reconciliation",
            F.init_financial_integrity_loop,
            required=False,
            deps=["database", "broker"],
        )
        .register(
            "ml_performance_monitor",
            F.init_performance_monitor,
            required=False,
            deps=["hourly_trainer"],
        )
        .register("reconciler", F.init_reconciler, required=False, deps=["database", "broker"])
        # Master Control Centre — strategy orchestration, regime detection,
        # signal aggregation, and broker execution routing.
        # Depends on broker + signal_engine so it starts after both are live.
        .register(
            "mcc",
            F.init_mcc,
            required=False,
            deps=["broker", "signal_engine"],
        )
        # ── Multi-source tick feed (yFinance → Alpha Vantage → Twelve Data) ──
        # Runs concurrently with the existing TickFeedManager (OANDA/Finnhub/Polygon).
        # Writes to Redis tick:SYMBOL keys and hopefx:tick pub/sub channel.
        # Depends on cache (Redis) and broker (price bridge) but is non-fatal
        # when either is unavailable — degrades gracefully to in-process only.
        .register(
            "multi_source_feed",
            F.init_multi_source_feed,
            required=False,
            deps=["cache", "broker"],
        )
        .register("telegram_bot", F.init_telegram_bot, required=False, deps=["alert_engine"])
        .register("mobile", _app(F.init_mobile), required=False, deps=["config"])
        .register("hyperopt", _app(F.init_hyperopt), required=False, deps=["config"])
        # ── Feature-flagged ───────────────────────────────────────────────────
        .register(
            "research_engine",
            _app_flags(F.init_research),
            required=False,
            deps=["config"],
        )
        .register(
            "explainer",
            _app_flags(F.init_explainability),
            required=False,
            deps=["config"],
        )
        .register(
            "transparency_engine",
            _app_flags(F.init_transparency),
            required=False,
            deps=["config"],
        )
        .register("teams_manager", _app_flags(F.init_teams), required=False, deps=["config"])
        .register("nocode_builder", _app_flags(F.init_nocode), required=False, deps=["config"])
        .register("replay_engine", _app_flags(F.init_replay), required=False, deps=["config"])
        .register(
            "ml_feature_engineer",
            _app_flags(F.init_ml_predictions),
            required=False,
            deps=["config"],
        )
        # ── Security subsystems ───────────────────────────────────────────────
        # global_fortress mounts /api/security/* (attacks, lockdown, blocked-ips,
        # alerts, fixes) and starts the 24/7 HOPEFXBrain monitor loop.
        .register(
            "security_brain",
            _app(F.init_security_brain),
            required=False,
            deps=["config"],
        )
        # self_healer mounts /api/security/heal/* and starts the file-integrity
        # drift-detection + auto-patch background task.
        .register(
            "self_healer",
            _app(F.init_self_healer),
            required=False,
            deps=["config"],
        )
        # antivirus mounts /api/security/av/* and starts the YARA/ClamAV scan loop.
        .register(
            "antivirus",
            _app(F.init_antivirus),
            required=False,
            deps=["config"],
        )
        # auto_rollback monitors circuit breakers, error rates, and health
        # checks; triggers soft/medium/hard/full rollback when thresholds are
        # exceeded.  Depends on broker and cache so it can observe their state.
        .register(
            "auto_rollback",
            F.init_auto_rollback,
            required=False,
            deps=["broker", "cache"],
        )
        # HopeFXEngine — main trading engine wired to broker, risk, and brain.
        # Registered last so all dependencies are available.
        .register(
            "engine",
            F.init_trading_engine,
            required=False,
            deps=["broker", "risk_manager", "brain", "signal_engine"],
        )
        # ── Roadmap additions ─────────────────────────────────────────────────
        .register(
            "secrets_vault",
            F.init_secrets_vault,
            required=False,
            deps=["config"],
        )
        .register(
            "telemetry",
            F.init_telemetry,
            required=False,
            deps=["config"],
        )
        .register(
            "durable_ai_telemetry",
            F.init_durable_ai_telemetry,
            required=False,
            deps=["config", "telemetry"],
        )
        .register(
            "dynamic_strategy_registry",
            F.init_dynamic_strategy_registry,
            required=False,
            deps=["config", "event_bus"],
        )
        .register(
            "advanced_order_manager",
            F.init_advanced_order_manager,
            required=False,
            deps=["broker", "trade_executor"],
        )
        .register(
            "continuous_learning",
            F.init_continuous_learning,
            required=False,
            deps=["inference_engine", "model_registry", "event_bus"],
        )
        .register(
            "tenant_isolation",
            F.init_tenant_isolation,
            required=False,
            deps=["database", "cache"],
        )
    )

    return registry


async def init_trading_engine(s: Any) -> Any | None:
    """
    Initialise HopeFXEngine and store it on s.engine.

    HopeFXEngine reads its own configuration from environment variables and
    lazily connects to the broker on first tick.  We store the instance on
    app_state.engine so health probes and admin endpoints can inspect
    _running / status without importing hopefx_engine directly.
    """
    try:
        from hopefx_engine import HopeFXEngine

        engine = HopeFXEngine()
        # Inject already-initialised components so the engine doesn't create
        # duplicate instances when they are available.
        if getattr(s, "broker", None) is not None:
            engine._broker = s.broker
        if getattr(s, "risk_manager", None) is not None:
            engine._risk_manager = s.risk_manager
        if getattr(s, "brain", None) is not None or getattr(s, "strategy_brain", None) is not None:
            engine._brain = s.brain or s.strategy_brain
        s.engine = engine
        # Admin/health endpoints read app_state.hopefx_engine — keep both in sync
        # so the dashboard sees the engine instead of reporting it "offline".
        s.hopefx_engine = engine
        logger.info("HopeFXEngine initialised and wired to app_state.engine")

        # ── Gated, non-blocking auto-start ────────────────────────────────────
        # Startup only initialises the engine unless the operator opts in.
        # Live trading requires
        # BOTH ENGINE_AUTOSTART=true AND LIVE_TRADING_ENABLED=true, and still
        # passes the kill switch + Sharpe/CI deployment gates before any real
        # order. start() runs as a background task so a slow/absent price feed
        # can't block app startup or crash it.
        mode = os.getenv("TRADING_MODE", "paper").lower()
        if mode == "live":
            autostart = (
                os.getenv("ENGINE_AUTOSTART", "false").lower() == "true"
                and os.getenv("LIVE_TRADING_ENABLED", "false").lower() == "true"
            )
        else:
            autostart = os.getenv("ENGINE_AUTOSTART", "false").lower() == "true"

        if autostart:

            async def _run_engine() -> None:
                try:
                    await engine.start()
                except asyncio.CancelledError:
                    raise  # clean shutdown — let cancellation propagate
                except (Exception, SystemExit) as _eexc:  # never let the engine crash the app
                    logger.warning("HopeFXEngine autostart failed (non-fatal): %s", _eexc)

            s.engine_task = asyncio.create_task(_run_engine())
            logger.info("HopeFXEngine autostart scheduled (mode=%s)", mode)
        else:
            logger.info(
                "HopeFXEngine autostart disabled (mode=%s) — set ENGINE_AUTOSTART=true%s to enable.",
                mode,
                " and LIVE_TRADING_ENABLED=true" if mode == "live" else "",
            )

        return engine
    except Exception as exc:
        logger.warning("HopeFXEngine init failed (non-fatal): %s", exc)
        return None


async def init_mcc(s: Any) -> Any | None:
    """
    Initialise the Master Control Centre and wire it to all live components.

    Connects:
      - config_manager  → s.config
      - cache           → s.cache
      - broker          → s.broker  (price updates routed via on_price_update)
      - risk_manager    → s.risk_manager  (daily P&L / kill-switch sync)
      - brain           → s.brain / s.strategy_brain
      - signal_engine   → s.signal_engine  (task handle)
      - db_session      → s.db_session_factory

    The MCC instance is stored on app_state.mcc so health checks and the
    /api/health/components endpoint can report its status.
    """
    try:
        from core.mcc.master_control import MasterControlCore, MCCConfig

        cfg = MCCConfig(
            max_strategies_active=int(os.getenv("MCC_MAX_STRATEGIES", "5")),
            emergency_drawdown_pct=float(os.getenv("MCC_EMERGENCY_DD_PCT", "0.10")),
        )
        mcc = MasterControlCore(cfg)

        # Wire config + cache
        config_mgr = getattr(s, "config", None)
        cache = getattr(s, "cache", None)
        db_session = None
        if s.db_session_factory is not None:
            with contextlib.suppress(Exception):
                db_session = s.db_session_factory()

        if config_mgr is not None or cache is not None:
            mcc.initialize(
                config_manager=config_mgr,
                cache=cache,
                db_session=db_session,
            )

        # Seed current prices from broker market_prices
        broker = getattr(s, "broker", None)
        if broker is not None:
            market_prices = getattr(broker, "market_prices", {})
            from decimal import Decimal as _D

            for sym, price in market_prices.items():
                if price and price > 0:
                    mcc.current_prices[sym] = _D(str(price))

        # Register price-update callback on the price engine so MCC receives
        # every tick and can route it to registered strategies.
        pe = getattr(s, "price_engine", None)
        if pe is not None:
            from decimal import Decimal as _D

            def _mcc_price_cb(tick: Any) -> None:
                try:
                    mcc.on_price_update(
                        symbol=tick.symbol,
                        price=_D(str(tick.mid)),
                        bid=_D(str(tick.bid)),
                        ask=_D(str(tick.ask)),
                    )
                except Exception as _cb_exc:
                    logger.debug("MCC price callback error: %s", _cb_exc)

            pe.register_price_callback(_mcc_price_cb) if hasattr(pe, "register_price_callback") else None

        # Sync kill-switch state with risk manager
        rm = getattr(s, "risk_manager", None)
        if rm is not None and getattr(rm, "kill_switch_active", False):
            mcc.trigger_kill_switch("risk_manager kill switch active at startup")

        mcc.is_running = True
        s.mcc = mcc
        logger.info(
            "MCC initialised — broker=%s price_engine=%s brain=%s signal_engine=%s",
            type(broker).__name__ if broker else "None",
            type(pe).__name__ if pe else "None",
            type(getattr(s, "brain", None) or getattr(s, "strategy_brain", None)).__name__
            if (getattr(s, "brain", None) or getattr(s, "strategy_brain", None))
            else "None",
            "running" if getattr(s, "signal_engine", None) else "None",
        )
        return mcc
    except Exception as exc:
        logger.warning("MCC init failed (non-fatal): %s", exc)
        return None


def _skip_prod_only_subsystem(component: str, enable_var: str) -> bool:
    """True when a production-only background subsystem should be skipped.

    The security brain, self-healer and auto-rollback run heavy scan/rollback
    loops that misbehave in local dev: OTel route 500s, and AutoRollback even
    git-reverts code + restarts when the (always-degraded) dev readiness probe
    or code-scan trips. They are skipped outside production; set
    ``<enable_var>=true`` to force them on.
    """
    env = os.getenv("APP_ENV", "development").lower()
    if env == "production" or os.getenv(enable_var, "").lower() == "true":
        return False
    logger.info("%s disabled in %s mode (set %s=true to force on)", component, env, enable_var)
    return True


async def init_security_brain(s: Any, app: Any) -> Any | None:
    """Mount HOPEFXBrain router (/api/security/*) and start the 24/7 monitor loop."""
    if _skip_prod_only_subsystem("HOPEFXBrain", "SECURITY_BRAIN_ENABLED"):
        return None
    try:
        from security.global_fortress import start_brain as _start_brain

        brain = await _start_brain(app)
        s.security_brain = brain
        logger.info("HOPEFXBrain started — /api/security/* routes mounted")
        return brain
    except Exception as exc:
        logger.warning("HOPEFXBrain failed to start (non-fatal): %s", exc)
        return None


async def init_self_healer(s: Any, app: Any) -> Any | None:
    """Mount SelfHealer router (/api/security/heal/*) and start the integrity scan loop."""
    if _skip_prod_only_subsystem("SelfHealer", "SELF_HEALER_ENABLED"):
        return None
    try:
        from security.self_healer import start_healer as _start_healer

        await _start_healer(app)
        logger.info("SelfHealer started — /api/security/heal/* routes mounted")
        return getattr(s, "self_healer", None)
    except Exception as exc:
        logger.warning("SelfHealer failed to start (non-fatal): %s", exc)
        return None


async def init_auto_rollback(s: Any) -> Any | None:
    """
    Start the AutoRollbackManager as an independent component.

    Monitors circuit breaker states, error rates, and health check results.
    Triggers soft/medium/hard/full rollback when configured thresholds are
    exceeded.  Runs as a background asyncio task — non-fatal if unavailable.

    Registered after 'broker' and 'cache' so it can observe their state from
    the first monitoring cycle.
    """
    if _skip_prod_only_subsystem("AutoRollbackManager", "AUTO_ROLLBACK_ENABLED"):
        return None
    try:
        from resilience.auto_rollback import rollback_manager as _rm

        # Register a health-check trigger that fires when the readiness probe
        # returns degraded — this catches DB/Redis/ML failures not covered by
        # the circuit breakers alone.
        from resilience.auto_rollback import RollbackTrigger, RollbackStrategy

        def _health_degraded() -> bool:
            """Return True when the /api/health/ready probe would return 503."""
            try:
                from api.health import _check_ready_sync

                return not _check_ready_sync()
            except Exception:
                return False

        _rm.register_trigger(
            RollbackTrigger(
                name="health_ready_degraded",
                condition=_health_degraded,
                strategy=RollbackStrategy.SOFT,
                description="Readiness probe degraded — disable affected feature flags",
                cooldown_seconds=300,  # at most once every 5 minutes
            )
        )

        await _rm.start()
        s.auto_rollback = _rm
        logger.info(
            "AutoRollbackManager started — monitoring %d triggers",
            len(_rm._triggers),
        )
        return _rm
    except Exception as exc:
        logger.warning("AutoRollbackManager failed to start (non-fatal): %s", exc)
        return None


async def init_antivirus(s: Any, app: Any) -> Any | None:
    """Mount AntivirusScanner router (/api/security/av/*) and start the scan loop."""
    try:
        from security.antivirus import start_av_scanner as _start_av

        await _start_av(app)
        logger.info("AntivirusScanner started — /api/security/av/* routes mounted")
        return getattr(s, "antivirus", None)
    except Exception as exc:
        logger.warning("AntivirusScanner failed to start (non-fatal): %s", exc)
        return None


async def init_chaos_controller(s: Any) -> Any | None:
    """
    Initialise ChaosController and MutationTestRunner.

    ChaosController is registered on app_state.chaos_controller so the
    /api/chaos/* endpoints can trigger scenarios on demand.

    MutationTestRunner is registered on app_state.mutation_runner.

    Both are optional — skipped gracefully if imports fail.
    """
    try:
        from chaos.controller import ChaosController
        from chaos.mutation_runner import MutationTestRunner

        orchestrator = getattr(s, "orchestrator", None)
        controller = ChaosController(orchestrator=orchestrator)
        s.chaos_controller = controller

        runner = MutationTestRunner()
        s.mutation_runner = runner

        logger.info(
            "ChaosController + MutationTestRunner initialised (orchestrator=%s)",
            "wired" if orchestrator else "not available",
        )
        return controller

    except Exception:
        logger.exception("init_chaos_controller failed")
        return None


def _seed_drawdown_peak(risk: Any, peak: float) -> None:
    """Raise the risk manager's high-water mark to ``peak`` before equity is set.

    Replays the peak as an equity observation, which is how the mark is
    established in normal operation, so DrawdownTracker and RiskState stay
    consistent with each other rather than being poked at directly. The caller
    immediately follows with the real equity, so the peak is the only lasting
    effect.
    """
    try:
        risk.update_equity(peak)
    except Exception as exc:  # pragma: no cover - defensive
        logger.error(
            "HOT-STANDBY: could not restore drawdown peak %.2f — the promoted pod "
            "will measure drawdown against a fresh peak: %s",
            peak,
            exc,
        )


def restore_engine_state_after_promotion(engine: Any, snapshot: Any) -> list[str]:
    """Push a hot-standby snapshot back into the live engine. Returns what was restored.

    Two different classes are named ``HopeFXEngine``: the root ``hopefx_engine``
    module's — which is what ``init_engine`` actually wires into
    ``s.hopefx_engine`` — and ``execution.hopefx_engine``'s. The promotion
    callback was written against the latter. It set
    ``_open_positions``/``_current_equity`` and then reached for
    ``_dd_tracker``/``_intra_monitor``, and the root engine has none of those
    four; it has ``_risk_manager``.

    So on every real promotion the first two assignments quietly created orphan
    attributes nothing reads, and the third raised ``AttributeError``. The
    promoted pod restored *nothing* — no equity, no drawdown state, no
    intra-trade state — and the only trace was a single
    ``on_promote_callback failed`` line inside the replicator.

    Equity is restored through ``RiskManager.update_equity`` rather than by
    poking the drawdown tracker directly: it syncs the tracker *and*
    re-evaluates the auto-halt drawdown limits, so a pod promoted into a breach
    halts instead of trading on with a fresh-looking peak.

    The position *count* is deliberately not synthesised. On the root engine
    ``RiskState.open_positions`` is re-derived from ``_open_positions_list``, so
    seeding it here would just be overwritten; whatever cannot be restored is
    named in the log rather than faked.
    """
    if engine is None:
        logger.error("HOT-STANDBY: promoted with no engine — state NOT restored")
        return []

    restored: list[str] = []
    missing: list[str] = []

    if hasattr(engine, "_open_positions"):
        engine._open_positions = snapshot.positions
        restored.append("positions")
    else:
        missing.append("positions")

    # An empty snapshot means "there was no state to replicate", NOT "equity is
    # zero". Feeding 0.0 into the risk manager makes DrawdownTracker reject it as
    # invalid and fail CLOSED at 100% drawdown, which auto-halts trading and
    # latches the kill switch — observed on main, where a standby promoted with
    # no replicated state produced:
    #     DrawdownTracker.update: invalid equity=0.0 balance=0.0 — failing CLOSED
    #     RiskManager: TRADING HALTED — auto_halt:drawdown=100.00%>=10.0%
    #     KILL SWITCH ACTIVATED
    # Halting is the safe direction to be wrong in, but halting a healthy system
    # because the snapshot was empty is still wrong. Skip the restore and say so.
    equity = float(getattr(snapshot, "equity", 0.0) or 0.0)
    equity_usable = math.isfinite(equity) and equity > 0.0

    if hasattr(engine, "_current_equity") and equity_usable:
        engine._current_equity = equity

    # Prefer the risk manager: it re-arms the auto-halt gates.
    risk = getattr(engine, "_risk_manager", None) or getattr(engine, "_risk", None)
    if risk is not None and hasattr(risk, "update_equity") and not equity_usable:
        logger.error(
            "HOT-STANDBY: promoted with no usable equity in the snapshot (equity=%r) — "
            "risk state NOT restored, leaving the risk manager on its own accounting "
            "rather than halting on a phantom 100%% drawdown",
            getattr(snapshot, "equity", None),
        )
        missing.append("equity/drawdown")
    elif risk is not None and hasattr(risk, "update_equity"):
        # Restore the drawdown peak BEFORE the equity, or the gate is armed
        # against the wrong reference. A freshly promoted pod has never seen the
        # primary's high-water mark, so feeding it only the current equity makes
        # that equity its peak: drawdown reads 0%, and a pod whose primary had
        # already auto-halted resumes trading mid-breach. Measured, with a 120k
        # peak, 105k restored equity and a 10% cap:
        #     primary   dd=12.50%  halted=True
        #     promoted  dd= 0.00%  halted=False   (before this)
        # max() so a snapshot that somehow carries a lower peak can only ever
        # tighten the gate, never loosen it.
        peak = float(getattr(snapshot, "peak_equity", 0.0) or 0.0)
        if math.isfinite(peak) and peak > equity:
            _seed_drawdown_peak(risk, peak)
            restored.append(f"drawdown-peak={peak:.2f}")
        risk.update_equity(equity)
        restored.append("equity+drawdown+halt-gates")
    elif hasattr(engine, "_dd_tracker"):
        engine._dd_tracker.update(equity=snapshot.equity)
        restored.append("equity+drawdown")
    else:
        missing.append("equity/drawdown")

    if hasattr(engine, "_intra_monitor"):
        engine._intra_monitor.update_equity(snapshot.equity)
        restored.append("intra-trade")
    else:
        missing.append("intra-trade")

    if not restored:
        logger.error(
            "HOT-STANDBY: promoted but %s exposes none of the expected state "
            "attributes — positions and equity NOT restored",
            type(engine).__name__,
        )
        return []

    logger.info(
        "HOT-STANDBY: engine state restored [%s] on %s — positions=%d equity=%.2f",
        ", ".join(restored),
        type(engine).__name__,
        len(snapshot.positions),
        snapshot.equity,
    )
    if missing:
        logger.warning(
            "HOT-STANDBY: %s does not carry %s — left to normal broker/risk "
            "reconciliation, NOT restored from the snapshot",
            type(engine).__name__,
            ", ".join(missing),
        )
    return restored


async def init_hot_standby(s: Any) -> Any | None:
    """
    Initialise HotStandbyReplicator for position-state replication and
    auto-failover beyond Redis Sentinel.

    Requires a Redis client on app_state.cache (set by init_cache).
    Skipped gracefully if Redis is unavailable.

    The replicator is stored on app_state.hot_standby so the execution
    engine can call update_positions() / update_equity() / record_fill()
    on every state change.
    """
    try:
        from resilience.hot_standby import HotStandbyReplicator

        # HotStandbyReplicator requires an async Redis client (calls await
        # self._redis.get() / .set() / .setex()).  s.cache is a MarketDataCache
        # (sync, no .get/.set), so we obtain a dedicated async client here.
        from cache.redis_client import get_redis as _get_async_redis

        redis_client = await _get_async_redis()
        if redis_client is None:
            logger.warning("init_hot_standby: no Redis client available — hot-standby replication disabled")
            return None

        async def _on_promote(snapshot: Any) -> None:
            """Restore engine state after standby promotion."""
            logger.warning(
                "HOT-STANDBY PROMOTED: restoring %d positions equity=%.2f",
                len(snapshot.positions),
                snapshot.equity,
            )
            restore_engine_state_after_promotion(getattr(s, "hopefx_engine", None), snapshot)

        async def _on_demote() -> None:
            logger.critical("HOT-STANDBY DEMOTED: this pod lost the leader key")

        replicator = HotStandbyReplicator(
            redis_client=redis_client,
            on_promote_callback=_on_promote,
            on_demote_callback=_on_demote,
        )
        await replicator.start()
        s.hot_standby = replicator
        logger.info(
            "HotStandbyReplicator started role=%s pod=%s",
            replicator._role.value,
            replicator._pod_id,
        )
        return replicator

    except Exception:
        logger.exception("init_hot_standby failed")
        return None


async def init_tick_feed(s: Any) -> Any:
    """
    Start the TickFeedManager — live tick ingestion from OANDA, Finnhub, Polygon.

    Wires ticks into:
      - broker.update_market_price() so paper broker and signal engine see live prices
      - execution engine's last_tick cache for latency-sensitive order pricing
      - NuclearStreamer bridge (if already running) for deduplication

    Best-effort — missing API keys disable individual sources but never block startup.
    """
    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    try:
        from data.tick_feed import TickFeedManager

        symbol = os.getenv("DATA_SYMBOL", "XAU_USD")
        bar_tf = int(os.getenv("TICK_BAR_TIMEFRAME_S", "60"))
        manager = TickFeedManager(symbol=symbol, bar_timeframe_s=bar_tf)

        # Bridge: push every validated tick into the broker price table
        broker_ref = getattr(s, "broker", None)
        execution_engine_ref = getattr(s, "execution_engine", None)

        class _TickBridge:
            async def on_tick(self, tick: Any) -> None:
                mid = tick.mid
                # Update broker price table
                if broker_ref is not None and hasattr(broker_ref, "update_market_price"):
                    try:
                        broker_ref.update_market_price(tick.symbol, mid)
                    except Exception as _exc:
                        logger.debug("tick_feed broker bridge error: %s", _exc)
                # Update execution engine last-tick cache
                if execution_engine_ref is not None and hasattr(execution_engine_ref, "update_last_tick"):
                    try:
                        execution_engine_ref.update_last_tick(tick.symbol, tick)
                    except Exception as _exc:
                        logger.debug("tick_feed exec engine bridge error: %s", _exc)

        manager.subscribe(_TickBridge())

        # Wire OHLCV bars into the signal engine's bar buffer if available
        signal_engine_ref = getattr(s, "signal_engine", None)
        if signal_engine_ref is not None and hasattr(signal_engine_ref, "on_bar"):
            manager.add_bar_callback(signal_engine_ref.on_bar)

        await manager.start()
        s.tick_feed = manager

        log_activity(f"TickFeedManager started — symbol={symbol} sources=OANDA+Finnhub+Polygon bar_tf={bar_tf}s")
        return manager

    except Exception as exc:
        logger.warning("init_tick_feed failed (non-fatal): %s", exc)
        return None


async def init_multi_source_feed(s: Any) -> Any:
    """
    Start the MultiSourceTickFeed — yFinance → Alpha Vantage → Twelve Data fallback chain.

    Responsibilities
    ----------------
    * Polls all configured symbols concurrently on a configurable interval.
    * Per-source circuit breakers prevent cascading failures.
    * Validated ticks are written to Redis (tick:SYMBOL, hopefx:dl:tick:SYMBOL,
      hopefx:tick:SYMBOL pub/sub, hopefx:tick CH_TICK, price_queue list).
    * Bridges every tick into the broker price table and execution engine cache.
    * Wires OHLCV bars into the signal engine bar buffer when available.

    Symbols are driven by config/multi_source_feed.yaml.
    API keys: ALPHA_VANTAGE_KEY, TWELVE_API_KEY (yFinance needs no key).

    Best-effort — missing keys disable individual sources but never block startup.
    """
    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    try:
        # Allow operator to restrict symbols via env var (comma-separated).
        symbols_env = os.getenv("MULTI_FEED_SYMBOLS", "").strip()
        symbols = [s.strip() for s in symbols_env.split(",") if s.strip()] if symbols_env else None

        # Construct through the factory so the module-level singleton is set.
        #
        # This used to call MultiSourceTickFeed(...) directly, which leaves
        # `_feed_instance` as None. get_feed_status() reads that singleton, so
        # every consumer of it — security/diagnostics.py and the health checks —
        # reported
        #
        #     data_feeds_module  WARNING
        #     Data feed singleton has not been initialised
        #
        # on a deployment whose feed was constructed, started, and polling. The
        # feed was fine; the status accessor was looking at a different object.
        from data_feed.multi_source_feed import get_multi_source_feed

        feed = get_multi_source_feed(symbols=symbols)

        # Bridge: push every validated tick into the broker price table and
        # execution engine last-tick cache so all downstream components see
        # live prices from the multi-source feed.
        broker_ref = getattr(s, "broker", None)
        execution_engine_ref = getattr(s, "execution_engine", None)
        price_engine_ref = getattr(s, "price_engine", None)

        class _MultiSourceBridge:
            async def on_new_price(self, symbol: str, price: float) -> None:
                # Update broker price table (paper broker + live broker) for any symbol.
                if broker_ref is not None and hasattr(broker_ref, "update_market_price"):
                    try:
                        broker_ref.update_market_price(symbol, price)
                    except Exception as _exc:
                        logger.debug("multi_source_feed broker bridge error: %s", _exc)
                # Update execution engine last-tick cache for any symbol.
                if execution_engine_ref is not None and hasattr(execution_engine_ref, "update_last_tick"):
                    try:
                        execution_engine_ref.update_last_tick(symbol, price)
                    except Exception as _exc:
                        logger.debug("multi_source_feed exec engine bridge error: %s", _exc)
                # Update price engine current price (symbol-aware when supported).
                if price_engine_ref is not None and hasattr(price_engine_ref, "on_new_price"):
                    try:
                        import inspect as _inspect

                        _sig = _inspect.signature(price_engine_ref.on_new_price)
                        _nparams = sum(
                            1
                            for p in _sig.parameters.values()
                            if p.default is _inspect.Parameter.empty
                            and p.kind
                            not in (
                                _inspect.Parameter.VAR_POSITIONAL,
                                _inspect.Parameter.VAR_KEYWORD,
                            )
                        )
                        if _nparams >= 2:
                            await price_engine_ref.on_new_price(symbol, price)
                        else:
                            await price_engine_ref.on_new_price(price)
                    except Exception as _exc:
                        logger.debug("multi_source_feed price engine bridge error: %s", _exc)

        feed.subscribe(_MultiSourceBridge())

        # Wire signal engine if available
        signal_engine_ref = getattr(s, "signal_engine", None)
        if signal_engine_ref is not None and hasattr(signal_engine_ref, "on_new_price"):
            feed.subscribe(signal_engine_ref)

        await feed.start()

        # Store on app_state
        s.multi_source_feed = feed

        active_symbols = list(feed._states.keys())
        log_activity(
            f"MultiSourceTickFeed started — symbols={active_symbols} "
            f"chain=yFinance→AlphaVantage→TwelveData "
            f"redis={'connected' if feed._tick_writer else 'unavailable'}"
        )
        logger.info(
            "MultiSourceTickFeed registered on app_state | symbols=%s",
            active_symbols,
        )
        return feed

    except Exception as exc:
        logger.warning("init_multi_source_feed failed (non-fatal): %s", exc)
        return None


async def init_factor_engine(s: Any) -> Any:
    """
    Start the LiveFactorEngine — real-time Barra/PCA factor attribution.

    Fits Ridge regression betas for each tracked symbol against 6 systematic
    factors (rates, vol, momentum, carry, macro PCA, DXY) using FRED + yfinance.

    Attaches to app_state.factor_engine so signal_engine and risk_manager
    can call engine.attribute() and engine.factor_var() on every tick.

    Best-effort — factor engine failure never blocks trading.
    """
    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    try:
        from portfolio.factor_model import LiveFactorEngine

        symbols_raw = os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAU_USD,BTC_USD,ETH_USD")
        symbols = [s_sym.strip() for s_sym in symbols_raw.split(",") if s_sym.strip()]
        interval_s = int(os.getenv("FACTOR_ENGINE_INTERVAL_S", "3600"))

        engine = LiveFactorEngine(interval_s=interval_s, symbols=symbols)
        await engine.start()
        s.factor_engine = engine

        log_activity(
            f"LiveFactorEngine started — symbols={symbols} "
            f"interval={interval_s}s factors=rates,vol,momentum,carry,macro,dxy"
        )
        return engine

    except Exception as exc:
        logger.warning("init_factor_engine failed (non-fatal): %s", exc)
        return None


async def init_portfolio_rebalancer(s: Any) -> Any:
    """
    Initialise the DynamicRebalancer and attach it to the StrategyOrchestra.

    Method is controlled by REBALANCER_METHOD env var (default: risk_parity).
    Supported: risk_parity | mean_variance | equal_weight

    The rebalancer is also attached to app_state.rebalancer so the API
    route can expose current weights and trigger manual rebalances.
    """
    try:
        from api.admin import log_activity
    except Exception:

        def log_activity(message: str) -> None:
            logger.info(message)

    try:
        from portfolio.rebalancer import DynamicRebalancer

        method = os.getenv("REBALANCER_METHOD", "risk_parity")
        max_weight = float(os.getenv("REBALANCER_MAX_WEIGHT", "0.40"))
        dd_limit = float(os.getenv("REBALANCER_DD_LIMIT", "0.15"))
        interval_hours = float(os.getenv("REBALANCER_INTERVAL_HOURS", "4.0"))

        rebalancer = DynamicRebalancer(
            method=method,
            max_weight=max_weight,
            dd_limit=dd_limit,
            interval_hours=interval_hours,
        )
        s.rebalancer = rebalancer

        # Wire into StrategyOrchestra if available
        orchestra = getattr(s, "strategy_orchestra", None)
        if orchestra is not None and hasattr(orchestra, "attach_rebalancer"):
            orchestra._rebalancer = rebalancer
            logger.info("DynamicRebalancer wired into StrategyOrchestra")

        # Wire into PortfolioManager if available
        pms = getattr(s, "portfolio_manager", None)
        if pms is not None and hasattr(pms, "attach_rebalancer"):
            pms._rebalancer = rebalancer
            logger.info("DynamicRebalancer wired into PortfolioManager")

        log_activity(
            f"DynamicRebalancer initialised — method={method} "
            f"max_weight={max_weight:.0%} dd_limit={dd_limit:.0%} "
            f"interval={interval_hours}h"
        )
        return rebalancer

    except Exception as exc:
        logger.warning("init_portfolio_rebalancer failed (non-fatal): %s", exc)
        return None


def run_startup_stress_tests(risk_manager: Any) -> None:
    """
    Run standard stress scenarios against the risk manager at startup.
    Logs a WARNING for any scenario that projects >20% portfolio loss.
    """
    try:
        from risk.advanced_analytics import AdvancedRiskAnalytics

        AdvancedRiskAnalytics()

        scenarios: list[dict[str, str | float]] = [
            {
                "name": "2008 Financial Crisis",
                "equity_shock": -0.38,
                "vol_multiplier": 3.5,
            },
            {
                "name": "COVID-19 March 2020",
                "equity_shock": -0.34,
                "vol_multiplier": 4.0,
            },
            {"name": "Gold Flash Crash", "equity_shock": -0.15, "vol_multiplier": 2.5},
            {"name": "USD Spike +10%", "equity_shock": -0.12, "vol_multiplier": 2.0},
            {"name": "Liquidity Crunch", "equity_shock": -0.20, "vol_multiplier": 3.0},
        ]

        portfolio_value = risk_manager.current_balance or 100_000.0
        threshold = 0.20

        for scenario in scenarios:
            shock = scenario["equity_shock"]
            if not isinstance(shock, (int, float)):
                logger.warning("Startup stress test skipped malformed scenario: %s", scenario.get("name"))
                continue
            projected_loss_pct = abs(float(shock))
            projected_loss = portfolio_value * projected_loss_pct
            if projected_loss_pct > threshold:
                logger.warning(
                    "Startup stress test — scenario '%s' projects %.1f%% portfolio loss "
                    "(%.2f on %.2f balance) — review risk limits",
                    scenario["name"],
                    projected_loss_pct * 100,
                    projected_loss,
                    portfolio_value,
                )
            else:
                logger.info(
                    "Startup stress test — scenario '%s': projected loss %.1f%% — within threshold",
                    scenario["name"],
                    projected_loss_pct * 100,
                )
    except Exception as exc:
        logger.warning("Startup stress tests could not run: %s", exc)


# ---------------------------------------------------------------------------
# Broker manager accessor — used by MCC and integration tests
# ---------------------------------------------------------------------------


def get_broker_manager() -> Any | None:
    """
    Return a ``BrokerManager`` instance backed by the active broker on
    ``app_state``, or ``None`` when no broker is configured.

    The manager is cached on ``app_state._mcc_broker_manager`` so
    subsequent calls within the same process reuse the same instance.
    A new manager is created whenever the active broker reference changes.
    """
    try:
        from core.app_state import app_state
        from brokers.manager import BrokerManager

        broker = getattr(app_state, "broker", None)
        if broker is None:
            return None

        # Return cached manager when the broker reference hasn't changed.
        cached: BrokerManager | None = getattr(app_state, "_mcc_broker_manager", None)
        if cached is not None and getattr(cached, "_mcc_broker_ref", None) is broker:
            return cached

        mgr = BrokerManager(primary_broker_name="primary")
        mgr.register("primary", broker)
        mgr.set_active("primary")
        cached_manager: Any = mgr
        cached_manager._mcc_broker_ref = broker
        state_with_manager: Any = app_state
        state_with_manager._mcc_broker_manager = mgr
        return mgr

    except Exception as exc:
        logger.debug("get_broker_manager: could not build manager: %s", exc)
        return None


def create_app_state() -> Any:
    """
    Create and return a fresh AppState instance.

    Convenience factory used by tests and external callers that need a
    clean app state without importing core.app_state directly.
    """
    from core.app_state import AppState

    return AppState()


async def init_feature_engineer(s: Any) -> Any:
    """
    Initialise the AdvancedFeatureEngineer and attach it to app_state.

    The engineer is fitted on a short warm-up window fetched from the
    data layer.  If the data layer is unavailable the engineer is returned
    unfitted — it will fit lazily on the first transform() call.

    Stores the result in ``s.feature_engineer``.
    """
    try:
        from ml.features.advanced_features import AdvancedFeatureEngineer

        fe = AdvancedFeatureEngineer(lookback_periods=252)

        # Attempt to warm-fit on recent OHLCV data
        try:
            orch = getattr(s, "data_orchestrator", None) or getattr(s, "orchestrator", None)
            if orch is not None and hasattr(orch, "get_ohlcv"):
                df = await orch.get_ohlcv("XAUUSD", "1h", limit=300)
                if df is not None and len(df) >= 60:
                    fe.fit(df)
                    logger.info("FeatureEngineer fitted on %d bars", len(df))
                else:
                    logger.info("FeatureEngineer: insufficient warm-up data — will fit lazily")
            else:
                logger.info("FeatureEngineer: data orchestrator unavailable — will fit lazily")
        except Exception as _fit_exc:
            logger.debug("FeatureEngineer warm-fit skipped: %s", _fit_exc)

        s.feature_engineer = fe
        return fe
    except Exception as exc:
        logger.warning("init_feature_engineer failed: %s", exc)
        return None


async def init_decision_engine(s: Any) -> Any:
    """
    Initialise HOPEFXDecisionEngine and attach it to app_state.

    Wires all required sub-systems from app_state:
      - brain / strategy_brain  → Phase 1 signal generation
      - risk_manager            → Phase 3 position sizing
      - gatekeeper              → Phase 3 pre-trade gate
      - trade_executor          → Phase 4 order execution
      - event_bus / bus         → Phase 5 fill broadcast
      - feature_engineer        → optional ML feature pipeline
      - compliance_manager      → optional Phase 5 audit log
      - inference_engine        → optional Phase 2 ML predictor

    All sub-systems are optional — the engine degrades gracefully when
    any component is absent.  Stores the result in ``s.decision_engine``.
    """
    try:
        from core.decision.HOPEFXDecisionEngine import HOPEFXDecisionEngine
        from core.event_bus import bus as _bus

        # Resolve brain: prefer strategy_brain (StrategyBrain), fall back to brain (HOPEFXBrain)
        brain = getattr(s, "strategy_brain", None) or getattr(s, "brain", None)
        if brain is None:
            logger.warning("init_decision_engine: no brain available — decision engine will produce NO_SIGNAL")

        risk_manager = getattr(s, "risk_manager", None)
        gatekeeper = getattr(s, "gatekeeper", None)

        # Gatekeeper may not be on app_state yet — build one if missing
        if gatekeeper is None:
            try:
                from risk.gatekeeper import Gatekeeper

                # `data_orchestrator` is assigned nowhere in this codebase.
                # core/startup_helpers.py stores the live one as
                # `data_layer_orchestrator`, one word away, so this read always
                # produced None and the Gatekeeper ran unwired — and because a
                # missing orchestrator used to score a perfect 1.0 rather than
                # raising, nothing ever surfaced it.
                _gk_orch = (
                    getattr(s, "data_layer_orchestrator", None)
                    or getattr(s, "data_orchestrator", None)
                    or getattr(s, "orchestrator", None)
                )
                if _gk_orch is None:
                    logger.warning(
                        "init_decision_engine: no data-layer orchestrator on app_state — the "
                        "Gatekeeper's data-quality gate will block every signal until one is wired"
                    )
                gatekeeper = Gatekeeper(
                    orchestrator=_gk_orch,
                    risk_manager=getattr(s, "risk_manager", None),
                )
                logger.info("init_decision_engine: built Gatekeeper inline")
            except Exception as _gk_exc:
                logger.warning("init_decision_engine: could not build Gatekeeper: %s", _gk_exc)

        # Start the Gatekeeper's breach listener. It is the only production
        # writer of _kill_active and the equity tracker, so without it gate
        # checks 1 (kill switch), 3 (daily drawdown) and 4 (max drawdown)
        # compare constants against their limits and can never fire.
        # start() cannot be used here — it awaits the signal consumer forever.
        # See docs/HARDENING_BACKLOG.md S2-02.
        if gatekeeper is not None:
            try:
                gatekeeper.start_breach_listener()
            except Exception as _gk_start_exc:
                logger.error(
                    "init_decision_engine: could not start Gatekeeper breach listener (%s) — "
                    "its kill-switch and drawdown checks will not fire",
                    _gk_start_exc,
                )

        trade_executor = getattr(s, "trade_executor", None)
        feature_engineer = getattr(s, "feature_engineer", None)
        compliance_manager = getattr(s, "compliance_manager", None)
        ml_predictor = getattr(s, "inference_engine", None)

        engine = HOPEFXDecisionEngine(
            brain=brain,
            risk_manager=risk_manager,
            gatekeeper=gatekeeper,
            trade_executor=trade_executor,
            event_bus=_bus,
            feature_engineer=feature_engineer,
            compliance_manager=compliance_manager,
            ml_predictor=ml_predictor,
        )

        s.decision_engine = engine
        logger.info(
            "HOPEFXDecisionEngine initialised — brain=%s risk=%s gate=%s executor=%s",
            type(brain).__name__ if brain else "None",
            type(risk_manager).__name__ if risk_manager else "None",
            type(gatekeeper).__name__ if gatekeeper else "None",
            type(trade_executor).__name__ if trade_executor else "None",
        )
        return engine
    except Exception as exc:
        logger.exception("init_decision_engine failed: %s", exc)
        return None


# ── Roadmap Factory Functions ─────────────────────────────────────────────────


async def init_secrets_vault(s: Any) -> Any | None:
    """Initialise the production Secrets Manager (Vault/AWS/Env)."""
    try:
        from core.secrets_vault import get_secrets_manager

        manager = get_secrets_manager()
        success = await manager.initialize()
        if success:
            s.secrets_vault = manager
            logger.info("SecretsManager initialised (provider=%s)", manager.provider_name)
            return manager
        else:
            logger.warning("SecretsManager initialisation returned False")
            return None
    except Exception as exc:
        logger.warning("init_secrets_vault failed: %s", exc)
        return None


async def init_telemetry(s: Any) -> bool:
    """Initialise OpenTelemetry tracing and metrics."""
    try:
        from tracing.opentelemetry_setup import init_telemetry as _init_otel

        success = await _init_otel()
        if success:
            logger.info("OpenTelemetry initialised")
        else:
            logger.info("OpenTelemetry not available (packages not installed)")
        return success
    except Exception as exc:
        logger.warning("init_telemetry failed: %s", exc)
        return False


async def init_dynamic_strategy_registry(s: Any) -> Any | None:
    """Initialise the Dynamic Strategy Registry."""
    try:
        from strategies.dynamic_registry import get_dynamic_registry

        # The API routes all resolve the module singleton.  Startup must start
        # that exact object too; constructing a second registry here made
        # "registered/active" state invisible across startup and HTTP callers.
        registry = get_dynamic_registry()
        if not registry._running:
            await registry.start()
        s.dynamic_strategy_registry = registry
        logger.info(
            "DynamicStrategyRegistry initialised (%d strategy versions loaded)",
            len(registry.get_all_versions()),
        )
        return registry
    except Exception as exc:
        logger.warning("init_dynamic_strategy_registry failed: %s", exc)
        return None


async def init_advanced_order_manager(s: Any) -> Any | None:
    """Initialise the Advanced Order Manager (OCO, Trailing Stop, etc.)."""
    try:
        from execution.advanced_orders import AdvancedOrderManager

        broker = getattr(s, "broker", None)
        # AdvancedOrderManager takes no constructor args — broker/event_bus are
        # passed to start().
        manager = AdvancedOrderManager()
        await manager.start(broker=broker)
        s.advanced_order_manager = manager
        logger.info("AdvancedOrderManager initialised")
        return manager
    except Exception as exc:
        logger.warning("init_advanced_order_manager failed: %s", exc)
        return None


async def init_continuous_learning(s: Any) -> Any | None:
    """Initialise the ML Continuous Learning Pipeline."""
    try:
        from ml.continuous_learning import get_continuous_learning_pipeline

        inference_engine = getattr(s, "inference_engine", None)
        model_registry = getattr(s, "model_registry", None)
        event_bus = getattr(s, "event_bus", None)
        if model_registry is None:
            raise RuntimeError("Continuous learning requires the real ModelRegistry instance")
        if event_bus is None:
            raise RuntimeError("Continuous learning requires the real EventBus instance")

        # Continuous learning consumes the same durable tick history the rest
        # of the data layer writes. Creating the singleton here does not create
        # a second backend; AsyncTickStore wraps get_tick_store().
        from data_layer.tick_store import get_async_tick_store

        data_store = get_async_tick_store()

        # The module singleton, not a fresh ContinuousLearningPipeline().
        #
        # This constructed its own instance and started that, while every
        # endpoint in api/ml_ops.py reads get_continuous_learning_pipeline() —
        # a different object, lazily constructed on first request and never
        # started. So the ML-Ops page reported the state of a pipeline nobody
        # was running: PIPELINE Stopped, RETRAIN STATE idle, DRIFT CHECKS 0,
        # "No shadow deployments", "No retrain history yet" — while the real
        # pipeline ran unobserved, and the page's retrain button pushed work
        # into the idle copy.
        #
        # Sharing one instance also stops two pipelines from independently
        # running drift checks and promotions against the same models, which is
        # the worse failure the split was one step away from.
        pipeline: Any = get_continuous_learning_pipeline()
        if inference_engine is not None:
            pipeline.inference_engine = inference_engine
        await pipeline.start(
            model_registry=model_registry,
            data_store=data_store,
            event_bus=event_bus,
        )
        s.continuous_learning = pipeline
        logger.info("ContinuousLearningPipeline initialised")
        return pipeline
    except Exception as exc:
        logger.warning("init_continuous_learning failed: %s", exc)
        return None


async def init_tenant_isolation(s: Any) -> Any | None:
    """Initialise the Cross-Tenant Data Isolation layer."""
    try:
        from whitelabel.tenant_isolation import TenantIsolationManager

        db_engine = getattr(s, "db_engine", None)
        cache = getattr(s, "cache", None)
        manager = TenantIsolationManager(db_engine=db_engine, cache=cache)
        await manager.initialize()
        s.tenant_isolation = manager
        logger.info("TenantIsolationManager initialised")
        return manager
    except Exception as exc:
        logger.warning("init_tenant_isolation failed: %s", exc)
        return None
