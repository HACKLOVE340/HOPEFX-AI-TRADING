#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
scripts/create_admin.py
=======================
Create or reset an admin user for local / dev use.

Usage
-----
    python scripts/create_admin.py
    python scripts/create_admin.py --email admin@hopefx.io --username admin --password MyPass123!
    python scripts/create_admin.py --reset   # reset password for existing user

The user is created with:
  - role: admin
  - status: active
  - is_email_verified: True   (no email required)

Safe to run multiple times — updates the user if it already exists.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

# ── Bootstrap path & env ─────────────────────────────────────────────────────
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
os.environ.setdefault("SECURITY_JWT_SECRET", "dev_secret_for_admin_seed_script_32c")
os.environ.setdefault("DATABASE_URL", "sqlite:///hopefx.db")

# ── Imports ───────────────────────────────────────────────────────────────────
from sqlalchemy import create_engine

# Use the same hash_password as AuthService (auth.service uses pbkdf2_sha256 via passlib).
# auth.jwt uses bcrypt — a different scheme. Using the wrong one causes
# "hash could not be identified" at login time.
from auth.service import hash_password
from database.models import Base
from database.user_models import User, UserRole, UserStatus
import logging

logger = logging.getLogger(__name__)


def _get_engine():
    from database.dsn import sync_database_url

    db_url = sync_database_url(os.environ.get("DATABASE_URL", "sqlite:///hopefx.db"))
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    return create_engine(db_url, connect_args=connect_args)


def create_or_update_admin(email: str, username: str, password: str, reset: bool) -> None:
    from database.schema_state import create_all_for_local_use

    engine = _get_engine()
    # dev/test only: in production the schema comes from `alembic upgrade head`.
    create_all_for_local_use(Base.metadata, engine, caller="create_admin")

    from sqlalchemy.orm import sessionmaker

    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        existing = session.query(User).filter((User.email == email.lower()) | (User.username == username)).first()

        if existing and not reset:
            logger.info("\n[INFO] User '%s' already exists.", existing.username)
            logger.info("       Use --reset to update the password.\n")
            return

        hashed = hash_password(password)

        if existing:
            existing.hashed_password = hashed
            existing.role = UserRole.ADMIN.value
            existing.status = UserStatus.ACTIVE.value
            existing.is_email_verified = True
            existing.email_verify_token = None
            existing.email_verify_expires = None
            session.commit()
            logger.info("\n✅  Password reset for user '%s'", existing.username)
        else:
            user = User(
                id=str(uuid.uuid4()),
                email=email.lower().strip(),
                username=username.strip(),
                hashed_password=hashed,
                role=UserRole.ADMIN.value,
                status=UserStatus.ACTIVE.value,
                is_email_verified=True,
                email_verify_token=None,
                email_verify_expires=None,
            )
            session.add(user)
            session.commit()
            logger.info("\n✅  Admin user created: '%s'", username)

        logger.info("─" * 50)
        logger.info("  Email    : %s", email)
        logger.info("  Username : %s", username)
        # Do not echo the password here — it was either supplied by the caller
        # (who already knows it) or printed once by main() before this call.
        logger.info("  Password : (set — use the value shown above or your supplied value)")
        logger.info("  Role     : admin")
        logger.info("  Status   : active (email pre-verified)")
        logger.info("─" * 50)
        logger.info("\n  Login endpoint: POST /api/auth/login")
        logger.info('  Body: {"username": "<email or username>", "password": "<password>"}')
        logger.info("\n  Swagger UI: /docs")
        logger.info("  Dashboard : /app\n")

    finally:
        session.close()


def main():
    parser = argparse.ArgumentParser(description="Create or reset HOPEFX admin user")
    parser.add_argument("--email", default="admin@hopefx.io", help="Admin email")
    parser.add_argument("--username", default="admin", help="Admin username")
    parser.add_argument("--password", default=None, help="Password (auto-generated if omitted)")
    parser.add_argument("--reset", action="store_true", help="Reset password if user exists")
    args = parser.parse_args()

    if args.password is None:
        import secrets
        import string

        alphabet = string.ascii_letters + string.digits + "!@#$%"
        args.password = "".join(secrets.choice(alphabet) for _ in range(16))

        # Write the generated password to a mode-0600 restricted local file so
        # it survives terminal scroll. The user is instructed to delete it
        # immediately after saving to a password manager.
        # os.open with O_CREAT|O_WRONLY|O_TRUNC and mode=0o600 creates the file
        # with restricted permissions atomically — no world-readable window.
        import datetime as _dt

        pw_file = ROOT / "admin_password.txt"
        pw_content = (
            f"Admin password (generated {_dt.datetime.now().isoformat()}):\n"
            f"{args.password}\n"
            "Delete this file after saving the password to a password manager.\n"
        ).encode()
        fd = os.open(str(pw_file), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, pw_content)
        finally:
            os.close(fd)
        logger.info("[INFO] Auto-generated password written to: %s", pw_file)
        logger.info("[INFO] Delete that file after saving the password to a password manager.")

    create_or_update_admin(args.email, args.username, args.password, args.reset)


if __name__ == "__main__":
    main()
