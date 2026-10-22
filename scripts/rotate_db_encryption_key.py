#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
scripts/rotate_db_encryption_key.py
===================================
Re-encrypt every ``EncryptedString`` column from an old ``DB_ENCRYPTION_KEY``
to a new one, in place.

Why this exists
---------------
``database/encryption.py`` can decrypt with exactly one key — the one currently
in the environment. Every *other* secret can be rotated by generating a value and
updating the deployment secret, but ``DB_ENCRYPTION_KEY`` cannot: the rows
already in the database were written under the old key. Swapping the environment
variable and restarting does not rotate anything, it makes every stored
ciphertext unreadable (``EncryptedString`` logs a warning and returns ``None``).

``docs/ONBOARDING.md`` has documented this command since the column was
introduced; the script itself was never written, so the documented recovery path
failed with ``No such file`` and the obvious alternative destroyed the data.

What it does
------------
1. Discovers the target columns from the SQLAlchemy models — every column whose
   type is an ``EncryptedString`` — so a new encrypted column cannot be forgotten.
2. Reads the **raw stored value** of each row (never through the TypeDecorator,
   which would decrypt with the current environment key).
3. Classifies each value: already under the new key, a candidate to rotate,
   legacy plaintext, or unreadable.
4. In ``--apply`` mode: re-encrypts candidates, **verifies each new ciphertext
   decrypts back to the original plaintext under the new key**, then writes all
   of them in a single transaction.

Safety
------
* **Dry run by default.** Without ``--apply`` nothing is written, ever.
* **One transaction.** Either every row is rotated or none is.
* **Verify before commit.** A ciphertext that does not round-trip aborts.
* **Fail-closed on unreadable rows.** A row that decrypts under neither key means
  a wrong old key, a truncated value, or data written under a key nobody has.
  Rotation aborts rather than stepping around it; ``--skip-unreadable`` proceeds
  and reports exactly what it left behind.
* **Idempotent.** Run it twice; the second run finds nothing to do.
* ``--backup`` runs ``database.backup.run_backup`` first, so the pre-rotation
  state is recoverable.

Usage
-----
    # see what would happen, change nothing (the default)
    python scripts/rotate_db_encryption_key.py --old-key "$OLD" --new-key "$NEW"

    # rotate, after taking a backup
    python scripts/rotate_db_encryption_key.py --old-key "$OLD" --new-key "$NEW" --backup --apply

Then update ``DB_ENCRYPTION_KEY`` in the deployment's secret store to the new
value and restart. ``--old-key`` defaults to the current environment value, so
the second run after a restart is a no-op.

Exit codes: 0 success · 1 rotation refused or unreadable rows · 2 usage error.
"""

from __future__ import annotations

import argparse
import base64
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

# Running `python scripts/rotate_db_encryption_key.py` — the exact form
# docs/ONBOARDING.md documents — puts `scripts/` on sys.path rather than the
# repository root, so `import database` would fail in the form operators are
# told to use. Both invocations have to work; the document gives the first.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.engine import Engine

KEY_ENV = "DB_ENCRYPTION_KEY"
NEW_KEY_ENV = "DB_ENCRYPTION_KEY_NEW"
AES_KEY_BYTES = 32
NONCE_BYTES = 12
TAG_BYTES = 16

#: How a stored value was classified. Reported per row so nothing is silent.
ALREADY_NEW = "already encrypted with the new key"
CANDIDATE = "will be re-encrypted"
PLAINTEXT = "stored in the clear (no key was configured when it was written)"
UNREADABLE = "decrypts under neither key"


# ── Keys ──────────────────────────────────────────────────────────────────────
def load_key(raw: str) -> bytes | None:
    """Decode a URL-safe base64 32-byte key, exactly as ``database.encryption`` does.

    Mirrors ``_load_key`` deliberately: a key this script accepts but the
    application rejects would rotate data into a state the app cannot read.
    """
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        key = base64.urlsafe_b64decode(raw + "==")
    except Exception:
        return None
    return key if len(key) == AES_KEY_BYTES else None


def describe_key(key: bytes) -> str:
    """A fingerprint an operator can compare between runs without printing the key."""
    import hashlib

    return "sha256:" + hashlib.sha256(key).hexdigest()[:16]


# ── Values ────────────────────────────────────────────────────────────────────
def decrypt_value(key: bytes, stored: str) -> str | None:
    """Decrypt one stored value with *key*; ``None`` when it cannot be decrypted."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        blob = base64.urlsafe_b64decode(stored + "==")
    except Exception:
        return None
    if len(blob) < NONCE_BYTES + TAG_BYTES:
        return None
    try:
        return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], None).decode()
    except Exception:
        return None


def encrypt_value(key: bytes, plaintext: str) -> str:
    """Encrypt one plaintext into the on-disk format ``EncryptedString`` writes."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(NONCE_BYTES)
    return base64.urlsafe_b64encode(nonce + AESGCM(key).encrypt(nonce, plaintext.encode(), None)).decode()


def looks_like_ciphertext(stored: str) -> bool:
    """True when *stored* has the shape of an encrypted value rather than plaintext.

    The app degrades to plaintext when no key is configured, so a value that is
    not valid base64 of at least nonce+tag length is reported as plaintext
    instead of being counted as a failure to decrypt.
    """
    try:
        blob = base64.urlsafe_b64decode(stored + "==")
    except Exception:
        return False
    return len(blob) >= NONCE_BYTES + TAG_BYTES


_BASE32_SECRET = re.compile(r"[A-Z2-7]+=*")


def is_base32_secret(stored: str) -> bool:
    """True when *stored* has the alphabet of a base32 TOTP secret (A-Z, 2-7).

    Random ciphertext in its base64 form almost always contains lowercase letters,
    digits 0/1/8/9, or ``-``/``_``, so a value that is pure base32 is treated as a
    plaintext secret by the enable path. Anything else that looks like ciphertext
    still refuses the run.
    """
    return _BASE32_SECRET.fullmatch(stored) is not None


@dataclass
class RowPlan:
    table: str
    pk: Any
    column: str
    verdict: str
    new_value: str | None = None


@dataclass
class RotationPlan:
    old_key: bytes
    new_key: bytes
    columns: list[tuple[str, str, str]] = field(default_factory=list)
    rows: list[RowPlan] = field(default_factory=list)

    @property
    def candidates(self) -> list[RowPlan]:
        return [r for r in self.rows if r.verdict == CANDIDATE]

    @property
    def unreadable(self) -> list[RowPlan]:
        return [r for r in self.rows if r.verdict == UNREADABLE]

    def summary(self) -> str:
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[row.verdict] = counts.get(row.verdict, 0) + 1
        parts = [f"{count} {verdict}" for verdict, count in sorted(counts.items())]
        return f"{len(self.rows)} value(s) across {len(self.columns)} column(s): " + (
            "; ".join(parts) if parts else "nothing to do"
        )


# ── Discovery ─────────────────────────────────────────────────────────────────
def encrypted_columns() -> list[tuple[str, str, str]]:
    """Every ``EncryptedString`` column in the models, with its table's key.

    Derived rather than listed: a column added later is covered without anyone
    remembering to update this script.
    """
    import database.user_models  # noqa: F401 — populates Base.metadata
    from database.encryption import EncryptedString
    from database.models import Base

    found: list[tuple[str, str, str]] = []
    for table in Base.metadata.sorted_tables:
        keys = [c.name for c in table.primary_key.columns]
        if not keys:
            continue
        for column in table.columns:
            if isinstance(column.type, EncryptedString):
                found.append((table.name, column.name, keys[0]))
    return found


# ── Planning ──────────────────────────────────────────────────────────────────
def build_plan(
    engine: Engine, old_key: bytes | None, new_key: bytes, *, encrypt_plaintext: bool = False
) -> RotationPlan:
    """Classify every stored value. Reads only; writes nothing.

    ``old_key=None`` with ``encrypt_plaintext=True`` is the enable path: a
    deployment that never had a key holds its values in the clear, and each one
    is encrypted under ``new_key``. Ciphertext-shaped values that no key can open
    still stop the plan. The enable path never guesses at them.
    """
    import sqlalchemy as sa

    plan = RotationPlan(old_key=old_key, new_key=new_key, columns=encrypted_columns())
    if not plan.columns:
        return plan

    preparer = engine.dialect.identifier_preparer
    with engine.connect() as conn:
        for table, column, key in plan.columns:
            sql = sa.text(f"SELECT {preparer.quote(key)}, {preparer.quote(column)} FROM {preparer.quote(table)}")
            for pk, stored in conn.execute(sql):
                if stored is None or stored == "":
                    continue
                if decrypt_value(new_key, stored) is not None:
                    verdict, new_value = ALREADY_NEW, None
                elif old_key is not None and decrypt_value(old_key, stored) is not None:
                    # Round-trip the replacement now, so a bad new key aborts the
                    # plan instead of half-written data later.
                    plaintext = decrypt_value(old_key, stored)
                    candidate = encrypt_value(new_key, plaintext)
                    if decrypt_value(new_key, candidate) != plaintext:
                        verdict, new_value = UNREADABLE, None
                    else:
                        verdict, new_value = CANDIDATE, candidate
                elif encrypt_plaintext and (not looks_like_ciphertext(stored) or is_base32_secret(stored)):
                    # A deployment that never had a key wrote every value in the clear. A
                    # long TOTP secret is still ciphertext-shaped to the decoder, so a
                    # base32 secret is recognised as plaintext by its alphabet instead.
                    candidate = encrypt_value(new_key, stored)
                    if decrypt_value(new_key, candidate) != stored:
                        verdict, new_value = UNREADABLE, None
                    else:
                        verdict, new_value = CANDIDATE, candidate
                elif looks_like_ciphertext(stored):
                    verdict, new_value = UNREADABLE, None
                else:
                    verdict, new_value = PLAINTEXT, None
                plan.rows.append(RowPlan(table, pk, column, verdict, new_value))
    return plan


def apply_plan(engine: Engine, plan: RotationPlan) -> int:
    """Write every candidate in ONE transaction. Returns the number of rows written."""
    import sqlalchemy as sa

    candidates = plan.candidates
    if not candidates:
        return 0
    preparer = engine.dialect.identifier_preparer
    with engine.begin() as conn:  # commits on success, rolls back on any exception
        for row in candidates:
            sql = sa.text(
                f"UPDATE {preparer.quote(row.table)} SET {preparer.quote(row.column)} = :value"
                f" WHERE {preparer.quote(plan.columns[[c[0] for c in plan.columns].index(row.table)][2])} = :pk"
            )
            conn.execute(sql, {"value": row.new_value, "pk": row.pk})
    return len(candidates)


def verify_after(engine: Engine, plan: RotationPlan) -> list[str]:
    """Re-read every rotated row and confirm it decrypts under the new key."""
    import sqlalchemy as sa

    key_for = {c[0]: c[2] for c in plan.columns}
    failures: list[str] = []
    with engine.connect() as conn:
        for row in plan.candidates:
            sql = sa.text(
                f"SELECT {preparer_quote(engine, row.column)} FROM {preparer_quote(engine, row.table)}"
                f" WHERE {preparer_quote(engine, key_for[row.table])} = :pk"
            )
            stored = conn.execute(sql, {"pk": row.pk}).scalar()
            if stored is None or decrypt_value(plan.new_key, stored) is None:
                failures.append(f"{row.table}.{row.column} (pk={row.pk}) does not decrypt under the new key")
    return failures


def preparer_quote(engine: Engine, identifier: str) -> str:
    return engine.dialect.identifier_preparer.quote(identifier)


# ── Entry point ───────────────────────────────────────────────────────────────
def _get_engine() -> Engine:
    from database.connection import engine  # type: ignore[attr-defined]

    return engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Re-encrypt EncryptedString columns from the old DB_ENCRYPTION_KEY to the new one. "
            "Dry run by default: nothing is written without --apply."
        ),
        epilog='Generate a new key with: python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"',
    )
    parser.add_argument("--old-key", default=os.getenv(KEY_ENV, ""), help=f"current key (default: ${KEY_ENV})")  # nosec - env-var name in help text; no key literal
    parser.add_argument(
        "--new-key",
        default=os.getenv(NEW_KEY_ENV, ""),
        help=f"replacement key (default: ${NEW_KEY_ENV})",  # nosec - env-var name in help text; no key literal
    )
    parser.add_argument(
        "--enable",
        action="store_true",
        help=(
            "turn encryption on for a deployment that has never had a key: encrypt every value "
            "currently stored in the clear with --new-key. Pass no --old-key."
        ),
    )
    parser.add_argument("--apply", action="store_true", help="write the rotation (default: dry run)")
    parser.add_argument("--backup", action="store_true", help="run database.backup.run_backup before writing")
    parser.add_argument(
        "--skip-unreadable",
        action="store_true",
        help="continue when a value decrypts under neither key, reporting what is left behind",
    )
    args = parser.parse_args(argv)

    old_key = load_key(args.old_key)
    new_key = load_key(args.new_key)
    if new_key is None:
        print(f"--new-key (or ${NEW_KEY_ENV}) is missing or is not a base64 32-byte key.", file=sys.stderr)
        return 2
    if args.enable:
        if (args.old_key or "").strip():
            print(
                "--enable is for a deployment that has never had a key: do not pass --old-key "
                f"(or set ${KEY_ENV}) with it.",
                file=sys.stderr,
            )
            return 2
    elif old_key is None:
        print(
            f"--old-key (or ${KEY_ENV}) is missing or is not a base64 32-byte key. "
            "If this deployment has never had a key, use --enable instead.",
            file=sys.stderr,
        )
        return 2
    if old_key is not None and old_key == new_key:
        print("--old-key and --new-key are the same key: nothing to rotate.", file=sys.stderr)
        return 2

    if old_key is None:
        print(f"enable encryption: new key {describe_key(new_key)} (no previous key)")
    else:
        print(f"old key {describe_key(old_key)} -> new key {describe_key(new_key)}")

    engine = _get_engine()
    plan = build_plan(engine, old_key, new_key, encrypt_plaintext=args.enable)
    print(plan.summary())
    for row in plan.rows:
        if row.verdict != ALREADY_NEW:
            print(f"  {row.table}.{row.column} (pk={row.pk}): {row.verdict}")

    if not plan.columns:
        print("No EncryptedString columns found in the models — nothing to rotate.")
        return 0

    if plan.unreadable and not args.skip_unreadable:
        print(
            f"{len(plan.unreadable)} value(s) could not be decrypted with the old key. "
            "Rotation refused: re-run with the correct --old-key, or --skip-unreadable to leave "
            "them exactly as they are and rotate the rest.",
            file=sys.stderr,
        )
        return 1

    if not args.apply:
        print(f"Dry run: {len(plan.candidates)} value(s) would be re-encrypted. Nothing was written.")
        return 0

    if args.backup:
        from database.backup import run_backup

        print(f"Backup written to {run_backup()}")
    elif not args.skip_unreadable:
        print("Note: no --backup requested. The rotation is a single transaction and is verifiable after the fact.")

    written = apply_plan(engine, plan)
    failures = verify_after(engine, plan)
    if failures:
        print("Post-rotation verification FAILED:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1
    print(f"{written} value(s) re-encrypted and verified. Update ${KEY_ENV} to the new key and restart.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
