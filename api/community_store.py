# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The durable side of community chat: rooms, members, messages, DMs, moderation.

`api/community_chat.py` is the HTTP and WebSocket surface; every durable read and
write it makes comes here. Synchronous on an injected session factory (the
``support.tickets`` pattern), so the routes run in FastAPI's thread pool and the
WebSocket path calls it through ``asyncio.to_thread``.

Rules this module keeps, each pinned by a test:

* **Tenant.** Every query filters on ``COMMUNITY_TENANT_ID`` (default
  ``"default"``), never a value from a request or a token.
* **Limits are measured in the database**, so they hold across workers without
  Redis: message length, attachments, per-user burst and rate, room slow mode.
* **A moderation action and its audit row commit together.** `_audit` runs in
  the same session before the commit; if it raises, the action is rolled back.
* **Nobody moderates themselves**: not a sanction, a lift, a report on their
  own message, a moderator grant, or a member removal.
* **A deleted message is a tombstone** (who, when, why), never a vanished row.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy import text as sql_text
from sqlalchemy.exc import IntegrityError

from database.community_models import (
    CommunityDirectMessage,
    CommunityMessage,
    CommunityModerationAction,
    CommunityModerator,
    CommunityReaction,
    CommunityReport,
    CommunityRoom,
    CommunityRoomMember,
    CommunitySanction,
)

# ── limits ───────────────────────────────────────────────────────────────────

#: Longest message or DM, in characters (PAGE_DEFECTS M-03: 20,000 was stored).
MAX_MESSAGE_CHARS = 4000
MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_CHARS = 500
MAX_ROOM_NAME = 80
MAX_ROOM_DESCRIPTION = 500
MAX_REASON = 500
MAX_SLOW_MODE_S = 3600

#: The reactions a message can carry (M-08: any string was stored as a key).
ALLOWED_REACTIONS: tuple[str, ...] = ("👍", "👎", "❤️", "😂", "🎯", "🚀", "👀", "🔥", "✅", "❓")

REPORT_REASONS = ("spam", "abuse", "financial_promotion", "impersonation", "off_topic", "other")

#: Account roles that are STAFF for the purpose of being sanctioned: only a
#: superadmin may mute or ban one (owner decision 2026-12-07). These roles carry
#: NO community power of their own: moderating and reading support rooms are
#: explicit grants (`CommunityModerator.kind`), made only by a superadmin.
STAFF_ROLES = frozenset({"admin", "superadmin"})
#: The one account role that may grant or revoke a community right, and the only
#: one that may sanction a staff account (it must also hold the moderator grant).
GRANTER_ROLE = "superadmin"

SUPPORT_ROOM_ID = "support"
_DEFAULT_ROOMS = (
    ("general", "General", "General trading discussion", True),
    ("signals", "Signals", "AI signal alerts and discussion", True),
    ("gold-xauusd", "Gold / XAUUSD", "Gold trading strategies", False),
)

_MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_.\-]{2,100})")


def _int_env(name: str, default: int) -> int:
    """A positive integer, or *default*. A zero, negative or garbage value must not
    quietly become a one-second window that disables flood control."""
    try:
        value = int(os.getenv(name, "") or default)
    except ValueError:
        return default
    return value if value >= 1 else default


def burst_limit() -> tuple[int, int]:
    """(messages, seconds): the short window."""
    return _int_env("COMMUNITY_BURST_MESSAGES", 5), _int_env("COMMUNITY_BURST_WINDOW_S", 10)


def rate_limit() -> tuple[int, int]:
    """(messages, seconds): the long window."""
    return _int_env("COMMUNITY_RATE_MESSAGES", 30), _int_env("COMMUNITY_RATE_WINDOW_S", 60)


def rooms_per_day() -> int:
    """How many rooms one user may create in 24 hours."""
    return _int_env("COMMUNITY_ROOMS_PER_DAY", 10)


def tenant_id() -> str:
    return (os.getenv("COMMUNITY_TENANT_ID", "") or "default").strip()[:64] or "default"


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    value = _aware(value)
    return value.isoformat() if value else None


class Refused(Exception):
    """A request the rules turn down; the router maps it to an HTTP status."""

    def __init__(self, status: int, message: str, *, code: str = "refused", retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code
        self.retry_after = retry_after


NOT_FOUND = "Room not found"


@dataclass(frozen=True)
class RoomScope:
    """The rooms a caller moderates, explicitly.

    ``everywhere`` (a platform moderator): every room EXCEPT ``excluded`` (the
    rooms they are banned from), and rows with no room (global sanctions and
    actions). Otherwise exactly ``included``. Replaces a ``None`` = "every room"
    sentinel, which a room-banned platform moderator turned into access to the
    room that banned them (third independent review of PR #438).
    """

    everywhere: bool
    included: frozenset[str] = frozenset()
    excluded: frozenset[str] = frozenset()

    @property
    def empty(self) -> bool:
        return not self.everywhere and not self.included

    def where(self, column: Any) -> Any:
        """A filter on *column* (a room id) for this scope; None when nothing is filtered."""
        if not self.everywhere:
            return column.in_(self.included)
        if not self.excluded:
            return None
        return or_(column.is_(None), column.notin_(self.excluded))


@dataclass(frozen=True)
class Caller:
    """Who is acting. ``role`` is the ACCOUNT role: it grants no community power."""

    sub: str
    role: str | None
    name: str


# ── shapes ───────────────────────────────────────────────────────────────────


def room_view(row: CommunityRoom) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "type": row.kind,
        "pinned": bool(row.pinned),
        "slow_mode_s": int(row.slow_mode_s or 0),
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "last_message_at": _iso(row.last_message_at),
    }


def message_view(row: CommunityMessage, reactions: dict[str, int] | None = None) -> dict[str, Any]:
    deleted = row.deleted_at is not None
    return {
        "id": row.public_id,
        "room_id": row.room_id,
        "user_id": row.author_sub,
        "username": row.author_name,
        "content": "" if deleted else row.content,
        "attachments": [] if deleted else json.loads(row.attachments_json or "[]"),
        "reply_to": row.reply_to,
        "created_at": _iso(row.created_at),
        "edited": bool(row.edited),
        "deleted": deleted,
        "deleted_by_moderator": bool(deleted and row.deleted_by and row.deleted_by != row.author_sub),
        "reactions": reactions or {},
    }


def dm_view(row: CommunityDirectMessage) -> dict[str, Any]:
    return {
        "id": row.public_id,
        "from_user_id": row.sender_sub,
        "to_user_id": row.recipient_sub,
        "content": row.content,
        "created_at": _iso(row.created_at),
        "read": row.read_at is not None,
    }


def report_view(row: CommunityReport) -> dict[str, Any]:
    return {
        "id": row.id,
        "message_id": row.message_id,
        "room_id": row.room_id,
        "reporter_id": row.reporter_sub,
        "reason": row.reason,
        "note": row.note,
        "state": row.state,
        "created_at": _iso(row.created_at),
        "resolved_by": row.resolved_by,
        "resolved_at": _iso(row.resolved_at),
    }


def sanction_view(row: CommunitySanction) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "room_id": row.room_id,
        "scope": "room" if row.room_id else "global",
        "target_id": row.target_sub,
        "actor_id": row.actor_sub,
        "reason": row.reason,
        "created_at": _iso(row.created_at),
        "expires_at": _iso(row.expires_at),
        "lifted_at": _iso(row.lifted_at),
    }


def action_view(row: CommunityModerationAction) -> dict[str, Any]:
    return {
        "id": row.id,
        "actor_id": row.actor_sub,
        "action": row.action,
        "target_id": row.target_sub,
        "room_id": row.room_id,
        "message_id": row.message_id,
        "report_id": row.report_id,
        "reason": row.reason,
        "self_approved": bool(row.self_approved),
        "at": _iso(row.created_at),
    }


def validate_content(content: str, attachments: Iterable[str] | None = None) -> tuple[str, list[str]]:
    text = (content or "").strip()
    if not text:
        raise Refused(422, "Message content must not be empty", code="empty")
    if len(text) > MAX_MESSAGE_CHARS:
        raise Refused(
            422,
            f"Message is {len(text)} characters; the limit is {MAX_MESSAGE_CHARS}.",
            code="too_long",
        )
    items = [str(a) for a in (attachments or [])]
    if len(items) > MAX_ATTACHMENTS:
        raise Refused(422, f"At most {MAX_ATTACHMENTS} attachments per message.", code="too_many_attachments")
    if any(len(a) > MAX_ATTACHMENT_CHARS for a in items):
        raise Refused(
            422,
            f"An attachment reference is longer than {MAX_ATTACHMENT_CHARS} characters.",
            code="attachment_too_long",
        )
    return text, items


def _reason(reason: str | None) -> str:
    text = (reason or "").strip()
    if len(text) < 3:
        raise Refused(422, "A moderation action needs a reason (at least 3 characters).", code="reason_required")
    return text[:MAX_REASON]


# ── the store ────────────────────────────────────────────────────────────────


class CommunityStore:
    def __init__(self, session_factory: Callable[[], Any], *, tenant: str | None = None) -> None:
        self._session_factory = session_factory
        self.tenant = tenant or tenant_id()
        self.defaults_seeded = False
        self._locks_guard = threading.Lock()
        self._sender_locks: dict[str, threading.Lock] = {}

    # ── plumbing ──────────────────────────────────────────────────────────

    def _audit(
        self,
        session: Any,
        *,
        actor: str,
        action: str,
        reason: str,
        target: str | None = None,
        room_id: str | None = None,
        message_id: str | None = None,
        report_id: str | None = None,
        self_approved: bool = False,
    ) -> None:
        """Append the audit row in the caller's transaction (committed with the action)."""
        session.add(
            CommunityModerationAction(
                tenant_id=self.tenant,
                actor_sub=actor,
                action=action,
                target_sub=target,
                room_id=room_id,
                message_id=message_id,
                report_id=report_id,
                reason=reason[:MAX_REASON],
                self_approved=bool(self_approved),
                created_at=_now(),
            )
        )

    def _room(self, session: Any, room_id: str) -> CommunityRoom | None:
        return session.query(CommunityRoom).filter_by(tenant_id=self.tenant, id=room_id).one_or_none()

    def _member(self, session: Any, room_id: str, sub: str) -> CommunityRoomMember | None:
        return (
            session.query(CommunityRoomMember)
            .filter_by(tenant_id=self.tenant, room_id=room_id, user_sub=sub)
            .one_or_none()
        )

    def _active_sanction(self, session: Any, sub: str, kind: str, room_id: str | None) -> CommunitySanction | None:
        now = _now()
        scopes = [CommunitySanction.room_id.is_(None)]
        if room_id is not None:
            scopes.append(CommunitySanction.room_id == room_id)
        rows = (
            session.query(CommunitySanction)
            .filter(
                CommunitySanction.tenant_id == self.tenant,
                CommunitySanction.target_sub == sub,
                CommunitySanction.kind == kind,
                CommunitySanction.lifted_at.is_(None),
                or_(*scopes),
            )
            .all()
        )
        live = [r for r in rows if r.expires_at is None or _aware(r.expires_at) > now]
        return max(live, key=lambda r: _aware(r.expires_at) or datetime.max.replace(tzinfo=UTC)) if live else None

    def _has_grant(self, session: Any, sub: str, kind: str) -> bool:
        row = session.query(CommunityModerator).filter_by(tenant_id=self.tenant, user_sub=sub, kind=kind).one_or_none()
        return row is not None and row.revoked_at is None

    def _is_platform_moderator(self, session: Any, caller: Caller) -> bool:
        """An explicit moderator grant; no account role is one (owner decision 2026-12-07).

        A globally banned moderator moderates nothing while the ban lasts: the
        grant stays on record, the power does not (second independent review of
        PR #438).
        """
        return self._has_grant(session, caller.sub, "moderator") and (
            self._active_sanction(session, caller.sub, "ban", None) is None
        )

    def _is_support_staff(self, session: Any, caller: Caller) -> bool:
        """An explicit support grant; no account role is one (owner decision 2026-12-07)."""
        return self._has_grant(session, caller.sub, "support")

    @staticmethod
    def _own_support_room(room: CommunityRoom, caller: Caller) -> bool:
        return room.kind == "support" and room.owner_sub == caller.sub

    def _is_room_moderator(self, session: Any, caller: Caller, room: CommunityRoom) -> bool:
        """The platform grant or a moderating membership, and never while banned from *room*.

        The platform grant is not unconditional: a platform moderator banned from
        this room (or globally) does not moderate it (third independent review of
        PR #438; `_is_platform_moderator` alone covers only the global ban).
        """
        if self._is_platform_moderator(session, caller):
            return self._active_sanction(session, caller.sub, "ban", room.id) is None
        return self._is_member_moderator(session, caller, room)

    def _is_member_moderator(self, session: Any, caller: Caller, room: CommunityRoom) -> bool:
        """An active owner or moderator MEMBERSHIP of *room*; the platform grant does not count.

        Inviting someone into a private room, or appointing its moderators, gives
        other people its history: that is the room's to give, not a platform
        moderator's (independent review of PR #438).
        """
        member = self._member(session, room.id, caller.sub)
        if not (member and member.state == "active" and member.role in ("owner", "moderator")):
            return False
        # Banned here or everywhere: no moderation of this room, whatever the
        # membership says (second independent review of PR #438).
        return self._active_sanction(session, caller.sub, "ban", room.id) is None

    # ── rooms and access ──────────────────────────────────────────────────

    def seed_defaults(self) -> None:
        """Create the default rooms that are missing. Safe when workers race.

        Each worker seeds on its first request, so two can both see a room
        missing. Each room is committed on its own and a duplicate key means
        another worker made it first: that one is kept (Codex review of PR #438).
        """
        with self._session_factory() as session:
            have = {r.id for r in session.query(CommunityRoom.id).filter_by(tenant_id=self.tenant)}
            now = _now()
            for rid, name, desc, pinned in _DEFAULT_ROOMS:
                if rid in have:
                    continue
                session.add(
                    CommunityRoom(
                        id=rid,
                        tenant_id=self.tenant,
                        name=name,
                        description=desc,
                        kind="public",
                        pinned=pinned,
                        slow_mode_s=0,
                        created_at=now,
                        last_message_at=now,
                    )
                )
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()

    @staticmethod
    def support_room_id(owner: str) -> str:
        """Deterministic per owner, so concurrent first opens cannot make two rooms.

        The primary key (tenant_id, id) then refuses the second insert, where a
        random id let several rows exist and every later lookup raise.
        """
        import hashlib

        return "support-" + hashlib.sha256(owner.encode("utf-8")).hexdigest()[:40]

    def _support_room(self, session: Any, owner: str, *, create: bool) -> CommunityRoom | None:
        rid = self.support_room_id(owner)
        row = self._room(session, rid)
        if row is None and create:
            now = _now()
            row = CommunityRoom(
                id=rid,
                tenant_id=self.tenant,
                name="Support",
                description="Your conversation with platform support. Only you and support staff can read it.",
                kind="support",
                owner_sub=owner,
                created_by=owner,
                pinned=False,
                slow_mode_s=0,
                created_at=now,
                last_message_at=now,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError:
                # Another request created it first: use theirs.
                session.rollback()
                row = self._room(session, rid)
        return row

    def resolve(self, caller: Caller, room_id: str, *, invited_ok: bool = False) -> tuple[dict[str, Any], str] | None:
        """(room, access) when *caller* may read *room_id*; None reads exactly like a missing room.

        Access is "open", "member", "staff" (support staff in a customer's support
        room) or "moderator" (a platform moderator in a private room, logged by the
        caller). A ban — in this room or global — hides the room, except the
        caller's OWN support room, which no sanction reaches (owner decision
        2026-12-07: a globally banned user keeps support).
        The legacy id ``support`` resolves to the caller's OWN support room.
        ``invited_ok`` lets an invited (not yet joined) caller see the room, for
        the join route only: access "invited" reads nothing.
        """
        with self._session_factory() as session:
            if room_id == SUPPORT_ROOM_ID:
                room = self._support_room(session, caller.sub, create=True)
            else:
                room = self._room(session, room_id)
            access = self._access(session, caller, room, invited_ok=invited_ok)
            if access is None:
                return None
            return room_view(room), access

    def _access(
        self, session: Any, caller: Caller, room: CommunityRoom | None, *, invited_ok: bool = False
    ) -> str | None:
        """The access rule `resolve` applies, for any transaction that must re-check it.

        None when *caller* may not read *room*. `post` calls this inside its own
        write, so a removal or ban that lands after the route's check still stops
        the message (Codex review of PR #438).
        """
        if room is None or room.archived_at is not None:
            return None
        own_support = self._own_support_room(room, caller)
        if not own_support and self._active_sanction(session, caller.sub, "ban", room.id) is not None:
            return None
        if room.kind == "public":
            return "open"
        if room.kind == "support":
            if own_support:
                return "member"
            return "staff" if self._is_support_staff(session, caller) else None
        member = self._member(session, room.id, caller.sub)
        if member is not None and member.state == "active":
            return "member"
        if invited_ok and member is not None and member.state == "invited":
            return "invited"
        return "moderator" if self._is_platform_moderator(session, caller) else None

    def record_private_access(self, caller: Caller, room_id: str, action: str) -> None:
        with self._session_factory() as session:
            self._audit(
                session, actor=caller.sub, action="private_room_access", room_id=room_id, reason=f"moderator {action}"
            )
            session.commit()

    def list_rooms(self, caller: Caller) -> list[dict[str, Any]]:
        """Public rooms, the caller's own private rooms and their own support room.

        A moderator is not shown other people's private rooms: listing is not
        moderation. Support staff see every support room (their queue). A private
        room the caller is invited to but has not joined is listed with
        ``"invited": True``, so the invite can be accepted from the list (Codex
        review of PR #438); it reads nothing until ``/join``.
        """
        with self._session_factory() as session:
            member_rooms = select(CommunityRoomMember.room_id).where(
                CommunityRoomMember.tenant_id == self.tenant,
                CommunityRoomMember.user_sub == caller.sub,
                CommunityRoomMember.state.in_(("active", "invited")),
            )
            invited = {
                r.room_id
                for r in session.query(CommunityRoomMember.room_id).filter_by(
                    tenant_id=self.tenant, user_sub=caller.sub, state="invited"
                )
            }
            staff = self._is_support_staff(session, caller)
            support_clause = CommunityRoom.kind == "support"
            if not staff:
                support_clause = and_(support_clause, CommunityRoom.owner_sub == caller.sub)
            rows = (
                session.query(CommunityRoom)
                .filter(
                    CommunityRoom.tenant_id == self.tenant,
                    CommunityRoom.archived_at.is_(None),
                    or_(
                        CommunityRoom.kind == "public",
                        support_clause,
                        and_(CommunityRoom.kind == "private", CommunityRoom.id.in_(member_rooms)),
                    ),
                )
                .all()
            )
            banned = self._banned_room_ids(session, caller.sub)
            # A global ban (None) leaves only the caller's own support room.
            out = [
                {**room_view(r), "invited": True} if r.id in invited and r.kind == "private" else room_view(r)
                for r in rows
                if self._own_support_room(r, caller) or (banned is not None and r.id not in banned)
            ]
            if not staff and not any(r["type"] == "support" for r in out):
                out.append(
                    {
                        "id": SUPPORT_ROOM_ID,
                        "name": "Support",
                        "type": "support",
                        "pinned": False,
                        "slow_mode_s": 0,
                        "description": "Your conversation with platform support. Only you and support staff can read it.",
                        "created_by": None,
                        "created_at": None,
                        "last_message_at": None,
                    }
                )
            out.sort(key=lambda r: (not r.get("pinned", False), r.get("name", "")))
            return out

    def _banned_room_ids(self, session: Any, sub: str) -> set[str] | None:
        """Room ids the caller is banned from; None when banned everywhere."""
        now = _now()
        rows = (
            session.query(CommunitySanction)
            .filter_by(tenant_id=self.tenant, target_sub=sub, kind="ban")
            .filter(CommunitySanction.lifted_at.is_(None))
            .all()
        )
        live = [r for r in rows if r.expires_at is None or _aware(r.expires_at) > now]
        if any(r.room_id is None for r in live):
            return None
        return {r.room_id for r in live if r.room_id}

    def create_room(self, caller: Caller, *, name: str, description: str, kind: str) -> dict[str, Any]:
        name = (name or "").strip()
        if not name or len(name) > MAX_ROOM_NAME:
            raise Refused(422, f"A room name is 1 to {MAX_ROOM_NAME} characters.", code="bad_name")
        if len(description or "") > MAX_ROOM_DESCRIPTION:
            raise Refused(
                422, f"A room description is at most {MAX_ROOM_DESCRIPTION} characters.", code="bad_description"
            )
        legacy = (kind or "public").strip()
        normal = legacy.lower()
        # Fail closed: only these two spellings make a room everyone can read.
        resolved = "public" if normal in ("public", "community") else "private"
        now = _now()
        with self._session_factory() as session:
            # A globally banned user has lost public chat: a room they create would
            # still be listed to everyone else (Codex review of PR #438).
            if self._active_sanction(session, caller.sub, "ban", None) is not None:
                raise Refused(403, "You are banned from the community.", code="banned")
            # A globally muted user has lost public speech, and a room name and
            # description are public text (independent review of PR #438).
            if self._active_sanction(session, caller.sub, "mute", None) is not None:
                raise Refused(403, "You are muted.", code="muted")
            limit = rooms_per_day()
            made = (
                session.query(func.count(CommunityRoom.id))
                .filter(
                    CommunityRoom.tenant_id == self.tenant,
                    CommunityRoom.created_by == caller.sub,
                    CommunityRoom.created_at >= now - timedelta(days=1),
                )
                .scalar()
                or 0
            )
            if made >= limit:
                raise Refused(429, f"At most {limit} new rooms a day.", code="room_limit", retry_after=24 * 3600)
            row = CommunityRoom(
                id=str(uuid.uuid4()),
                tenant_id=self.tenant,
                name=name,
                description=description or "",
                kind=resolved,
                legacy_type=legacy[:32],
                created_by=caller.sub,
                pinned=False,
                slow_mode_s=0,
                created_at=now,
                last_message_at=now,
            )
            session.add(row)
            session.add(
                CommunityRoomMember(
                    tenant_id=self.tenant,
                    room_id=row.id,
                    user_sub=caller.sub,
                    role="owner",
                    state="active",
                    joined_at=now,
                )
            )
            session.commit()
            view = room_view(row)
            view["member_count"] = 1
            return view

    def set_slow_mode(self, caller: Caller, room_id: str, seconds: int, reason: str) -> dict[str, Any]:
        reason = _reason(reason)
        if seconds < 0 or seconds > MAX_SLOW_MODE_S:
            raise Refused(422, f"Slow mode is 0 to {MAX_SLOW_MODE_S} seconds.", code="bad_slow_mode")
        with self._session_factory() as session:
            room = self._room(session, room_id)
            if room is None:
                raise Refused(404, NOT_FOUND)
            if not self._is_room_moderator(session, caller, room):
                raise Refused(403, "Only a moderator of this room can change slow mode.", code="not_moderator")
            room.slow_mode_s = seconds
            self._audit(
                session, actor=caller.sub, action="set_slow_mode", room_id=room.id, reason=f"{seconds}s: {reason}"
            )
            session.commit()
            return room_view(room)

    # ── membership ────────────────────────────────────────────────────────

    def members(self, room_id: str) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.query(CommunityRoomMember).filter_by(tenant_id=self.tenant, room_id=room_id).all()
            return [
                {"user_id": r.user_sub, "role": r.role, "state": r.state, "joined_at": _iso(r.joined_at)}
                for r in rows
                if r.state in ("active", "invited")
            ]

    def join(self, caller: Caller, room_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            room = self._room(session, room_id)
            if room is None or room.kind == "support":
                raise Refused(404, NOT_FOUND)
            if self._active_sanction(session, caller.sub, "ban", room.id) is not None:
                raise Refused(404, NOT_FOUND)
            member = self._member(session, room.id, caller.sub)
            if room.kind == "private" and (member is None or member.state not in ("invited", "active")):
                raise Refused(404, NOT_FOUND)
            if member is None:
                member = CommunityRoomMember(tenant_id=self.tenant, room_id=room.id, user_sub=caller.sub, role="member")
                session.add(member)
            if member.state != "active":
                member.state = "active"
                member.joined_at = _now()
            session.commit()
            return {"room_id": room.id, "state": "active", "role": member.role}

    def leave(self, caller: Caller, room_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            member = self._member(session, room_id, caller.sub)
            if member is None or member.state != "active":
                raise Refused(404, "You are not a member of this room.", code="not_member")
            if member.role == "owner":
                raise Refused(409, "The owner cannot leave their room.", code="owner_cannot_leave")
            member.state = "left"
            # Leaving ends a room-moderator appointment: coming back needs a new one.
            member.role = "member"
            session.commit()
            return {"room_id": room_id, "state": "left"}

    def invite(self, caller: Caller, room_id: str, invitee: str) -> dict[str, Any]:
        if invitee == caller.sub:
            raise Refused(409, "You cannot invite yourself.", code="self")
        with self._session_factory() as session:
            room = self._room(session, room_id)
            if room is None or room.kind != "private":
                raise Refused(404, NOT_FOUND)
            if not self._is_member_moderator(session, caller, room):
                raise Refused(403, "Only the owner or a moderator of this room can invite.", code="not_moderator")
            # A banned invitee gets no invite row and so no notification naming the
            # room. The refusal does not say why (as for DMs).
            if self._active_sanction(session, invitee, "ban", room.id) is not None:
                raise Refused(403, "This user cannot be invited.", code="recipient_unavailable")
            member = self._member(session, room.id, invitee)
            if member is not None and member.state == "active":
                return {"room_id": room.id, "user_id": invitee, "state": "active"}
            if member is None:
                member = CommunityRoomMember(tenant_id=self.tenant, room_id=room.id, user_sub=invitee, role="member")
                session.add(member)
            member.state = "invited"
            member.role = "member"
            member.invited_by = caller.sub
            # An invite opens the room's history to someone: always on the record.
            self._audit(session, actor=caller.sub, action="invite", target=invitee, room_id=room.id, reason="invite")
            session.commit()
            return {"room_id": room.id, "user_id": invitee, "state": "invited", "room_name": room.name}

    def remove_member(self, caller: Caller, room_id: str, target: str, reason: str) -> dict[str, Any]:
        reason = _reason(reason)
        if target == caller.sub:
            raise Refused(403, "You cannot moderate yourself.", code="self_moderation")
        with self._session_factory() as session:
            room = self._room(session, room_id)
            if room is None:
                raise Refused(404, NOT_FOUND)
            if not self._is_room_moderator(session, caller, room):
                raise Refused(403, "Only a moderator of this room can remove members.", code="not_moderator")
            member = self._member(session, room.id, target)
            if member is None or member.state not in ("active", "invited"):
                raise Refused(404, "That user is not a member of this room.", code="not_member")
            if member.role == "owner":
                raise Refused(409, "The owner cannot be removed.", code="owner")
            member.state = "removed"
            # A removal ends a room-moderator appointment; a re-invite or re-join
            # must not bring it back (Codex review of PR #438).
            member.role = "member"
            self._audit(
                session, actor=caller.sub, action="remove_member", target=target, room_id=room.id, reason=reason
            )
            session.commit()
            return {"room_id": room.id, "user_id": target, "state": "removed"}

    def set_room_moderator(self, caller: Caller, room_id: str, target: str, grant: bool, reason: str) -> dict[str, Any]:
        reason = _reason(reason)
        if target == caller.sub:
            raise Refused(403, "You cannot moderate yourself.", code="self_moderation")
        with self._session_factory() as session:
            room = self._room(session, room_id)
            if room is None:
                raise Refused(404, NOT_FOUND)
            owner = self._member(session, room.id, caller.sub)
            # The owner's membership, not the platform grant (independent review of PR #438).
            if not (owner and owner.role == "owner" and owner.state == "active"):
                raise Refused(403, "Only the room owner can appoint room moderators.", code="not_owner")
            # A banned owner (here or globally) appoints nobody, checked in the same
            # transaction as the write, not only at the route (third independent review).
            if self._active_sanction(session, caller.sub, "ban", room.id) is not None:
                raise Refused(404, NOT_FOUND)
            member = self._member(session, room.id, target)
            if member is None or member.state != "active":
                raise Refused(404, "That user is not a member of this room.", code="not_member")
            if member.role == "owner":
                raise Refused(409, "The owner already moderates the room.", code="owner")
            member.role = "moderator" if grant else "member"
            self._audit(
                session,
                actor=caller.sub,
                action="grant_room_moderator" if grant else "revoke_room_moderator",
                target=target,
                room_id=room.id,
                reason=reason,
            )
            session.commit()
            return {"room_id": room.id, "user_id": target, "role": member.role}

    # ── platform moderators ──────────────────────────────────────────────

    def set_platform_moderator(self, caller: Caller, target: str, grant: bool, reason: str) -> dict[str, Any]:
        return self.set_grant(caller, target, "moderator", grant, reason)

    def set_grant(
        self,
        caller: Caller,
        target: str,
        kind: str,
        grant: bool,
        reason: str,
        *,
        fresh_totp_verified: bool = False,
    ) -> dict[str, Any]:
        """Grant or revoke ``kind`` ("moderator" or "support"), audited in the same transaction.

        Owner decisions 2026-12-07 — the bootstrap: only a superadmin grants or
        revokes, and granting gives the granter no power. A superadmin may grant
        ITSELF only when the caller has just verified a fresh TOTP code
        (directive 109, ADR 0060): ``fresh_totp_verified`` is set by the route
        after ``core.step_up._default_second_factor`` accepts a code presented
        with this request, never from a session claim. Such a grant, and its
        audit row, carry ``self_approved = True``. Revoking one's own right is
        still refused (unchanged). The router also requires the role.
        """
        reason = _reason(reason)
        if kind not in ("moderator", "support"):
            raise Refused(422, "kind must be moderator or support", code="bad_kind")
        if (caller.role or "") != GRANTER_ROLE:
            raise Refused(403, "Only a superadmin can grant or revoke community rights.", code="not_granter")
        self_approved = target == caller.sub
        if self_approved and not grant:
            raise Refused(403, "You cannot revoke your own community rights.", code="self_moderation")
        if self_approved and not fresh_totp_verified:
            raise Refused(
                403,
                "Granting yourself a community right needs a fresh TOTP code with this request (totp_code).",
                code="self_grant_needs_fresh_totp",
            )
        with self._session_factory() as session:
            row = (
                session.query(CommunityModerator)
                .filter_by(tenant_id=self.tenant, user_sub=target, kind=kind)
                .one_or_none()
            )
            now = _now()
            if grant:
                if row is None:
                    row = CommunityModerator(
                        tenant_id=self.tenant,
                        user_sub=target,
                        kind=kind,
                        granted_by=caller.sub,
                        granted_at=now,
                        self_approved=self_approved,
                    )
                    session.add(row)
                else:
                    row.granted_by, row.granted_at, row.revoked_by, row.revoked_at = caller.sub, now, None, None
                    row.self_approved = self_approved
            else:
                if row is None or row.revoked_at is not None:
                    raise Refused(404, f"That user does not hold the {kind} grant.", code="not_granted")
                row.revoked_by, row.revoked_at = caller.sub, now
            self._audit(
                session,
                actor=caller.sub,
                action=f"{'grant' if grant else 'revoke'}_{kind}",
                target=target,
                reason=reason,
                self_approved=self_approved,
            )
            session.commit()
            return {"user_id": target, "kind": kind, "granted": grant, kind: grant, "self_approved": self_approved}

    def grants(self, caller: Caller, *, self_approved: bool | None = None) -> list[dict[str, Any]]:
        """Current (unrevoked) grants, for the superadmin who must be able to revoke them.

        ``self_approved=True`` lists only fresh-TOTP self-grants: the queryable
        stand-in for ADR 0060's weekly self-approval list, which does not exist yet.
        """
        if (caller.role or "") != GRANTER_ROLE:
            raise Refused(403, "Only a superadmin can list community grants.", code="not_granter")
        with self._session_factory() as session:
            rows = (
                session.query(CommunityModerator)
                .filter_by(tenant_id=self.tenant)
                .filter(CommunityModerator.revoked_at.is_(None))
                .order_by(CommunityModerator.granted_at)
                .all()
            )
            return [
                {
                    "user_id": r.user_sub,
                    "kind": r.kind,
                    "granted_by": r.granted_by,
                    "granted_at": _iso(r.granted_at),
                    "self_approved": bool(r.self_approved),
                }
                for r in rows
                if self_approved is None or bool(r.self_approved) is self_approved
            ]

    def is_moderator_anywhere(self, caller: Caller) -> bool:
        with self._session_factory() as session:
            return not self._moderated_room_ids(session, caller).empty

    # ── messages ─────────────────────────────────────────────────────────

    def _sender_key(self, sub: str) -> int:
        """A signed 64-bit key for *sub* in this tenant, stable across workers."""
        digest = hashlib.sha256(f"community-send:{self.tenant}:{sub}".encode()).digest()
        return int.from_bytes(digest[:8], "big", signed=True)

    @contextmanager
    def _sender_lock(self, session: Any, sub: str) -> Iterator[None]:
        """Serialise one sender's sends, so the flood count and the insert are one step.

        Counting and then inserting let concurrent sends each see a count under
        the limit (Codex review of PR #438). On PostgreSQL a transaction-scoped
        advisory lock covers every worker and is released by the commit or
        rollback. Elsewhere (SQLite, development and tests) a per-sender lock in
        this process, held until the caller's block, which contains the commit,
        exits.
        """
        if session.get_bind().dialect.name == "postgresql":
            session.execute(sql_text("SELECT pg_advisory_xact_lock(:key)"), {"key": self._sender_key(sub)})
            yield
            return
        with self._locks_guard:
            lock = self._sender_locks.setdefault(sub, threading.Lock())
        with lock:
            yield

    def _flood(self, session: Any, sub: str) -> None:
        """Burst and rate, counted in rows (rooms and DMs together), so every worker agrees."""
        now = _now()
        for limit, window in (burst_limit(), rate_limit()):
            since = now - timedelta(seconds=window)
            sent = (
                session.query(func.count(CommunityMessage.id))
                .filter(
                    CommunityMessage.tenant_id == self.tenant,
                    CommunityMessage.author_sub == sub,
                    CommunityMessage.created_at >= since,
                )
                .scalar()
                or 0
            ) + (
                session.query(func.count(CommunityDirectMessage.id))
                .filter(
                    CommunityDirectMessage.tenant_id == self.tenant,
                    CommunityDirectMessage.sender_sub == sub,
                    CommunityDirectMessage.created_at >= since,
                )
                .scalar()
                or 0
            )
            if sent >= limit:
                raise Refused(
                    429, f"Slow down: at most {limit} messages per {window} seconds.", code="flood", retry_after=window
                )

    def post(
        self,
        caller: Caller,
        room_id: str,
        content: str,
        *,
        attachments: list[str] | None = None,
        reply_to: str | None = None,
    ) -> dict[str, Any]:
        body, items = validate_content(content, attachments)
        with self._session_factory() as session, self._sender_lock(session, caller.sub):
            room = self._room(session, room_id)
            # Re-checked here, in the write: the route's check ran in another
            # transaction, and a removal or ban may have landed since.
            if self._access(session, caller, room) is None:
                raise Refused(404, NOT_FOUND)
            moderator = self._is_room_moderator(session, caller, room)
            mute = self._active_sanction(session, caller.sub, "mute", room.id)
            if mute is not None:
                until = _iso(mute.expires_at)
                raise Refused(403, f"You are muted here{' until ' + until if until else ''}.", code="muted")
            if reply_to is not None:
                parent = (
                    session.query(CommunityMessage).filter_by(tenant_id=self.tenant, public_id=reply_to).one_or_none()
                )
                if parent is None or parent.room_id != room.id:
                    raise Refused(422, "reply_to must be a message in this room.", code="bad_reply_to")
            if room.slow_mode_s and not moderator:
                since = _now() - timedelta(seconds=int(room.slow_mode_s))
                last = (
                    session.query(func.max(CommunityMessage.created_at))
                    .filter(
                        CommunityMessage.tenant_id == self.tenant,
                        CommunityMessage.room_id == room.id,
                        CommunityMessage.author_sub == caller.sub,
                        CommunityMessage.created_at >= since,
                    )
                    .scalar()
                )
                if last is not None:
                    wait = int((_aware(last) + timedelta(seconds=int(room.slow_mode_s)) - _now()).total_seconds()) + 1
                    raise Refused(
                        429,
                        f"Slow mode: one message every {room.slow_mode_s} seconds.",
                        code="slow_mode",
                        retry_after=max(1, wait),
                    )
            self._flood(session, caller.sub)
            now = _now()
            row = CommunityMessage(
                public_id=str(uuid.uuid4()),
                tenant_id=self.tenant,
                room_id=room.id,
                author_sub=caller.sub,
                author_name=caller.name[:100],
                content=body,
                attachments_json=json.dumps(items),
                reply_to=reply_to,
                created_at=now,
                edited=False,
            )
            session.add(row)
            room.last_message_at = now
            session.commit()
            return message_view(row)

    def history(self, room_id: str, *, limit: int = 50, before: str | None = None) -> dict[str, Any]:
        """Oldest first within the page; ``before`` pages back from a message id."""
        with self._session_factory() as session:
            query = session.query(CommunityMessage).filter_by(tenant_id=self.tenant, room_id=room_id)
            if before:
                anchor = (
                    session.query(CommunityMessage)
                    .filter_by(tenant_id=self.tenant, room_id=room_id, public_id=before)
                    .one_or_none()
                )
                if anchor is None:
                    raise Refused(422, "before must be a message in this room.", code="bad_cursor")
                query = query.filter(CommunityMessage.id < anchor.id)
            rows = query.order_by(CommunityMessage.id.desc()).limit(limit + 1).all()
            more = len(rows) > limit
            rows = list(reversed(rows[:limit]))
            reactions = self._reaction_counts(session, [r.public_id for r in rows])
            return {
                "messages": [message_view(r, reactions.get(r.public_id)) for r in rows],
                "has_more": more,
                "next_before": rows[0].public_id if more and rows else None,
            }

    def message(self, room_id: str, message_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            row = (
                session.query(CommunityMessage)
                .filter_by(tenant_id=self.tenant, room_id=room_id, public_id=message_id)
                .one_or_none()
            )
            if row is None:
                raise Refused(404, "Message not found")
            return message_view(row)

    def delete(self, caller: Caller, room_id: str, message_id: str, reason: str | None) -> dict[str, Any]:
        """The author deletes their own; a moderator deletes anyone's with a reason. Both leave a tombstone."""
        with self._session_factory() as session:
            room = self._room(session, room_id)
            row = (
                session.query(CommunityMessage)
                .filter_by(tenant_id=self.tenant, room_id=room_id, public_id=message_id)
                .one_or_none()
                if room
                else None
            )
            if row is None or self._access(session, caller, room) is None:
                raise Refused(404, "Message not found")
            own = row.author_sub == caller.sub
            if not own:
                if not self._is_room_moderator(session, caller, room):
                    # 404, not 403: a caller should not learn the message exists.
                    raise Refused(404, "Message not found")
                why = _reason(reason)
            else:
                why = (reason or "deleted by the author").strip()[:MAX_REASON] or "deleted by the author"
            if row.deleted_at is not None:
                return message_view(row)
            row.deleted_at = _now()
            row.deleted_by = caller.sub
            row.delete_reason = why
            if not own:
                self._audit(
                    session,
                    actor=caller.sub,
                    action="delete_message",
                    target=row.author_sub,
                    room_id=room_id,
                    message_id=message_id,
                    reason=why,
                )
            session.commit()
            return message_view(row)

    # ── reactions ────────────────────────────────────────────────────────

    def _reaction_counts(self, session: Any, ids: list[str]) -> dict[str, dict[str, int]]:
        if not ids:
            return {}
        out: dict[str, dict[str, int]] = {}
        rows = (
            session.query(CommunityReaction.message_id, CommunityReaction.emoji, func.count())
            .filter(CommunityReaction.tenant_id == self.tenant, CommunityReaction.message_id.in_(ids))
            .group_by(CommunityReaction.message_id, CommunityReaction.emoji)
            .all()
        )
        for mid, emoji, n in rows:
            out.setdefault(mid, {})[emoji] = int(n)
        return out

    def react(self, caller: Caller, room_id: str, message_id: str, emoji: str, add: bool) -> dict[str, Any]:
        emoji = (emoji or "").strip()
        if emoji not in ALLOWED_REACTIONS:
            raise Refused(422, f"Reaction must be one of: {' '.join(ALLOWED_REACTIONS)}", code="bad_reaction")
        with self._session_factory() as session:
            msg = (
                session.query(CommunityMessage)
                .filter_by(tenant_id=self.tenant, room_id=room_id, public_id=message_id)
                .one_or_none()
            )
            if (
                msg is None
                or msg.deleted_at is not None
                or self._access(session, caller, self._room(session, room_id)) is None
            ):
                raise Refused(404, "Message not found")
            if self._active_sanction(session, caller.sub, "mute", room_id) is not None:
                raise Refused(403, "You are muted here.", code="muted")
            row = (
                session.query(CommunityReaction)
                .filter_by(tenant_id=self.tenant, message_id=message_id, user_sub=caller.sub, emoji=emoji)
                .one_or_none()
            )
            if add and row is None:
                session.add(
                    CommunityReaction(
                        tenant_id=self.tenant,
                        message_id=message_id,
                        user_sub=caller.sub,
                        emoji=emoji,
                        created_at=_now(),
                    )
                )
            elif not add and row is not None:
                session.delete(row)
            session.commit()
            counts = self._reaction_counts(session, [message_id]).get(message_id, {})
            return {"msg_id": message_id, "emoji": emoji, "count": counts.get(emoji, 0), "reactions": counts}

    # ── read state ───────────────────────────────────────────────────────

    def mark_read(self, caller: Caller, room_id: str) -> None:
        """Record the read position. Only a PUBLIC room adds a membership row for a
        reader; in a private or support room, reading as staff or as a moderator
        must never turn into membership."""
        with self._session_factory() as session:
            member = self._member(session, room_id, caller.sub)
            if member is None:
                room = self._room(session, room_id)
                if room is None or room.kind != "public":
                    return
                member = CommunityRoomMember(
                    tenant_id=self.tenant,
                    room_id=room_id,
                    user_sub=caller.sub,
                    role="member",
                    state="active",
                    joined_at=_now(),
                )
                session.add(member)
            member.last_read_at = _now()
            session.commit()

    # ── direct messages ──────────────────────────────────────────────────

    def send_dm(self, caller: Caller, recipient: str, content: str) -> dict[str, Any]:
        if recipient == caller.sub:
            raise Refused(422, "You cannot send a direct message to yourself.", code="self")
        body, _ = validate_content(content)
        low, high = sorted((caller.sub, recipient))
        with self._session_factory() as session, self._sender_lock(session, caller.sub):
            if self._active_sanction(session, caller.sub, "ban", None) is not None:
                raise Refused(403, "You are banned from the community.", code="banned")
            if self._active_sanction(session, caller.sub, "mute", None) is not None:
                raise Refused(403, "You are muted.", code="muted")
            # A globally banned user loses DMs in both directions (owner decision
            # 2026-12-07): a stored DM would reach them through its notification.
            # The refusal does not say why, so the sender does not learn of the ban.
            if self._active_sanction(session, recipient, "ban", None) is not None:
                raise Refused(403, "This user cannot receive direct messages.", code="recipient_unavailable")
            self._flood(session, caller.sub)
            row = CommunityDirectMessage(
                public_id=str(uuid.uuid4()),
                tenant_id=self.tenant,
                user_low=low,
                user_high=high,
                sender_sub=caller.sub,
                recipient_sub=recipient,
                content=body,
                created_at=_now(),
            )
            session.add(row)
            session.commit()
            return dm_view(row)

    def dms(self, caller: Caller, other: str, *, limit: int = 50, before: str | None = None) -> dict[str, Any]:
        low, high = sorted((caller.sub, other))
        with self._session_factory() as session:
            if self._active_sanction(session, caller.sub, "ban", None) is not None:
                raise Refused(403, "You are banned from the community.", code="banned")
            query = session.query(CommunityDirectMessage).filter_by(tenant_id=self.tenant, user_low=low, user_high=high)
            if before:
                anchor = query.filter_by(public_id=before).one_or_none()
                if anchor is None:
                    raise Refused(422, "before must be a message in this conversation.", code="bad_cursor")
                query = query.filter(CommunityDirectMessage.id < anchor.id)
            rows = query.order_by(CommunityDirectMessage.id.desc()).limit(limit + 1).all()
            more = len(rows) > limit
            rows = list(reversed(rows[:limit]))
            return {
                "messages": [dm_view(r) for r in rows],
                "has_more": more,
                "next_before": rows[0].public_id if more and rows else None,
            }

    # ── reports, sanctions, audit ────────────────────────────────────────

    def report(self, caller: Caller, room_id: str, message_id: str, reason: str, note: str | None) -> dict[str, Any]:
        if reason not in REPORT_REASONS:
            raise Refused(422, f"reason must be one of: {', '.join(REPORT_REASONS)}", code="bad_reason")
        with self._session_factory() as session:
            msg = (
                session.query(CommunityMessage)
                .filter_by(tenant_id=self.tenant, room_id=room_id, public_id=message_id)
                .one_or_none()
            )
            if msg is None or self._access(session, caller, self._room(session, room_id)) is None:
                raise Refused(404, "Message not found")
            if msg.author_sub == caller.sub:
                raise Refused(409, "You cannot report your own message.", code="self")
            exists = (
                session.query(CommunityReport)
                .filter_by(tenant_id=self.tenant, reporter_sub=caller.sub, message_id=message_id)
                .one_or_none()
            )
            if exists is not None:
                raise Refused(409, "You have already reported this message.", code="duplicate")
            row = CommunityReport(
                id=str(uuid.uuid4()),
                tenant_id=self.tenant,
                reporter_sub=caller.sub,
                message_id=message_id,
                room_id=room_id,
                reason=reason,
                note=(note or "")[:500] or None,
                state="open",
                created_at=_now(),
            )
            session.add(row)
            session.commit()
            return report_view(row)

    def _moderated_room_ids(self, session: Any, caller: Caller) -> RoomScope:
        """The rooms *caller* moderates, as an explicit `RoomScope`.

        A globally banned caller moderates no room (empty, never "every room");
        a platform moderator moderates every room except those they are banned
        from; anyone else, the rooms they own or moderate, minus banned ones
        (second and third independent reviews of PR #438).
        """
        banned = self._banned_room_ids(session, caller.sub)
        if banned is None:
            return RoomScope(everywhere=False)
        if self._is_platform_moderator(session, caller):
            return RoomScope(everywhere=True, excluded=frozenset(banned))
        rooms = {
            r.room_id
            for r in session.query(CommunityRoomMember)
            .filter_by(tenant_id=self.tenant, user_sub=caller.sub, state="active")
            .filter(CommunityRoomMember.role.in_(("owner", "moderator")))
        }
        return RoomScope(everywhere=False, included=frozenset(rooms - banned))

    def reports(self, caller: Caller, state: str = "open") -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rooms = self._moderated_room_ids(session, caller)
            query = session.query(CommunityReport).filter_by(tenant_id=self.tenant, state=state)
            if rooms.empty:
                raise Refused(403, "Only moderators can read the report queue.", code="not_moderator")
            scope = rooms.where(CommunityReport.room_id)
            if scope is not None:
                query = query.filter(scope)
            if not self._is_support_staff(session, caller):
                # A support conversation is the customer's and support staff's alone:
                # a community moderator does not see it through the queue either.
                support_rooms = select(CommunityRoom.id).where(
                    CommunityRoom.tenant_id == self.tenant, CommunityRoom.kind == "support"
                )
                query = query.filter(CommunityReport.room_id.notin_(support_rooms))
            rows = query.order_by(CommunityReport.created_at).limit(200).all()
            # Reading a private room's reported message through the queue is a read
            # of that room: log it as a direct read is logged, once per room per
            # call, unless the reader belongs to the room (independent review of PR #438).
            logged: set[str] = set()
            for r in rows:
                if r.room_id in logged:
                    continue
                room = self._room(session, r.room_id)
                if room is not None and room.kind == "private":
                    member = self._member(session, room.id, caller.sub)
                    if member is None or member.state != "active":
                        self._audit(
                            session,
                            actor=caller.sub,
                            action="private_room_access",
                            room_id=room.id,
                            reason="moderator read_report_queue",
                        )
                        logged.add(room.id)
            if logged:
                session.commit()
            out = []
            for r in rows:
                view = report_view(r)
                msg = (
                    session.query(CommunityMessage)
                    .filter_by(tenant_id=self.tenant, public_id=r.message_id)
                    .one_or_none()
                )
                view["message"] = message_view(msg) if msg else None
                out.append(view)
            return out

    def resolve_report(self, caller: Caller, report_id: str, action: str, reason: str) -> dict[str, Any]:
        reason = _reason(reason)
        if action not in ("dismiss", "delete_message"):
            raise Refused(422, "action must be dismiss or delete_message", code="bad_action")
        with self._session_factory() as session:
            report = session.query(CommunityReport).filter_by(tenant_id=self.tenant, id=report_id).one_or_none()
            if report is None:
                raise Refused(404, "Report not found")
            room = self._room(session, report.room_id)
            if room is None or not self._is_room_moderator(session, caller, room):
                raise Refused(404, "Report not found")
            if room.kind == "support" and not self._is_support_staff(session, caller):
                raise Refused(404, "Report not found")
            msg = (
                session.query(CommunityMessage)
                .filter_by(tenant_id=self.tenant, public_id=report.message_id)
                .one_or_none()
            )
            if msg is not None and msg.author_sub == caller.sub:
                raise Refused(403, "You cannot moderate yourself.", code="self_moderation")
            if report.state != "open":
                raise Refused(409, "This report is already resolved.", code="resolved")
            now = _now()
            if action == "delete_message" and msg is not None and msg.deleted_at is None:
                msg.deleted_at, msg.deleted_by, msg.delete_reason = now, caller.sub, reason
                self._audit(
                    session,
                    actor=caller.sub,
                    action="delete_message",
                    target=msg.author_sub,
                    room_id=room.id,
                    message_id=msg.public_id,
                    report_id=report.id,
                    reason=reason,
                )
            report.state = "actioned" if action == "delete_message" else "dismissed"
            report.resolved_by, report.resolved_at = caller.sub, now
            self._audit(
                session,
                actor=caller.sub,
                action=f"report_{report.state}",
                target=msg.author_sub if msg else None,
                room_id=room.id,
                message_id=report.message_id,
                report_id=report.id,
                reason=reason,
            )
            session.commit()
            view = report_view(report)
            view["message"] = message_view(msg) if msg else None
            return view

    def sanction(
        self,
        caller: Caller,
        *,
        kind: str,
        target: str,
        target_role: str | None,
        room_id: str | None,
        minutes: int | None,
        reason: str,
    ) -> dict[str, Any]:
        """Mute or ban *target*. ``target_role`` is the target's ACCOUNT role, looked up
        by the caller of this method; it has no default so nothing can skip it.

        Owner decision 2026-12-07: a staff account (admin or superadmin) can be
        sanctioned only by a superadmin who holds the moderator right for the
        scope. A sanction never reaches a customer's support room.
        """
        reason = _reason(reason)
        if kind not in ("mute", "ban"):
            raise Refused(422, "kind must be mute or ban", code="bad_kind")
        if target == caller.sub:
            raise Refused(403, "You cannot moderate yourself.", code="self_moderation")
        if minutes is not None and (minutes < 1 or minutes > 525_600):
            raise Refused(422, "minutes is 1 to 525600, or omitted for no expiry.", code="bad_expiry")
        with self._session_factory() as session:
            if room_id is None:
                if not self._is_platform_moderator(session, caller):
                    raise Refused(
                        403, "Only a platform moderator can sanction across every room.", code="not_moderator"
                    )
            else:
                room = self._room(session, room_id)
                if room is not None and room.kind == "support":
                    raise Refused(
                        422, "A sanction cannot be scoped to a support room: support stays open.", code="support_room"
                    )
                if room is None or not self._is_room_moderator(session, caller, room):
                    raise Refused(403, "Only a moderator of this room can sanction in it.", code="not_moderator")
                owner = self._member(session, room.id, target)
                if owner is not None and owner.role == "owner":
                    raise Refused(409, "The owner of a room cannot be sanctioned in it.", code="owner")
            # A staff target needs the superadmin ROLE and the moderator GRANT in every
            # scope: room ownership is not the grant (independent review of PR #438).
            if (target_role or "") in STAFF_ROLES and (
                (caller.role or "") != GRANTER_ROLE or not self._is_platform_moderator(session, caller)
            ):
                raise Refused(
                    403,
                    "Only a superadmin holding the moderator grant can mute or ban an admin or superadmin account.",
                    code="staff_target",
                )
            now = _now()
            row = CommunitySanction(
                id=str(uuid.uuid4()),
                tenant_id=self.tenant,
                kind=kind,
                room_id=room_id,
                target_sub=target,
                actor_sub=caller.sub,
                reason=reason,
                created_at=now,
                expires_at=now + timedelta(minutes=minutes) if minutes else None,
            )
            session.add(row)
            if kind == "ban" and room_id is not None:
                # A ban ends a room-moderator appointment, as a removal does; lifting
                # the ban does not restore it (second independent review of PR #438).
                member = self._member(session, room_id, target)
                if member is not None and member.role == "moderator":
                    member.role = "member"
            self._audit(session, actor=caller.sub, action=kind, target=target, room_id=room_id, reason=reason)
            session.commit()
            return sanction_view(row)

    def lift(self, caller: Caller, sanction_id: str, reason: str) -> dict[str, Any]:
        reason = _reason(reason)
        with self._session_factory() as session:
            row = session.query(CommunitySanction).filter_by(tenant_id=self.tenant, id=sanction_id).one_or_none()
            if row is None:
                raise Refused(404, "Sanction not found")
            if row.target_sub == caller.sub:
                raise Refused(403, "You cannot moderate yourself.", code="self_moderation")
            if row.room_id is None:
                allowed = self._is_platform_moderator(session, caller)
            else:
                room = self._room(session, row.room_id)
                allowed = room is not None and self._is_room_moderator(session, caller, room)
            if not allowed:
                raise Refused(403, "Only a moderator of that scope can lift it.", code="not_moderator")
            if row.lifted_at is None:
                row.lifted_at, row.lifted_by = _now(), caller.sub
                self._audit(
                    session,
                    actor=caller.sub,
                    action=f"lift_{row.kind}",
                    target=row.target_sub,
                    room_id=row.room_id,
                    reason=reason,
                )
                session.commit()
            return sanction_view(row)

    def sanctions(self, caller: Caller) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rooms = self._moderated_room_ids(session, caller)
            query = (
                session.query(CommunitySanction)
                .filter_by(tenant_id=self.tenant)
                .filter(CommunitySanction.lifted_at.is_(None))
            )
            if rooms.empty:
                raise Refused(403, "Only moderators can read sanctions.", code="not_moderator")
            scope = rooms.where(CommunitySanction.room_id)
            if scope is not None:
                query = query.filter(scope)
            now = _now()
            return [sanction_view(r) for r in query.all() if r.expires_at is None or _aware(r.expires_at) > now]

    def actions(self, caller: Caller, limit: int = 200) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rooms = self._moderated_room_ids(session, caller)
            query = session.query(CommunityModerationAction).filter_by(tenant_id=self.tenant)
            if rooms.empty:
                raise Refused(403, "Only moderators can read the moderation log.", code="not_moderator")
            scope = rooms.where(CommunityModerationAction.room_id)
            if scope is not None:
                query = query.filter(scope)
            return [action_view(r) for r in query.order_by(CommunityModerationAction.id.desc()).limit(limit)]

    # ── search ───────────────────────────────────────────────────────────

    def search(self, caller: Caller, q: str, *, room_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Messages containing *q*, only in rooms the caller can read — filtered IN the query."""
        text = (q or "").strip()
        if len(text) < 2 or len(text) > 200:
            raise Refused(422, "Search text is 2 to 200 characters.", code="bad_query")
        with self._session_factory() as session:
            banned = self._banned_room_ids(session, caller.sub)
            member_rooms = select(CommunityRoomMember.room_id).where(
                CommunityRoomMember.tenant_id == self.tenant,
                CommunityRoomMember.user_sub == caller.sub,
                CommunityRoomMember.state == "active",
            )
            own_support = and_(CommunityRoom.kind == "support", CommunityRoom.owner_sub == caller.sub)
            if banned is None:
                # Globally banned: only the caller's own support room stays readable.
                readable_rooms = own_support
            else:
                support = CommunityRoom.kind == "support" if self._is_support_staff(session, caller) else own_support
                readable_rooms = or_(
                    CommunityRoom.kind == "public",
                    support,
                    and_(CommunityRoom.kind == "private", CommunityRoom.id.in_(member_rooms)),
                )
            readable = select(CommunityRoom.id).where(
                CommunityRoom.tenant_id == self.tenant,
                CommunityRoom.archived_at.is_(None),
                readable_rooms,
            )
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            query = session.query(CommunityMessage).filter(
                CommunityMessage.tenant_id == self.tenant,
                CommunityMessage.deleted_at.is_(None),
                CommunityMessage.room_id.in_(readable),
                CommunityMessage.content.ilike(f"%{escaped}%", escape="\\"),
            )
            if banned:
                query = query.filter(CommunityMessage.room_id.notin_(banned))
            if room_id:
                query = query.filter(CommunityMessage.room_id == room_id)
            rows = query.order_by(CommunityMessage.id.desc()).limit(max(1, min(limit, 100))).all()
            return [message_view(r) for r in rows]

    # ── mentions ─────────────────────────────────────────────────────────

    @staticmethod
    def mentioned_handles(content: str) -> list[str]:
        seen: list[str] = []
        for raw in _MENTION.findall(content or ""):
            handle = raw.rstrip(".-")
            if handle and handle.lower() not in (h.lower() for h in seen):
                seen.append(handle)
        return seen[:10]


def default_store() -> CommunityStore:
    from database.connection import SessionLocal

    return CommunityStore(SessionLocal)


__all__ = [
    "ALLOWED_REACTIONS",
    "MAX_MESSAGE_CHARS",
    "REPORT_REASONS",
    "Caller",
    "CommunityStore",
    "Refused",
    "default_store",
    "tenant_id",
]
