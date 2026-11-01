#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/migrate_totp_secrets_to_vault.py
========================================
Re-encrypt legacy TOTP secrets from the ``CONFIG_ENCRYPTION_KEY`` Fernet format
to the ``KeyManager`` vault format (``v2:``).

Two stores hold TOTP ciphertext:

* ``users.totp_secret`` -- read and written through the ORM, so the outer
  ``EncryptedString`` layer (``DB_ENCRYPTION_KEY``) is handled for us. The
  inner value is the TOTP token.
* ``configurations`` rows whose key starts with ``2fa:secret:`` -- the value is
  a JSON string holding the TOTP token.

What it does
------------
1. Reads every TOTP value from both stores.
2. Classifies each one: already ``v2`` (checked), legacy (candidate), or
   unreadable (refuses to continue).
3. For every legacy value, decrypts it with ``CONFIG_ENCRYPTION_KEY``,
   re-encrypts it with the vault, and **verifies the new token decrypts back to
   the original secret** before anything is written.
4. With ``--apply``: takes a backup, then writes every candidate in one
   transaction and re-checks the stores afterwards.

Safety
------
* Dry run by default. Without ``--apply`` nothing is written.
* Refuses to run when ``HOPEFX_MASTER_KEY`` is missing, because a temporary
  development key would make the migrated values unreadable after a restart.
* Refuses to apply when any value is unreadable: fix or remove it first.
* Secrets are never printed. Reports contain counts and row references only.

Usage
-----
    python scripts/migrate_totp_secrets_to_vault.py            # dry run
    python scripts/migrate_totp_secrets_to_vault.py --apply --backup
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.totp_secret_codec import is_v2, legacy_fernet

logger = logging.getLogger("migrate_totp_secrets")

CONFIG_PREFIX = "2fa:secret:"
STORE_USERS = "users.totp_secret"
STORE_CONFIG = "configurations"

# Statuses
ALREADY_V2 = "already_v2"
CANDIDATE = "candidate_legacy"
UNREADABLE = "unreadable"
EMPTY = "empty"
# Marker for a stored value that is not even a JSON string. It cannot decrypt, so it is UNREADABLE.
_MALFORMED = "<malformed>"


@dataclass(frozen=True)
class Record:
    store: str
    ref: Any  # primary key or a stable identifier, never the secret
    stored: str | None  # codec-level value (the TOTP token), as read


@dataclass(frozen=True)
class Entry:
    store: str
    ref: Any
    status: str
    new: str | None = None


@dataclass
class Plan:
    entries: list[Entry] = field(default_factory=list)

    @property
    def counts(self) -> Counter:
        return Counter((e.store, e.status) for e in self.entries)

    @property
    def candidates(self) -> list[Entry]:
        return [e for e in self.entries if e.status == CANDIDATE]

    @property
    def unreadable(self) -> list[Entry]:
        return [e for e in self.entries if e.status == UNREADABLE]


def plan_migration(records: Iterable[Record], legacy: Any, vault: Any) -> Plan:
    """Classify every record and build the new ciphertext for legacy values.

    ``legacy`` is the Fernet instance for ``CONFIG_ENCRYPTION_KEY``; ``vault``
    is an initialised persistent ``KeyManager``. Raises ``RuntimeError`` if a
    new token fails its round-trip check.
    """
    plan = Plan()
    for rec in records:
        if not rec.stored:
            plan.entries.append(Entry(rec.store, rec.ref, EMPTY))
            continue
        if is_v2(rec.stored):
            try:
                vault.decrypt(rec.stored)
                plan.entries.append(Entry(rec.store, rec.ref, ALREADY_V2))
            except Exception:
                plan.entries.append(Entry(rec.store, rec.ref, UNREADABLE))
            continue
        try:
            plain = legacy.decrypt(rec.stored.encode()).decode()
        except Exception:
            plan.entries.append(Entry(rec.store, rec.ref, UNREADABLE))
            continue
        new = vault.encrypt(plain)
        if vault.decrypt(new) != plain:
            raise RuntimeError(f"round-trip verification failed for {rec.store} ref={rec.ref!r}; nothing was written")
        plan.entries.append(Entry(rec.store, rec.ref, CANDIDATE, new))
    return plan


def apply_plan(plan: Plan, writers: dict[str, Callable[[Any, str], None]]) -> int:
    """Write every candidate through ``writers[store](ref, new)``. Returns the count written.

    The caller owns the transaction: it must commit only if this returns normally.
    """
    if plan.unreadable:
        raise RuntimeError(f"{len(plan.unreadable)} unreadable value(s); refusing to apply")
    written = 0
    for entry in plan.candidates:
        if entry.new is None:
            raise RuntimeError(
                f"candidate is missing encrypted data for {entry.store} ref={entry.ref!r}; refusing to apply"
            )
        writers[entry.store](entry.ref, entry.new)
        written += 1
    return written


# ── Database adapters (imported lazily so the pure core is testable alone) ──


def read_records(session: Any) -> list[Record]:
    from database.models import Configuration
    from database.user_models import User

    records: list[Record] = []
    for user in session.query(User).filter(User.totp_secret.isnot(None)).all():
        records.append(Record(STORE_USERS, str(user.id), user.totp_secret))
    for row in session.query(Configuration).filter(Configuration.config_key.like(f"{CONFIG_PREFIX}%")).all():
        token: str | None
        try:
            token = json.loads(row.config_value) if row.config_value else None
        except (TypeError, ValueError):
            token = _MALFORMED  # not decryptable, so it is classified UNREADABLE
        if token is not None and not isinstance(token, str):
            token = _MALFORMED
        records.append(Record(STORE_CONFIG, row.config_key, token))
    return records


def make_writers(session: Any) -> dict[str, Callable[[Any, str], None]]:
    from database.models import Configuration
    from database.user_models import User

    def write_user(ref: Any, new: str) -> None:
        session.query(User).filter(User.id == int(ref)).one().totp_secret = new

    def write_config(ref: Any, new: str) -> None:
        session.query(Configuration).filter_by(config_key=ref).one().config_value = json.dumps(new)

    return {STORE_USERS: write_user, STORE_CONFIG: write_config}


def _require_environment() -> tuple[Any, Any]:
    """Return ``(legacy_fernet, vault)`` or exit with a clear reason."""
    legacy = legacy_fernet()
    if legacy is None:
        raise SystemExit("CONFIG_ENCRYPTION_KEY is not set: the legacy values cannot be decrypted.")
    if not os.getenv("HOPEFX_MASTER_KEY", "").strip():
        raise SystemExit("HOPEFX_MASTER_KEY is not set: refusing to migrate onto a temporary development key.")
    from security.key_manager import KeyManager

    vault = KeyManager()
    vault.initialize(require_production_key=True)
    if vault.is_temporary_key:
        raise SystemExit("KeyManager fell back to a temporary key: refusing to migrate.")
    return legacy, vault


def _summary(plan: Plan) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for (store, status), n in sorted(plan.counts.items()):
        out.setdefault(store, {})[status] = n
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy TOTP secrets to the KeyManager vault.")
    parser.add_argument("--apply", action="store_true", help="write the migration (default: dry run)")
    parser.add_argument(
        "--backup", action="store_true", help="take a database backup before writing (required with --apply)"
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.apply and not args.backup:
        print("Refusing to apply without --backup.", file=sys.stderr)
        return 2

    legacy, vault = _require_environment()
    from database.connection import SessionLocal

    session = SessionLocal()
    try:
        plan = plan_migration(read_records(session), legacy, vault)
        print(json.dumps({"mode": "apply" if args.apply else "dry-run", "counts": _summary(plan)}, indent=2))
        if plan.unreadable:
            print(f"{len(plan.unreadable)} unreadable value(s). Nothing will be written. Fix or remove them first.")
            return 3
        if not args.apply:
            print(f"Dry run: {len(plan.candidates)} value(s) would be migrated. Re-run with --apply --backup.")
            return 0

        from database.backup import run_backup

        print(f"Backup written to {run_backup()}")
        written = apply_plan(plan, make_writers(session))
        session.commit()
        print(f"Committed {written} value(s).")

        verify = plan_migration(read_records(session), legacy, vault)
        print(json.dumps({"post_check": _summary(verify)}, indent=2))
        if verify.candidates:
            print("Post-check still finds legacy values. Investigate before going further.")
            return 1
        return 0
    except Exception:
        session.rollback()
        logger.exception("migration failed; transaction rolled back")
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
