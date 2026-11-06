"""Behaviour of deployment_guide.py, the pre-flight checker (MASTER_OUTSTANDING §A21).

Each check is run against a controlled working directory and environment, with
the network, subprocess and Redis calls replaced, so the tests are deterministic
and touch nothing outside the temporary directory.
"""

from __future__ import annotations

import importlib
import json
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]


class _VersionInfo(tuple):
    """A tuple that behaves like sys.version_info (slicing and .major/.minor)."""

    @property
    def major(self):
        return self[0]

    @property
    def minor(self):
        return self[1]


def _vi(major: int, minor: int):
    return _VersionInfo((major, minor, 0, "final", 0))


@pytest.fixture
def dg(monkeypatch, tmp_path):
    sys.path.insert(0, str(REPO))
    try:
        module = importlib.import_module("deployment_guide")
    finally:
        sys.path.pop(0)
    module._errors.clear()
    module._warnings.clear()
    module._ok.clear()
    monkeypatch.chdir(tmp_path)
    for name in (
        "LIVE_TRADING_ENABLED",
        "PAPER_TRADING",
        "DATABASE_URL",
        "REDIS_URL",
        "API_PORT",
        "METRICS_PORT",
        "SECURITY_JWT_SECRET",
        "CONFIG_ENCRYPTION_KEY",
        "HOPEFX_KILL_SWITCH_TOKEN",
        "OANDA_API_KEY",
        "OANDA_ACCOUNT_ID",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "SENTRY_DSN",
        "SMTP_HOST",
    ):
        monkeypatch.delenv(name, raising=False)
    return module


# ── helpers and Python version ────────────────────────────────────────────────


def test_helpers_record_into_the_three_collectors(dg):
    dg._err("e")
    dg._warn("w")
    dg._good("g")
    assert (dg._errors, dg._warnings, dg._ok) == (["e"], ["w"], ["g"])


def test_dockerfile_version_is_read_from_the_root_dockerfile(dg):
    assert dg._dockerfile_python_version() == "3.12"


def test_dockerfile_version_falls_back_when_the_file_is_unreadable(dg, monkeypatch):
    def _missing(*_a, **_k):
        raise OSError("gone")

    monkeypatch.setattr(Path, "read_text", _missing)
    assert dg._dockerfile_python_version() == "3.12"


def test_dockerfile_without_a_python_from_line_falls_back(dg, monkeypatch, tmp_path):
    fake = tmp_path / "pkg" / "deployment_guide.py"
    fake.parent.mkdir()
    (fake.parent / "Dockerfile").write_text("FROM alpine:3.19\n", encoding="utf-8")
    monkeypatch.setattr(dg, "__file__", str(fake))
    assert dg._dockerfile_python_version() == "3.12"


def test_python_311_and_312_are_supported_and_match_the_image(dg, monkeypatch):
    monkeypatch.setattr(sys, "version_info", _vi(3, 12))
    dg.check_python_version()
    assert dg._errors == [] and dg._warnings == []
    assert any("matches the image" in m for m in dg._ok)


def test_a_python_that_differs_from_the_image_is_warned_not_refused(dg, monkeypatch):
    monkeypatch.setattr(sys, "version_info", _vi(3, 11))
    dg.check_python_version()
    assert dg._errors == []
    assert any("Docker image uses 3.12" in w for w in dg._warnings)


def test_an_unsupported_python_is_an_error(dg, monkeypatch):
    monkeypatch.setattr(sys, "version_info", _vi(3, 9))
    dg.check_python_version()
    assert any("supports 3.11 and 3.12" in e for e in dg._errors)


# ── environment variables ─────────────────────────────────────────────────────


def _set_required(monkeypatch, *, broker: bool):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "x" * 64)
    monkeypatch.setenv("CONFIG_ENCRYPTION_KEY", "y" * 48)
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "tok")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/db")
    if broker:
        monkeypatch.setenv("OANDA_API_KEY", "real-key")
        monkeypatch.setenv("OANDA_ACCOUNT_ID", "123")


def test_paper_mode_does_not_require_oanda(dg, monkeypatch):
    _set_required(monkeypatch, broker=False)
    dg.check_required_env_vars()
    assert dg._errors == []
    assert any("OANDA credentials not required" in m for m in dg._ok)


def test_live_mode_requires_oanda(dg, monkeypatch):
    _set_required(monkeypatch, broker=False)
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    dg.check_required_env_vars()
    assert any("OANDA_API_KEY not set" in e for e in dg._errors)
    assert any("OANDA_ACCOUNT_ID not set" in e for e in dg._errors)


def test_paper_switched_off_requires_oanda(dg, monkeypatch):
    _set_required(monkeypatch, broker=False)
    monkeypatch.setenv("PAPER_TRADING", "false")
    dg.check_required_env_vars()
    assert any("OANDA_API_KEY not set" in e for e in dg._errors)


def test_a_placeholder_secret_is_refused(dg, monkeypatch):
    _set_required(monkeypatch, broker=False)
    monkeypatch.setenv("SECURITY_JWT_SECRET", "CHANGE_ME_please")
    dg.check_required_env_vars()
    assert any("SECURITY_JWT_SECRET still contains placeholder" in e for e in dg._errors)


def test_a_missing_required_secret_is_refused(dg):
    dg.check_required_env_vars()
    assert any("SECURITY_JWT_SECRET not set" in e for e in dg._errors)


def test_optional_variables_only_warn(dg, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    dg.check_optional_env_vars()
    assert dg._errors == []
    assert any("SENTRY_DSN not set" in w for w in dg._warnings)
    assert any("TELEGRAM_BOT_TOKEN set" in m for m in dg._ok)


# ── kill switch, model, dependencies, migrations, docker ──────────────────────


def test_a_kill_switch_flag_halts_the_deployment(dg):
    Path("kill_switch.flag").write_text("halted by operator", encoding="utf-8")
    dg.check_kill_switch()
    assert any("trading is halted" in e for e in dg._errors)


def test_no_kill_switch_flag_is_good(dg):
    dg.check_kill_switch()
    assert any("not halted" in m for m in dg._ok)


def test_a_missing_model_is_an_error(dg):
    dg.check_ml_model()
    assert any("advanced_oos.pkl not found" in e for e in dg._errors)


def test_a_model_that_loads_reports_its_metrics(dg, monkeypatch):
    model_dir = Path("ml/saved_models")
    model_dir.mkdir(parents=True)
    (model_dir / "advanced_oos.pkl").write_bytes(b"not really a model")
    (model_dir / "advanced_oos_meta.json").write_text(
        json.dumps({"oos_accuracy": 0.61, "sharpe_gate": {"sharpe": 1.4}}), encoding="utf-8"
    )

    class _Model:
        pass

    monkeypatch.setitem(sys.modules, "joblib", SimpleNamespace(load=lambda _p: _Model()))
    dg.check_ml_model()
    assert any("loads cleanly (_Model)" in m for m in dg._ok)
    assert any("OOS accuracy=61.0%" in m for m in dg._ok)


def test_a_model_that_fails_to_load_names_the_retrain_python(dg, monkeypatch):
    model_dir = Path("ml/saved_models")
    model_dir.mkdir(parents=True)
    (model_dir / "advanced_oos.pkl").write_bytes(b"garbage")

    def _boom(_p):
        raise ValueError("bad pickle")

    monkeypatch.setitem(sys.modules, "joblib", SimpleNamespace(load=_boom))
    dg.check_ml_model()
    assert any("failed to load" in e and "Python 3.12" in e for e in dg._errors)


def test_missing_model_metadata_only_warns(dg, monkeypatch):
    model_dir = Path("ml/saved_models")
    model_dir.mkdir(parents=True)
    (model_dir / "advanced_oos.pkl").write_bytes(b"x")
    monkeypatch.setitem(sys.modules, "joblib", SimpleNamespace(load=lambda _p: object()))
    dg.check_ml_model()
    assert any("cannot verify model metrics" in w for w in dg._warnings)


def test_dependencies_report_each_missing_package(dg, monkeypatch):
    real = importlib.import_module

    def _fake(name, *a, **k):
        if name == "xgboost":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(importlib, "import_module", _fake)
    dg.check_dependencies()
    assert any("xgboost not installed" in e for e in dg._errors)
    assert any("fastapi importable" in m for m in dg._ok)


def test_alembic_check_without_ini_only_warns(dg):
    dg.check_alembic()
    assert any("alembic.ini not found" in w for w in dg._warnings)


def test_alembic_check_reports_the_current_revision(dg, monkeypatch):
    Path("alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="abc123 (head)\n", stderr="")
    )
    dg.check_alembic()
    assert any("abc123" in m for m in dg._ok)


def test_alembic_check_failure_only_warns(dg, monkeypatch):
    Path("alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="no db"))
    dg.check_alembic()
    assert any("Alembic check failed" in w for w in dg._warnings)


def test_alembic_check_that_cannot_run_only_warns(dg, monkeypatch):
    Path("alembic.ini").write_text("[alembic]\n", encoding="utf-8")

    def _raise(*_a, **_k):
        raise FileNotFoundError("python")

    monkeypatch.setattr(subprocess, "run", _raise)
    dg.check_alembic()
    assert any("Could not run alembic" in w for w in dg._warnings)


def test_docker_check_reports_each_missing_tool_as_a_warning(dg, monkeypatch):
    def _no_docker(*_a, **_k):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "check_output", _no_docker)
    dg.check_docker()
    assert len([w for w in dg._warnings if "not available" in w]) == 2


def test_docker_check_reports_the_version_when_present(dg, monkeypatch):
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "Docker version 27.0.1\n")
    dg.check_docker()
    assert any("Docker version 27.0.1" in m for m in dg._ok)


# ── connectivity and ports ────────────────────────────────────────────────────


def test_database_check_skips_without_a_url(dg):
    dg.check_database_connectivity()
    assert any("DATABASE_URL not set" in w for w in dg._warnings)


def test_database_check_reports_an_unreachable_host(dg, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.invalid:5432/x")

    def _refuse(*_a, **_k):
        raise OSError("refused")

    monkeypatch.setattr(socket, "create_connection", _refuse)
    dg.check_database_connectivity()
    assert any("Cannot reach database" in e for e in dg._errors)


def test_database_check_reports_a_reachable_host(dg, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/x")

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: _Conn())
    dg.check_database_connectivity()
    assert any("TCP connection to db:5432 succeeded" in m for m in dg._ok)


def test_database_check_reports_a_parse_error_as_a_warning(dg, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:notaport/x")
    dg.check_database_connectivity()
    assert any("parse error" in w for w in dg._warnings)


def test_redis_check_reports_pong(dg, monkeypatch):
    class _Client:
        def ping(self):
            return True

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=lambda *a, **k: _Client()))
    dg.check_redis_connectivity()
    assert any("PING → PONG" in m for m in dg._ok)


def test_redis_check_reports_a_falsy_ping_as_a_warning(dg, monkeypatch):
    class _Client:
        def ping(self):
            return False

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=lambda *a, **k: _Client()))
    dg.check_redis_connectivity()
    assert any("falsy response" in w for w in dg._warnings)


def test_redis_check_reports_an_unreachable_server(dg, monkeypatch):
    def _from_url(*_a, **_k):
        raise ConnectionError("no route")

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=_from_url))
    dg.check_redis_connectivity()
    assert any("Redis unreachable" in e for e in dg._errors)


def test_redis_check_falls_back_to_tcp_without_the_client(dg, monkeypatch):
    monkeypatch.setitem(sys.modules, "redis", None)  # import raises ImportError

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: _Conn())
    dg.check_redis_connectivity()
    assert any("redis-py not installed" in m for m in dg._ok)


def test_redis_tcp_fallback_reports_failure(dg, monkeypatch):
    monkeypatch.setitem(sys.modules, "redis", None)

    def _refuse(*_a, **_k):
        raise OSError("refused")

    monkeypatch.setattr(socket, "create_connection", _refuse)
    dg.check_redis_connectivity()
    assert any("Cannot reach Redis" in e for e in dg._errors)


def test_port_check_reports_a_busy_port(dg, monkeypatch):
    monkeypatch.setenv("API_PORT", "18080")
    monkeypatch.setenv("METRICS_PORT", "19090")

    class _Busy:
        def setsockopt(self, *a):
            pass

        def bind(self, addr):
            raise OSError("in use")

        def close(self):
            pass

    monkeypatch.setattr(socket, "socket", lambda *a, **k: _Busy())
    dg.check_port_availability()
    assert len([e for e in dg._errors if "already in use" in e]) == 2


def test_port_check_reports_free_ports(dg, monkeypatch):
    class _Free:
        def setsockopt(self, *a):
            pass

        def bind(self, addr):
            pass

        def close(self):
            pass

    monkeypatch.setattr(socket, "socket", lambda *a, **k: _Free())
    dg.check_port_availability()
    assert any("Port 8000 (API) is free" in m for m in dg._ok)


def test_disk_space_check_runs(dg):
    dg.check_disk_space()
    assert dg._ok or dg._warnings or dg._errors


# ── .env file ─────────────────────────────────────────────────────────────────


def test_a_missing_env_file_is_a_warning_that_names_a_generator(dg):
    dg.check_env_file()
    assert dg._errors == []
    assert any(".env file not found" in w and "bootstrap_dev.py" in w for w in dg._warnings)


def test_an_env_file_with_placeholders_is_an_error(dg):
    Path(".env").write_text(
        '# comment\nSECURITY_JWT_SECRET=CHANGE_ME\nAPP="ok"\nOTHER=your_key_here\n\nBARE\n',
        encoding="utf-8",
    )
    dg.check_env_file()
    assert any("2 unresolved placeholder" in e for e in dg._errors)


def test_a_clean_env_file_is_good(dg):
    Path(".env").write_text("APP_ENV=development\nPORT='8000'\n", encoding="utf-8")
    dg.check_env_file()
    assert dg._errors == []
    assert any("no placeholder values" in m for m in dg._ok)


# ── entry point ───────────────────────────────────────────────────────────────


def _stub_all_checks(dg, monkeypatch):
    for name in (
        "check_python_version",
        "check_env_file",
        "check_required_env_vars",
        "check_optional_env_vars",
        "check_kill_switch",
        "check_disk_space",
        "check_port_availability",
        "check_database_connectivity",
        "check_redis_connectivity",
        "check_ml_model",
        "check_dependencies",
        "check_alembic",
        "check_docker",
    ):
        monkeypatch.setattr(dg, name, lambda: None)


def test_main_passes_when_nothing_failed(dg, monkeypatch):
    _stub_all_checks(dg, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["deployment_guide.py"])
    assert dg.main() == 0


def test_main_fails_on_an_error(dg, monkeypatch):
    _stub_all_checks(dg, monkeypatch)
    monkeypatch.setattr(dg, "check_env_file", lambda: dg._err("boom"))
    monkeypatch.setattr(sys, "argv", ["deployment_guide.py"])
    assert dg.main() == 1


def test_strict_mode_fails_on_a_warning(dg, monkeypatch):
    _stub_all_checks(dg, monkeypatch)
    monkeypatch.setattr(dg, "check_docker", lambda: dg._warn("no docker"))
    monkeypatch.setattr(sys, "argv", ["deployment_guide.py", "--strict"])
    assert dg.main() == 1


def test_a_warning_alone_passes_without_strict(dg, monkeypatch):
    _stub_all_checks(dg, monkeypatch)
    monkeypatch.setattr(dg, "check_docker", lambda: dg._warn("no docker"))
    monkeypatch.setattr(sys, "argv", ["deployment_guide.py"])
    assert dg.main() == 0
