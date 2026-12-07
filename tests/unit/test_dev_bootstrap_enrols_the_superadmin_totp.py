# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The development superadmin gets a real second factor, because there is no other way in.

Owner decision 2026-11-23 removed the development exception to
``require_superadmin_2fa`` (``AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA``). A seeded
development superadmin without TOTP can sign in but reach no Super Admin route,
so ``scripts/bootstrap_dev.py`` (run as a script) enrols TOTP for it through the
same service calls the enrolment routes make, and prints the secret once.

Driven in a subprocess against a throwaway SQLite database, because
``database.connection`` binds ``DATABASE_URL`` at import. What is proved:

* development: the account ends ``totp_enabled``, the printed secret produces a
  code the account's own verifier accepts, and the secret is not stored in
  plain text in the database;
* a second run changes nothing and prints no secret;
* ``APP_ENV=production`` (and ``test``) refuses and leaves the account without TOTP;
* the app-start path (``bootstrap()`` without ``enrol_totp``) does not enrol.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.unit

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_DEV = _ROOT / "scripts/bootstrap_dev.py"
_PASSWORD = "dev-superadmin-password-for-tests"  # pragma: allowlist secret — test fixture


def _run(tmp_path: pathlib.Path, body: str, app_env: str = "development") -> dict:
    db = tmp_path / "dev.db"
    script = textwrap.dedent(
        f"""
        import contextlib, io, json, os, sys
        sys.path.insert(0, {str(_ROOT)!r})
        import importlib.util
        spec = importlib.util.spec_from_file_location("bootstrap_dev", {str(_DEV)!r})
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)

        def account():
            from sqlalchemy.orm import sessionmaker
            from database.user_models import User
            with sessionmaker(bind=dev._make_engine())() as s:
                u = s.query(User).filter_by(email=dev.DEFAULT_SUPERADMIN_EMAIL).first()
                return u and {{"id": str(u.id), "enabled": bool(u.totp_enabled), "stored": u.totp_secret}}

        dev._seed_superadmin()
        out = {{}}
        """
    ) + textwrap.dedent(body)
    env = {
        "PATH": "/usr/bin:/bin",
        "APP_ENV": app_env,
        "DATABASE_URL": f"sqlite:///{db}",
        "BOOTSTRAP_SUPERADMIN_PASSWORD": _PASSWORD,
        "CONFIG_ENCRYPTION_KEY": "a" * 64,
        "CONFIG_SALT": "b" * 32,
        "SECURITY_JWT_SECRET": "bootstrap-totp-test-secret-32-chars!!",  # pragma: allowlist secret — test fixture
        "PYTHONPATH": str(_ROOT),
    }
    proc = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    line = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")][-1]
    return json.loads(line[len("RESULT ") :])


_ENROL_AND_REPORT = """
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    first = dev.enrol_dev_superadmin_totp(verbose=False)
printed = buf.getvalue()
secret = next(
    (ln.split("secret:", 1)[1].strip() for ln in printed.splitlines() if "secret:" in ln), None
)
acct = account()
verified = None
if secret:
    import pyotp
    from sqlalchemy.orm import sessionmaker
    from auth.service import AuthService
    svc = AuthService(sessionmaker(bind=dev._make_engine()))
    # The bootstrap already used the current time step to confirm enrolment, and a
    # step is single-use (TRB-10), so prove the secret with the next step's code.
    import time as _time

    verified = svc.verify_totp_for_user(acct["id"], pyotp.TOTP(secret).at(_time.time() + 30))[0]

buf2 = io.StringIO()
with contextlib.redirect_stdout(buf2):
    second = dev.enrol_dev_superadmin_totp(verbose=False)
out.update(
    first=first,
    second=second,
    printed_secret=bool(secret),
    printed_uri="otpauth://" in printed,
    enabled=acct["enabled"],
    stored_is_plain=bool(secret) and acct["stored"] == secret,
    verified=verified,
    second_printed=buf2.getvalue(),
    after_second=account(),
    before_second_stored=acct["stored"],
)
print("RESULT " + json.dumps(out))
"""


def test_development_enrols_once_with_a_secret_that_verifies(tmp_path):
    result = _run(tmp_path, _ENROL_AND_REPORT)

    assert result["first"] == "enrolled"
    assert result["printed_secret"] and result["printed_uri"]
    assert result["enabled"] is True
    assert result["verified"] is True, "the printed secret does not produce a code the account accepts"
    assert result["stored_is_plain"] is False, "the TOTP secret was stored in plain text"


def test_a_second_run_changes_nothing_and_prints_no_secret(tmp_path):
    result = _run(tmp_path, _ENROL_AND_REPORT)

    assert result["second"] == "already_enrolled"
    assert result["second_printed"] == ""
    assert result["after_second"]["stored"] == result["before_second_stored"]


@pytest.mark.parametrize("app_env", ["production", "test", "staging"])
def test_a_non_development_environment_is_refused(tmp_path, app_env):
    body = """
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out["status"] = dev.enrol_dev_superadmin_totp(verbose=False)
out["printed"] = buf.getvalue()
out["account"] = account()
print("RESULT " + json.dumps(out))
"""
    result = _run(tmp_path, body, app_env=app_env)

    assert result["status"] == "refused"
    assert result["printed"] == ""
    assert result["account"]["enabled"] is False
    assert result["account"]["stored"] is None


def test_the_app_start_bootstrap_does_not_enrol(tmp_path):
    """`app.py` calls `bootstrap(verbose=True)`; its output is the server log, so no secret there."""
    body = """
dev._generate_env = lambda: False
dev.seed_ai_egress_policy = lambda verbose=True: "skipped"
dev.install_git_hooks = lambda verbose=True: False
dev.build_frontend = lambda verbose=True: False
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    dev.bootstrap(verbose=False)
out["printed"] = buf.getvalue()
out["account"] = account()
print("RESULT " + json.dumps(out))
"""
    result = _run(tmp_path, body)

    assert result["account"]["enabled"] is False
    assert "secret:" not in result["printed"]
