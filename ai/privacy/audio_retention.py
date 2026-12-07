"""Audio retention: none (timing only, the default) / 30 days / 1 year.

Owner decision 2026-11-30. A deployment-wide superadmin setting kept in the
same SQLite file as camera consent (``HOPEFX_CONSENT_STORE``), with an
append-only record of who changed it and when. ``may_store_audio()`` is the
gate a recorder must ask before writing any audio; ``purge()`` enforces the
window over ``HOPEFX_AUDIO_DIR`` and is run by the ``audio_retention_purge``
admin job (``scripts/purge_audio.py``).

Fail closed: a setting that cannot be read is ``none``.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Final

from ai.privacy.durable_store import default_path

logger = logging.getLogger(__name__)

POLICIES: Final[dict[str, int]] = {"none": 0, "30_days": 30, "1_year": 365}
DEFAULT_POLICY: Final = "none"
_DEFAULT_AUDIO_DIR: Final = Path(__file__).resolve().parents[2] / "data" / "presence_audio"

PRIVACY_NOTE: Final = (
    "Audio retention controls whether recordings of your voice are kept. With 'None' (the default) "
    "only turn timing is recorded and no audio is written. With 30 days or 1 year, audio clips are "
    "kept on this server for that long and then deleted by the purge job. Changing the setting to a "
    "shorter window deletes older clips at the next purge."
)


def audio_dir() -> Path:
    raw = os.environ.get("HOPEFX_AUDIO_DIR", "").strip()
    return Path(raw) if raw else _DEFAULT_AUDIO_DIR


def _connect() -> sqlite3.Connection:
    path = default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5.0)
    db.execute(
        "CREATE TABLE IF NOT EXISTS audio_retention_history ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, policy TEXT NOT NULL, actor TEXT NOT NULL, at REAL NOT NULL)"
    )
    return db


def _none(reason: str = "") -> dict[str, Any]:
    return {"policy": DEFAULT_POLICY, "retention_days": 0, "changed_by": None, "changed_at": None, "reason": reason}


def read_setting() -> dict[str, Any]:
    try:
        with _connect() as db:
            row = db.execute(
                "SELECT policy, actor, at FROM audio_retention_history ORDER BY id DESC LIMIT 1"
            ).fetchone()
    except (sqlite3.Error, OSError) as exc:
        logger.error("audio retention setting unreadable, treating as none: %s", exc)
        return _none(f"setting unreadable: {type(exc).__name__}")
    if row is None or row[0] not in POLICIES:
        return _none()
    return {
        "policy": row[0],
        "retention_days": POLICIES[row[0]],
        "changed_by": row[1],
        "changed_at": row[2],
        "reason": "",
    }


def set_policy(policy: str, *, actor: str, now: float | None = None) -> dict[str, Any]:
    if policy not in POLICIES:
        raise ValueError(f"unknown audio retention policy {policy!r}")
    with _connect() as db:
        db.execute(
            "INSERT INTO audio_retention_history (policy, actor, at) VALUES (?,?,?)",
            (policy, actor, time.time() if now is None else now),
        )
    return read_setting()


def history() -> list[dict[str, Any]]:
    with _connect() as db:
        rows = db.execute("SELECT policy, actor, at FROM audio_retention_history ORDER BY id").fetchall()
    return [{"policy": r[0], "actor": r[1], "at": r[2]} for r in rows]


def may_store_audio() -> bool:
    return read_setting()["retention_days"] > 0


def purge(*, now: float | None = None) -> int:
    """Delete clips older than the window (every clip under 'none'). Returns the count removed."""
    root = audio_dir()
    if not root.is_dir():
        return 0
    days = read_setting()["retention_days"]
    cutoff = (time.time() if now is None else now) - days * 86400
    removed = 0
    for p in root.rglob("*"):
        if p.is_symlink():
            p.unlink()  # remove the link itself, never its target
            removed += 1
            continue
        if p.is_file() and (days == 0 or p.stat().st_mtime < cutoff):
            p.unlink()
            removed += 1
    return removed
