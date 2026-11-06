# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A generated .env must mean the same thing to every program that reads it.

Owner report, 2026-09-26: "the env file doesn't generate correctly" -- on Mac,
Windows and a VPS. Measured, 2026-10-01, by generating real files and loading
them with every reader this repository ships:

* python-dotenv (the app), Docker Compose (the stack), bash ``source`` (start.sh,
  scripts/start_prod.sh, scripts/preflight.sh) and start.ps1's own loader.

Python and Compose read every generated file correctly. Two shapes broke the
shell readers, and neither is visible to a Python test that reads the file back
with python-dotenv -- which is how every existing bootstrap test reads it:

1. **The repository path contains a space.** ``bootstrap_dev.py`` writes
   ``DATABASE_URL=sqlite:///<absolute repo path>/hopefx.db`` unquoted. Under
   ``C:/Users/John Smith/...`` or ``.../OneDrive - Company/...`` -- ordinary
   Windows and macOS paths -- bash reads ``DATABASE_URL=sqlite:///.../OneDrive``
   and then runs ``-`` as a command. start.sh has ``set -euo pipefail``, so it
   exits 127 at the ``source .env`` line and the server never starts. Measured.
2. **The file was generated on Windows.** ``Path.write_text`` with no
   ``newline=`` translates every ``\\n`` to ``os.linesep``, so the file is CRLF.
   bash then carries a ``\\r`` on every value (``API_PORT=$'8000\\r'``) and
   reports ``$'\\r': command not found`` for every blank line.

The fix is in the writers -- LF always, and a quoted value only where an
unquoted one would be misread -- plus start.ps1's loader, which kept the quotes
python-dotenv and Compose strip, so a quoted value reached the app with its
quotes on.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import pathlib
import shutil
import subprocess  # nosec B404 -- runs bash/pwsh with fixed arguments
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

_pyio = importlib.import_module("_pyio")
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP_DEV = ROOT / "scripts" / "bootstrap_dev.py"
BOOTSTRAP_ENV = ROOT / "scripts" / "bootstrap_env.py"
START_PS1 = ROOT / "start.ps1"

BASH = shutil.which("bash")
# CI has no PowerShell. The test that needs it says so when it skips rather than
# passing silently; set HOPEFX_PWSH to a pwsh binary to run it anywhere.
PWSH = os.environ.get("HOPEFX_PWSH") or shutil.which("pwsh")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load test module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _dev_env_at(tmp_path: Path, repo_dir: str) -> tuple[Path, str]:
    """Generate the dev .env as if the repository lived at *repo_dir*."""
    module = _load(BOOTSTRAP_DEV, "_bd_env_everywhere")
    repo = tmp_path / repo_dir
    repo.mkdir(parents=True)
    module.ENV_PATH = repo / ".env"
    module.DB_PATH = repo / "hopefx.db"
    module._DB_URL_PATH = str(module.DB_PATH)
    assert module._generate_env() is True
    return module.ENV_PATH, f"sqlite:///{module.DB_PATH}"


def _bash_sourced(env_file: Path, *names: str) -> dict[str, str]:
    """``set -a; source .env`` exactly as start.sh does, under its own ``set -euo pipefail``."""
    script = 'set -euo pipefail; set -a; source ./.env; set +a; for n in "$@"; do printf "%s=%s\\0" "$n" "${!n}"; done'
    bash = BASH
    if bash is None:
        pytest.skip("bash is required for environment-source compatibility checks")
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [bash, "-c", script, "bash", *names],
        cwd=env_file.parent,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, (
        f"`source .env` failed (exit {proc.returncode}) -- start.sh would stop here:\n"
        f"{proc.stderr.decode(errors='replace')[:600]}"
    )
    assert not proc.stderr, f"`source .env` printed errors:\n{proc.stderr.decode(errors='replace')[:600]}"
    pairs = [p for p in proc.stdout.decode().split("\0") if p]
    return dict(p.split("=", 1) for p in pairs)


# ── 1. A path with a space (or an apostrophe) ─────────────────────────────────


@pytest.mark.skipif(BASH is None, reason="needs bash, which start.sh runs under")
@pytest.mark.parametrize(
    "repo_dir",
    [
        "OneDrive - Company/hopefx repo",  # Windows OneDrive default, macOS "My Projects"
        "Users/John O'Brien/hopefx",  # an apostrophe: single quotes alone cannot carry it
    ],
)
def test_the_dev_env_survives_bash_source_from_a_path_with_spaces(tmp_path, repo_dir):
    env_file, expected_url = _dev_env_at(tmp_path, repo_dir)

    from_bash = _bash_sourced(env_file, "DATABASE_URL", "APP_ENV", "API_PORT")
    from_dotenv = dotenv_values(env_file)

    assert from_bash["DATABASE_URL"] == expected_url
    assert from_dotenv["DATABASE_URL"] == expected_url, "python-dotenv and bash disagree on the database"
    assert from_bash["APP_ENV"] == "development"
    assert from_bash["API_PORT"] == "8000"


def test_the_database_url_opens_the_file_it_names(tmp_path):
    from sqlalchemy import create_engine, text

    env_file, _ = _dev_env_at(tmp_path, "OneDrive - Company/hopefx repo")
    url = dotenv_values(env_file)["DATABASE_URL"]
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    engine.dispose()
    assert (env_file.parent / "hopefx.db").exists(), f"{url!r} opened a database somewhere else"


def test_a_path_that_needs_no_quoting_is_written_unquoted(tmp_path):
    """The common case stays byte-identical to what every launcher already reads."""
    env_file, expected_url = _dev_env_at(tmp_path, "plain_repo")
    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert f"DATABASE_URL={expected_url}" in lines


# ── 2. A file generated on Windows ────────────────────────────────────────────


@pytest.fixture
def windows_text_mode(monkeypatch):
    """Make ``Path.open`` translate newlines exactly as text mode does on Windows.

    The C ``io`` module bakes the platform's line separator in at build time, so
    patching ``os.linesep`` alone changes nothing on Linux. ``_pyio`` is CPython's
    pure-Python reference implementation of the same class and reads
    ``os.linesep`` when ``newline`` is None -- which is the Windows behaviour,
    reproduced faithfully on any OS.
    """
    monkeypatch.setattr(os, "linesep", "\r\n")

    def _open(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        return _pyio.open(self, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(pathlib.Path, "open", _open)


def test_the_simulation_does_produce_crlf(tmp_path, windows_text_mode):
    """Prove the fixture bites -- otherwise the two tests below assert nothing."""
    probe = tmp_path / "probe"
    probe.write_text("a=1\nb=2\n", encoding="utf-8")
    assert probe.read_bytes() == b"a=1\r\nb=2\r\n"


def test_bootstrap_dev_writes_lf_where_text_mode_writes_crlf(tmp_path, windows_text_mode):
    env_file, _ = _dev_env_at(tmp_path, "repo")
    crs = env_file.read_bytes().count(b"\r")
    assert crs == 0, f"{crs} carriage returns -- bash `source` keeps one on every value"


def test_bootstrap_env_writes_lf_where_text_mode_writes_crlf(tmp_path, windows_text_mode):
    module = _load(BOOTSTRAP_ENV, "_be_env_everywhere")
    out = tmp_path / ".env"
    rc = module.main(["--domain", "example.com", "--template", str(ROOT / ".env.example"), "--output", str(out)])
    assert rc == 0
    crs = out.read_bytes().count(b"\r")
    assert crs == 0, f"{crs} carriage returns -- bash `source` keeps one on every value"


# ── 3. The two hand-written readers strip quotes as python-dotenv does ────────


def _start_ps1_loader() -> str:
    """The .env-loading block of start.ps1, verbatim, so the test runs what ships."""
    lines = START_PS1.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if "Load .env into process environment" in line)
    end = next(i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("# ──"))
    return "\n".join(lines[start:end])


@pytest.mark.skipif(PWSH is None, reason="needs PowerShell (pwsh); set HOPEFX_PWSH to run it")
def test_start_ps1_loads_a_quoted_value_without_its_quotes(tmp_path):
    env_file, expected_url = _dev_env_at(tmp_path, "OneDrive - Company/hopefx repo")
    script = tmp_path / "load.ps1"
    script.write_text(
        _start_ps1_loader()
        + "\n'DATABASE_URL=' + [Environment]::GetEnvironmentVariable('DATABASE_URL')"
        + "\n'API_PORT=' + [Environment]::GetEnvironmentVariable('API_PORT')\n",
        encoding="utf-8",
    )
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [PWSH, "-NoProfile", "-NonInteractive", "-File", str(script)],
        cwd=env_file.parent,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    loaded = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    assert loaded["DATABASE_URL"] == expected_url
    assert loaded["API_PORT"] == "8000"


def test_the_bootstrap_fallback_reader_strips_quotes(tmp_path, monkeypatch):
    """Without python-dotenv, bootstrap_dev parses .env itself; it must agree with dotenv.

    Probed with its own keys: ``_load_env`` pre-seeds DATABASE_URL with
    ``setdefault`` before it reads the file, so asserting on DATABASE_URL would
    pass whatever the reader did.
    """
    module = _load(BOOTSTRAP_DEV, "_bd_env_fallback")
    module.ENV_PATH = tmp_path / ".env"
    module.ENV_PATH.write_text(
        "HOPEFX_PROBE_SQ='a b/c'\nHOPEFX_PROBE_DQ=\"it's\"\nHOPEFX_PROBE_BARE=x\n", encoding="utf-8"
    )
    expected = dotenv_values(module.ENV_PATH)

    monkeypatch.setitem(sys.modules, "dotenv", None)  # `from dotenv import ...` now raises ImportError
    for key in expected:
        monkeypatch.delenv(key, raising=False)
    module._load_env()
    assert (
        {k: os.environ[k] for k in expected}
        == expected
        == {
            "HOPEFX_PROBE_SQ": "a b/c",
            "HOPEFX_PROBE_DQ": "it's",
            "HOPEFX_PROBE_BARE": "x",
        }
    )
