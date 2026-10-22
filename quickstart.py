#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One-command local setup and paper-trading demo.

Run from anywhere:  python quickstart.py [--skip-install] [--skip-tests] [--skip-demo]

Steps (each stops the run on failure unless noted):
  1. Check the interpreter is Python 3.11 or 3.12 (the range pyproject.toml declares).
  2. Create ``.venv`` in the repository root and install ``requirements.txt`` into it.
     The system interpreter is never used for installs.
  3. Create ``.env`` with ``scripts/bootstrap_dev.py`` if it does not exist. That
     script is the verified local generator (the same one ``start.bat`` runs). Copying
     ``.env.example`` is not enough: its other ``CHANGE_ME_*`` placeholders make the
     startup validator refuse the app.
  4. Create the local ``logs``, ``data``, ``results`` and ``credentials`` directories.
  5. Run the unit tests (optional; a failure is reported but does not stop the run).
  6. Run the 60-second XAUUSD paper-trading demo, which writes
     ``results/xauusd_paper_results.json``.

Everything this writes is ignored by git (``.venv/``, ``.env``, ``logs/``, ``data/``,
``results/``, ``credentials/``).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
VENV = REPO / ".venv"
MIN_PY = (3, 11)
MAX_PY_EXCLUSIVE = (3, 13)


def venv_python() -> Path:
    """Path to the interpreter inside ``.venv`` on this platform."""
    if sys.platform == "win32":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def run(cmd: list[str], description: str) -> bool:
    """Run *cmd* in the repository root. Returns True on exit code 0."""
    print(f"\n{'=' * 60}\n{description}\n{'=' * 60}")
    print("$ " + " ".join(cmd), flush=True)
    result = subprocess.run(cmd, cwd=REPO, check=False)
    if result.returncode != 0:
        print(f"FAILED: {description} (exit {result.returncode})")
        return False
    return True


def check_interpreter() -> bool:
    if not (MIN_PY <= sys.version_info[:2] < MAX_PY_EXCLUSIVE):
        print(f"Python {sys.version_info.major}.{sys.version_info.minor} is not supported. Use Python 3.11 or 3.12.")
        return False
    return True


def ensure_venv_and_dependencies(skip_install: bool) -> bool:
    if not venv_python().exists():
        print("Creating .venv ...")
        if not run([sys.executable, "-m", "venv", str(VENV)], "Create virtual environment"):
            return False
    if skip_install:
        print("Skipping dependency installation (--skip-install).")
        return True
    python = str(venv_python())
    return run(
        [python, "-m", "pip", "install", "-q", "-r", "requirements.txt"],
        "Install dependencies into .venv",
    )


def create_env_file() -> bool:
    """Create ``.env`` through the verified dev bootstrap, if it is missing."""
    env_file = REPO / ".env"
    if env_file.exists():
        print(".env already exists; left unchanged.")
        return True
    return run(
        [str(venv_python()), "scripts/bootstrap_dev.py"],
        "Generate .env and seed the local users (scripts/bootstrap_dev.py)",
    )


def create_directories() -> None:
    for name in ("logs", "data", "results", "credentials"):
        (REPO / name).mkdir(parents=True, exist_ok=True)
    print("Local directories ready.")


def run_unit_tests() -> bool:
    ok = run(
        [str(venv_python()), "-m", "pytest", "tests/unit", "-q", "--tb=short"],
        "Unit tests (optional)",
    )
    if not ok:
        print("Some unit tests failed. This does not stop the demo.")
    return ok


def run_demo() -> bool:
    ok = run(
        [
            str(venv_python()),
            "scripts/xauusd_bot.py",
            "--mode",
            "paper",
            "--symbol",
            "XAUUSD",
            "--duration",
            "1",
            "--capital",
            "10000",
        ],
        "Paper-trading demo (about 60 seconds)",
    )
    if ok:
        print("Results: results/xauusd_paper_results.json")
        print("Next: python app.py (API)  |  docker compose up (stack)")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--skip-install", action="store_true", help="reuse .venv as it is")
    parser.add_argument("--skip-tests", action="store_true", help="do not run unit tests")
    parser.add_argument("--skip-demo", action="store_true", help="do not run the paper demo")
    args = parser.parse_args(argv)

    if not check_interpreter():
        return 1
    if not ensure_venv_and_dependencies(args.skip_install):
        return 1
    if not create_env_file():
        return 1
    create_directories()
    if not args.skip_tests:
        run_unit_tests()
    if not args.skip_demo and not run_demo():
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
