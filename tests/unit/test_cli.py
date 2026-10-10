"""Tests for ``cli.py``, the ``hopefx`` command-line entry point.

Until this file existed, nothing executed ``cli.py``: the repo-wide scanners
mention it as text and the coverage gate measured it at 0%. Each subcommand is
driven through ``main()`` or called directly with its real ``argparse``
namespace. The database engine, the market-data cache, the configuration
loader and uvicorn are replaced with mocks, so no server, Redis or database is
needed.

Two side effects are contained: ``cmd_start`` writes ``CONFIG_ENCRYPTION_KEY``
into ``os.environ`` and ``cmd_init`` creates ``logs/``, ``data/`` and
``credentials/`` in the working directory. The ``env_guard`` fixture restores
the environment and ``monkeypatch.chdir`` keeps directories under ``tmp_path``.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import cli

pytestmark = pytest.mark.unit


@pytest.fixture
def env_guard():
    """Restore ``os.environ`` exactly after the test (``cmd_start`` mutates it)."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.fixture
def in_tmp(tmp_path, monkeypatch):
    """Run in a scratch directory so ``cmd_init`` does not create folders in the repo."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _config(**overrides):
    cfg = MagicMock(name="config")
    cfg.app_name = "HOPEFX"
    cfg.version = "1.0.0"
    cfg.environment = "development"
    cfg.debug = False
    cfg.database.db_type = "sqlite"
    cfg.database.get_connection_string.return_value = "sqlite:///:memory:"
    cfg.trading.trading_enabled = False
    cfg.trading.paper_trading_mode = True
    cfg.api_configs = {"openai": object()}
    cfg.validate.return_value = True
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _stats(**overrides):
    values = dict(total_keys=3, total_hits=7, total_misses=2, hit_rate=0.78, memory_usage_bytes=2 * 1024 * 1024)
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def log(caplog):
    caplog.set_level(logging.INFO, logger="cli")
    return caplog


def _messages(caplog) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)


# ── main(): dispatch and argument handling ───────────────────────────────────


class TestMain:
    def test_no_command_prints_help_and_succeeds(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["hopefx"])
        assert cli.main() == 0
        assert "usage: hopefx" in capsys.readouterr().out

    def test_version_flag_exits_zero(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["hopefx", "--version"])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 0
        assert "HOPEFX AI Trading Framework v1.0.0" in capsys.readouterr().out

    def test_unknown_command_is_a_usage_error(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["hopefx", "launch-rockets"])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 2

    def test_config_action_is_limited_to_show_and_validate(self, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["hopefx", "config", "delete"])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 2

    def test_the_environment_flag_reaches_the_command(self, monkeypatch):
        seen = {}

        def fake_init(args):
            seen["environment"] = args.environment
            return 0

        monkeypatch.setattr(cli, "cmd_init", fake_init)
        monkeypatch.setattr(sys, "argv", ["hopefx", "--env", "staging", "init"])
        assert cli.main() == 0
        assert seen["environment"] == "staging"

    def test_dispatch_routes_to_the_matching_command(self, monkeypatch):
        calls = []
        monkeypatch.setattr(cli, "cmd_cache", lambda args: calls.append(args.action) or 0)
        monkeypatch.setattr(sys, "argv", ["hopefx", "cache", "health"])
        assert cli.main() == 0
        assert calls == ["health"]

    def test_an_exception_escaping_a_command_becomes_exit_one(self, monkeypatch, log):
        def boom(args):
            raise RuntimeError("disk on fire")

        monkeypatch.setattr(cli, "cmd_status", boom)
        monkeypatch.setattr(sys, "argv", ["hopefx", "status"])
        assert cli.main() == 1
        assert "Command failed: disk on fire" in _messages(log)


# ── init ──────────────────────────────────────────────────────────────────────


class TestInit:
    def test_creates_schema_and_directories_and_succeeds(self, in_tmp, log):
        cfg = _config()
        with (
            patch.object(cli, "initialize_config", return_value=cfg) as init_cfg,
            patch.object(cli, "create_engine") as engine,
            patch("database.schema_state.create_all_for_local_use", return_value=True) as create_all,
        ):
            rc = cli.cmd_init(argparse.Namespace(environment="development"))

        assert rc == 0
        init_cfg.assert_called_once_with(environment="development")
        engine.assert_called_once_with("sqlite:///:memory:")
        assert create_all.call_args.kwargs == {"caller": "cli init"}
        for name in ("logs", "data", "credentials"):
            assert (in_tmp / name).is_dir()
        assert "Initialization complete" in _messages(log)

    def test_existing_directories_are_not_an_error(self, in_tmp):
        (in_tmp / "logs").mkdir()
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine"),
            patch("database.schema_state.create_all_for_local_use", return_value=False),
        ):
            assert cli.cmd_init(argparse.Namespace(environment=None)) == 0

    def test_a_config_failure_is_reported_and_exits_one(self, in_tmp, log):
        with patch.object(cli, "initialize_config", side_effect=ValueError("bad env")):
            rc = cli.cmd_init(argparse.Namespace(environment="production"))
        assert rc == 1
        assert "Initialization failed: bad env" in _messages(log)
        assert not (in_tmp / "logs").exists()


# ── status ────────────────────────────────────────────────────────────────────


class TestStatus:
    def _run(self, *, cache_healthy=True, cache=None):
        cache_cls = MagicMock(name="MarketDataCache")
        instance = cache_cls.return_value
        if cache is not None:
            cache_cls.side_effect = cache
        else:
            instance.health_check.return_value = cache_healthy
            instance.get_statistics.return_value = _stats()
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine"),
            patch.object(cli, "MarketDataCache", cache_cls),
        ):
            return cli.cmd_status(argparse.Namespace()), instance

    def test_healthy_system_reports_each_component(self, in_tmp, log):
        rc, instance = self._run(cache_healthy=True)
        assert rc == 0
        messages = _messages(log)
        assert "Database: Connected (sqlite)" in messages
        assert "Cache: Connected (hit rate: 0.78%)" in messages
        assert "API Configurations: 1 configured" in messages
        assert "System status check complete" in messages
        instance.health_check.assert_called_once()

    def test_an_unhealthy_cache_is_a_warning_not_a_failure(self, in_tmp, log):
        rc, _ = self._run(cache_healthy=False)
        assert rc == 0
        assert "Cache: Connection failed" in _messages(log)

    def test_a_cache_that_raises_is_a_warning_not_a_failure(self, in_tmp, log):
        rc, _ = self._run(cache=RuntimeError("redis down"))
        assert rc == 0
        assert "Cache: Not available (redis down)" in _messages(log)

    def test_missing_directories_are_warned_about(self, in_tmp, log):
        self._run(cache_healthy=True)
        assert "Directory 'logs': Not found" in _messages(log)
        (in_tmp / "logs").mkdir()
        log.clear()
        self._run(cache_healthy=True)
        assert "Directory 'logs': Exists" in _messages(log)

    def test_a_database_failure_exits_one(self, in_tmp, log):
        engine = MagicMock()
        engine.connect.side_effect = RuntimeError("db unreachable")
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine", return_value=engine),
        ):
            rc = cli.cmd_status(argparse.Namespace())
        assert rc == 1
        assert "Status check failed: db unreachable" in _messages(log)


# ── config ────────────────────────────────────────────────────────────────────


class TestConfig:
    def test_show_prints_the_effective_settings(self, log):
        with patch.object(cli, "initialize_config", return_value=_config()):
            rc = cli.cmd_config(argparse.Namespace(action="show"))
        assert rc == 0
        messages = _messages(log)
        assert "App: HOPEFX v1.0.0" in messages
        assert "Environment: development" in messages
        assert "Trading enabled: False" in messages
        assert "Paper trading: True" in messages

    def test_show_failure_exits_one(self, log):
        with patch.object(cli, "initialize_config", side_effect=RuntimeError("no config")):
            assert cli.cmd_config(argparse.Namespace(action="show")) == 1
        assert "Failed to show config: no config" in _messages(log)

    def test_validate_passes_for_a_valid_configuration(self, log):
        with patch.object(cli, "initialize_config", return_value=_config(validate=MagicMock(return_value=True))):
            assert cli.cmd_config(argparse.Namespace(action="validate")) == 0
        assert "Configuration is valid" in _messages(log)

    def test_validate_fails_for_an_invalid_configuration(self, log):
        cfg = _config()
        cfg.validate.return_value = False
        with patch.object(cli, "initialize_config", return_value=cfg):
            assert cli.cmd_config(argparse.Namespace(action="validate")) == 1
        assert "Configuration validation failed" in _messages(log)

    def test_validate_raising_exits_one(self, log):
        with patch.object(cli, "initialize_config", side_effect=KeyError("SECRET_KEY")):
            assert cli.cmd_config(argparse.Namespace(action="validate")) == 1
        assert "Validation failed" in _messages(log)

    def test_an_unrecognised_action_is_a_no_op(self):
        assert cli.cmd_config(argparse.Namespace(action="something-else")) == 0


# ── cache ─────────────────────────────────────────────────────────────────────


class TestCache:
    def _run(self, action, *, instance_setup=None):
        cache_cls = MagicMock(name="MarketDataCache")
        instance = cache_cls.return_value
        instance.get_statistics.return_value = _stats()
        instance.clear_all.return_value = True
        instance.health_check.return_value = True
        if instance_setup:
            instance_setup(instance)
        with patch.object(cli, "MarketDataCache", cache_cls):
            return cli.cmd_cache(argparse.Namespace(action=action)), instance

    def test_stats_reports_hits_misses_and_memory_in_megabytes(self, log):
        rc, _ = self._run("stats")
        assert rc == 0
        messages = _messages(log)
        assert "Total hits: 7" in messages
        assert "Total misses: 2" in messages
        assert "Memory usage: 2.0 MB" in messages

    def test_clear_succeeds_when_the_cache_clears(self, log):
        rc, instance = self._run("clear")
        assert rc == 0
        instance.clear_all.assert_called_once()
        assert "Cache cleared" in _messages(log)

    def test_clear_failure_exits_one(self, log):
        rc, _ = self._run("clear", instance_setup=lambda i: setattr(i.clear_all, "return_value", False))
        assert rc == 1
        assert "Failed to clear cache" in _messages(log)

    def test_health_succeeds_when_the_cache_is_healthy(self, log):
        rc, _ = self._run("health")
        assert rc == 0
        assert "Cache is healthy" in _messages(log)

    def test_health_failure_exits_one(self, log):
        rc, _ = self._run("health", instance_setup=lambda i: setattr(i.health_check, "return_value", False))
        assert rc == 1
        assert "Cache health check failed" in _messages(log)

    def test_an_exception_exits_one(self, log):
        cache_cls = MagicMock(side_effect=ConnectionError("no redis"))
        with patch.object(cli, "MarketDataCache", cache_cls):
            assert cli.cmd_cache(argparse.Namespace(action="stats")) == 1
        assert "Cache operation failed: no redis" in _messages(log)


# ── db ────────────────────────────────────────────────────────────────────────


class TestDb:
    def test_create_builds_the_schema_when_the_environment_allows_it(self, log):
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine") as engine,
            patch("database.schema_state.create_all_for_local_use", return_value=True) as create_all,
        ):
            rc = cli.cmd_db(argparse.Namespace(action="create", force=False))
        assert rc == 0
        assert create_all.call_args.kwargs == {"caller": "cli db create"}
        engine.assert_called_once()
        assert "Database tables created" in _messages(log)

    def test_create_is_refused_outside_development_and_points_at_alembic(self, log):
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine"),
            patch("database.schema_state.create_all_for_local_use", return_value=False),
        ):
            rc = cli.cmd_db(argparse.Namespace(action="create", force=False))
        assert rc == 1
        assert "alembic upgrade head" in _messages(log)

    def test_drop_without_force_deletes_nothing(self, log):
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine"),
            patch.object(cli.Base.metadata, "drop_all") as drop_all,
        ):
            rc = cli.cmd_db(argparse.Namespace(action="drop", force=False))
        assert rc == 1
        drop_all.assert_not_called()
        assert "Use --force to confirm" in _messages(log)

    def test_drop_with_force_drops_the_tables(self, log):
        with (
            patch.object(cli, "initialize_config", return_value=_config()),
            patch.object(cli, "create_engine") as engine,
            patch.object(cli.Base.metadata, "drop_all") as drop_all,
        ):
            rc = cli.cmd_db(argparse.Namespace(action="drop", force=True))
        assert rc == 0
        drop_all.assert_called_once_with(engine.return_value)
        assert "Database tables dropped" in _messages(log)

    def test_a_failure_exits_one(self, log):
        with patch.object(cli, "initialize_config", side_effect=RuntimeError("no db config")):
            assert cli.cmd_db(argparse.Namespace(action="create", force=False)) == 1
        assert "Database operation failed: no db config" in _messages(log)


# ── start ─────────────────────────────────────────────────────────────────────


def _start_args(**overrides):
    values = dict(host="127.0.0.1", port=5000, workers=1, no_reload=False)
    values.update(overrides)
    return argparse.Namespace(**values)


@pytest.fixture
def uvicorn_run(env_guard):
    with patch("uvicorn.run") as run:
        yield run


class TestStart:
    def test_production_refuses_to_start_without_an_encryption_key(self, env_guard, uvicorn_run, log, monkeypatch):
        monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
        monkeypatch.setenv("APP_ENV", "production")
        rc = cli.cmd_start(_start_args())
        assert rc == 1
        uvicorn_run.assert_not_called()
        assert "CONFIG_ENCRYPTION_KEY must be set for production" in _messages(log)

    def test_staging_is_held_to_the_same_rule(self, env_guard, uvicorn_run, monkeypatch):
        monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.setenv("ENVIRONMENT", "staging")
        assert cli.cmd_start(_start_args()) == 1
        uvicorn_run.assert_not_called()

    def test_development_installs_the_dev_key_and_starts_with_reload(self, env_guard, uvicorn_run, log, monkeypatch):
        monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
        monkeypatch.setenv("APP_ENV", "development")
        rc = cli.cmd_start(_start_args(workers=4))
        assert rc == 0
        assert os.environ["CONFIG_ENCRYPTION_KEY"].startswith("dev-key-")
        assert "development only" in _messages(log)
        uvicorn_run.assert_called_once_with(
            "app:app", host="127.0.0.1", port=5000, workers=1, reload=True, log_level="info"
        )

    def test_no_reload_honours_the_requested_worker_count(self, env_guard, uvicorn_run, monkeypatch):
        monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "k" * 32)
        assert cli.cmd_start(_start_args(workers=4, no_reload=True, host="0.0.0.0", port=8080)) == 0
        uvicorn_run.assert_called_once_with(
            "app:app", host="0.0.0.0", port=8080, workers=4, reload=False, log_level="info"
        )

    def test_a_supplied_key_is_left_untouched(self, env_guard, uvicorn_run, monkeypatch):
        monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "real-key-supplied-by-operator-xx")
        monkeypatch.setenv("APP_ENV", "production")
        assert cli.cmd_start(_start_args(no_reload=True)) == 0
        assert os.environ["CONFIG_ENCRYPTION_KEY"] == "real-key-supplied-by-operator-xx"

    def test_app_env_takes_precedence_over_environment(self, env_guard, uvicorn_run, monkeypatch):
        monkeypatch.delenv("CONFIG_ENCRYPTION_KEY", raising=False)
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("ENVIRONMENT", "production")
        assert cli.cmd_start(_start_args()) == 0
        uvicorn_run.assert_called_once()


# ── start: argument defaults come from the environment ───────────────────────


class TestStartArgumentDefaults:
    def test_port_and_workers_default_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("API_PORT", "7001")
        monkeypatch.setenv("API_WORKERS", "3")
        monkeypatch.setenv("API_HOST", "10.0.0.5")
        seen = {}
        monkeypatch.setattr(cli, "cmd_start", lambda args: seen.update(vars(args)) or 0)
        monkeypatch.setattr(sys, "argv", ["hopefx", "start"])
        assert cli.main() == 0
        assert seen["port"] == 7001
        assert seen["workers"] == 3
        assert seen["host"] == "10.0.0.5"
        assert seen["no_reload"] is False
