# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_a_lost_second_factor_can_be_cleared.py
======================================================
The recovery path for an account whose second factor is gone.

The 2026-10-13 sandbox rebuild hit this and there was no way out. `bootstrap_dev.py`
regenerated `.env` — including `CONFIG_ENCRYPTION_KEY`, which is what encrypts
`User.totp_secret` at rest — and the superadmin's stored secret became
undecryptable. The consequences composed into a deadlock nobody had written down:

* `/auth/login` answers **401 "2FA code required"** for an enrolled account;
* `POST /auth/2fa/setup` requires an authenticated session;
* `POST /auth/2fa/disable` requires a valid code from the factor being disabled.

So the account could not be recovered through the API at all. The audit's own
superadmin was locked out of the deployment it was auditing, and the only
"procedure" that existed was editing the database by hand — which is worse than
no procedure, because it is unauditable and unrepeatable.

What this file pins about the fix (`scripts/create_superadmin.py --clear-2fa`):

* **it recovers the account** — after clearing, the enrolment is gone and the
  account can log in with its password, which is what makes re-enrolment possible;
* **it is not implied** — `--reset` alone must NOT clear a second factor, so
  rotating a password never silently downgrades an administrator;
* **it fails closed outside development** — an unset `APP_ENV` counts as
  production here, as it does everywhere else in the platform, and `--force` is
  required before a real deployment's factor can be removed;
* **it says so when there is nothing to do** — an account with no enrolment is
  reported, not "cleared", so a caller cannot read success from a no-op;
* **it is audited** — the act lands in the tamper-evident `audit_log` chain with
  the reason recorded, because removing a second factor is precisely the event
  such a log exists for;
* **it recovers the factor and not the account** — the password hash is untouched.

Everything runs against a temporary SQLite database; the deployment's own is
never opened.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "create_superadmin.py"


# ── Helpers ──────────────────────────────────────────────────────────────────


def _run(args: list[str], *, db: Path, env: str | None) -> subprocess.CompletedProcess[str]:
    """Run the script as an operator would: as a process, against `db`."""
    import os

    environment = dict(os.environ)
    environment["DATABASE_URL"] = f"sqlite:///{db}"
    environment["SECURITY_JWT_SECRET"] = "a-test-secret-long-enough-for-the-jwt-signer"
    environment["CONFIG_ENCRYPTION_KEY"] = "a-test-encryption-key"
    if env is None:
        environment.pop("APP_ENV", None)
    else:
        environment["APP_ENV"] = env
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=environment,
        cwd=ROOT,
        timeout=120,
        check=False,
    )


def _seed(db: Path) -> str:
    """Create a superadmin in `db`; return its user id."""
    out = _run(
        [
            "--email",
            "recovery@hopefx.io",
            "--username",
            "recovery-operator",
            "--password",
            "Str0ng-Passw0rd-For-Tests!",
        ],
        db=db,
        env="development",
    )
    assert out.returncode == 0, out.stdout + out.stderr
    return _user_id(db)


def _enrol(db: Path, secret: str = "JBSWY3DPEHPK3PXP") -> None:
    """Put an enrolled (encrypted) second factor on the account, as enrolment does."""
    code = (
        "import os, sys, pathlib\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "sys.path.insert(0, str(pathlib.Path('.') / 'scripts'))\n"
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('seed', {str(SCRIPT)!r})\n"
        "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)\n"
        "from sqlalchemy.orm import sessionmaker\n"
        "from sqlalchemy import create_engine\n"
        "from database.user_models import User\n"
        "from auth.service import encrypt_totp_secret\n"
        "engine = create_engine(os.environ['DATABASE_URL'])\n"
        "s = sessionmaker(bind=engine)()\n"
        "u = s.query(User).filter_by(email='recovery@hopefx.io').first()\n"
        f"u.totp_secret = encrypt_totp_secret({secret!r})\n"
        "u.totp_enabled = True\n"
        "s.commit(); s.close()\n"
        "print('enrolled')\n"
    )
    import os

    environment = dict(os.environ)
    environment["DATABASE_URL"] = f"sqlite:///{db}"
    environment["CONFIG_ENCRYPTION_KEY"] = "a-test-encryption-key"
    environment["SECURITY_JWT_SECRET"] = "a-test-secret-long-enough-for-the-jwt-signer"
    environment["APP_ENV"] = "development"
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=environment,
        cwd=ROOT,
        timeout=120,
        check=False,
    )
    assert out.returncode == 0, out.stdout + out.stderr


def _read_state(db: Path) -> dict[str, object]:
    import sqlite3

    con = sqlite3.connect(db)
    try:
        row = con.execute(
            "select id, totp_enabled, totp_secret, hashed_password from users where email='recovery@hopefx.io'"
        ).fetchone()
        assert row is not None
        audits = con.execute(
            "select sequence_number, level, action, detail, hash_chain from audit_log where action='second_factor.cleared'"
        ).fetchall()
        return {
            "user_id": row[0],
            "totp_enabled": bool(row[1]),
            "totp_secret": row[2],
            "hashed_password": row[3],
            "clear_audits": audits,
        }
    finally:
        con.close()


def _user_id(db: Path) -> str:
    state = _read_state(db)
    return str(state["user_id"])


# ── The controls ─────────────────────────────────────────────────────────────


def test_a_lost_factor_can_be_cleared_and_the_path_back_in_reopens(tmp_path: Path) -> None:
    """The incident: enrolled, secret unrecoverable, no way to answer the challenge."""
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)
    assert _read_state(db)["totp_enabled"] is True

    out = _run(["--email", "recovery@hopefx.io", "--clear-2fa", "--reason", "device lost"], db=db, env="development")
    assert out.returncode == 0, out.stdout + out.stderr

    state = _read_state(db)
    assert state["totp_enabled"] is False
    assert state["totp_secret"] is None
    assert "SECOND FACTOR CLEARED" in out.stdout


def test_the_recovery_leaves_the_password_alone(tmp_path: Path) -> None:
    """It recovers the factor, not the account: the credential that stays is the password."""
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)
    before = _read_state(db)["hashed_password"]

    _run(["--email", "recovery@hopefx.io", "--clear-2fa"], db=db, env="development")

    assert _read_state(db)["hashed_password"] == before


def test_reset_alone_never_clears_a_second_factor(tmp_path: Path) -> None:
    """A password rotation must not silently downgrade an administrator to one factor."""
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)

    out = _run(
        ["--email", "recovery@hopefx.io", "--reset", "--password", "Another-Str0ng-Passw0rd!"],
        db=db,
        env="development",
    )
    assert out.returncode == 0, out.stdout + out.stderr

    state = _read_state(db)
    assert state["totp_enabled"] is True
    assert state["totp_secret"] is not None
    assert state["clear_audits"] == []


@pytest.mark.parametrize("env", ["production", "staging", None])
def test_it_fails_closed_outside_development(tmp_path: Path, env: str | None) -> None:
    """`None` is the interesting case: an unset APP_ENV counts as production, as it does platform-wide."""
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)

    out = _run(["--email", "recovery@hopefx.io", "--clear-2fa"], db=db, env=env)

    assert out.returncode == 2, out.stdout + out.stderr
    assert "REFUSED" in out.stderr
    assert _read_state(db)["totp_enabled"] is True


def test_force_is_what_unlocks_a_non_development_deployment(tmp_path: Path) -> None:
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)

    out = _run(
        ["--email", "recovery@hopefx.io", "--clear-2fa", "--force", "--reason", "device lost, break-glass"],
        db=db,
        env="production",
    )

    assert out.returncode == 0, out.stdout + out.stderr
    assert _read_state(db)["totp_enabled"] is False


def test_the_act_lands_in_the_audit_chain_with_its_reason(tmp_path: Path) -> None:
    """Removing a second factor is exactly what a tamper-evident log is for."""
    db = tmp_path / "recovery.db"
    _seed(db)
    _enrol(db)

    _run(["--email", "recovery@hopefx.io", "--clear-2fa", "--reason", "phone in the harbour"], db=db, env="development")

    audits = _read_state(db)["clear_audits"]
    assert len(audits) == 1
    seq, level, action, detail, hash_chain = audits[0]
    assert level == "CRITICAL"
    assert action == "second_factor.cleared"
    assert "phone in the harbour" in detail
    assert len(hash_chain) == 64


def test_an_account_with_nothing_enrolled_is_reported_not_cleared(tmp_path: Path) -> None:
    """A no-op must not read as success, or a caller believes a factor was removed."""
    db = tmp_path / "recovery.db"
    _seed(db)

    out = _run(["--email", "recovery@hopefx.io", "--clear-2fa"], db=db, env="development")

    assert out.returncode == 0, out.stdout + out.stderr
    assert "nothing to clear" in out.stdout
    assert "SECOND FACTOR CLEARED" not in out.stdout
    assert _read_state(db)["clear_audits"] == []


def test_an_unknown_account_is_an_error_not_a_success(tmp_path: Path) -> None:
    db = tmp_path / "recovery.db"
    _seed(db)

    out = _run(["--email", "nobody@hopefx.io", "--clear-2fa"], db=db, env="development")

    assert out.returncode == 1
    assert "no account matches" in out.stderr


def test_the_recovery_is_explained_where_a_locked_out_operator_will_look(tmp_path: Path) -> None:
    """`--help` has to say what the flag is FOR, not only that it exists.

    Asserted against the program's real output rather than against the file's text:
    an operator who cannot sign in is running `--help`, and a docstring that no
    command displays would not have helped them.
    """
    out = _run(["--help"], db=tmp_path / "unused.db", env="development")

    assert out.returncode == 0
    assert "--clear-2fa" in out.stdout
    assert "--reason" in out.stdout
    assert "--force" in out.stdout
    assert "lost or unrecoverable second factor" in out.stdout
    assert "enrol a replacement" in out.stdout


def test_the_module_still_guards_its_imports(tmp_path: Path) -> None:
    """A guard against the file being edited into importing the app at import time."""
    spec = importlib.util.spec_from_file_location("_create_superadmin_probe", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module._clear_second_factor)
