#!/usr/bin/env python3
"""Make sure one operator can answer a TOTP step-up, and leave the secret in /tmp.

    .venv/bin/python audit-2026-10/enrol_operator_2fa.py \
        --email superadmin@hopefx.io --secret-out /tmp/superadmin_totp_secret

Why this file exists: the checks that drive the step-up path need to *answer* a
challenge, which means they need the operator's TOTP secret. The secret itself is
stored encrypted at rest, and the plaintext is deliberately not recoverable on a
host that has lost `.env` — so after the 2026-10-13 recycle there was no way to
answer a challenge at all, and the F-84 evidence was irreproducible until an
enrolment was performed by hand.

It tries, in this order:

1. **Recover** the enrolled secret from the database and write it to
   ``--secret-out``. This is the normal path on a deployment that is already
   enrolled, and it never changes the account's second factor.
2. **Enrol** through the operator's own two routes (``/auth/2fa/setup`` then
   ``/auth/2fa/confirm``) when recovery is impossible, and say plainly that the
   previous factor was replaced. Replacing is the honest fallback: the
   alternative is a deployment whose checks cannot run.

The secret is written only to the path given, which is a scratch path by
convention (/tmp). It is never printed, never committed, and never placed on a
command line where `ps` would show it. The password is read from `.env` by key
(``BOOTSTRAP_SUPERADMIN_PASSWORD`` for superadmin@hopefx.io, and so on) or from
``--password-file``, so no credential reaches this process's argv either.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]

#: Scratch, not a tracked path: the plaintext secret the checks need never enters
#: the repository. `tempfile.gettempdir()` is `/tmp` on this host, which is what
#: the bootstrap recipe names, but spelled so it is not a hard-coded location.
SCRATCH = pathlib.Path(tempfile.gettempdir())

HTTP_OK = 200


def _env() -> dict[str, str]:
    """Parse `.env` the way the deployment does: first `=`, quotes stripped."""
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return values
    for raw in path.read_text().splitlines():
        entry = raw.strip()
        if not entry or entry.startswith("#") or "=" not in entry:
            continue
        key, _, value = entry.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _password_for(email: str, explicit_file: str | None) -> str:
    if explicit_file:
        return pathlib.Path(explicit_file).read_text().strip()
    key = {
        "superadmin@hopefx.io": "BOOTSTRAP_SUPERADMIN_PASSWORD",
        "admin@hopefx.io": "BOOTSTRAP_ADMIN_PASSWORD",
        "trader@hopefx.io": "BOOTSTRAP_TRADER_PASSWORD",
    }.get(email)
    if key:
        value = _env().get(key)
        if value:
            return value
    # An operator created later by scripts/create_superadmin.py has its password in
    # the scratch file that script's caller wrote, not in .env.
    for candidate in (SCRATCH / "review2_password",):
        if candidate.exists():
            return candidate.read_text().strip()
    raise SystemExit(f"no password known for {email}: pass --password-file")


def _recover(email: str, secret_out: pathlib.Path) -> bool:
    """Read the enrolled secret out of the database and write it to `secret_out`."""
    code = f"""
import os, pathlib, sqlite3, sys
sys.path.insert(0, {str(ROOT)!r})
for line in pathlib.Path({str(ROOT / ".env")!r}).read_text().splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        k, _, v = line.partition('=')
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from auth.service import decrypt_totp_secret
con = sqlite3.connect({str(ROOT / "hopefx.db")!r})
row = con.execute("select totp_enabled, totp_secret from users where email=?", ({email!r},)).fetchone()
if not row or not row[0] or not row[1]:
    print('not enrolled'); raise SystemExit(3)
try:
    secret = decrypt_totp_secret(row[1])
except Exception as exc:
    print(f'undecryptable: {{exc}}'); raise SystemExit(4)
out = pathlib.Path({str(secret_out)!r})
out.write_text(secret)
out.chmod(0o600)
print(f'recovered from the database ({{len(secret)}} chars)')
"""
    proc = subprocess.run([str(ROOT / ".venv/bin/python"), "-c", code], capture_output=True, text=True, check=False)
    print(f"  recovery: {proc.stdout.strip() or proc.stderr.strip()[:200]}")
    return proc.returncode == 0


def _enrol(email: str, password: str, secret_out: pathlib.Path, base: str) -> int:
    """Enrol through the operator's own routes, exactly as the SPA does."""
    import pyotp  # imported here so `--help` works without the venv

    jar = str(SCRATCH / f"enrol-{email.split('@')[0]}.jar")
    pathlib.Path(jar).unlink(missing_ok=True)
    csrf = ""

    def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
        nonlocal csrf
        cmd = [
            "curl",
            "-s",
            "-w",
            "\n%{http_code}",
            "-b",
            jar,
            "-c",
            jar,
            "-X",
            method,
            f"{base}{path}",
            "-H",
            "Content-Type: application/json",
        ]
        if csrf:
            cmd += ["-H", f"X-CSRF-Token: {csrf}"]
        if token:
            cmd += ["-H", f"Authorization: Bearer {token}"]
        if body is not None:
            cmd += ["-d", json.dumps(body)]
        out = subprocess.run(cmd, capture_output=True, text=True, check=False).stdout
        head, _, code = out.rpartition("\n")
        try:
            return int(code or 0), json.loads(head)
        except json.JSONDecodeError:
            return int(code or 0), {"raw": head[:300]}

    status, payload = call("GET", "/api/v1/auth/csrf-token")
    csrf = str(payload.get("csrf_token") or "")
    status, payload = call("POST", "/api/v1/auth/login", {"email": email, "password": password})
    if status != HTTP_OK:
        print(f"  login refused ({status}): {json.dumps(payload)[:200]}")
        return 1
    token = payload["access_token"]
    status, payload = call("POST", "/api/v1/auth/2fa/setup", token=token)
    if status != HTTP_OK:
        print(f"  2fa/setup refused ({status}): {json.dumps(payload)[:200]}")
        return 1
    secret = str(payload["secret"])
    status, payload = call("POST", "/api/v1/auth/2fa/confirm", {"code": pyotp.TOTP(secret).now()}, token=token)
    if status != HTTP_OK:
        print(f"  2fa/confirm refused ({status}): {json.dumps(payload)[:200]}")
        return 1
    secret_out.write_text(secret)
    secret_out.chmod(0o600)
    print(f"  enrolled through /auth/2fa/setup + /confirm; secret written to {secret_out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    parser.add_argument("--secret-out", required=True)
    parser.add_argument("--password-file", default=None)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--require-recovery",
        action="store_true",
        help="fail instead of enrolling when the stored secret cannot be recovered",
    )
    args = parser.parse_args()

    secret_out = pathlib.Path(args.secret_out)
    print(f"{args.email} → {secret_out}")
    if _recover(args.email, secret_out):
        return 0
    if args.require_recovery:
        print("  refusing to re-enrol: --require-recovery was given, so a replaced factor would be a surprise")
        return 1
    print("  enrolling (this REPLACES any second factor the account cannot prove it holds)")
    return _enrol(args.email, _password_for(args.email, args.password_file), secret_out, args.base)


if __name__ == "__main__":
    sys.exit(main())
