# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/accounts.py
===============
Sub-account and team management API.

Endpoints
---------
GET    /api/accounts/sub-accounts          — list sub-accounts for current user
POST   /api/accounts/sub-accounts          — create sub-account
GET    /api/accounts/sub-accounts/{id}     — get a specific sub-account
DELETE /api/accounts/sub-accounts/{id}     — remove sub-account
PATCH  /api/accounts/sub-accounts/{id}     — update label / role
POST   /api/accounts/sub-accounts/{id}/transfer — transfer balance between sub-accounts
GET    /api/accounts/teams                 — list teams the user belongs to
POST   /api/accounts/teams                 — create team
POST   /api/accounts/teams/{id}/members    — invite member
DELETE /api/accounts/teams/{id}/members/{uid} — remove member
PATCH  /api/accounts/teams/{id}/members/{uid} — change role

Storage
-------
Sub-accounts are persisted via api.db_store (backed by the configurations table
or an in-memory fallback). Keys follow the pattern:
  sub_account:{owner_id}:{account_id}  -> account dict
  sub_accounts_index:{owner_id}        -> list of account_ids

This allows the test suite to patch api.db_store.db_get/db_set/db_delete with
an in-memory dict without requiring a live database.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import os
import uuid
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

UTC = timezone.utc

# Per-user async lock to serialize concurrent sub-account balance mutations.
_TRANSFER_LOCKS: dict[str, asyncio.Lock] = {}

# Upper bounds for user-supplied monetary values. These are defensive caps:
# they reject absurd / overflow-inducing inputs (e.g. 1e308) before they ever
# reach balance arithmetic or persistence. Generous by default so legitimate
# accounts are unaffected; tunable per-deployment via env.
MAX_ACCOUNT_BALANCE = float(os.getenv("MAX_ACCOUNT_BALANCE", "1_000_000_000"))  # 1B
MAX_TRANSFER_AMOUNT = float(os.getenv("MAX_TRANSFER_AMOUNT", "1_000_000_000"))  # 1B

CENT = Decimal("0.01")


def _money(value: Any) -> Decimal:
    """Read a stored balance as an exact decimal.

    Always via ``str``: ``Decimal(0.1)`` inherits the binary error verbatim
    (0.1000000000000000055511151231257827…), while ``Decimal(str(0.1))`` is
    exactly ``0.1``. ``hopefx-money-precision`` lists the first form as the
    mistake this codebase makes most.

    Deliberately does NOT quantise. A stored balance may carry sub-cent dust —
    ``initial_balance`` is a plain float with no cent constraint — and rounding
    it here would silently restate someone's balance on a read.
    """
    try:
        return Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(0)


def _to_cents(amount: float) -> Decimal:
    """Quantise a requested amount to cents, half away from zero.

    Python's ``round`` is ROUND_HALF_EVEN (banker's rounding), which is correct
    for statistics and wrong for money: it rounds 0.125 down and 0.135 up, so
    the direction depends on a digit the payer never sees.
    """
    return Decimal(str(amount)).quantize(CENT, rounding=ROUND_HALF_UP)


from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from api.auth import TokenPayload

# ── F4-01b: the plan gate must exist on the side that counts ─────────────────
#
# `SubscriptionGate` in React and `PLAN_FEATURES` in TypeScript are UI
# affordances, not authorization: anyone with devtools can set the store's plan,
# and nothing stops a direct call carrying a valid free-tier token. The routes
# below depended on `get_current_user` alone, which checks *authentication* and
# never *plan*, so the advertised gate existed on neither side.
#
# Same defect, and the same sentence, as the one already fixed in api/nocode.py.
# Admin and superadmin bypass require_plan by design.
# Advertised in frontend/src/lib/subscription.ts as: sub-accounts (elite) / teams (enterprise) -> per-endpoint
from monetization.subscription import require_plan

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/accounts", tags=["Accounts"])

_MAX_ACCOUNTS_PER_USER = 10


# ── db_store helpers ──────────────────────────────────────────────────────────


def _store_get(key: str) -> Any | None:
    from api.db_store import db_get

    return db_get(key)


def _store_set(key: str, value: Any) -> bool:
    """Write through to the config store and hand the caller the verdict.

    This wrapper used to swallow it: `db_set` reports failure by returning `False` and
    never raises, so every money-bearing write in this module was unchecked *two* layers
    deep — and the register's probe cannot see it, because the key here is a variable and
    the discarded result is on a line that looks like a non-money site. The rule for the
    family is fixed at the wrapper (return the bool) and applied by the money callers,
    which is why `_save_account` now refuses while `_save_index` stays quiet.
    """
    from api.db_store import db_set

    return db_set(key, value)


def _store_delete(key: str) -> None:
    from api.db_store import db_delete

    db_delete(key)


def _index_key(owner_id: str) -> str:
    return f"sub_accounts_index:{owner_id}"


def _account_key(owner_id: str, account_id: str) -> str:
    return f"sub_account:{owner_id}:{account_id}"


# ── DB-backed sub_accounts helpers ───────────────────────────────────────────


def _db_session() -> Any | None:
    """Return a synchronous DB session or None."""
    try:
        from database.connection import SessionLocal

        return SessionLocal()
    except Exception:
        return None


def _db_list_sub_accounts(owner_id: str) -> list[dict] | None:
    """Query sub_accounts table for owner. Returns None when DB unavailable."""
    db = _db_session()
    if db is None:
        return None
    try:
        from sqlalchemy import text as _text

        rows = db.execute(
            _text("SELECT * FROM sub_accounts WHERE owner_id = :oid AND is_active = true ORDER BY created_at DESC"),
            {"oid": owner_id},
        ).fetchall()
        return [dict(r._mapping) for r in rows]
    except Exception as exc:
        logger.debug("_db_list_sub_accounts failed: %s", exc)
        return None
    finally:
        db.close()


def _db_create_sub_account(data: dict) -> dict | None:
    """Insert into sub_accounts table. Returns inserted row or None."""
    db = _db_session()
    if db is None:
        return None
    try:
        from sqlalchemy import text as _text

        db.execute(
            _text(
                "INSERT INTO sub_accounts "
                "(id, owner_id, label, description, account_type, currency, "
                " initial_balance, balance, max_drawdown_pct, daily_loss_limit, "
                " broker, broker_account_id, is_active, created_at, updated_at) "
                "VALUES (:id, :owner_id, :label, :description, :account_type, :currency, "
                " :initial_balance, :balance, :max_drawdown_pct, :daily_loss_limit, "
                " :broker, :broker_account_id, :is_active, :created_at, :updated_at)"
            ),
            data,
        )
        db.commit()
        return data
    except Exception as exc:
        logger.debug("_db_create_sub_account failed: %s", exc)
        db.rollback()
        return None
    finally:
        db.close()


_SUB_ACCOUNT_UPDATABLE_COLS: frozenset[str] = frozenset(
    {
        "label",
        "name",
        "description",
        "active",
        "is_active",
        "max_drawdown_pct",
        "daily_loss_limit",
        "broker",
        "broker_account_id",
        "updated_at",
    }
)


def _db_update_sub_account(account_id: str, owner_id: str, updates: dict) -> dict | None:
    """Update sub_accounts row. Returns updated row or None."""
    if not updates:
        return None
    # Allowlist column names to prevent SQL injection via key names
    safe_updates = {k: v for k, v in updates.items() if k in _SUB_ACCOUNT_UPDATABLE_COLS}
    if not safe_updates:
        return None
    db = _db_session()
    if db is None:
        return None
    try:
        from sqlalchemy import text as _text

        set_parts = ", ".join(f"{k} = :{k}" for k in safe_updates)
        # Build params dict separately — do not mutate safe_updates in place
        # as that would add account_id/owner_id to the column set on the next call.
        params = {**safe_updates, "account_id": account_id, "owner_id": owner_id}
        db.execute(
            _text(f"UPDATE sub_accounts SET {set_parts} WHERE id = :account_id AND owner_id = :owner_id"),  # nosec B608
            params,
        )
        db.commit()
        row = db.execute(
            _text("SELECT * FROM sub_accounts WHERE id = :aid"),
            {"aid": account_id},
        ).fetchone()
        return dict(row._mapping) if row else None
    except Exception as exc:
        logger.debug("_db_update_sub_account failed: %s", exc)
        db.rollback()
        return None
    finally:
        db.close()


def _db_get_team_members(team_id: str) -> list[dict] | None:
    """Query sub_account_members table for a team. Returns None when DB unavailable."""
    db = _db_session()
    if db is None:
        return None
    try:
        from sqlalchemy import text as _text

        rows = db.execute(
            _text("SELECT * FROM sub_account_members WHERE sub_account_id = :tid ORDER BY joined_at DESC"),
            {"tid": team_id},
        ).fetchall()
        return [dict(r._mapping) for r in rows]
    except Exception as exc:
        logger.debug("_db_get_team_members failed: %s", exc)
        return None
    finally:
        db.close()


def _get_index(owner_id: str) -> list[str]:
    return _store_get(_index_key(owner_id)) or []


def _save_index(owner_id: str, ids: list[str]) -> None:
    """Best-effort by decision, and said at the call site so no reader has to infer it.

    The index is a listing, not an entitlement: a lost write means one sub-account does not
    appear in a list until the next write, while `_get_account` still resolves it by id.
    Making it fatal would take the account's page down to protect a number nobody acts on,
    which is the trade this project has already refused once for the leaderboard.
    """
    if not _store_set(_index_key(owner_id), ids):
        logger.warning("accounts: sub-account index for %s could not be recorded", owner_id)


def _get_account(owner_id: str, account_id: str) -> dict | None:
    return _store_get(_account_key(owner_id, account_id))


def _get_account_any(owner_id: str, account_id: str) -> dict | None:
    """Return a sub-account from the DB table first, then the key-value store.

    Accounts created via the DB path are not present in the key-value store,
    so endpoints that only call _get_account() return 404 for those accounts.
    This helper checks both sources so all creation paths are covered.
    """
    # 1. DB-backed sub_accounts table (primary path)
    db = _db_session()
    if db is not None:
        try:
            from sqlalchemy import text as _text

            row = db.execute(
                _text("SELECT * FROM sub_accounts WHERE id = :aid AND owner_id = :oid AND is_active = true"),
                {"aid": account_id, "oid": owner_id},
            ).fetchone()
            if row is not None:
                return dict(row._mapping)
        except Exception as exc:
            logger.debug("_get_account_any DB lookup failed: %s", exc)
        finally:
            db.close()
    # 2. Key-value store fallback
    return _store_get(_account_key(owner_id, account_id))


def _save_account(owner_id: str, account: dict) -> bool:
    """Persist one sub-account, or report that its balances are not what they claim to be."""
    return _store_set(_account_key(owner_id, account["account_id"]), account)


def _delete_account(owner_id: str, account_id: str) -> None:
    _store_delete(_account_key(owner_id, account_id))


# ── Schemas ───────────────────────────────────────────────────────────────────


class CreateSubAccountRequest(BaseModel):
    # Accept both "label" (canonical) and "name" (alias).
    label: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    account_type: str = Field(default="personal", pattern="^(personal|prop_firm|team|managed)$")
    currency: str = Field(default="USD", max_length=10)
    initial_balance: float | None = Field(default=None, ge=0, le=MAX_ACCOUNT_BALANCE)
    max_drawdown_pct: float | None = Field(default=None, ge=0, le=100)
    daily_loss_limit: float | None = Field(default=None, ge=0, le=MAX_ACCOUNT_BALANCE)
    broker: str | None = None
    broker_account_id: str | None = None

    @model_validator(mode="after")
    def require_label_or_name(self) -> CreateSubAccountRequest:
        if not (self.label or self.name):
            raise ValueError("Either 'label' or 'name' must be provided")
        return self

    @property
    def resolved_label(self) -> str:
        return (self.label or self.name) or ""


class UpdateSubAccountRequest(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=100)
    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = None
    active: bool | None = None
    is_active: bool | None = None
    max_drawdown_pct: float | None = Field(default=None, ge=0, le=100)
    daily_loss_limit: float | None = Field(default=None, ge=0, le=MAX_ACCOUNT_BALANCE)
    broker: str | None = None
    broker_account_id: str | None = None

    @property
    def resolved_label(self) -> str | None:
        return self.label or self.name

    @property
    def resolved_active(self) -> bool | None:
        if self.active is not None:
            return self.active
        return self.is_active


class CreateTeamRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)


class InviteMemberRequest(BaseModel):
    user_id: str
    role: str = Field(default="trader", pattern="^(owner|trader|viewer|risk_manager)$")


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(..., pattern="^(owner|trader|viewer|risk_manager)$")


class TransferRequest(BaseModel):
    to_account_id: str
    amount: float = Field(..., gt=0, le=MAX_TRANSFER_AMOUNT)
    note: str = Field("", max_length=200)


# ── Sub-account endpoints ─────────────────────────────────────────────────────


@router.get("/sub-accounts")
async def list_sub_accounts(
    user: TokenPayload = Depends(require_plan("elite")),
) -> dict[str, Any]:
    """List all sub-accounts owned by the current user."""
    # Prefer DB-backed sub_accounts table
    db_accounts = _db_list_sub_accounts(user.sub)
    if db_accounts is not None:
        return {"accounts": db_accounts, "total": len(db_accounts), "source": "db"}
    # Fallback: Redis/db_store
    ids = _get_index(user.sub)
    accounts = []
    for acc_id in ids:
        acc = _get_account(user.sub, acc_id)
        if acc is not None:
            accounts.append(acc)
    return {"accounts": accounts, "total": len(accounts), "source": "store"}


@router.post("/sub-accounts", status_code=status.HTTP_201_CREATED)
async def create_sub_account(
    req: CreateSubAccountRequest,
    user: TokenPayload = Depends(require_plan("elite")),
) -> dict[str, Any]:
    """Create a new sub-account."""
    ids = _get_index(user.sub)
    if len(ids) >= _MAX_ACCOUNTS_PER_USER:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {_MAX_ACCOUNTS_PER_USER} sub-accounts per user",
        )
    acc_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    balance = req.initial_balance if req.initial_balance is not None else 0.0
    account: dict[str, Any] = {
        "account_id": acc_id,
        "owner_id": user.sub,
        "label": req.resolved_label,
        "name": req.resolved_label,
        "description": req.description,
        "account_type": req.account_type,
        "currency": req.currency,
        "initial_balance": balance,
        "balance": balance,
        "current_balance": balance,
        "max_drawdown_pct": req.max_drawdown_pct,
        "daily_loss_limit": req.daily_loss_limit,
        "active": True,
        "is_active": True,
        "broker": req.broker,
        "broker_account_id": req.broker_account_id,
        "created_at": now,
        "updated_at": now,
    }
    # Persist to DB sub_accounts table
    db_data = {
        "id": acc_id,
        "owner_id": user.sub,
        "label": req.resolved_label,
        "description": req.description or "",
        "account_type": req.account_type,
        "currency": req.currency,
        "initial_balance": balance,
        "balance": balance,
        "max_drawdown_pct": req.max_drawdown_pct,
        "daily_loss_limit": req.daily_loss_limit,
        "broker": req.broker or "",
        "broker_account_id": req.broker_account_id or "",
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    db_result = _db_create_sub_account(db_data)
    if db_result is None:
        # Fallback: store in Redis/db_store
        _save_account(user.sub, account)
        ids.append(acc_id)
        _save_index(user.sub, ids)
    logger.info("Sub-account created: %s for user %s", acc_id, user.sub)
    return account


@router.get("/sub-accounts/{account_id}", summary="Get a specific sub-account")
async def get_sub_account(
    account_id: str,
    user: TokenPayload = Depends(require_plan("elite")),
) -> dict[str, Any]:
    """Return details of a single sub-account owned by the current user."""
    acc = _get_account_any(user.sub, account_id)
    if acc is None:
        raise HTTPException(status_code=404, detail="Sub-account not found")
    return acc


@router.patch("/sub-accounts/{account_id}")
async def update_sub_account(
    account_id: str,
    req: UpdateSubAccountRequest,
    user: TokenPayload = Depends(require_plan("elite")),
) -> dict[str, Any]:
    """Update sub-account fields."""
    acc = _get_account_any(user.sub, account_id)
    if acc is None:
        raise HTTPException(status_code=404, detail="Sub-account not found")

    if req.resolved_label is not None:
        acc["label"] = req.resolved_label
        acc["name"] = req.resolved_label
    if req.description is not None:
        acc["description"] = req.description
    if req.resolved_active is not None:
        acc["active"] = req.resolved_active
        acc["is_active"] = req.resolved_active
    if req.max_drawdown_pct is not None:
        acc["max_drawdown_pct"] = req.max_drawdown_pct
    if req.daily_loss_limit is not None:
        acc["daily_loss_limit"] = req.daily_loss_limit
    if req.broker is not None:
        acc["broker"] = req.broker
    if req.broker_account_id is not None:
        acc["broker_account_id"] = req.broker_account_id

    acc["updated_at"] = datetime.now(UTC).isoformat()
    _save_account(user.sub, acc)
    return acc


@router.delete("/sub-accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sub_account(
    account_id: str,
    user: TokenPayload = Depends(require_plan("elite")),
) -> None:
    """Delete a sub-account. Cannot delete the last active account."""
    acc = _get_account_any(user.sub, account_id)
    if acc is None:
        raise HTTPException(status_code=404, detail="Sub-account not found")

    if acc.get("active", True) or acc.get("is_active", True):
        ids = _get_index(user.sub)
        active_count = sum(
            1
            for aid in ids
            if (a := _get_account(user.sub, aid)) and (a.get("active", True) or a.get("is_active", True))
        )
        if active_count <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the last active sub-account",
            )

    _delete_account(user.sub, account_id)
    ids = _get_index(user.sub)
    ids = [i for i in ids if i != account_id]
    _save_index(user.sub, ids)


@router.post("/sub-accounts/{account_id}/transfer", summary="Transfer balance between sub-accounts")
async def transfer_between_sub_accounts(
    account_id: str,
    req: TransferRequest,
    user: TokenPayload = Depends(require_plan("elite")),
) -> dict[str, Any]:
    """Transfer funds between two sub-accounts owned by the same user."""
    if account_id == req.to_account_id:
        raise HTTPException(status_code=400, detail="Source and destination must be different accounts")

    # Serialize transfers per user to prevent double-spend TOCTOU race.
    # dict.setdefault is atomic in CPython (GIL-protected) — two concurrent
    # coroutines calling setdefault for the same key will both get the same
    # Lock object. The previous check-then-set pattern was not atomic: two
    # coroutines could both pass the 'not in' check and create two different
    # locks, defeating the serialization entirely.
    _TRANSFER_LOCKS.setdefault(user.sub, asyncio.Lock())
    async with _TRANSFER_LOCKS[user.sub]:
        src = _get_account_any(user.sub, account_id)
        dst = _get_account_any(user.sub, req.to_account_id)

        if src is None:
            raise HTTPException(status_code=404, detail="Source sub-account not found")
        if dst is None:
            raise HTTPException(status_code=404, detail="Destination sub-account not found")

        # The rollback snapshot has to be taken here, while `src` is still what the store
        # returned. Capturing it next to the write — which is where it was first — copied a
        # dict the arithmetic above had already mutated, so "roll the debit back" restored
        # the post-transfer balance and the test caught it: 600 written back over 600.
        src_before = copy.deepcopy(src)

        # Exact decimals from here to the write. This used to be:
        #
        #     new_src_bal = round(src_bal - req.amount, 2)
        #     new_dst_bal = round(dst_bal + req.amount, 2)
        #
        # Two independent roundings of two independent floats, so the two
        # results were under no obligation to sum to what went in — and did
        # not: src=10.125 dst=20.125 amt=5.00 took a total of 30.250 to 30.240,
        # destroying a cent, while 33.335/66.665/1.00 created one. `round` is
        # also ROUND_HALF_EVEN, which is the wrong tie-break for money.
        #
        # A transfer is one movement, so it is now one quantised amount applied
        # to both sides. Decimal addition and subtraction of the same value are
        # exactly conservative, so nothing is rounded after the split and there
        # is no second place for a cent to go missing.
        src_bal = _money(src.get("balance") if src.get("balance") is not None else src.get("current_balance"))
        dst_bal = _money(dst.get("balance") if dst.get("balance") is not None else dst.get("current_balance"))
        amount = _to_cents(req.amount)

        if amount <= 0:
            # Only reachable when a sub-cent request quantises to zero; the
            # Pydantic gt=0 stops a literal zero. Moving nothing while
            # reporting a transfer is its own kind of wrong answer.
            raise HTTPException(
                status_code=400,
                detail=f"Amount {req.amount} is below the smallest transferable unit (0.01)",
            )

        if src_bal < amount:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient balance: {src_bal:.2f}",
            )

        new_src = src_bal - amount
        new_dst = dst_bal + amount

        # No Hidden Capital (invariants/constitution.py). The arithmetic above
        # cannot lose a cent, so this is here to catch a future edit that can —
        # a re-introduced round(), a float creeping back in, a quantise added
        # "for tidiness". It refuses rather than warns: a transfer that does not
        # reconcile must not be written, and the caller gets a 500 instead of a
        # silently wrong balance.
        if (new_src + new_dst) != (src_bal + dst_bal):
            logger.error(
                "Transfer refused — capital would not reconcile: %s + %s -> %s + %s (user %s)",
                src_bal,
                dst_bal,
                new_src,
                new_dst,
                user.sub,
            )
            raise HTTPException(
                status_code=500,
                detail="Transfer refused: balances would not reconcile",
            )

        new_src_bal = float(new_src)
        new_dst_bal = float(new_dst)

        src["balance"] = new_src_bal
        src["current_balance"] = new_src_bal
        src["updated_at"] = datetime.now(UTC).isoformat()

        dst["balance"] = new_dst_bal
        dst["current_balance"] = new_dst_bal
        dst["updated_at"] = datetime.now(UTC).isoformat()

        # A transfer is two writes with no transaction between them, so the failure mode
        # worth engineering for is "exactly one landed". The debit is written first: if the
        # credit then fails, the worst case is a shortfall that a rollback erases, whereas
        # crediting first could leave money created from nothing if the debit failed — and
        # an invented balance is a number someone will trade. `dst` is never written unless
        # `src` landed, so no path here both deducts and skips the credit. If the rollback
        # itself fails the record is wrong in a way no caller can see, so that is logged at
        # ERROR with the amounts rather than folded into the reply text.
        ok_src = _save_account(user.sub, src)
        ok_dst = _save_account(user.sub, dst) if ok_src else False
        if not (ok_src and ok_dst):
            restored = _save_account(user.sub, src_before) if ok_src else True
            if not restored:
                logger.error(
                    "accounts: transfer of %s from %s to %s for %s could not be recorded and "
                    "the debit could not be rolled back — %s may show a missing deduction",
                    req.amount,
                    account_id,
                    req.to_account_id,
                    user.sub,
                    account_id,
                )
            raise HTTPException(
                status_code=503,
                detail=(
                    "The transfer could not be recorded, so it is not in effect. "
                    + (
                        "The debit was put back."
                        if restored
                        else f"The debit on {account_id} could not be put back — check that balance."
                    )
                    + " Try again shortly."
                ),
            ) from None
        # Capture balances inside the lock so the return values are always
        # defined even if an exception is raised before this point.
        _result_src_bal = new_src_bal
        _result_dst_bal = new_dst_bal
        # Report what moved, not what was asked for. A request of 10.005 moves
        # 10.01; echoing the request back would put a number in the response
        # that no balance agrees with.
        _result_amount = float(amount)

    logger.info(
        "Transfer %.2f from %s to %s by user %s",
        _result_amount,
        account_id,
        req.to_account_id,
        user.sub,
    )
    return {
        "ok": True,
        "from_account_id": account_id,
        "to_account_id": req.to_account_id,
        "amount": _result_amount,
        "from_balance": _result_src_bal,
        "to_balance": _result_dst_bal,
        "note": req.note,
    }


# ── Team endpoints ────────────────────────────────────────────────────────────


def _team_members_key(team_id: str) -> str:
    return f"team_members:{team_id}"


def _get_team_members(team_id: str) -> list[dict]:
    # Prefer DB-backed sub_account_members table
    db_members = _db_get_team_members(team_id)
    if db_members is not None:
        return db_members
    return _store_get(_team_members_key(team_id)) or []


def _save_team_members(team_id: str, members: list[dict]) -> None:
    _store_set(_team_members_key(team_id), members)


@router.get("/teams")
async def list_teams(user: TokenPayload = Depends(require_plan("enterprise"))) -> dict[str, Any]:
    """List teams the current user belongs to."""
    teams = []
    ids = _get_index(user.sub)
    for acc_id in ids:
        acc = _get_account(user.sub, acc_id)
        if acc and acc.get("account_type") == "team":
            members = _get_team_members(acc_id)
            my_role = next((m["role"] for m in members if m["user_id"] == user.sub), "owner")
            teams.append({**acc, "my_role": my_role})
    return {"teams": teams, "total": len(teams)}


@router.post("/teams", status_code=status.HTTP_201_CREATED)
async def create_team(
    req: CreateTeamRequest,
    user: TokenPayload = Depends(require_plan("enterprise")),
) -> dict[str, Any]:
    """Create a new team. Creator is added as owner member."""
    ids = _get_index(user.sub)
    if len(ids) >= _MAX_ACCOUNTS_PER_USER:
        raise HTTPException(status_code=400, detail="Maximum accounts limit reached")

    team_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    team: dict[str, Any] = {
        "account_id": team_id,
        "owner_id": user.sub,
        "label": req.name,
        "name": req.name,
        "account_type": "team",
        "currency": "USD",
        "balance": 0.0,
        "current_balance": 0.0,
        "active": True,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    _save_account(user.sub, team)
    ids.append(team_id)
    _save_index(user.sub, ids)

    members = [{"user_id": user.sub, "role": "owner", "joined_at": now}]
    _save_team_members(team_id, members)

    logger.info("Team created: %s by %s", team_id, user.sub)
    return {"team_id": team_id, "name": req.name, "owner_id": user.sub, "created_at": now}


@router.post("/teams/{team_id}/members", status_code=status.HTTP_201_CREATED)
async def invite_member(
    team_id: str,
    req: InviteMemberRequest,
    user: TokenPayload = Depends(require_plan("enterprise")),
) -> dict[str, Any]:
    """Invite a member to a team. Requires owner role."""
    members = _get_team_members(team_id)
    caller = next((m for m in members if m["user_id"] == user.sub), None)
    if caller is None or caller["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only team owners can invite members")
    if any(m["user_id"] == req.user_id for m in members):
        raise HTTPException(status_code=409, detail="User is already a member")

    now = datetime.now(UTC).isoformat()
    members.append({"user_id": req.user_id, "role": req.role, "joined_at": now})
    _save_team_members(team_id, members)
    return {"team_id": team_id, "user_id": req.user_id, "role": req.role}


@router.delete("/teams/{team_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    team_id: str,
    member_id: str,
    user: TokenPayload = Depends(require_plan("enterprise")),
) -> None:
    """Remove a member from a team. Requires owner role."""
    members = _get_team_members(team_id)
    caller = next((m for m in members if m["user_id"] == user.sub), None)
    if caller is None or caller["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only team owners can remove members")
    updated = [m for m in members if m["user_id"] != member_id]
    if len(updated) == len(members):
        raise HTTPException(status_code=404, detail="Member not found")
    _save_team_members(team_id, updated)


@router.patch("/teams/{team_id}/members/{member_id}")
async def update_member_role(
    team_id: str,
    member_id: str,
    req: UpdateMemberRoleRequest,
    user: TokenPayload = Depends(require_plan("enterprise")),
) -> dict[str, Any]:
    """Change a team member's role. Requires owner role."""
    members = _get_team_members(team_id)
    caller = next((m for m in members if m["user_id"] == user.sub), None)
    if caller is None or caller["role"] != "owner":
        raise HTTPException(status_code=403, detail="Only team owners can change roles")
    target = next((m for m in members if m["user_id"] == member_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Member not found")
    target["role"] = req.role
    _save_team_members(team_id, members)
    return {"team_id": team_id, "user_id": member_id, "role": req.role}
