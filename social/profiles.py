# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Trader Profiles Management
- Profile creation and updates
- Performance statistics
- Verification system
- Durable identity and follow relations (`ProfileStore`, `FollowStore`)

`TraderProfileManager` below is the in-memory view that shipped first. It is
still here and still used — for the fields no table holds (website, is_public)
and as a cache of the last write in this process. What it cannot do is remember
anything across a restart or answer "who follows whom", which is why the two
stores at the bottom of this file own the durable halves:

  * `ProfileStore`  — `user_profiles` (display_name, bio, avatar_url) and
    `users` (username, country, created_at). Read by every profile response.
  * `FollowStore`   — the `follows` relation. Counters are counts of its rows.

Both raise a `*StorageUnavailable` error instead of degrading quietly. The
endpoints turn that into a 503: a follow that was not written must not answer
200 (audit F-42).
"""

import functools
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

UTC = timezone.utc


_UNSET: Any = object()


class StorageUnavailable(RuntimeError):
    """The database cannot be reached, so this answer would be invented."""


class ProfileStorageUnavailable(StorageUnavailable):
    """Profile identity or profile fields cannot be read or written."""


class FollowStorageUnavailable(StorageUnavailable):
    """The follow relation cannot be read or written."""


@dataclass
class TraderProfile:
    """Complete trader profile"""

    trader_id: str
    username: str
    email: str
    bio: str = ""
    avatar_url: str | None = None
    website: str | None = None
    verified: bool = False
    #: Opt-out flag honoured by the directory in this process. It has no column
    #: yet, so it is not durable — see the note in `api/profiles.list_profiles`.
    is_public: bool = True
    verification_date: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    # Statistics
    total_followers: int = 0
    total_following: int = 0
    total_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    sharpe_ratio: float = 0.0

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return {
            "trader_id": self.trader_id,
            "username": self.username,
            "email": self.email,
            "bio": self.bio,
            "avatar_url": self.avatar_url,
            "website": self.website,
            "verified": self.verified,
            "is_public": self.is_public,
            "verification_date": self.verification_date.isoformat() if self.verification_date else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "total_followers": self.total_followers,
            "total_following": self.total_following,
            "total_trades": self.total_trades,
            "win_rate": self.win_rate,
            "total_pnl": self.total_pnl,
            "avg_win": self.avg_win,
            "avg_loss": self.avg_loss,
            "sharpe_ratio": self.sharpe_ratio,
        }


class TraderProfileManager:
    """Manage trader profiles"""

    def __init__(self):
        self.profiles: dict[str, TraderProfile] = {}

    def create_profile(self, trader_id: str, username: str, email: str) -> TraderProfile:
        """Create new trader profile"""
        profile = TraderProfile(
            trader_id=trader_id,
            username=username,
            email=email,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        self.profiles[trader_id] = profile
        return profile

    def update_profile(self, trader_id: str, **kwargs) -> TraderProfile | None:
        """Update trader profile"""
        if trader_id not in self.profiles:
            return None

        profile = self.profiles[trader_id]
        for key, value in kwargs.items():
            if hasattr(profile, key):
                setattr(profile, key, value)

        profile.updated_at = datetime.now(UTC)
        return profile

    def get_profile(self, trader_id: str) -> TraderProfile | None:
        """Get trader profile"""
        return self.profiles.get(trader_id)

    def list_profiles(self, public_only: bool = False) -> list:
        """Return all profiles, optionally filtered to public/opted-in traders."""
        profiles = list(self.profiles.values())
        if public_only:
            profiles = [p for p in profiles if getattr(p, "is_public", True)]
        return profiles


# ── Durable stores ────────────────────────────────────────────────────────────
#
# Session factories are injected, not imported at module scope: the SQLAlchemy
# session in this repository is a lazy proxy around a manager that reads
# DATABASE_URL, and a store that resolves it at import time cannot be pointed at
# a test database. Tests pass `sessionmaker(bind=engine)`; production passes
# nothing and gets `database.connection.SessionLocal`.


def default_session_factory() -> Callable[[], Any]:
    """Return the repository's session factory or refuse."""
    try:
        from database.connection import SessionLocal
    except Exception as exc:  # pragma: no cover - import-time failure
        raise ProfileStorageUnavailable(f"database.connection unavailable: {exc}") from exc
    if SessionLocal is None:
        raise ProfileStorageUnavailable("SQLAlchemy is not available in this process")
    return SessionLocal


def _is_database_error(exc: BaseException) -> bool:
    """True for a SQLAlchemy error (DBAPI errors reach callers wrapped in one)."""
    try:
        from sqlalchemy.exc import SQLAlchemyError
    except Exception:  # pragma: no cover - SQLAlchemy absent: nothing could have raised one
        return False
    return isinstance(exc, SQLAlchemyError)


def _storage_errors(method: Callable[..., Any]) -> Callable[..., Any]:
    """Report a database error raised inside a store method as the store's `*StorageUnavailable`.

    The module promises that both stores raise a `*StorageUnavailable` error instead of degrading,
    and `api/profiles.py` relies on it: it turns that error into a 503, or, for an avatar that is
    already on disk, into an honest ``linked_in: "session"``. Only a session that could not be
    opened and a commit that failed were converted. A read that failed, e.g. ``users`` missing on
    a database that was never migrated, escaped as a raw SQLAlchemy error and the request answered
    an unexplained 500 (hosted CI, 2026-12-13: POST /api/profiles/me/avatar).
    """

    @functools.wraps(method)
    def _guarded(self: "_SessionStore", *args: Any, **kwargs: Any) -> Any:
        try:
            return method(self, *args, **kwargs)
        except StorageUnavailable:
            raise
        except Exception as exc:
            if not _is_database_error(exc):
                raise
            raise self._unavailable(f"{method.__name__} failed: {exc}") from exc

    return _guarded


class _SessionStore:
    """Shared session plumbing for the stores below."""

    #: The error a subclass reports when its database cannot answer.
    _unavailable: type[StorageUnavailable] = StorageUnavailable

    def __init__(self, session_factory: Callable[[], Any] | None = None) -> None:
        self._injected_factory = session_factory

    def _session(self):
        factory = self._injected_factory or default_session_factory()
        try:
            return factory()
        except Exception as exc:
            raise ProfileStorageUnavailable(f"cannot open a database session: {exc}") from exc

    @staticmethod
    def _iso(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.isoformat()
        return str(value)


class ProfileStore(_SessionStore):
    """Read and write the durable half of a trader profile.

    Sources, in one place so no caller has to guess:
      * `users`         — username, country, created_at (the account row)
      * `user_profiles` — display_name, bio, avatar_url (a row per user, 1:1)

    `user_profiles` was declared with the rest of the schema and, until this
    change, not one line of application code read or wrote it: the profile page
    accepted a display name, sent it, and the API dropped it. `display_name`
    here is therefore stored or derived (username) — never invented.
    """

    _unavailable = ProfileStorageUnavailable

    @_storage_errors
    def identity(self, user_id: str) -> dict | None:
        """Return identity fields for `user_id`, or None when no account row exists."""
        from database.models import UserProfile
        from database.user_models import User

        db = self._session()
        try:
            user = db.get(User, user_id)
            if user is None:
                return None
            profile = db.get(UserProfile, user_id)
            return {
                "trader_id": user.id,
                "username": user.username,
                "stored_display_name": getattr(profile, "display_name", None),
                "bio": getattr(profile, "bio", None),
                "avatar_url": getattr(profile, "avatar_url", None),
                "country": getattr(user, "country", None),
                "created_at": self._iso(getattr(user, "created_at", None)),
                "role": getattr(user, "role", None),
            }
        finally:
            db.close()

    @_storage_errors
    def identities(self, user_ids: list[str]) -> dict[str, dict]:
        """Return identity fields for each known id, keyed by id."""
        if not user_ids:
            return {}
        from database.models import UserProfile
        from database.user_models import User

        db = self._session()
        try:
            rows = db.query(User).filter(User.id.in_(list(user_ids))).all()
            profiles = {
                p.user_id: p for p in db.query(UserProfile).filter(UserProfile.user_id.in_(list(user_ids))).all()
            }
            out: dict[str, dict] = {}
            for user in rows:
                profile = profiles.get(user.id)
                out[user.id] = {
                    "trader_id": user.id,
                    "username": user.username,
                    "stored_display_name": getattr(profile, "display_name", None),
                    "avatar_url": getattr(profile, "avatar_url", None),
                    "country": getattr(user, "country", None),
                    "created_at": self._iso(getattr(user, "created_at", None)),
                }
            return out
        finally:
            db.close()

    @_storage_errors
    def list_identities(self, limit: int, offset: int, search: str | None = None) -> tuple[list[dict], int]:
        """Paginated account directory, newest first."""
        from database.models import UserProfile
        from database.user_models import User

        db = self._session()
        try:
            query = db.query(User)
            if search:
                query = query.filter(User.username.ilike(f"{search}%"))
            total = query.count()
            rows = query.order_by(User.username.asc()).offset(offset).limit(limit).all()
            ids = [r.id for r in rows]
            profiles = (
                {p.user_id: p for p in db.query(UserProfile).filter(UserProfile.user_id.in_(ids)).all()} if ids else {}
            )
            out = []
            for user in rows:
                profile = profiles.get(user.id)
                out.append(
                    {
                        "trader_id": user.id,
                        "username": user.username,
                        "stored_display_name": getattr(profile, "display_name", None),
                        "avatar_url": getattr(profile, "avatar_url", None),
                        "country": getattr(user, "country", None),
                        "created_at": self._iso(getattr(user, "created_at", None)),
                    }
                )
            return out, total
        finally:
            db.close()

    @_storage_errors
    def save(
        self,
        user_id: str,
        *,
        display_name: Any = _UNSET,
        bio: Any = _UNSET,
        avatar_url: Any = _UNSET,
        country: Any = _UNSET,
    ) -> dict:
        """Write the given profile fields and return the stored identity.

        Only fields passed explicitly are written; `None` clears a field and an
        omitted field is left alone. Unknown ids raise `ProfileStorageUnavailable`
        rather than creating a profile row that a foreign key would reject.
        """
        from database.models import UserProfile
        from database.user_models import User

        db = self._session()
        try:
            user = db.get(User, user_id)
            if user is None:
                raise ProfileStorageUnavailable(f"no account row for {user_id!r}")

            profile = db.get(UserProfile, user_id)
            if profile is None:
                profile = UserProfile(user_id=user_id)
                db.add(profile)
            if display_name is not _UNSET:
                profile.display_name = display_name or None
            if bio is not _UNSET:
                profile.bio = bio or None
            if avatar_url is not _UNSET:
                profile.avatar_url = avatar_url or None
            if country is not _UNSET:
                user.country = country or None
            try:
                db.commit()
            except Exception as exc:
                db.rollback()
                raise ProfileStorageUnavailable(f"profile write failed: {exc}") from exc
            return {
                "trader_id": user.id,
                "username": user.username,
                "stored_display_name": getattr(profile, "display_name", None),
                "bio": getattr(profile, "bio", None),
                "avatar_url": getattr(profile, "avatar_url", None),
                "country": getattr(user, "country", None),
                "created_at": self._iso(getattr(user, "created_at", None)),
            }
        finally:
            db.close()


class FollowStore(_SessionStore):
    """The `follows` relation. Every follower/following number is a count here."""

    _unavailable = FollowStorageUnavailable

    @_storage_errors
    def is_following(self, follower_id: str, followee_id: str) -> bool:
        from database.models import Follow

        db = self._session()
        try:
            return (
                db.query(Follow.id).filter(Follow.follower_id == follower_id, Follow.followee_id == followee_id).first()
                is not None
            )
        finally:
            db.close()

    @_storage_errors
    def follow(self, follower_id: str, followee_id: str) -> bool:
        """Create the relation. Returns True when it was created, False when it already existed."""
        from sqlalchemy.exc import IntegrityError

        from database.models import Follow

        db = self._session()
        try:
            already = (
                db.query(Follow.id).filter(Follow.follower_id == follower_id, Follow.followee_id == followee_id).first()
            )
            if already is not None:
                return False
            db.add(Follow(follower_id=follower_id, followee_id=followee_id))
            try:
                db.commit()
            except IntegrityError:
                # Two simultaneous follows of the same trader: the unique
                # constraint settled the race, and the relation exists.
                db.rollback()
                return False
            return True
        finally:
            db.close()

    @_storage_errors
    def unfollow(self, follower_id: str, followee_id: str) -> bool:
        """Delete the relation. Returns True when a row was removed."""
        from database.models import Follow

        db = self._session()
        try:
            removed = (
                db.query(Follow)
                .filter(Follow.follower_id == follower_id, Follow.followee_id == followee_id)
                .delete(synchronize_session=False)
            )
            db.commit()
            return bool(removed)
        finally:
            db.close()

    @_storage_errors
    def counts(self, trader_id: str) -> tuple[int, int]:
        """(followers, following) for one trader, counted from the relation table."""
        from database.models import Follow

        db = self._session()
        try:
            followers = db.query(Follow.id).filter(Follow.followee_id == trader_id).count()
            following = db.query(Follow.id).filter(Follow.follower_id == trader_id).count()
            return followers, following
        finally:
            db.close()

    @_storage_errors
    def followee_ids(self, trader_id: str, limit: int, offset: int) -> tuple[list[tuple[str, str | None]], int]:
        """Ids this trader follows, newest first, with the relation timestamp."""
        from database.models import Follow

        db = self._session()
        try:
            query = db.query(Follow).filter(Follow.follower_id == trader_id)
            total = query.count()
            rows = query.order_by(Follow.created_at.desc(), Follow.id.desc()).offset(offset).limit(limit).all()
            return [(row.followee_id, self._iso(row.created_at)) for row in rows], total
        finally:
            db.close()

    @_storage_errors
    def follower_ids(self, trader_id: str, limit: int, offset: int) -> tuple[list[tuple[str, str | None]], int]:
        """Ids that follow this trader, newest first, with the relation timestamp."""
        from database.models import Follow

        db = self._session()
        try:
            query = db.query(Follow).filter(Follow.followee_id == trader_id)
            total = query.count()
            rows = query.order_by(Follow.created_at.desc(), Follow.id.desc()).offset(offset).limit(limit).all()
            return [(row.follower_id, self._iso(row.created_at)) for row in rows], total
        finally:
            db.close()
