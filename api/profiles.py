# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Trader Profile API

Endpoints:
  GET  /api/profiles                     — paginated directory of trader profiles
  GET  /api/profiles/me                  — current user's profile (includes email)
  PUT  /api/profiles/me                  — update current user's profile
  GET  /api/profiles/{trader_id}         — public profile by trader_id
  GET  /api/profiles/{trader_id}/signals — recent public signals
  POST /api/profiles/{trader_id}/follow  — follow a trader (idempotent)
  DELETE /api/profiles/{trader_id}/follow— unfollow a trader (no-op when absent)
  GET  /api/profiles/{trader_id}/followers — the relation rows, with usernames
  GET  /api/profiles/{trader_id}/following — the relation rows, with usernames

Contract
--------
Every profile response is built by `_build_public_profile` and validated against
`PublicProfile`, so the field names the page reads and the field names the API
sends are the same list in one place. The names the frontend used to read
(`user_id`, `followers_count`, `following_count`) were never sent, and the page
rendered `undefined` for them (audit F-42); the canonical names below are the
ones the profile store actually has.

Rules that shaped this file:
  * `country` is the value in `users.country` or `null` — never `""`.
  * `joined_at` is a server-derived ISO timestamp, never absent for a real account.
  * relation counts are `int | None`: `null` means "the relation table could not
    be read", which is not the same as zero followers.
  * a follow that was not written never answers 200 — see `_follow_unavailable`.
"""

from __future__ import annotations

import asyncio

import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from api.auth import _bearer, TokenPayload, get_current_user
from social.profiles import (
    FollowStore,
    ProfileStore,
    StorageUnavailable,
    TraderProfile,
    TraderProfileManager,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/profiles", tags=["Profiles"])

_manager = TraderProfileManager()

# Durable halves. Module-level so tests can substitute a store bound to a
# temporary database (`monkeypatch.setattr(profiles, "_follows", ...)`), which is
# how the contract test proves the endpoints really do go through the table.
_identity_store = ProfileStore()
_follows = FollowStore()

# Persistent avatar storage (outside the gitignored static/ build dir, which is
# wiped on every deploy). Served back via GET /api/profiles/avatar/{name}.
_AVATAR_DIR = Path(os.getenv("AVATAR_UPLOAD_DIR", "data/uploads/avatars"))
_AVATAR_MAX_BYTES = int(os.getenv("AVATAR_MAX_BYTES", str(2 * 1024 * 1024)))  # 2 MiB
_AVATAR_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
_AVATAR_NAME_RE = re.compile(r"^[a-f0-9]{32}\.(png|jpg|webp|gif)$")

_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")


# ── Models ────────────────────────────────────────────────────────────────────


class ProfileUpdate(BaseModel):
    """Writable profile fields.

    `display_name` and `country` are here because the profile page has always
    offered both: the display name was dropped by this model and the country had
    no column. Both are stored now (`user_profiles.display_name`, `users.country`).
    """

    display_name: str | None = Field(None, max_length=100)
    bio: str | None = Field(None, max_length=500)
    avatar_url: str | None = Field(None, max_length=500)
    website: str | None = Field(None, max_length=300)
    is_public: bool | None = None
    country: str | None = Field(None, description="ISO 3166-1 alpha-2 code, e.g. NG")

    @field_validator("country")
    @classmethod
    def _validate_country(cls, value: str | None) -> str | None:
        """Accept an ISO 3166-1 alpha-2 code or nothing at all.

        An empty string is refused rather than stored: `""` is what turns a
        field the platform does not hold into a field that looks held and empty.
        """
        if value is None:
            return None
        code = value.strip().upper()
        if not _COUNTRY_RE.match(code):
            raise ValueError("country must be a two-letter ISO 3166-1 code, e.g. 'NG'")
        return code


class PublicProfile(BaseModel):
    """The public contract. Every field here is one the server actually holds."""

    trader_id: str
    username: str
    display_name: str
    bio: str | None = None
    avatar_url: str | None = None
    website: str | None = None
    verified: bool = False
    is_public: bool = True
    country: str | None = None
    joined_at: str | None = None
    created_at: str | None = None
    total_followers: int | None = None
    total_following: int | None = None
    is_following: bool | None = None
    #: Present only when the profile has measured statistics; absent otherwise.
    stats: dict[str, float | int | None] | None = None


class PrivateProfile(PublicProfile):
    """`GET /me` — the same contract plus the caller's own email."""

    email: str | None = None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    iso = getattr(value, "isoformat", None)
    return iso() if callable(iso) else str(value)


def _memory_profile(trader_id: str) -> TraderProfile | None:
    return _manager.get_profile(trader_id)


def _identity(trader_id: str) -> dict | None:
    """Identity from the account table. Raises `StorageUnavailable` when unreadable."""
    return _identity_store.identity(trader_id)


def _relation_counts(trader_id: str) -> tuple[int | None, int | None]:
    """(followers, following) or (None, None) when the relation table is unreadable."""
    try:
        return _follows.counts(trader_id)
    except StorageUnavailable as exc:
        logger.warning("follow counters unavailable for %s: %s", trader_id, exc)
        return None, None


def _measured_stats(profile: TraderProfile | None) -> dict | None:
    """Profile statistics, or None when nothing has been measured.

    The in-memory record starts every statistic at its zero value and no code
    path in the repository updates them yet, so a profile with `total_trades == 0`
    has no measurement to report. Returning zeros there is what makes an
    unmeasured profile look like a losing one; the key is omitted instead, and
    the page renders "not measured".
    """
    if profile is None or not getattr(profile, "total_trades", 0):
        return None
    total = profile.total_trades
    return {
        "total_trades": total,
        "win_rate": profile.win_rate,
        "avg_win": profile.avg_win,
        "avg_loss": profile.avg_loss,
        "sharpe_ratio": profile.sharpe_ratio,
        "total_pnl": profile.total_pnl,
        # Mean result per closed trade, from the two fields above. Derived here
        # rather than in the page: `api/trading.py::get_performance_summary`
        # already reports the same quantity under this name, and two clients
        # dividing the same numbers in two places is how the units drifted in
        # the first place.
        "avg_trade_pnl": round(profile.total_pnl / total, 2) if total else None,
    }


def _build_public_profile(
    trader_id: str,
    *,
    viewer_id: str | None,
    identity: dict | None,
    memory: TraderProfile | None,
    followers: int | None,
    following: int | None,
) -> dict:
    """One builder for every profile response, so the contract has one author.

    `is_following` is `None` when nobody is asking on behalf of a viewer: a
    public profile fetched anonymously must not claim a relation was checked.
    """
    username = (identity or {}).get("username") or (getattr(memory, "username", None) if memory else None) or trader_id
    display_name = (
        (identity or {}).get("stored_display_name")
        or (getattr(memory, "username", None) if memory else None)
        or username
    )
    joined = (identity or {}).get("created_at") or _iso(getattr(memory, "created_at", None))

    is_following: bool | None = None
    if viewer_id is not None and viewer_id != trader_id:
        try:
            is_following = _follows.is_following(viewer_id, trader_id)
        except StorageUnavailable as exc:
            logger.warning("follow state unreadable for %s→%s: %s", viewer_id, trader_id, exc)
            is_following = None

    return {
        "trader_id": trader_id,
        "username": username,
        "display_name": display_name,
        "bio": (identity or {}).get("bio") or (getattr(memory, "bio", None) or None),
        "avatar_url": (identity or {}).get("avatar_url") or (getattr(memory, "avatar_url", None) or None),
        "website": getattr(memory, "website", None) or None,
        "verified": bool(getattr(memory, "verified", False)),
        "is_public": bool(getattr(memory, "is_public", True)),
        "country": (identity or {}).get("country") or None,
        "joined_at": joined,
        "created_at": joined,
        "total_followers": followers,
        "total_following": following,
        "is_following": is_following,
        "stats": _measured_stats(memory),
    }


async def optional_viewer(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> TokenPayload | None:
    """The caller when a token is present, else None.

    A public profile has to be readable by anyone, and it also has to tell a
    signed-in reader whether they follow the trader. The viewer is resolved by
    the canonical gate (`api.auth.get_current_user`) with the canonical scheme
    dependency, so the header, the X-Access-Token fallback and the cookie are
    all honoured. Absence is a value rather than an error: a public route must
    not answer 401 to an anonymous reader.

    Passing `credentials` through matters — the first version of this function
    called the gate with `None` and silently ignored a perfectly good bearer
    header, so a signed-in reader was told they follow nobody. Measured live:
    `GET /api/profiles/{id}` with a token answered `is_following: null`.
    """
    try:
        return get_current_user(request, credentials)
    except HTTPException:
        return None


def _get_or_create(user: TokenPayload) -> TraderProfile:
    profile = _manager.get_profile(user.sub)
    if not profile:
        profile = _manager.create_profile(
            trader_id=user.sub,
            # Both fields are declared Optional on TokenPayload, so the
            # attribute exists and a getattr default never applies — `or` is
            # what actually supplies the fallback.
            username=user.username or user.sub,
            email=user.email or "",
        )
    return profile


def _required_identity(trader_id: str) -> dict:
    """Identity for a trader the caller named, or the right refusal.

    Unknown ids are 404 — the same answer for a profile, a follow and a follower
    list, so a caller can tell "does not exist" from "cannot be read".
    """
    memory = _memory_profile(trader_id)
    try:
        identity = _identity(trader_id)
    except StorageUnavailable as exc:
        if memory is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Profile storage is unavailable — cannot confirm this trader exists.",
            ) from exc
        identity = None
    if identity is None and memory is None:
        raise HTTPException(status_code=404, detail="Trader profile not found")
    return identity or {}


def _follow_unavailable(exc: Exception) -> HTTPException:
    """A follow that was not written must never look like a follow that was."""
    logger.error("follow relation store unavailable: %s", exc)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Follow storage is unavailable — nothing was changed.",
    )


def _names_for(trader_ids: list[str]) -> dict[str, str]:
    """Usernames for the ids in a relation page, from the account table then memory."""
    names: dict[str, str] = {}
    try:
        identities = _identity_store.identities(trader_ids)
        names.update({uid: row["username"] for uid, row in identities.items() if row.get("username")})
    except StorageUnavailable as exc:
        logger.warning("username lookup unavailable: %s", exc)
    for trader_id in trader_ids:
        if trader_id not in names:
            memory = _memory_profile(trader_id)
            if memory is not None:
                names[trader_id] = memory.username
    return names


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("")
async def list_profiles(
    limit: int = 20,
    offset: int = 0,
    search: str | None = None,
    sort_by: str = "username",
) -> dict:
    """
    Return a paginated directory of trader profiles.

    Query params:
      limit   — max results (default 20, max 100)
      offset  — pagination offset
      search  — filter by username prefix (case-insensitive)
      sort_by — the caller's requested ordering

    The directory is the account table, so it survives a restart: it used to be
    an in-process dict that every deploy started empty, which is why
    `/api/profiles` answered `[]` no matter how many traders existed (F-42).
    Only `username` is orderable — the table holds no performance columns, and
    `sort_by_applied` says so rather than silently re-sorting by something else.
    """
    limit = min(max(1, limit), 100)
    offset = max(0, offset)
    try:
        rows, total = _identity_store.list_identities(limit, offset, search)
    except StorageUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Profile storage is unavailable.",
        ) from exc

    # A trader who opted out in this process is left out of this process's
    # directory. `is_public` has no column yet, so this is best-effort — noted in
    # the backlog rather than presented as a privacy guarantee.
    profiles = []
    for row in rows:
        trader_id = row["trader_id"]
        memory = _memory_profile(trader_id)
        if memory is not None and getattr(memory, "is_public", True) is False:
            continue
        followers, following = _relation_counts(trader_id)
        profiles.append(
            _build_public_profile(
                trader_id,
                viewer_id=None,
                identity=row,
                memory=memory,
                followers=followers,
                following=following,
            )
        )

    return {
        "profiles": profiles,
        "total": total,
        "limit": limit,
        "offset": offset,
        "sort_by_requested": sort_by,
        "sort_by_applied": "username",
    }


def list_traders_for_ranking(limit: int = 500) -> list[dict]:
    """Durable identities for surfaces that rank traders.

    The leaderboard used to enumerate `social.profiles.TraderProfileManager()`,
    which is an in-process dict: a freshly constructed manager has never seen
    anyone, so the endpoint answered `[]` no matter how many real traders were
    opted in — and the 15-minute cache job could not warm it either (F-137).
    This is the same durable directory `/api/profiles` serves from the account
    table, exposed as a function so a caller does not reach into
    `_identity_store` directly.

    Returns the durable half only (trader_id, username, stored display name,
    avatar, country) — no performance figures. Those are measured per trader by
    the caller, because a trader with no closed trades has no performance to
    report and must be absent rather than present with zeros.
    """
    rows, _total = _identity_store.list_identities(max(1, min(int(limit), 2000)), 0, None)
    return rows


@router.get("/me", response_model=PrivateProfile)
async def get_my_profile(user: TokenPayload = Depends(get_current_user)) -> Any:
    """Return the authenticated user's profile."""
    memory = _get_or_create(user)
    try:
        identity = _identity(user.sub)
    except StorageUnavailable as exc:
        logger.warning("profile identity unavailable for %s: %s", user.sub, exc)
        identity = None
    followers, following = _relation_counts(user.sub)
    payload = _build_public_profile(
        user.sub,
        viewer_id=None,
        identity=identity,
        memory=memory,
        followers=followers,
        following=following,
    )
    payload["email"] = user.email or (identity or {}).get("email")
    return payload


@router.put("/me", response_model=PrivateProfile)
async def update_my_profile(
    body: ProfileUpdate,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Update the authenticated user's profile fields.

    The durable halves are written first (`user_profiles` for the display name,
    bio and avatar; `users.country` for the country) and the in-memory record is
    written alongside for the fields no table holds. A write that cannot reach
    the database raises — the response never claims a save that did not happen.
    """
    _get_or_create(user)
    provided = body.model_dump(exclude_unset=True)

    durable = {k: provided[k] for k in ("display_name", "bio", "avatar_url", "country") if k in provided}
    if durable:
        try:
            _identity_store.save(user.sub, **durable)
        except StorageUnavailable as exc:
            logger.error("profile write failed for %s: %s", user.sub, exc)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Profile storage is unavailable — nothing was saved.",
            ) from exc

    memory_updates = {k: v for k, v in provided.items() if k != "country"}
    if memory_updates:
        _manager.update_profile(user.sub, **memory_updates)

    try:
        identity = _identity(user.sub)
    except StorageUnavailable:
        identity = None
    followers, following = _relation_counts(user.sub)
    payload = _build_public_profile(
        user.sub,
        viewer_id=None,
        identity=identity,
        memory=_manager.get_profile(user.sub),
        followers=followers,
        following=following,
    )
    payload["email"] = user.email or (identity or {}).get("email")
    return payload


@router.get("/{trader_id}", response_model=PublicProfile)
async def get_public_profile(trader_id: str, viewer: TokenPayload | None = Depends(optional_viewer)) -> Any:
    """Return a public trader profile. 404 when the trader does not exist."""

    memory = _memory_profile(trader_id)
    try:
        identity = _identity(trader_id)
    except StorageUnavailable as exc:
        # Degraded read: identity is unknown and the relation counts are null,
        # but a trader with an in-process profile is still a trader. An
        # unknown id cannot be distinguished from an unreadable one, so that
        # case is a 503 rather than a 404 that might be false.
        if memory is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Profile storage is unavailable — cannot confirm this trader exists.",
            ) from exc
        identity = None
    if identity is None and memory is None:
        raise HTTPException(status_code=404, detail="Trader profile not found")
    followers, following = _relation_counts(trader_id)
    return _build_public_profile(
        trader_id,
        viewer_id=viewer.sub if viewer else None,
        identity=identity,
        memory=memory,
        followers=followers,
        following=following,
    )


@router.get("/{trader_id}/signals")
async def get_trader_signals(trader_id: str, limit: int = 10) -> Any:
    """
    Return recent public signals for a trader.

    Reads from the live social feed store — only signals that were
    published by the signal engine from opted-in users are returned.
    Returns an empty list when the trader has no public signals yet.
    """
    _required_identity(trader_id)

    from api.social_feed import _feed_items

    signals = [item for item in _feed_items.values() if item.get("trader_id") == trader_id and item.get("is_public")]
    signals.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    limit = min(max(1, limit), 100)
    return {"signals": signals[:limit], "total": len(signals)}


@router.post("/{trader_id}/follow")
async def follow_trader(
    trader_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Follow a trader. Idempotent; 404 for an unknown trader; 400 for yourself."""
    if trader_id == user.sub:
        raise HTTPException(status_code=400, detail="Cannot follow yourself")
    _required_identity(trader_id)
    _get_or_create(user)
    try:
        created = _follows.follow(user.sub, trader_id)
        followers, following = _follows.counts(trader_id)
    except StorageUnavailable as exc:
        raise _follow_unavailable(exc) from exc
    return {
        "followed": True,
        "created": created,
        "trader_id": trader_id,
        "total_followers": followers,
        "total_following": following,
    }


@router.delete("/{trader_id}/follow")
async def unfollow_trader(
    trader_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Unfollow a trader. Removing a follow that is not there is not an error."""
    if trader_id == user.sub:
        raise HTTPException(status_code=400, detail="Cannot unfollow yourself")
    _required_identity(trader_id)
    _get_or_create(user)
    try:
        removed = _follows.unfollow(user.sub, trader_id)
        followers, following = _follows.counts(trader_id)
    except StorageUnavailable as exc:
        raise _follow_unavailable(exc) from exc
    return {
        "unfollowed": True,
        "removed": removed,
        "trader_id": trader_id,
        "total_followers": followers,
        "total_following": following,
    }


def _relation_page(trader_id: str, direction: str, limit: int, offset: int) -> dict:
    """Shared body for /followers and /following: rows, never a count alone."""
    _required_identity(trader_id)
    limit = min(max(1, limit), 100)
    offset = max(0, offset)
    try:
        if direction == "followers":
            rows, total = _follows.follower_ids(trader_id, limit, offset)
        else:
            rows, total = _follows.followee_ids(trader_id, limit, offset)
    except StorageUnavailable as exc:
        raise _follow_unavailable(exc) from exc

    names = _names_for([row_id for row_id, _ in rows])
    entries = [
        {
            "trader_id": row_id,
            "username": names.get(row_id, row_id),
            "since": since,
        }
        for row_id, since in rows
    ]
    return {
        "trader_id": trader_id,
        direction: entries,
        "count": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{trader_id}/followers")
async def get_followers(trader_id: str, limit: int = 50, offset: int = 0) -> Any:
    """Return the traders following this trader, with their usernames."""
    return _relation_page(trader_id, "followers", limit, offset)


@router.get("/{trader_id}/following")
async def get_following(trader_id: str, limit: int = 50, offset: int = 0) -> Any:
    """Return the traders this trader follows, with their usernames."""
    return _relation_page(trader_id, "following", limit, offset)


@router.get("/{trader_id}/strategies")
async def get_trader_strategies(trader_id: str) -> Any:
    """Return public strategies for a trader."""
    _required_identity(trader_id)
    try:
        from api.db_store import db_get

        strategies = db_get(f"strategies:{trader_id}") or []
    except Exception as exc:
        logger.warning("strategy lookup failed for %s: %s", trader_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Strategy storage is unavailable.",
        ) from exc
    public = [s for s in strategies if s.get("is_public", False)]
    return {"strategies": public, "total": len(public)}


@router.get("/{trader_id}/stats")
async def get_trader_stats(trader_id: str) -> Any:
    """Return performance stats for a trader.

    Unmeasured statistics are `null`. This endpoint used to answer a request for
    a trader who does not exist with a full set of zeros — a track record of
    nothing, presented as a track record.
    """
    _required_identity(trader_id)
    memory = _memory_profile(trader_id)
    followers, following = _relation_counts(trader_id)
    return {
        "trader_id": trader_id,
        "total_trades": getattr(memory, "total_trades", None) if memory else None,
        "win_rate": getattr(memory, "win_rate", None) if memory else None,
        "total_pnl": getattr(memory, "total_pnl", None) if memory else None,
        "sharpe_ratio": getattr(memory, "sharpe_ratio", None) if memory else None,
        "total_return_pct": None,
        "max_drawdown_pct": None,
        "followers": followers,
        "following": following,
        "measured": memory is not None and bool(getattr(memory, "total_trades", 0)),
    }


@router.post("/me/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Store the uploaded avatar image and return its served URL.

    Previously this ignored the uploaded file and returned a Gravatar — the
    user's chosen image was silently discarded. Now the file is validated and
    persisted, and a stable served URL is returned.
    """
    ext = _AVATAR_EXT.get((file.content_type or "").lower())
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Avatar must be a PNG, JPEG, WebP or GIF image",
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > _AVATAR_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Avatar exceeds the {_AVATAR_MAX_BYTES // (1024 * 1024)} MiB limit",
        )

    # Deterministic per-user filename → one avatar per user, bounded growth,
    # no user-controlled path component (no traversal).
    name = f"{hashlib.sha256(user.sub.encode()).hexdigest()[:32]}.{ext}"
    try:
        _AVATAR_DIR.mkdir(parents=True, exist_ok=True)
        # Remove any prior avatar with a different extension for this user.
        stem = name.split(".")[0]
        for old in _AVATAR_DIR.glob(f"{stem}.*"):
            if old.name != name:
                old.unlink(missing_ok=True)
        await asyncio.to_thread((_AVATAR_DIR / name).write_bytes, data)
    except OSError as exc:
        logger.error("avatar store failed for %s: %s", user.sub, exc)
        raise HTTPException(status_code=500, detail="Could not store avatar") from exc

    avatar_url = f"/api/profiles/avatar/{name}"
    # Linked in both halves: the file is durable, so its URL has to be too — an
    # avatar whose URL lives only in process memory is orphaned by the next
    # restart, which is what made uploads appear to "not stick" (F-42).
    linked_in = "account"
    try:
        _identity_store.save(user.sub, avatar_url=avatar_url)
    except StorageUnavailable as exc:
        # Two cases reach here and the caller is told which one it got: an
        # account that exists only in the in-process profile store (no row to
        # link) and a database that could not be written. Either way the image
        # is on disk and the URL is deterministic, so the link goes to the
        # session store — and the response says so rather than claiming a
        # durable link it does not have.
        logger.warning("avatar stored but not durably linked for %s: %s", user.sub, exc)
        linked_in = "session"
    _manager.update_profile(user.sub, avatar_url=avatar_url)
    return {"success": True, "avatar_url": avatar_url, "linked_in": linked_in}


@router.get("/avatar/{name}")
async def get_avatar(name: str) -> Any:
    """Serve a previously-uploaded avatar image by its stored filename."""
    if not _AVATAR_NAME_RE.match(name):
        raise HTTPException(status_code=404, detail="Not found")
    path = _AVATAR_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(str(path))
