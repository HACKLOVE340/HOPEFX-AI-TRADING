# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
api/community_chat.py
Community chat: rooms, messages, DMs, membership, moderation, search.
Mounted at /api/chat (separate from the AI brain chat routes in api/chat.py).

Storage is the database (``api/community_store.py``, tables from migration
``cm1a2b3c4d5e``). Redis carries only two things here:

* presence for ``GET /api/chat/online`` (a sorted set of who was seen in the
  last 60 s; without Redis it is this process's view only), and
* cross-worker fan-out of WebSocket frames (pub/sub on ``_FANOUT_CHANNEL``).
  Each frame is delivered by the worker that produced it to its own sockets and
  published once; every other worker delivers it to theirs, and the producer
  ignores its own echo, so a socket gets each frame once. Without Redis,
  fan-out is per process: a socket attached to another worker misses frames
  until it re-reads history. That is stated in ``GET /api/chat/community/status``
  (not ``/api/chat/status``: that path is the AI assistant's, in api/chat.py).

When the database is unreachable a route answers 503; nothing falls back to
process memory, because a fallback store is a second, divergent truth.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api.auth import TokenPayload, get_current_user, require_role
from api.community_store import (
    MAX_MESSAGE_CHARS,
    NOT_FOUND,
    Caller,
    CommunityStore,
    Refused,
    _reason,
    default_store,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["Community Chat"])
ws_router = APIRouter(tags=["Community Chat WS"])

_ROOM_NOT_FOUND = NOT_FOUND
_ONLINE_KEY = "hopefx:community:online"
_FANOUT_CHANNEL = "hopefx:community:fanout"
_WORKER_ID = uuid.uuid4().hex
_MAX_CONNECTIONS_PER_ROOM = 500
#: Close code sent to a socket whose owner was banned or removed.
WS_EVICTED = 4403
#: Close code for a socket whose access could not be CHECKED (e.g. a brief
#: database error). Still fail-closed, but no "evicted" frame: the client
#: reconnects, and the reconnect checks again (second independent review of
#: PR #438). 1013 is the standard "try again later".
WS_RECHECK_FAILED = 1013

# ── store and user lookup (both injectable) ──────────────────────────────────

_STORE: CommunityStore | None = None


def _store() -> CommunityStore:
    global _STORE
    if _STORE is None:
        _STORE = default_store()
    # Marked on the instance, not by id(): a collected store's id is reused, and
    # a fresh store would then be taken for seeded and have no default rooms.
    if not getattr(_STORE, "defaults_seeded", False):
        _STORE.seed_defaults()
        _STORE.defaults_seeded = True
    return _STORE


@dataclass(frozen=True)
class UserInfo:
    sub: str
    username: str
    role: str | None


class UserDirectory:
    """Who exists. The default reads ``users``; tests inject a fake.

    A lookup that raises is NOT "no such user": callers treat it as unknown
    state and refuse (fail closed), never as permission.
    """

    def by_id(self, sub: str) -> UserInfo | None:
        from database.connection import SessionLocal
        from database.user_models import User

        with SessionLocal() as session:
            row = session.query(User).filter(User.id == sub).one_or_none()
            return UserInfo(row.id, row.username, row.role) if row else None

    def by_handle(self, handle: str) -> UserInfo | None:
        from sqlalchemy import func

        from database.connection import SessionLocal
        from database.user_models import User

        with SessionLocal() as session:
            row = session.query(User).filter(func.lower(User.username) == handle.lower()).one_or_none()
            return UserInfo(row.id, row.username, row.role) if row else None


_USERS: UserDirectory = UserDirectory()


def _caller(user: TokenPayload) -> Caller:
    # `TokenPayload.email` is `str | None`: a token without an email claim
    # must still post (it once 500-ed every send).
    name = (user.email or user.sub).split("@")[0]
    return Caller(sub=str(user.sub), role=getattr(user, "role", None), name=name)


async def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run a store call off the event loop and map its refusals to HTTP."""
    from sqlalchemy.exc import SQLAlchemyError

    try:
        return await run_in_threadpool(fn, *args, **kwargs)
    except Refused as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(status_code=exc.status, detail=exc.message, headers=headers) from None
    except SQLAlchemyError as exc:
        logger.error("community chat: database unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Community chat storage is unavailable") from None


# ── room access: every room route comes through here ─────────────────────────


def _record_moderator_access(sub: str, role: str | None, room_id: str, action: str) -> None:
    """Log and audit a moderator reaching a private room they do not belong to.

    Never raises: a failed audit write must not turn a moderator's read into a 500.
    """
    logger.warning(
        "community chat: moderator access to private room %s by %s (role=%s, action=%s)", room_id, sub, role, action
    )
    try:
        _store().record_private_access(Caller(sub, role, sub), room_id, action)
    except Exception as exc:
        logger.error("community chat: moderator-access audit row failed for room %s: %s", room_id, exc)
    try:
        from api.superadmin._shared import _log_superadmin_action

        _log_superadmin_action(sub, "community_chat.private_room_access", {"room_id": room_id, "action": action})
    except Exception as exc:  # the log line above is the record of last resort
        logger.error("community chat: moderator-access audit write failed for room %s: %s", room_id, exc)


async def _room_for(user: TokenPayload, room_id: str, action: str, *, invited_ok: bool = False) -> dict:
    """The room, if *user* may reach it; otherwise the 404 a missing room gives.

    ``room["id"]`` is the RESOLVED id (``support`` is each caller's own room), so
    routes must use it, not the path value, from here on.
    """
    caller = _caller(user)
    found = await _call(_store().resolve, caller, room_id, invited_ok=invited_ok)
    if found is None:
        raise HTTPException(status_code=404, detail=_ROOM_NOT_FOUND)
    room, access = found
    if access == "moderator":
        await run_in_threadpool(_record_moderator_access, caller.sub, caller.role, room["id"], action)
    room = dict(room)
    room["access"] = access
    return room


#: `_ws_room_for`'s answer when the room could not be CHECKED (the store raised),
#: as opposed to None (not found or refused).
_CHECK_FAILED: dict = {}


async def _ws_room_for(sub: str | None, role: str | None, room_id: str) -> dict | None:
    """The WebSocket form of `_room_for`: None instead of raising.

    `_CHECK_FAILED` (an identity sentinel) when the check itself raised, so the
    socket closes with `WS_RECHECK_FAILED` and the client keeps backing off,
    instead of ROOM_NOT_FOUND/4404, which the client treats as final (third
    independent review of PR #438).

    An anonymous socket (``WS_AUTH_REQUIRED=false``) reaches public rooms only,
    and is refused ``support`` before resolving it, because resolving creates
    the caller's support room (second independent review of PR #438).
    """
    anonymous = sub is None
    if anonymous and room_id == "support":
        return None
    caller = Caller(f"anonymous-{uuid.uuid4().hex}", None, "anonymous") if anonymous else Caller(sub, role, sub)
    try:
        found = await run_in_threadpool(_store().resolve, caller, room_id)
    except Exception as exc:
        logger.error("community chat: socket room check failed: %s", type(exc).__name__)
        return _CHECK_FAILED
    if found is None:
        return None
    room, access = found
    if anonymous and access != "open":
        return None
    if access == "moderator":
        await run_in_threadpool(_record_moderator_access, caller.sub, caller.role, room["id"], "subscribe")
    return dict(room)


# ── fan-out ──────────────────────────────────────────────────────────────────

#: room id -> sockets in that room on THIS worker.
_CHAT_CONNECTIONS: dict[str, list[WebSocket]] = {}
#: socket -> the user it belongs to (for eviction).
_SOCKET_OWNER: dict[WebSocket, str | None] = {}
_SUBSCRIBER: dict[str, Any] = {"task": None, "connected": False}


def _redis() -> Any:
    try:
        import redis as _r

        from cache.redis_client import redis_url_for_clients
        from redis_url import redis_url_with_password

        url = redis_url_for_clients()
        if not url:
            return None
        c = _r.from_url(redis_url_with_password(url), socket_connect_timeout=1, socket_timeout=1)  # type: ignore[attr-defined]
        c.ping()
        return c
    except Exception:
        return None


async def _deliver_local(room_id: str, frame: dict) -> None:
    conns = _CHAT_CONNECTIONS.get(room_id, [])
    dead: list[WebSocket] = []
    for ws in list(conns):
        try:
            await ws.send_json(frame)
        except Exception:
            dead.append(ws)
    for d in dead:
        if d in conns:
            conns.remove(d)
        _SOCKET_OWNER.pop(d, None)


async def _evict_local(target: str, room_id: str | None) -> int:
    """Close every socket of *target* (in *room_id*, or everywhere when None).

    "Everywhere" excludes the target's own support room: a global ban keeps
    support open (owner decision 2026-12-07).
    """
    own_support = CommunityStore.support_room_id(target)
    rooms = [room_id] if room_id else [r for r in _CHAT_CONNECTIONS if r != own_support]
    closed = 0
    for rid in rooms:
        closed += await _close_room_sockets(target, rid)
    return closed


async def _close_room_sockets(target: str, rid: str, *, check_failed: bool = False) -> int:
    conns = _CHAT_CONNECTIONS.get(rid, [])
    closed = 0
    for ws in [w for w in conns if _SOCKET_OWNER.get(w) == target]:
        conns.remove(ws)
        _SOCKET_OWNER.pop(ws, None)
        closed += 1
        await _send_close(ws, rid, check_failed=check_failed)
    return closed


async def _send_close(ws: WebSocket, rid: str, *, check_failed: bool) -> None:
    """Close *ws*: evicted (frame + 4403) or a failed check (1013, no frame)."""
    try:
        if check_failed:
            await ws.close(code=WS_RECHECK_FAILED)
        else:
            await ws.send_json({"type": "evicted", "room_id": rid})
            await ws.close(code=WS_EVICTED)
    except Exception:  # noqa: S110  # nosec B110 — the client may already be gone
        pass


async def _reauthorise_local(target: str) -> int:
    """Re-check every room *target* holds a socket in; close those they can no longer read.

    A socket is authorised when it subscribes and frames reach it later without
    a new check, so a revoked grant has to reach the open sockets too (Codex
    review of PR #438). Their own support room, public rooms and private rooms
    they belong to stay open: those were never the grant's to give. A room that
    cannot be checked is closed with `WS_RECHECK_FAILED` and no evicted frame:
    the client reconnects, which re-checks.
    """
    rooms = [
        rid for rid, conns in list(_CHAT_CONNECTIONS.items()) if any(_SOCKET_OWNER.get(w) == target for w in conns)
    ]
    closed = 0
    caller = Caller(target, None, target)
    for rid in rooms:
        try:
            found = await run_in_threadpool(_store().resolve, caller, rid)
        except Exception as exc:
            logger.error("community chat: socket re-check failed, closing: %s", type(exc).__name__)
            closed += await _close_room_sockets(target, rid, check_failed=True)
            continue
        # "moderator" access is the grant itself: after a moderator revoke it is gone,
        # and before one it still reads (the revoke has committed when this runs).
        if found is None:
            closed += await _close_room_sockets(target, rid)
    return closed


def _recheck_interval() -> float:
    """Seconds between an open socket's access re-checks; also the heartbeat interval."""
    try:
        value = float(os.getenv("COMMUNITY_WS_RECHECK_S", "") or 30.0)
    except ValueError:
        return 30.0
    return value if value > 0 else 30.0


def _jittered(interval: float) -> float:
    """*interval* +/- 20%, so sockets opened together do not re-check (or
    reconnect after a failed check) in lockstep."""
    return interval * random.uniform(0.8, 1.2)  # nosec B311 — spreading load, not security


async def _still_allowed(sub: str | None, role: str | None, room_id: str) -> bool | None:
    """Whether the socket's owner may still read *room_id*. Writes no access row.

    None means the check itself failed (e.g. a brief database error). The
    socket still closes, but as `WS_RECHECK_FAILED` without an evicted frame,
    so the client reconnects instead of being told it lost access.
    """
    anonymous = sub is None
    caller = Caller(f"anonymous-{uuid.uuid4().hex}", None, "anonymous") if anonymous else Caller(sub, role, sub)
    try:
        found = await run_in_threadpool(_store().resolve, caller, room_id)
    except Exception as exc:
        logger.error("community chat: socket re-check failed, closing: %s", type(exc).__name__)
        return None
    if found is None:
        return False
    return not anonymous or found[1] == "open"


async def _close_socket(ws: WebSocket, rid: str, *, check_failed: bool = False) -> None:
    conns = _CHAT_CONNECTIONS.get(rid, [])
    if ws in conns:
        conns.remove(ws)
    _SOCKET_OWNER.pop(ws, None)
    await _send_close(ws, rid, check_failed=check_failed)


async def _apply(envelope: dict) -> None:
    if envelope.get("kind") == "evict":
        await _evict_local(str(envelope.get("target")), envelope.get("room_id"))
    elif envelope.get("kind") == "reauthorise":
        await _reauthorise_local(str(envelope.get("target")))
    else:
        await _deliver_local(str(envelope.get("room_id")), envelope.get("frame") or {})


def _publish(envelope: dict) -> bool:
    r = _redis()
    if r is None:
        return False
    try:
        r.publish(_FANOUT_CHANNEL, json.dumps({**envelope, "origin": _WORKER_ID}))
        return True
    except Exception as exc:
        logger.warning("community chat: fan-out publish failed: %s", type(exc).__name__)
        return False


async def _on_remote(raw: str | bytes) -> None:
    """A frame another worker published. Our own echo is ignored: we delivered it already."""
    try:
        envelope = json.loads(raw)
    except Exception:
        return
    if not isinstance(envelope, dict) or envelope.get("origin") == _WORKER_ID:
        return
    await _apply(envelope)


async def _subscribe_once(url: str) -> None:
    import redis.asyncio as aredis

    from redis_url import redis_url_with_password

    # The password is applied where the client is built, as at every other
    # from_url call site; a URL that already carries a credential is unchanged.
    client = aredis.from_url(redis_url_with_password(url))
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(_FANOUT_CHANNEL)
        _SUBSCRIBER["connected"] = True
        async for message in pubsub.listen():
            if message.get("type") == "message":
                await _on_remote(message.get("data"))
    finally:
        _SUBSCRIBER["connected"] = False
        try:
            await pubsub.aclose()
            await client.aclose()
        except Exception:  # noqa: S110  # nosec B110 — the connection is already gone
            pass


async def _subscribe_forever() -> None:
    """Listen for other workers' frames; reconnect with backoff when Redis drops.

    Without the loop, one Redis restart ended cross-worker delivery (and ban
    eviction) for the life of the process while status still said "pub/sub".
    """
    from cache.redis_client import redis_url_for_clients

    delay = 1.0
    while True:
        url = redis_url_for_clients()
        if not url:
            return
        try:
            await _subscribe_once(url)
            delay = 1.0
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("community chat: fan-out subscriber lost Redis (%s); retrying", type(exc).__name__)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30.0)


def _ensure_subscriber() -> None:
    task = _SUBSCRIBER.get("task")
    if task is not None and not task.done():
        return
    try:
        from cache.redis_client import redis_url_for_clients

        if not redis_url_for_clients():
            return
        from core.task_handles import spawn

        _SUBSCRIBER["task"] = spawn(_subscribe_forever(), name="community_chat_fanout")
    except Exception as exc:
        logger.warning("community chat: fan-out subscriber not started: %s", type(exc).__name__)


async def _fanout(room_id: str, frame: dict) -> None:
    envelope = {"kind": "frame", "room_id": room_id, "frame": frame}
    await _deliver_local(room_id, frame)
    await run_in_threadpool(_publish, envelope)


async def _publish_or_warn(envelope: dict) -> None:
    """Publish an access change; a failure is an ERROR, not a quiet warning.

    Other workers then keep the affected sockets open until each one's next
    re-check (`_recheck_interval`), which closes them: the envelope is the fast
    path, not the only one (independent review of PR #438).
    """
    if not await run_in_threadpool(_publish, envelope) and _redis() is not None:
        logger.error(
            "community chat: %s for a user was not published; other workers close their sockets "
            "at the next re-check (within %ss)",
            envelope.get("kind"),
            _recheck_interval(),
        )


async def _fanout_evict(target: str, room_id: str | None) -> None:
    envelope = {"kind": "evict", "target": target, "room_id": room_id}
    await _evict_local(target, room_id)
    await _publish_or_warn(envelope)


async def _fanout_reauthorise(target: str) -> None:
    envelope = {"kind": "reauthorise", "target": target}
    await _reauthorise_local(target)
    await _publish_or_warn(envelope)


def _spawn(coro: Any, name: str) -> None:
    try:
        from core.task_handles import spawn

        # `spawn`, not `ensure_future`: an unreferenced task can be collected
        # before its first step, and the sender would never know.
        spawn(coro, name=name)
    except Exception as exc:
        coro.close()
        logger.warning("community chat: push not scheduled: %s", type(exc).__name__)


# ── notifications ────────────────────────────────────────────────────────────


def _notify(user_id: str, kind: str, title: str, message: str, action_url: str) -> None:
    try:
        from api.notifications import push_notification

        push_notification(user_id, kind, title, message, "normal", action_url)
    except Exception as exc:
        logger.warning("community chat: notification not delivered: %s", type(exc).__name__)


def _notify_mentions(caller: Caller, room: dict, content: str) -> None:
    """Notify each @mentioned user who can READ the room (never a moderator's override)."""
    store = _store()
    for handle in store.mentioned_handles(content):
        try:
            info = _USERS.by_handle(handle)
        except Exception as exc:
            logger.warning("community chat: mention lookup failed: %s", type(exc).__name__)
            continue
        if info is None or info.sub == caller.sub:
            continue
        found = store.resolve(Caller(info.sub, info.role, info.username), room["id"])
        if found is None or found[1] not in ("open", "member", "staff"):
            continue
        _notify(
            info.sub,
            "community_mention",
            f"{caller.name} mentioned you in {room['name']}",
            content[:200],
            f"/chat?room={room['id']}",
        )


# ── bodies ───────────────────────────────────────────────────────────────────


class CreateRoomBody(BaseModel):
    name: str
    description: str = ""
    type: str = "public"


class SendMessageBody(BaseModel):
    content: str | None = None  # canonical field name
    text: str | None = None  # legacy alias — kept for backward compat
    attachments: list[str] | None = None
    reply_to: str | None = None

    @property
    def message_text(self) -> str:
        return (self.content or self.text or "").strip()


class ReactionBody(BaseModel):
    emoji: str = ""


class ReportBody(BaseModel):
    reason: str
    note: str | None = Field(default=None, max_length=500)


class ReasonBody(BaseModel):
    reason: str = ""


class GrantBody(ReasonBody):
    #: Required only when a superadmin grants ITSELF (directive 109): a TOTP code
    #: verified at that moment. Ignored when granting someone else.
    totp_code: str | None = None


class ResolveReportBody(BaseModel):
    action: str
    reason: str = ""


class SanctionBody(BaseModel):
    kind: str
    target_user_id: str
    room_id: str | None = None
    minutes: int | None = None
    reason: str = ""


class SlowModeBody(BaseModel):
    seconds: int
    reason: str = ""


class InviteBody(BaseModel):
    user_id: str


class RoomModeratorBody(BaseModel):
    grant: bool = True
    reason: str = ""


# ── rooms ────────────────────────────────────────────────────────────────────


@router.get("/rooms")
async def list_rooms(user: TokenPayload = Depends(get_current_user)) -> dict:
    # A moderator is not shown other people's private rooms: listing is not moderation.
    rooms = await _call(_store().list_rooms, _caller(user))
    return {"rooms": rooms, "total": len(rooms)}


@router.post("/rooms")
async def create_room(body: CreateRoomBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    return await _call(
        _store().create_room, _caller(user), name=body.name, description=body.description, kind=body.type
    )


@router.get("/rooms/{room_id}")
async def get_room(room_id: str, user: TokenPayload = Depends(get_current_user)) -> dict:
    return await _room_for(user, room_id, "get_room")


@router.get("/rooms/{room_id}/messages")
async def get_messages(
    room_id: str,
    limit: int = Query(50, ge=1, le=200),
    before: str | None = Query(None, max_length=36),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """History, oldest first within the page. ``before=<message id>`` pages back."""
    room = await _room_for(user, room_id, "read_messages")
    page = await _call(_store().history, room["id"], limit=limit, before=before)
    return {**page, "room_id": room["id"], "total": len(page["messages"])}


@router.post("/rooms/{room_id}/messages")
async def send_message(room_id: str, body: SendMessageBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "send_message")
    caller = _caller(user)
    msg = await _call(
        _store().post,
        caller,
        room["id"],
        body.message_text,
        attachments=body.attachments,
        reply_to=body.reply_to,
    )
    _spawn(_fanout(room["id"], {"type": "message", "message": msg}), name=f"chat_broadcast_{room['id']}")
    if "@" in msg["content"]:
        await run_in_threadpool(_notify_mentions, caller, room, msg["content"])
    return msg


@router.delete("/rooms/{room_id}/messages/{msg_id}")
async def delete_message(
    room_id: str,
    msg_id: str,
    reason: str | None = Query(None, max_length=500),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """The author deletes their own; a moderator deletes anyone's WITH a reason.

    Either way a tombstone stays in history and a ``message_deleted`` frame goes out.
    """
    room = await _room_for(user, room_id, "delete_message")
    tomb = await _call(_store().delete, _caller(user), room["id"], msg_id, reason)
    _spawn(
        _fanout(room["id"], {"type": "message_deleted", "room_id": room["id"], "message": tomb}),
        name=f"chat_tombstone_{room['id']}",
    )
    return {"success": True, "message": tomb}


@router.post("/rooms/{room_id}/messages/{msg_id}/reactions")
async def add_reaction(
    room_id: str, msg_id: str, body: ReactionBody, user: TokenPayload = Depends(get_current_user)
) -> dict:
    """Add an allow-listed emoji reaction. Idempotent; the response carries counts, never who."""
    room = await _room_for(user, room_id, "add_reaction")
    return await _call(_store().react, _caller(user), room["id"], msg_id, body.emoji, True)


@router.delete("/rooms/{room_id}/messages/{msg_id}/reactions/{emoji}")
async def remove_reaction(
    room_id: str, msg_id: str, emoji: str, user: TokenPayload = Depends(get_current_user)
) -> dict:
    room = await _room_for(user, room_id, "remove_reaction")
    return await _call(_store().react, _caller(user), room["id"], msg_id, emoji, False)


@router.post("/rooms/{room_id}/messages/{msg_id}/report")
async def report_message(
    room_id: str, msg_id: str, body: ReportBody, user: TokenPayload = Depends(get_current_user)
) -> dict:
    room = await _room_for(user, room_id, "report")
    return await _call(_store().report, _caller(user), room["id"], msg_id, body.reason, body.note)


@router.post("/rooms/{room_id}/read")
async def mark_room_read(room_id: str, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "mark_read")
    await _call(_store().mark_read, _caller(user), room["id"])
    return {"room_id": room["id"], "read": True}


@router.post("/rooms/{room_id}/slow-mode")
async def set_slow_mode(room_id: str, body: SlowModeBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "slow_mode")
    return await _call(_store().set_slow_mode, _caller(user), room["id"], body.seconds, body.reason)


# ── membership ───────────────────────────────────────────────────────────────


@router.get("/rooms/{room_id}/members")
async def list_members(room_id: str, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "list_members")
    if room["type"] == "public":
        # A public room has no meaningful member list to show.
        return {"room_id": room["id"], "members": []}
    members = await _call(_store().members, room["id"])
    return {"room_id": room["id"], "members": members}


@router.post("/rooms/{room_id}/join")
async def join_room(room_id: str, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "join", invited_ok=True)
    return await _call(_store().join, _caller(user), room["id"])


@router.post("/rooms/{room_id}/leave")
async def leave_room(room_id: str, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "leave")
    result = await _call(_store().leave, _caller(user), room["id"])
    if room["type"] == "private":
        # A member who left must stop receiving the room's frames on open sockets.
        _spawn(_fanout_evict(str(user.sub), room["id"]), name=f"chat_evict_leave_{room['id']}")
    return result


@router.post("/rooms/{room_id}/invite")
async def invite_member(room_id: str, body: InviteBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    room = await _room_for(user, room_id, "invite")
    invitee = await _known_user(body.user_id)
    result = await _call(_store().invite, _caller(user), room["id"], invitee.sub)
    if result.get("state") == "invited":
        await run_in_threadpool(
            _notify,
            invitee.sub,
            "community_invite",
            f"You were invited to {room['name']}",
            "Open the room to join it.",
            f"/chat?room={room['id']}",
        )
    return {"room_id": result["room_id"], "username": invitee.username, "state": result["state"]}


@router.post("/rooms/{room_id}/members/{target_user_id}/remove")
async def remove_member(
    room_id: str, target_user_id: str, body: ReasonBody, user: TokenPayload = Depends(get_current_user)
) -> dict:
    room = await _room_for(user, room_id, "remove_member")
    result = await _call(_store().remove_member, _caller(user), room["id"], target_user_id, body.reason)
    _spawn(_fanout_evict(target_user_id, room["id"]), name=f"chat_evict_{room['id']}")
    return result


@router.post("/rooms/{room_id}/moderators/{target_user_id}")
async def set_room_moderator(
    room_id: str, target_user_id: str, body: RoomModeratorBody, user: TokenPayload = Depends(get_current_user)
) -> dict:
    room = await _room_for(user, room_id, "set_room_moderator")
    return await _call(_store().set_room_moderator, _caller(user), room["id"], target_user_id, body.grant, body.reason)


# ── search ───────────────────────────────────────────────────────────────────


@router.get("/search")
async def search_messages(
    q: str = Query(..., min_length=2, max_length=200),
    room_id: str | None = Query(None, max_length=64),
    limit: int = Query(50, ge=1, le=100),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Messages containing *q*, only from rooms the caller can read (filtered in the query)."""
    resolved = None
    if room_id:
        resolved = (await _room_for(user, room_id, "search"))["id"]
    results = await _call(_store().search, _caller(user), q, room_id=resolved, limit=limit)
    return {"results": results, "total": len(results)}


# ── direct messages ──────────────────────────────────────────────────────────


async def _known_user(target: str) -> UserInfo:
    """The user *target* names (an id, or @username). Unknown → 404; lookup failure → 503."""
    target = (target or "").strip()
    try:
        if target.startswith("@"):
            info = await run_in_threadpool(_USERS.by_handle, target[1:])
        else:
            info = await run_in_threadpool(_USERS.by_id, target)
    except Exception as exc:
        logger.error("community chat: user lookup failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="User directory is unavailable") from None
    if info is None:
        raise HTTPException(status_code=404, detail="User not found")
    return info


@router.get("/dm/{target_user_id}")
async def get_dms(
    target_user_id: str,
    limit: int = Query(50, ge=1, le=200),
    before: str | None = Query(None, max_length=36),
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    caller = _caller(user)
    if target_user_id.startswith("@"):
        target_user_id = (await _known_user(target_user_id)).sub
    if target_user_id == caller.sub:
        raise HTTPException(status_code=422, detail="You cannot have a conversation with yourself.")
    page = await _call(_store().dms, caller, target_user_id, limit=limit, before=before)
    return {**page, "total": len(page["messages"])}


@router.post("/dm/{target_user_id}")
async def send_dm(target_user_id: str, body: SendMessageBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    caller = _caller(user)
    if target_user_id in (caller.sub, f"@{caller.name}"):
        raise HTTPException(status_code=422, detail="You cannot send a direct message to yourself.")
    recipient = await _known_user(target_user_id)
    msg = await _call(_store().send_dm, caller, recipient.sub, body.message_text)
    await run_in_threadpool(
        _notify,
        recipient.sub,
        "community_dm",
        f"New message from {caller.name}",
        msg["content"][:200],
        f"/chat?dm={caller.sub}",
    )
    return msg


# ── presence ─────────────────────────────────────────────────────────────────

_MEM_ONLINE: dict[str, float] = {}


@router.get("/online")
async def online_users(user: TokenPayload = Depends(get_current_user)) -> dict:
    """Who was seen in the last 60 s, as display names — never raw user ids."""
    now = time.time()
    subs: list[str] | None = None
    r = await run_in_threadpool(_redis)
    if r is not None:
        try:
            r.zadd(_ONLINE_KEY, {user.sub: now})
            r.zremrangebyscore(_ONLINE_KEY, 0, now - 60)
            subs = [m.decode() if isinstance(m, bytes) else str(m) for m in r.zrange(_ONLINE_KEY, 0, -1)]
        except Exception:
            subs = None
    scope = "all_workers"
    if subs is None:
        scope = "this_process"
        _MEM_ONLINE[user.sub] = now
        for sub, seen in list(_MEM_ONLINE.items()):
            if now - seen >= 60:
                _MEM_ONLINE.pop(sub, None)
        subs = list(_MEM_ONLINE)
    names: list[str] = []
    for sub in subs:
        try:
            info = await run_in_threadpool(_USERS.by_id, sub)
        except Exception:
            info = None
        if info is not None and info.username and info.username != sub:
            names.append(info.username)
    names.sort(key=str.lower)
    return {"online_users": [{"username": n} for n in names], "count": len(names), "scope": scope}


@router.get("/community/status")
async def chat_status(user: TokenPayload = Depends(get_current_user)) -> dict:
    """What this deployment's community chat can and cannot do, measured now."""
    redis_ok = await run_in_threadpool(_redis) is not None
    task = _SUBSCRIBER.get("task")
    return {
        "storage": "database",
        "fanout": "redis_pubsub" if redis_ok else "this_process_only",
        # Whether THIS worker is currently receiving other workers' frames.
        "fanout_subscriber_connected": bool(_SUBSCRIBER.get("connected") and task is not None and not task.done()),
        "presence": "all_workers" if redis_ok else "this_process_only",
        "max_message_chars": MAX_MESSAGE_CHARS,
    }


# ── moderation ───────────────────────────────────────────────────────────────


@router.get("/moderation/me")
async def moderation_me(user: TokenPayload = Depends(get_current_user)) -> dict:
    return {"moderator": await _call(_store().is_moderator_anywhere, _caller(user))}


@router.get("/moderation/reports")
async def moderation_reports(
    state: str = Query("open", pattern="^(open|actioned|dismissed)$"), user: TokenPayload = Depends(get_current_user)
) -> dict:
    reports = await _call(_store().reports, _caller(user), state)
    return {"reports": reports, "total": len(reports)}


@router.post("/moderation/reports/{report_id}/resolve")
async def moderation_resolve_report(
    report_id: str, body: ResolveReportBody, user: TokenPayload = Depends(get_current_user)
) -> dict:
    result = await _call(_store().resolve_report, _caller(user), report_id, body.action, body.reason)
    msg = result.get("message")
    if msg and msg.get("deleted"):
        _spawn(
            _fanout(result["room_id"], {"type": "message_deleted", "room_id": result["room_id"], "message": msg}),
            name=f"chat_tombstone_{result['room_id']}",
        )
    return result


@router.get("/moderation/sanctions")
async def moderation_sanctions(user: TokenPayload = Depends(get_current_user)) -> dict:
    rows = await _call(_store().sanctions, _caller(user))
    return {"sanctions": rows, "total": len(rows)}


@router.post("/moderation/sanctions")
async def moderation_sanction(body: SanctionBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    room_id = body.room_id
    if room_id:
        # Resolve the scope through the one helper, so "support" and a room the
        # moderator cannot reach behave exactly as everywhere else.
        room_id = (await _room_for(user, room_id, "sanction"))["id"]
    # The target's account role decides who may sanction it (owner decision
    # 2026-12-07): unknown -> 404, directory down -> 503, never a guess.
    target = await _known_user(body.target_user_id)
    row = await _call(
        _store().sanction,
        _caller(user),
        kind=body.kind,
        target=target.sub,
        target_role=target.role,
        room_id=room_id,
        minutes=body.minutes,
        reason=body.reason,
    )
    if row["kind"] == "ban":
        _spawn(_fanout_evict(row["target_id"], row["room_id"]), name="chat_evict_ban")
    return row


@router.post("/moderation/sanctions/{sanction_id}/lift")
async def moderation_lift(sanction_id: str, body: ReasonBody, user: TokenPayload = Depends(get_current_user)) -> dict:
    return await _call(_store().lift, _caller(user), sanction_id, body.reason)


@router.get("/moderation/actions")
async def moderation_actions(
    limit: int = Query(200, ge=1, le=1000), user: TokenPayload = Depends(get_current_user)
) -> dict:
    rows = await _call(_store().actions, _caller(user), limit)
    return {"actions": rows, "total": len(rows)}


# Owner decision 2026-12-07: no account role is a moderator or support staff.
# Each right is an explicit, audited grant; only a superadmin grants or revokes,
# never to itself, and granting gives the superadmin no power of its own.


@router.get("/moderation/grants")
async def moderation_grants(
    self_approved: bool | None = Query(None), user: TokenPayload = Depends(require_role("superadmin"))
) -> dict:
    """Current grants. ``?self_approved=true`` lists the fresh-TOTP self-grants: the
    queryable stand-in for ADR 0060's weekly self-approval list, which is not built."""
    rows = await _call(_store().grants, _caller(user), self_approved=self_approved)
    return {"grants": rows, "total": len(rows)}


async def _self_grant_step_up(user: TokenPayload, target_sub: str, code: str | None) -> bool:
    """True when this is a self-grant whose fresh TOTP step-up just verified.

    Directive 109 (ADR 0060 pattern): superadmin role (the route's dependency),
    the session's 2FA claim, AND a TOTP code presented with THIS request and
    verified now by the same verifier the step-up path uses
    (`core.step_up._default_second_factor` -> `AuthService.verify_totp_for_user`:
    the account's own secret, +/-1 time step, each step single-use). The session
    claim alone is stale — it survives token refresh — so it never suffices.
    Granting someone else returns False and needs no code.
    """
    if target_sub != str(user.sub):
        return False
    if getattr(user, "two_factor_verified", False) is not True:
        raise HTTPException(
            status_code=403,
            detail="Granting yourself a community right needs a 2FA-verified session and a fresh TOTP code.",
        )
    from core.step_up import _default_second_factor

    ok, message = await run_in_threadpool(_default_second_factor, str(user.sub), code)
    if not ok:
        raise HTTPException(
            status_code=403,
            detail=f"A fresh TOTP code is required to grant yourself a community right ({message}).",
        )
    return True


async def _grant(user: TokenPayload, target_user_id: str, kind: str, body: GrantBody) -> dict:
    target = await _known_user(target_user_id)
    # Validate the reason BEFORE the step-up spends the TOTP code: a bad reason
    # must not burn a valid code (second independent review of PR #438).
    try:
        _reason(body.reason)
    except Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    fresh = await _self_grant_step_up(user, target.sub, body.totp_code)
    return await _call(
        _store().set_grant, _caller(user), target.sub, kind, True, body.reason, fresh_totp_verified=fresh
    )


async def _revoke(user: TokenPayload, target_user_id: str, kind: str, reason: str) -> dict:
    """Revoke, then close the sockets the grant was keeping open, on every worker.

    Awaited rather than spawned: the revoke answers only once this worker's
    sockets are re-checked, and the envelope carries it to the others.
    """
    result = await _call(_store().set_grant, _caller(user), target_user_id, kind, False, reason)
    await _fanout_reauthorise(target_user_id)
    return result


@router.post("/moderation/moderators/{target_user_id}")
async def moderation_grant(
    target_user_id: str, body: GrantBody, user: TokenPayload = Depends(require_role("superadmin"))
) -> dict:
    return await _grant(user, target_user_id, "moderator", body)


@router.post("/moderation/moderators/{target_user_id}/revoke")
async def moderation_revoke(
    target_user_id: str, body: ReasonBody, user: TokenPayload = Depends(require_role("superadmin"))
) -> dict:
    return await _revoke(user, target_user_id, "moderator", body.reason)


@router.post("/moderation/support-staff/{target_user_id}")
async def moderation_grant_support(
    target_user_id: str, body: GrantBody, user: TokenPayload = Depends(require_role("superadmin"))
) -> dict:
    return await _grant(user, target_user_id, "support", body)


@router.post("/moderation/support-staff/{target_user_id}/revoke")
async def moderation_revoke_support(
    target_user_id: str, body: ReasonBody, user: TokenPayload = Depends(require_role("superadmin"))
) -> dict:
    return await _revoke(user, target_user_id, "support", body.reason)


# ── WebSocket real-time chat ─────────────────────────────────────────────────


@ws_router.websocket("/ws/chat/{room_id}")
async def chat_ws(room_id: str, websocket: WebSocket) -> None:
    """
    Real-time WebSocket endpoint for community chat rooms.

    Connect: ws[s]://host/ws/chat/{room_id} with the hopefx.auth.bearer subprotocol.
    Server pushes:  {"type": "message", "message": {...}}
                    {"type": "message_deleted", "room_id": ..., "message": {tombstone}}
                    {"type": "evicted", "room_id": ...} then close 4403 (banned/removed)
                    {"type": "heartbeat"}
    Client sends:   {"type": "ping"}  — server echoes {"type": "pong"}
    """
    from api.ws_live import ws_accept_subprotocol, ws_auth_required, ws_auth_token

    token_param = ws_auth_token(websocket) or ""
    auth_required = ws_auth_required()

    chat_role: str | None = None
    chat_user_id: str | None = None
    if auth_required:
        if token_param:
            try:
                from api.auth import _decode_token

                payload = _decode_token(token_param)
                chat_user_id = str(getattr(payload, "sub", "") or "") or None
                chat_role = getattr(payload, "role", None)
            except Exception:
                chat_user_id, chat_role = None, None
        if chat_user_id is None:
            try:
                await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
                await websocket.send_text(
                    json.dumps({"type": "error", "code": "AUTH_REQUIRED", "message": "Valid JWT required"})
                )
                await websocket.close(code=4001)
            except Exception:  # noqa: S110  # nosec B110 — client disconnected before we replied
                pass
            return

    # Authorise BEFORE registering: a registered socket receives every frame for
    # the room. Refused and missing rooms look the same.
    room = await _ws_room_for(chat_user_id, chat_role, room_id)
    if room is _CHECK_FAILED:
        try:
            await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
            await websocket.close(code=WS_RECHECK_FAILED)
        except Exception:  # noqa: S110  # nosec B110 — client disconnected before we replied
            pass
        return
    if room is None:
        try:
            await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
            await websocket.send_text(
                json.dumps({"type": "error", "code": "ROOM_NOT_FOUND", "message": _ROOM_NOT_FOUND})
            )
            await websocket.close(code=4404)
        except Exception:  # noqa: S110  # nosec B110 — client disconnected before we replied
            pass
        return

    try:
        await websocket.accept(subprotocol=ws_accept_subprotocol(websocket))
    except Exception:  # nosec B110 — client disconnected during handshake
        return

    # Keyed on the RESOLVED id: "support" is a different room for each customer.
    key = room["id"]
    conns = _CHAT_CONNECTIONS.setdefault(key, [])
    if len(conns) >= _MAX_CONNECTIONS_PER_ROOM:
        await websocket.close(code=1008, reason="Room connection limit reached")
        return
    conns.append(websocket)
    _SOCKET_OWNER[websocket] = chat_user_id
    _ensure_subscriber()

    interval = _recheck_interval()
    last_check = time.monotonic()
    next_check = _jittered(interval)
    try:
        while True:
            # Authorised at subscribe, and again every interval: a lost evict or
            # reauthorise envelope heals within one interval (independent review
            # of PR #438).
            if time.monotonic() - last_check >= next_check:
                last_check = time.monotonic()
                next_check = _jittered(interval)
                allowed = await _still_allowed(chat_user_id, chat_role, key)
                if allowed is None:
                    await _close_socket(websocket, key, check_failed=True)
                    break
                if not allowed:
                    await _close_socket(websocket, key)
                    break
            try:
                # Wake for whichever comes first: the heartbeat or the jittered re-check.
                remaining = next_check - (time.monotonic() - last_check)
                wait = min(interval, max(0.05, remaining))
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=wait)
                try:
                    data = json.loads(raw)
                    if data.get("type") == "ping":
                        await websocket.send_json({"type": "pong"})
                except Exception:  # nosec B110  # noqa: S110
                    pass
            except TimeoutError:
                try:
                    await websocket.send_json({"type": "heartbeat"})
                except Exception:
                    break
    except WebSocketDisconnect:  # nosec B110
        pass
    except RuntimeError as exc:
        # Starlette raises RuntimeError when the socket is used after it was
        # closed. Every eviction path (_close_room_sockets, _close_socket)
        # removes the socket from its room BEFORE closing it, so a socket that
        # is still registered here was not evicted: that RuntimeError is
        # unexpected and is logged where operators see it.
        if websocket in _CHAT_CONNECTIONS.get(key, []):
            logger.warning(
                "community chat: socket in room %s failed outside an eviction: %s", key, type(exc).__name__
            )
        else:
            logger.debug("community chat: evicted socket in room %s closed under the receive loop", key)
    finally:
        current = _CHAT_CONNECTIONS.get(key, [])
        if websocket in current:
            current.remove(websocket)
        _SOCKET_OWNER.pop(websocket, None)
