# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Saved blotter views, held server-side and owned by exactly one user (WP-10).

Research C05 in this audit's packet is a warning as much as a recommendation: a
filter that lives only in the browser cannot be shared, cannot be deep-linked,
and — the part that bites — lets the row count the user sees come from a
different scope than the total beside it. So the view is a **server record**,
scoped to the user who made it, and the endpoint that applies it echoes the
filters it actually applied. ``api/saved_views.py`` and ``GET /api/trading/orders``
are the readers.

Design notes that are decisions, not defaults:

* **Rows are updated in place, unlike the journals in this package.** A view is
  configuration a person edits; an append-only event log would make "rename my
  view" a two-row dance for no benefit. What replaces the append-only guarantee
  is a **revision counter**: every update and delete moves it, and a writer that
  read revision *n* cannot overwrite revision *n+1*. Two operators on one
  account (or one operator with two tabs) collide loudly instead of silently
  discarding the other's edit.
* **`default` is a property of (owner, resource), not of the row alone.** Setting
  one clears the others for that resource in the same transaction, so "the
  default orders view" cannot become ambiguous.
* **The filters are validated against a whitelist per resource before storage**,
  because a saved view is a query the platform will run later, unattended, on
  someone's behalf. Storing free-form JSON would defer that validation to the
  point where nobody is watching.
"""

from __future__ import annotations

import json
import math
import os
import secrets
import sqlite3
import threading
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: Resources a view may describe, and the filter keys each one accepts. A saved
#: view that names a filter the resource does not honour would be a query whose
#: results silently ignore part of what the user asked for.
RESOURCE_FILTERS: dict[str, dict[str, tuple[str, ...]]] = {
    "orders": {
        "status": ("open", "filled", "cancelled", "pending", "rejected"),
        "side": ("buy", "sell"),
    },
    "positions": {
        "side": ("long", "short"),
    },
}

#: Filter keys whose value is free text rather than an enum. `type` and
#: `created` apply to orders only (see RESOURCE_TYPED_FILTERS); `symbol` to all.
FREE_TEXT_FILTERS: frozenset[str] = frozenset({"symbol"})

#: Typed filters per resource, under the key `GET /api/trading/orders` applies
#: (its merge is `{**view_filters, **explicit}`, so the keys must line up).
#: "number": finite and >= 0, stored canonically; "date": ISO YYYY-MM-DD;
#: "text": bounded free text (`type` lower-cased, `created` a substring match).
RESOURCE_TYPED_FILTERS: dict[str, dict[str, str]] = {
    "orders": {
        "type": "text",
        "created": "text",
        "quantity": "number",
        "price": "number",
        "filled": "number",
        "quantity_min": "number",
        "quantity_max": "number",
        "price_min": "number",
        "price_max": "number",
        "filled_min": "number",
        "filled_max": "number",
        "created_from": "date",
        "created_to": "date",
    },
}

#: Range pairs that must not be reversed — the route refuses them with a 400,
#: so a stored view holding one would be a query the route rejects.
_RANGE_PAIRS: tuple[tuple[str, str], ...] = (
    ("quantity_min", "quantity_max"),
    ("price_min", "price_max"),
    ("filled_min", "filled_max"),
    ("created_from", "created_to"),
)

#: Columns each resource can show, in a canonical order. A view stores a
#: *selection* of these; anything else is refused rather than rendered blank.
RESOURCE_COLUMNS: dict[str, tuple[str, ...]] = {
    # A superset of the first contract, so a view saved before still loads.
    "orders": ("order_id", "created_at", "symbol", "side", "type", "quantity", "price", "filled", "status"),
    "positions": ("position_id", "symbol", "side", "quantity", "entry_price", "current_price", "unrealized_pnl"),
}

#: How long a free-text filter value may be. Bounded because the value is
#: stored and later handed to a query.
_FREE_TEXT_MAX = 32

MAX_VIEWS_PER_USER = 50
NAME_MAX = 64


class SavedViewError(RuntimeError):
    """Base for this module's refusals."""


class SavedViewStorageUnavailable(SavedViewError):
    """The store could not be read or written, so nothing may be claimed about it."""


class SavedViewConflict(SavedViewError):
    """The caller's revision is stale: somebody else changed this view first."""


class SavedViewInvalid(SavedViewError):
    """The view is not storable as described, and the reason is in the message."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_views (
    view_id     TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    resource    TEXT NOT NULL,
    name        TEXT NOT NULL,
    filters     TEXT NOT NULL DEFAULT '{}',
    columns     TEXT NOT NULL DEFAULT '[]',
    sort        TEXT,
    is_default  INTEGER NOT NULL DEFAULT 0,
    revision    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_saved_views_owner ON saved_views (user_id, resource);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def validate_filters(resource: str, filters: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return a canonical filter mapping, or raise naming the problem."""
    if resource not in RESOURCE_FILTERS:
        raise SavedViewInvalid(f"unknown resource {resource!r}; this store holds {sorted(RESOURCE_FILTERS)}")
    supplied = filters or {}
    if not isinstance(supplied, Mapping):
        raise SavedViewInvalid("filters must be a mapping of filter name to value")

    allowed = RESOURCE_FILTERS[resource]
    typed = RESOURCE_TYPED_FILTERS.get(resource, {})
    out: dict[str, Any] = {}
    for key, value in supplied.items():
        kind = typed.get(key)
        if kind is not None:
            out[key] = _typed_filter_value(key, kind, value)
            continue
        if key in FREE_TEXT_FILTERS:
            text = str(value).strip()
            if not text:
                raise SavedViewInvalid(f"filter {key!r} was given as empty text")
            if len(text) > _FREE_TEXT_MAX:
                raise SavedViewInvalid(f"filter {key!r} is longer than {_FREE_TEXT_MAX} characters")
            out[key] = text.upper() if key == "symbol" else text
            continue
        if key not in allowed:
            raise SavedViewInvalid(
                f"{resource!r} has no filter named {key!r}; it accepts {sorted([*allowed, *FREE_TEXT_FILTERS, *typed])}"
            )
        accepted = allowed[key]
        text = str(value).strip().lower()
        if text not in accepted:
            raise SavedViewInvalid(f"filter {key!r} must be one of {list(accepted)}, got {value!r}")
        out[key] = text
    for low, high in _RANGE_PAIRS:
        if low in out and high in out:
            lower, upper = out[low], out[high]
            reversed_ = (
                date.fromisoformat(lower) > date.fromisoformat(upper)
                if low == "created_from"
                else float(lower) > float(upper)
            )
            if reversed_:
                raise SavedViewInvalid(f"filter {low!r} ({lower}) must not exceed {high!r} ({upper})")
    return out


def _typed_filter_value(key: str, kind: str, value: Any) -> str:
    """Canonical text for one typed filter, or raise naming the filter."""
    text = str(value).strip()
    if not text:
        raise SavedViewInvalid(f"filter {key!r} was given as empty text")
    if kind == "number":
        try:
            number = float(text)
        except ValueError as exc:
            raise SavedViewInvalid(f"filter {key!r} must be a number, got {value!r}") from exc
        if not math.isfinite(number) or number < 0:
            raise SavedViewInvalid(f"filter {key!r} must be a finite number >= 0, got {value!r}")
        # repr of a float is the shortest exact text; drop a trailing ".0" so
        # "2" and "2.0" store the same view.
        canonical = repr(number)
        return canonical[:-2] if canonical.endswith(".0") else canonical
    if kind == "date":
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError as exc:
            raise SavedViewInvalid(f"filter {key!r} must be an ISO date (YYYY-MM-DD), got {value!r}") from exc
    if len(text) > _FREE_TEXT_MAX:
        raise SavedViewInvalid(f"filter {key!r} is longer than {_FREE_TEXT_MAX} characters")
    return text.lower() if key == "type" else text


def validate_columns(resource: str, columns: Iterable[str] | None) -> list[str]:
    """Return the column selection in canonical order, or raise."""
    known = RESOURCE_COLUMNS.get(resource)
    if known is None:
        raise SavedViewInvalid(f"unknown resource {resource!r}")
    if columns is None:
        return list(known)
    requested = [str(column) for column in columns]
    unknown = [column for column in requested if column not in known]
    if unknown:
        raise SavedViewInvalid(f"{resource!r} has no column(s) {unknown}; it has {list(known)}")
    if len(set(requested)) != len(requested):
        raise SavedViewInvalid("a column was listed twice")
    # Canonical order, not the caller's: two views that show the same columns
    # must hash to the same selection, or "these are the same view" stops being
    # answerable and dedup becomes impossible.
    return [column for column in known if column in set(requested)]


def validate_sort(resource: str, sort: str | None) -> str | None:
    if sort in (None, ""):
        return None
    text = str(sort)
    descending = text.startswith("-")
    field = text.lstrip("-+")
    if field not in RESOURCE_COLUMNS.get(resource, ()):
        raise SavedViewInvalid(f"{resource!r} cannot be sorted by {field!r}")
    return f"-{field}" if descending else field


class DurableSavedViewStore:
    """Per-user saved views in SQLite, with revisions and one default per resource."""

    def __init__(self, path: str | os.PathLike[str], *, timeout_seconds: float = 5.0) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("saved view store path is required")
        if str(path) == ":memory:":
            raise ValueError("saved views must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("saved view store timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._ensure_schema()

    @classmethod
    def from_env(cls) -> DurableSavedViewStore:
        return cls(os.getenv("HOPEFX_SAVED_VIEWS", "data/saved_views.sqlite3"))

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.path), timeout=self.timeout_seconds)
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"saved view store is not writable: {exc}") from exc
        connection.execute("PRAGMA journal_mode=WAL")
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"saved view schema failed: {exc}") from exc

    # ── Reads ────────────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_view(row: sqlite3.Row, *, include_owner: bool = False) -> dict[str, Any]:
        view = {
            "view_id": row["view_id"],
            "resource": row["resource"],
            "name": row["name"],
            "filters": json.loads(row["filters"] or "{}"),
            "columns": json.loads(row["columns"] or "[]"),
            "sort": row["sort"],
            "is_default": bool(row["is_default"]),
            "revision": int(row["revision"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if include_owner:
            view["user_id"] = row["user_id"]
        return view

    def list_for(self, user_id: str, resource: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM saved_views WHERE user_id = ?"
        params: list[Any] = [user_id]
        if resource:
            sql += " AND resource = ?"
            params.append(resource)
        sql += " ORDER BY resource, is_default DESC, name COLLATE NOCASE"
        try:
            with self._connect() as connection:
                rows = connection.execute(sql, params).fetchall()
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"saved views unreadable: {exc}") from exc
        return [self._row_to_view(row) for row in rows]

    def get(self, user_id: str, view_id: str) -> dict[str, Any] | None:
        """One view, if it is **this user's**. Another user's id is not found.

        Not forbidden: telling a caller that somebody else's view exists turns
        this into an enumeration oracle, and the caller cannot do anything with
        the id either way. Same convention as the signal alerts (F-48) and
        ``api/alerts.py::_get_owned_alert``.
        """
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT * FROM saved_views WHERE view_id = ? AND user_id = ?", (view_id, user_id)
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"saved view unreadable: {exc}") from exc
        return self._row_to_view(row) if row is not None else None

    def default_for(self, user_id: str, resource: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT * FROM saved_views WHERE user_id = ? AND resource = ? AND is_default = 1",
                    (user_id, resource),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"default view unreadable: {exc}") from exc
        return self._row_to_view(row) if row is not None else None

    def count_for(self, user_id: str) -> int:
        try:
            with self._connect() as connection:
                return int(
                    connection.execute("SELECT COUNT(*) FROM saved_views WHERE user_id = ?", (user_id,)).fetchone()[0]
                )
        except (OSError, sqlite3.Error) as exc:
            raise SavedViewStorageUnavailable(f"saved view count unreadable: {exc}") from exc

    # ── Writes ───────────────────────────────────────────────────────────────

    def create(
        self,
        *,
        user_id: str,
        resource: str,
        name: str,
        filters: Mapping[str, Any] | None = None,
        columns: Iterable[str] | None = None,
        sort: str | None = None,
        is_default: bool = False,
    ) -> dict[str, Any]:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise SavedViewInvalid("a view needs a name")
        if len(clean_name) > NAME_MAX:
            raise SavedViewInvalid(f"a view name may be at most {NAME_MAX} characters")
        canonical_filters = validate_filters(resource, filters)
        canonical_columns = validate_columns(resource, columns)
        canonical_sort = validate_sort(resource, sort)

        with self._lock:
            if self.count_for(user_id) >= MAX_VIEWS_PER_USER:
                raise SavedViewInvalid(f"at most {MAX_VIEWS_PER_USER} saved views per account")
            existing = self.default_for(user_id, resource)
            made_default = bool(is_default) or existing is None
            view_id = f"sv_{secrets.token_hex(8)}"
            now = _now()
            try:
                with self._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    if made_default:
                        connection.execute(
                            "UPDATE saved_views SET is_default = 0, revision = revision + 1, "
                            "updated_at = ? WHERE user_id = ? AND resource = ? AND is_default = 1",
                            (now, user_id, resource),
                        )
                    connection.execute(
                        "INSERT INTO saved_views "
                        "(view_id, user_id, resource, name, filters, columns, sort, is_default, "
                        " revision, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                        (
                            view_id,
                            user_id,
                            resource,
                            clean_name,
                            json.dumps(canonical_filters, sort_keys=True),
                            json.dumps(canonical_columns),
                            canonical_sort,
                            int(made_default),
                            now,
                            now,
                        ),
                    )
                    connection.commit()
            except (OSError, sqlite3.Error) as exc:
                raise SavedViewStorageUnavailable(f"saved view was not stored: {exc}") from exc
            created = self.get(user_id, view_id)
            if created is None:  # pragma: no cover - defensive
                raise SavedViewStorageUnavailable("the view was written and could not be read back")
            return created

    def update(
        self,
        *,
        user_id: str,
        view_id: str,
        revision: int | None = None,
        name: str | None = None,
        filters: Mapping[str, Any] | None = None,
        columns: Iterable[str] | None = None,
        sort: str | None = None,
        is_default: bool | None = None,
    ) -> dict[str, Any] | None:
        """Update one of this user's views. ``None`` means "no such view of yours"."""
        current = self.get(user_id, view_id)
        if current is None:
            return None
        if revision is not None and int(revision) != current["revision"]:
            raise SavedViewConflict(
                f"this view is at revision {current['revision']}, not {revision}; "
                "somebody else changed it — reload before writing"
            )
        clean_name = current["name"] if name is None else str(name).strip()
        if not clean_name:
            raise SavedViewInvalid("a view needs a name")
        if len(clean_name) > NAME_MAX:
            raise SavedViewInvalid(f"a view name may be at most {NAME_MAX} characters")
        canonical_filters = (
            validate_filters(current["resource"], filters) if filters is not None else current["filters"]
        )
        canonical_columns = (
            validate_columns(current["resource"], columns) if columns is not None else current["columns"]
        )
        canonical_sort = validate_sort(current["resource"], sort) if sort is not None else current["sort"]

        now = _now()
        with self._lock:
            try:
                with self._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    if is_default:
                        connection.execute(
                            "UPDATE saved_views SET is_default = 0, revision = revision + 1, "
                            "updated_at = ? WHERE user_id = ? AND resource = ? AND is_default = 1 "
                            "AND view_id != ?",
                            (now, user_id, current["resource"], view_id),
                        )
                    connection.execute(
                        "UPDATE saved_views SET name = ?, filters = ?, columns = ?, sort = ?, "
                        "is_default = ?, revision = revision + 1, updated_at = ? "
                        "WHERE view_id = ? AND user_id = ?",
                        (
                            clean_name,
                            json.dumps(canonical_filters, sort_keys=True),
                            json.dumps(canonical_columns),
                            canonical_sort,
                            int(current["is_default"] if is_default is None else is_default),
                            now,
                            view_id,
                            user_id,
                        ),
                    )
                    connection.commit()
            except (OSError, sqlite3.Error) as exc:
                raise SavedViewStorageUnavailable(f"saved view was not updated: {exc}") from exc
        return self.get(user_id, view_id)

    def delete(self, *, user_id: str, view_id: str) -> bool:
        """Delete one of this user's views. ``False`` when there is no such view of theirs."""
        with self._lock:
            try:
                with self._connect() as connection:
                    cursor = connection.execute(
                        "DELETE FROM saved_views WHERE view_id = ? AND user_id = ?", (view_id, user_id)
                    )
                    connection.commit()
            except (OSError, sqlite3.Error) as exc:
                raise SavedViewStorageUnavailable(f"saved view was not deleted: {exc}") from exc
            return cursor.rowcount > 0
