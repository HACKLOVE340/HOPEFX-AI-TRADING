"""quickstart.py: every step, its failure path, and the flags (MASTER_OUTSTANDING §A21).

Nothing is installed and no demo runs. ``subprocess.run`` is replaced by a
recorder, and the repository root is a temporary directory.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def qs(monkeypatch, tmp_path):
    sys.path.insert(0, str(REPO))
    try:
        module = importlib.import_module("quickstart")
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(module, "REPO", tmp_path)
    monkeypatch.setattr(module, "VENV", tmp_path / ".venv")
    module._calls = []

    def _recorder(cmd, returncode=0, **_kwargs):
        module._calls.append(list(cmd))
        return SimpleNamespace(returncode=returncode)

    module._recorder = _recorder
    monkeypatch.setattr(module.subprocess, "run", lambda cmd, **kw: _recorder(cmd, **kw))
    return module


def test_venv_python_is_inside_the_venv(qs, tmp_path):
    expected = tmp_path / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    assert qs.venv_python() == expected


def test_run_reports_success_and_failure(qs, capsys, monkeypatch):
    assert qs.run(["true"], "ok step") is True
    monkeypatch.setattr(qs.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=3))
    assert qs.run(["false"], "bad step") is False
    assert "FAILED: bad step (exit 3)" in capsys.readouterr().out


def test_an_unsupported_interpreter_is_refused(qs, monkeypatch):
    monkeypatch.setattr(sys, "version_info", _vi(3, 9))
    assert qs.check_interpreter() is False
    monkeypatch.setattr(sys, "version_info", _vi(3, 13))
    assert qs.check_interpreter() is False


def test_python_311_and_312_are_accepted(qs, monkeypatch):
    for minor in (11, 12):
        monkeypatch.setattr(sys, "version_info", _vi(3, minor))
        assert qs.check_interpreter() is True


def test_venv_is_created_when_missing(qs, tmp_path):
    assert qs.ensure_venv_and_dependencies(skip_install=True) is True
    assert qs._calls[0][1:] == ["-m", "venv", str(tmp_path / ".venv")]


def test_an_existing_venv_is_not_recreated(qs, tmp_path):
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("", encoding="utf-8")
    qs.ensure_venv_and_dependencies(skip_install=True)
    assert qs._calls == []


def test_dependencies_install_into_the_venv(qs):
    (qs.VENV / "bin").mkdir(parents=True)
    (qs.VENV / "bin" / "python").write_text("", encoding="utf-8")
    assert qs.ensure_venv_and_dependencies(skip_install=False) is True
    install = qs._calls[-1]
    assert install[0] == str(qs.venv_python())
    assert install[1:5] == ["-m", "pip", "install", "-q"]
    assert "requirements.txt" in install


def test_a_failed_install_stops_the_run(qs, monkeypatch):
    (qs.VENV / "bin").mkdir(parents=True)
    (qs.VENV / "bin" / "python").write_text("", encoding="utf-8")
    monkeypatch.setattr(qs.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=1))
    assert qs.ensure_venv_and_dependencies(skip_install=False) is False


def test_env_is_created_through_the_bootstrap(qs, tmp_path):
    assert qs.create_env_file() is True
    assert any("scripts/bootstrap_dev.py" in " ".join(c) for c in qs._calls)


def test_an_existing_env_is_left_alone(qs, tmp_path):
    (tmp_path / ".env").write_text("KEEP=1\n", encoding="utf-8")
    assert qs.create_env_file() is True
    assert qs._calls == []
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "KEEP=1\n"


def test_a_failed_bootstrap_is_reported(qs, monkeypatch):
    monkeypatch.setattr(qs.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=2))
    assert qs.create_env_file() is False


def test_local_directories_are_created(qs, tmp_path):
    qs.create_directories()
    for name in ("logs", "data", "results", "credentials"):
        assert (tmp_path / name).is_dir()


def test_failing_unit_tests_do_not_stop_the_demo(qs, monkeypatch, capsys):
    monkeypatch.setattr(qs.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=1))
    assert qs.run_unit_tests() is False
    assert "does not stop the demo" in capsys.readouterr().out


def test_the_demo_runs_the_paper_bot_with_fixed_arguments(qs, monkeypatch, capsys):
    assert qs.run_demo() is True
    cmd = qs._calls[-1]
    assert "scripts/xauusd_bot.py" in cmd
    assert cmd[cmd.index("--mode") + 1] == "paper"
    assert cmd[cmd.index("--capital") + 1] == "10000"
    assert "results/xauusd_paper_results.json" in capsys.readouterr().out


def test_a_failed_demo_is_reported(qs, monkeypatch):
    monkeypatch.setattr(qs.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=1))
    assert qs.run_demo() is False


def _stub_steps(qs, monkeypatch, *, interpreter=True, deps=True, env=True, demo=True):
    calls = []
    monkeypatch.setattr(qs, "check_interpreter", lambda: calls.append("interp") or interpreter)
    monkeypatch.setattr(
        qs, "ensure_venv_and_dependencies", lambda skip_install: calls.append(("deps", skip_install)) or deps
    )
    monkeypatch.setattr(qs, "create_env_file", lambda: calls.append("env") or env)
    monkeypatch.setattr(qs, "create_directories", lambda: calls.append("dirs"))
    monkeypatch.setattr(qs, "run_unit_tests", lambda: calls.append("tests") or True)
    monkeypatch.setattr(qs, "run_demo", lambda: calls.append("demo") or demo)
    return calls


def test_main_runs_every_step_in_order(qs, monkeypatch):
    calls = _stub_steps(qs, monkeypatch)
    assert qs.main([]) == 0
    assert calls == ["interp", ("deps", False), "env", "dirs", "tests", "demo"]


def test_main_flags_skip_steps(qs, monkeypatch):
    calls = _stub_steps(qs, monkeypatch)
    assert qs.main(["--skip-install", "--skip-tests", "--skip-demo"]) == 0
    assert calls == ["interp", ("deps", True), "env", "dirs"]


def test_main_stops_at_the_first_failed_required_step(qs, monkeypatch):
    calls = _stub_steps(qs, monkeypatch, env=False)
    assert qs.main([]) == 1
    assert calls == ["interp", ("deps", False), "env"]


def test_main_returns_one_when_the_demo_fails(qs, monkeypatch):
    _stub_steps(qs, monkeypatch, demo=False)
    assert qs.main([]) == 1


def test_main_stops_on_an_unsupported_interpreter(qs, monkeypatch):
    calls = _stub_steps(qs, monkeypatch, interpreter=False)
    assert qs.main([]) == 1
    assert calls == ["interp"]


def _vi(major: int, minor: int):
    class _VI(tuple):
        @property
        def major(self):
            return self[0]

        @property
        def minor(self):
            return self[1]

    return _VI((major, minor, 0, "final", 0))
