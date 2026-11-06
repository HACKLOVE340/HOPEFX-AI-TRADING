# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""There is one production .env generator, and the shell scripts delegate to it (A21 item 2).

Decided 2026-10-22: ``scripts/bootstrap_env.py`` is the single generator.

Before that there were three: ``deployments/gen_env.sh``, the copy inlined in
``deployments/vps_bootstrap.sh``, and ``scripts/bootstrap_env.py``. Two templates
meant ``BOOTSTRAP_SUPERADMIN_EMAIL`` and ``DB_ENCRYPTION_KEY`` each went missing
from one side. The shell copies now call the Python generator, so these tests pin:

* neither shell script generates a secret itself (no ``openssl rand``, no
  ``gen_password``);
* ``gen_env.sh`` output has exactly the key set ``bootstrap_env.py`` produces,
  passes production startup validation, and derives its paste files from ``.env``;
* ``vps_bootstrap.sh`` keeps the one value a bundled-proxy VPS needs
  (``COMPOSE_PROFILES=standalone-proxy``) and nothing else differs.

Fresh deployments only: both generators refuse to touch an existing .env.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # nosec B404 -- runs bash/python with fixed arguments
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
GEN_ENV = ROOT / "deployments" / "gen_env.sh"
VPS_BOOTSTRAP = ROOT / "deployments" / "vps_bootstrap.sh"
BOOTSTRAP_ENV = ROOT / "scripts" / "bootstrap_env.py"

_MISSING = [t for t in ("bash",) if shutil.which(t) is None]

#: A command substitution that generates a secret, e.g. "$(openssl rand -hex 32)".
GENERATES_INLINE = re.compile(r"\$\(\s*openssl\s+rand\b")


def _sanitised_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL")}


def _stage_repo(dest: Path) -> None:
    """A copy of the generator and its template, with its own ROOT."""
    (dest / "deployments").mkdir(parents=True)
    (dest / "scripts").mkdir()
    shutil.copy2(GEN_ENV, dest / "deployments" / "gen_env.sh")
    shutil.copy2(BOOTSTRAP_ENV, dest / "scripts" / "bootstrap_env.py")
    shutil.copy2(ROOT / ".env.example", dest / ".env.example")


def _run_gen_env(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603 -- fixed argv
        ["bash", str(repo / "deployments" / "gen_env.sh"), "example.com", *args],
        cwd=repo,
        env=_sanitised_env(),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


@pytest.fixture(scope="module")
def gen_env_repo(tmp_path_factory) -> Path:
    if _MISSING:
        pytest.skip(f"gen_env.sh needs {', '.join(_MISSING)}")
    repo = tmp_path_factory.mktemp("gen_env")
    _stage_repo(repo)
    proc = _run_gen_env(repo)
    assert proc.returncode == 0, f"gen_env.sh failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}"
    return repo


@pytest.fixture(scope="module")
def gen_env_output(gen_env_repo) -> dict[str, str]:
    values = dotenv_values(gen_env_repo / ".env")
    return {k: v for k, v in values.items() if v is not None}


# ── the shell scripts delegate ─────────────────────────────────────────────


@pytest.mark.parametrize("script", [GEN_ENV, VPS_BOOTSTRAP], ids=["gen_env", "vps_bootstrap"])
def test_the_shell_script_calls_the_single_generator(script):
    text = script.read_text(encoding="utf-8")
    assert "scripts/bootstrap_env.py" in text


@pytest.mark.parametrize("script", [GEN_ENV, VPS_BOOTSTRAP], ids=["gen_env", "vps_bootstrap"])
def test_the_shell_script_generates_no_secret_itself(script):
    text = script.read_text(encoding="utf-8")
    assert not GENERATES_INLINE.search(text), f"{script.name} generates a secret inline"
    assert "gen_password" not in text, f"{script.name} has its own password generator"


def test_vps_bootstrap_keeps_the_proxy_profile_and_no_other_override():
    """The only value a bundled-proxy VPS adds on top of bootstrap_env.py's output."""
    text = VPS_BOOTSTRAP.read_text(encoding="utf-8")
    sets = re.findall(r"^\s*env_set\s+\"?([A-Z][A-Z0-9_]+)", text, flags=re.M)
    assert sets == ["COMPOSE_PROFILES"], f"vps_bootstrap.sh overrides more than the proxy profile: {sets}"


def test_the_bootstrap_env_generator_is_the_only_production_generator_file():
    """Nothing else in deployments/ keeps its own copy of the generator logic.

    Matches a generation expression, not the words: vps_reset.sh mentions
    `openssl rand` in an error message that tells an operator what to type.
    """
    offenders = [
        path.name
        for path in sorted((ROOT / "deployments").glob("*.sh"))
        if GENERATES_INLINE.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"generators still carrying their own secrets: {offenders}"


# ── gen_env.sh output ──────────────────────────────────────────────────────


def test_gen_env_output_has_the_same_keys_as_bootstrap_env(gen_env_repo, gen_env_output):
    direct = gen_env_repo / "direct.env"
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [
            sys.executable,
            str(gen_env_repo / "scripts" / "bootstrap_env.py"),
            "--domain",
            "example.com",
            "--output",
            str(direct),
        ],
        cwd=gen_env_repo,
        env=_sanitised_env(),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr[-1500:]
    direct_keys = {k for k, v in dotenv_values(direct).items() if v is not None}
    assert set(gen_env_output) == direct_keys


def test_gen_env_output_passes_production_startup_validation(gen_env_output):
    """Validated as the compose app container sees it: compose overrides the two DSNs."""
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env.update(gen_env_output)
    env["DATABASE_URL"] = f"postgresql://hopefx:{gen_env_output['POSTGRES_PASSWORD']}@postgres:5432/hopefx"
    env["REDIS_URL"] = f"redis://:{gen_env_output['REDIS_PASSWORD']}@redis:6379/0"
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from config.startup_validator import validate_environment, StartupValidationError\n"
        "try:\n    validate_environment(strict=False); print('PASS')\n"
        "except StartupValidationError as e:\n    print(e)\n"
    )
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, "-c", probe, str(ROOT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.stdout.strip().endswith("PASS"), proc.stdout[-2000:] + proc.stderr[-2000:]


def test_gen_env_generates_a_usable_column_encryption_key(gen_env_output, monkeypatch):
    raw = gen_env_output.get("DB_ENCRYPTION_KEY", "")
    assert raw, "gen_env.sh wrote no DB_ENCRYPTION_KEY -- EncryptedString columns lose their AES-GCM layer"

    from database import encryption

    monkeypatch.setenv("DB_ENCRYPTION_KEY", raw)
    key = encryption._load_key()
    assert key is not None and len(key) == 32, "the loader rejected the generated key, which disables encryption"


def test_no_value_carries_a_character_the_shell_readers_misread(gen_env_output):
    """`source .env` must read every value whole. Spaces are allowed only because the generator
    double-quotes them (see _shell_quote_if_spaced). A '#' that starts a value is safe: the shell
    only starts a comment on a '#' that begins a word, and the value begins after the '='.
    A '#' after whitespace is not safe, so it is rejected here."""
    bad = {k: v for k, v in gen_env_output.items() if re.search(r"[$`\"'\\]|\s#", v)}
    assert not bad, json.dumps(sorted(bad))


def test_the_generated_env_sources_cleanly(gen_env_repo):
    """The same check scripts/preflight.sh depends on: `set -a; source .env` prints nothing."""
    proc = subprocess.run(  # nosec B603 -- fixed argv
        ["bash", "-c", "set -a; . ./.env; set +a"],
        cwd=gen_env_repo,
        env=_sanitised_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0 and proc.stderr == "", proc.stderr[-800:]


def test_gen_env_writes_paste_files_derived_from_the_generated_env(gen_env_repo, gen_env_output):
    env_lines = [
        ln
        for ln in (gen_env_repo / ".env").read_text(encoding="utf-8").splitlines()
        if re.match(r"^[A-Z_][A-Z0-9_]*=", ln)
    ]
    paste = (gen_env_repo / ".env.paste.txt").read_text(encoding="utf-8").splitlines()
    assert paste == env_lines, "paste file must carry the same secrets as .env, with no comment lines"
    minimal = (gen_env_repo / ".env.paste.min.txt").read_text(encoding="utf-8").splitlines()
    assert minimal and set(minimal) <= set(paste)
    assert all(re.match(r"^[A-Z_][A-Z0-9_]*=", ln) for ln in minimal)


def test_gen_env_refuses_to_overwrite_without_force(gen_env_repo):
    before = (gen_env_repo / ".env").read_text(encoding="utf-8")
    proc = _run_gen_env(gen_env_repo)
    assert proc.returncode != 0
    assert (gen_env_repo / ".env").read_text(encoding="utf-8") == before


def test_gen_env_force_replaces_and_keeps_a_backup(gen_env_repo):
    before = (gen_env_repo / ".env").read_text(encoding="utf-8")
    proc = _run_gen_env(gen_env_repo, "--force")
    assert proc.returncode == 0, proc.stdout[-1500:] + proc.stderr[-1500:]
    assert (gen_env_repo / ".env").read_text(encoding="utf-8") != before
    backups = list(gen_env_repo.glob(".env.backup-*"))
    assert backups and backups[0].read_text(encoding="utf-8") == before


def test_the_documented_seed_step_accepts_gen_env_output(gen_env_output, tmp_path):
    """DEPLOYMENT.md's next step after generating is `scripts/bootstrap_prod.py`.

    Measured 2026-10-01 on a live stack: with gen_env.sh's output it exited 1 with
    "BOOTSTRAP_SUPERADMIN_EMAIL is not set", because the old template lacked the key.
    """
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env.update(gen_env_output)
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'seed.db'}"
    env["APP_ENV"] = "development"  # sqlite is refused in production; the seed logic is identical
    schema = (
        "import os, sys; sys.path.insert(0, sys.argv[1])\n"
        "from sqlalchemy import create_engine\n"
        "from database.models import Base\n"
        "import database.user_models  # noqa: F401 -- registers the users table\n"
        "Base.metadata.create_all(create_engine(os.environ['DATABASE_URL']))\n"
    )
    made = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, "-c", schema, str(ROOT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert made.returncode == 0, made.stderr[-1500:]
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, str(ROOT / "scripts" / "bootstrap_prod.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-1500:]
