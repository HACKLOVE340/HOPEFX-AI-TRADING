#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/create_superadmin.py
============================
Create or reset the superadmin account.

Usage
-----
    python scripts/create_superadmin.py
    python scripts/create_superadmin.py --email sa@hopefx.io --username superadmin
    python scripts/create_superadmin.py --reset   # reset password for existing superadmin
    python scripts/create_superadmin.py --clear-2fa --force \
        --email superadmin@hopefx.io   # lost second factor: clear the enrolment

Password rules enforced:
  - Minimum 16 characters
  - At least 1 uppercase, 1 lowercase, 1 digit, 1 special character

Safe to run multiple times — updates the user if it already exists.

``--clear-2fa`` is the recovery path for a **lost or unrecoverable second
factor**, and it exists because there was none. Login requires a TOTP code once
an account is enrolled, and ``/auth/2fa/setup`` requires a session — so an
account whose secret is gone (device lost, restored database, regenerated
``CONFIG_ENCRYPTION_KEY``) could not be recovered through the API at all, and the
2026-10-13 sandbox rebuild locked the audit's own superadmin out exactly that
way. The console is the last resort that is already root-equivalent, so the
recovery lives here rather than in a route, and it is deliberately awkward:

  * it is never implied by ``--reset`` — the flag has to be named;
  * it requires ``--force`` outside development, so a stray run against a real
    deployment cannot quietly downgrade an administrator to a single factor;
  * it only ever *clears*; re-enrolment still goes through the account's own
    authenticated routes, so the next factor is proved the normal way;
  * the password hash is left alone — this recovers the factor, not the account;
  * and the change is written to the tamper-evident ``audit_log`` chain, because
    a second factor being removed is exactly the kind of event an audit log is
    for.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import string
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# Do NOT `os.environ.setdefault("APP_ENV", "development")` here. That used to
# default an UNSET APP_ENV to development, unlike the rest of the platform
# (`utils.production_guard.current_env`, where unset means production) — and
# it mutated the process environment, so `database.schema_state
# .create_all_for_local_use` (called below) also read "development" and ran
# `create_all()` against whatever DATABASE_URL an operator who forgot to set
# APP_ENV happened to be pointed at. Leaving APP_ENV alone lets `current_env()`
# apply its own fail-safe default, exactly like every other codepath here. A
# contributor doing local dev work sets APP_ENV=development themselves (e.g.
# via the `.env` `scripts/bootstrap_dev.py` writes).
os.environ.setdefault("SECURITY_JWT_SECRET", "dev_secret_for_superadmin_seed_script_32c")
os.environ.setdefault("DATABASE_URL", "sqlite:///hopefx.db")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from auth.jwt import create_access_token, hash_password
from database.models import Base
from database.user_models import User, UserRole, UserStatus
import logging

logger = logging.getLogger(__name__)


# ── Password policy ───────────────────────────────────────────────────────────

_SPECIAL = "!@#$%^&*()-_=+[]{}|;:,.<>?"


def _generate_password() -> str:
    """
    Generate a cryptographically random password that satisfies the policy:
    16 chars, guaranteed uppercase + lowercase + digit + special.
    """
    while True:
        # Build from guaranteed character classes first
        parts = [
            secrets.choice(string.ascii_uppercase),
            secrets.choice(string.ascii_uppercase),
            secrets.choice(string.ascii_lowercase),
            secrets.choice(string.ascii_lowercase),
            secrets.choice(string.digits),
            secrets.choice(string.digits),
            secrets.choice(_SPECIAL),
            secrets.choice(_SPECIAL),
        ]
        # Fill remaining 8 chars from full pool
        pool = string.ascii_letters + string.digits + _SPECIAL
        parts += [secrets.choice(pool) for _ in range(8)]
        # Shuffle so the guaranteed chars aren't always at the front
        secrets.SystemRandom().shuffle(parts)
        pw = "".join(parts)
        if _validate_password(pw) is None:
            return pw


def _validate_password(pw: str) -> str | None:
    """Return an error message if the password fails policy, else None."""
    if len(pw) < 16:
        return "Password must be at least 16 characters."
    if not re.search(r"[A-Z]", pw):
        return "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", pw):
        return "Password must contain at least one lowercase letter."
    if not re.search(r"\d", pw):
        return "Password must contain at least one digit."
    if not re.search(r"[!@#$%^&*()\-_=+\[\]{}|;:,.<>?]", pw):
        return "Password must contain at least one special character (!@#$%^&*…)."
    return None


# ── DB helpers ────────────────────────────────────────────────────────────────


def _get_engine():
    from database.dsn import sync_database_url

    db_url = sync_database_url(os.environ.get("DATABASE_URL", "sqlite:///hopefx.db"))
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    return create_engine(db_url, connect_args=connect_args)


def _clear_login_lockout(session, user) -> int:
    """Remove the account's recorded failed attempts, in the DB and in Redis.

    The lockout is derived from recent `login_attempts` rows (and mirrored into Redis
    while a lock is live), so deleting the rows is what actually unlocks the account —
    deleting only the Redis key is reversed by the next request, because the DB count is
    re-read first. Returns the number of rows removed.
    """
    from database.user_models import LoginAttempt

    removed = (
        session.query(LoginAttempt)
        .filter(LoginAttempt.user_id == str(user.id), LoginAttempt.success.is_(False))
        .delete(synchronize_session=False)
    )
    try:
        # `get_sync_redis()` is the canonical sync client: it applies the deployment's
        # TLS rule and password injection, and returns None when no Redis is configured.
        from cache.redis_client import get_sync_redis

        client = get_sync_redis()
        if client is not None:
            for key in (f"hopefx:auth:lockout:{user.id}", f"hopefx:auth:failures:{user.id}"):
                client.delete(key)
    except Exception as exc:  # Redis is optional here; the DB rows are the lockout
        print(f"  (Redis lockout keys not cleared: {exc})")
    return int(removed or 0)


def _create_or_update(email: str, username: str, password: str, reset: bool) -> dict:
    from database.schema_state import create_all_for_local_use

    engine = _get_engine()
    # dev/test only: in production the schema comes from `alembic upgrade head`.
    create_all_for_local_use(Base.metadata, engine, caller="create_superadmin")
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        existing = session.query(User).filter((User.email == email.lower()) | (User.username == username)).first()

        hashed = hash_password(password)

        if existing:
            if not reset:
                return {
                    "action": "exists",
                    "user_id": str(existing.id),
                    "username": existing.username,
                    "email": existing.email,
                    "role": existing.role,
                }
            existing.hashed_password = hashed
            existing.role = UserRole.SUPERADMIN.value
            existing.status = UserStatus.ACTIVE.value
            existing.is_email_verified = True
            existing.email_verify_token = None
            existing.email_verify_expires = None
            # Clear the brute-force lockout as part of the reset. `--reset` is the
            # platform's recovery path, and a lockout left over from the operator's own
            # failed attempts (or from an attacker's) meant the recovery printed a working
            # password that the login route refused for the rest of the window with
            # "Account locked" — found live on 2026-10-14, where a reset was followed by
            # two 401s and a 15-minute wait. Unlocking is logged, like every other
            # change this script makes.
            unlocked = _clear_login_lockout(session, existing)
            session.commit()
            return {
                "action": "reset",
                "unlocked_failed_attempts": unlocked,
                "user_id": str(existing.id),
                "username": existing.username,
                "email": existing.email,
                "role": existing.role,
            }

        user = User(
            id=str(uuid.uuid4()),
            email=email.lower().strip(),
            username=username.strip(),
            hashed_password=hashed,
            role=UserRole.SUPERADMIN.value,
            status=UserStatus.ACTIVE.value,
            is_email_verified=True,
            email_verify_token=None,
            email_verify_expires=None,
        )
        session.add(user)
        session.commit()
        return {
            "action": "created",
            "user_id": str(user.id),
            "username": user.username,
            "email": user.email,
            "role": user.role,
        }
    finally:
        session.close()


def _clear_second_factor(email: str, username: str, reason: str) -> dict:
    """Clear an account's enrolled second factor and record it in the audit chain.

    Deliberately narrow: it clears the enrolment, leaves the password hash and the
    role untouched, and audits the act. It does not enrol anything — a replacement
    factor has to be proved through the account's own authenticated routes, which
    is also what makes this a recovery rather than a bypass.
    """
    import hashlib
    import json

    from sqlalchemy.orm import sessionmaker

    from database.models import AuditLogEntry, Base
    from database.schema_state import create_all_for_local_use

    engine = _get_engine()
    create_all_for_local_use(Base.metadata, engine, caller="create_superadmin --clear-2fa")
    session = sessionmaker(bind=engine)()
    try:
        user = session.query(User).filter((User.email == email.lower()) | (User.username == username)).first()
        if user is None:
            return {"action": "no_such_account", "email": email}
        if not user.totp_enabled and not user.totp_secret:
            return {"action": "not_enrolled", "user_id": str(user.id), "email": user.email}

        was_enrolled = bool(user.totp_enabled)
        had_secret = bool(user.totp_secret)
        user.totp_enabled = False
        user.totp_secret = None
        session.flush()

        # Audit it in the same chain the API writes to: sequence, previous hash,
        # this entry's fields. A second factor being removed must be as visible as
        # a login is.
        actor = f"console:{os.environ.get('USER', 'operator')}"
        detail = json.dumps(
            {"email": user.email, "user_id": str(user.id), "reason": reason, "was_enrolled": was_enrolled}
        )
        last = session.query(AuditLogEntry).order_by(AuditLogEntry.sequence_number.desc()).first()
        seq = (last.sequence_number + 1) if last else 1
        prev_hash = last.hash_chain if last else "0" * 64
        now = datetime.now(timezone.utc)
        chain_input = f"{prev_hash}:{seq}:{actor}:second_factor.cleared:{detail}:{now.isoformat()}"
        session.add(
            AuditLogEntry(
                sequence_number=seq,
                timestamp=now,
                created_at=now,
                level="CRITICAL",
                category="SUPERADMIN",
                actor=actor,
                action="second_factor.cleared",
                data_json=json.dumps({"detail": detail}),
                hash_chain=hashlib.sha256(chain_input.encode()).hexdigest(),
                event_type="superadmin.second_factor.cleared",
                user_id=str(user.id),
                detail=detail,
                ip_address=None,
            )
        )
        session.commit()
        return {
            "action": "cleared",
            "user_id": str(user.id),
            "email": user.email,
            "had_secret": had_secret,
            "audit_sequence": seq,
        }
    finally:
        session.close()


def _generate_token(user_id: str) -> str:
    """Generate a short-lived (15 min) JWT for immediate login verification."""
    from auth.jwt import _get_access_token_expire_minutes
    from datetime import timedelta

    return create_access_token(
        data={"sub": user_id, "role": "superadmin", "type": "access"},
        expires_delta=timedelta(minutes=_get_access_token_expire_minutes()),
    )


# ── Main ──────────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="Create or reset HOPEFX superadmin account")
    parser.add_argument("--email", default="superadmin@hopefx.io", help="Superadmin email")
    parser.add_argument("--username", default="superadmin", help="Superadmin username")
    parser.add_argument("--password", default=None, help="Password (auto-generated if omitted)")
    parser.add_argument("--reset", action="store_true", help="Reset password if user already exists")
    parser.add_argument(
        "--clear-2fa",
        action="store_true",
        help=(
            "Recovery for a lost or unrecoverable second factor: clears the enrolled factor so the "
            "locked-out operator can sign in with their password and enrol a replacement"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Required by --clear-2fa outside development: without it a stray run against a real deployment is refused",
    )
    parser.add_argument(
        "--reason", default="", help="Why the second factor is being cleared; recorded in the audit chain"
    )
    args = parser.parse_args()

    if args.clear_2fa:
        # Fail closed outside development. `current_env()` treats an UNSET APP_ENV
        # as production, so forgetting to configure the environment refuses rather
        # than downgrades.
        from utils.production_guard import current_env

        env = current_env()
        if env not in ("development", "test") and not args.force:
            sys.stderr.write(
                f"\n[REFUSED] --clear-2fa removes a second factor and APP_ENV is {env!r}.\n"
                "          Pass --force if that is genuinely what you intend, and say why with --reason.\n\n"
            )
            sys.exit(2)
        outcome = _clear_second_factor(args.email, args.username, args.reason)
        if outcome["action"] == "no_such_account":
            sys.stderr.write(f"\n[ERROR] no account matches {args.email!r} or {args.username!r}\n\n")
            sys.exit(1)
        if outcome["action"] == "not_enrolled":
            sys.stdout.write(f"\n[INFO] {outcome['email']} has no enrolled second factor — nothing to clear.\n\n")
            return
        sys.stdout.write(
            "\n" + "=" * 60 + f"\n  SECOND FACTOR CLEARED — {outcome['email']}\n" + "=" * 60 + "\n"
            f"  Secret removed : {outcome['had_secret']}\n"
            f"  Environment    : {env}\n"
            f"  Audit sequence : {outcome['audit_sequence']}\n"
            "\n"
            "  The account can log in with its password alone until it enrols again.\n"
            "  Enrol the replacement through POST /api/v1/auth/2fa/setup then /confirm,\n"
            "  signed in as this account — the new factor is proved the normal way.\n" + "=" * 60 + "\n\n"
        )
        return

    # ── Validate or generate password ─────────────────────────────────────────
    if args.password:
        err = _validate_password(args.password)
        if err:
            # Write validation error to stderr directly — not via the logger —
            # so the taint path from args.password never reaches a log sink.
            sys.stderr.write(f"\n[ERROR] {err}\n\n")
            sys.exit(1)
        password = args.password
        auto_generated = False
    else:
        password = _generate_password()
        auto_generated = True

    # ── Write to DB ───────────────────────────────────────────────────────────
    result = _create_or_update(args.email, args.username, password, args.reset)

    if result["action"] == "exists":
        logger.info("\n[INFO] Superadmin '%s' already exists (role=%s).", result["username"], result["role"])
        logger.info("       Use --reset to update the password.\n")
        return

    # ── Generate a verification token ─────────────────────────────────────────
    try:
        token = _generate_token(result["user_id"])
        token_line = f"  Bearer Token : {token}"  # nosec B105 — display string, not a credential
        token_note = "  (valid 15 min — use in Authorization: Bearer <token> header or Swagger UI)"  # nosec B105 — instructional text, not a secret  # noqa: S105
    except Exception:
        token_line = "  Bearer Token : (JWT secret not set — run app.py to generate)"  # nosec B105 — display string, not a credential  # noqa: S105
        token_note = ""  # nosec B105 — empty string, not a credential

    # ── Save credentials to restricted file ───────────────────────────────────
    pw_file = ROOT / "superadmin_credentials.txt"
    now_iso = datetime.now(timezone.utc).isoformat()
    file_content = (
        f"HOPEFX Superadmin Credentials — {now_iso}\n"
        f"{'=' * 60}\n"
        f"Email    : {args.email}\n"
        f"Username : {args.username}\n"
        f"Password : {password}\n"
        f"Role     : superadmin\n"
        f"Action   : {result['action']}\n"
        f"{'=' * 60}\n"
        f"DELETE THIS FILE after saving credentials to a password manager.\n"
    )
    fd = os.open(str(pw_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # nosec B106 - intentional credential file, mode 0o600 restricts to owner only
    try:
        os.write(fd, file_content.encode())
    finally:
        os.close(fd)

    # ── Print summary ─────────────────────────────────────────────────────────
    # Credential values are written to sys.stdout directly (not via the logger)
    # so that log-aggregation pipelines never capture plaintext secrets.
    action_label = "CREATED" if result["action"] == "created" else "RESET"

    def _out(line: str = "") -> None:
        sys.stdout.write(line + "\n")

    _out()
    _out("=" * 60)
    _out(f"  SUPERADMIN {action_label} SUCCESSFULLY")
    _out("=" * 60)
    _out(f"  Email    : {args.email}")
    _out(f"  Username : {args.username}")
    if auto_generated:
        # One-time display of auto-generated credential — intentional, goes to
        # stdout only (not the logging system) to avoid log-sink exposure.
        _out(f"  Password : {password}   <- SAVE THIS NOW")
    else:
        _out("  Password : (your supplied value)")
    _out("  Role     : superadmin")
    _out(f"  User ID  : {result['user_id']}")
    if "unlocked_failed_attempts" in result:
        # Printed because it is the difference between "you can log in now" and "you can
        # log in in 15 minutes" — the lockout said the latter while looking like a bad
        # password, which is how a recovery path turns into a support ticket.
        _out(f"  Lockout  : cleared ({result['unlocked_failed_attempts']} failed attempt(s) removed)")
    _out()
    _out(token_line)
    if token_note:
        _out(token_note)
    _out()
    _out("  Login endpoint : POST /api/auth/login")
    _out('  Body           : {"username": "' + args.username + '", "password": "<password>"}')
    _out("  Swagger UI     : /docs")
    _out("  Superadmin UI  : /api/superadmin/")
    _out()
    _out(f"  Credentials saved to: {pw_file}")
    _out("  WARNING: Delete that file after saving to a password manager.")
    _out("=" * 60)
    _out()


if __name__ == "__main__":
    main()
