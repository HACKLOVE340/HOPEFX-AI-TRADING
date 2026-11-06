# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/saved_views.py — saved blotter views, owned by the caller (WP-10).

Research C05's recommendation (column templates, filter groups, saved views)
comes with a warning this module treats as the requirement: *filtering must be
server-scoped and totals must use the same scope*. A view that lives in the
browser cannot be deep-linked, cannot be shared, and can disagree with the
number beside it.

So:

* every view is a **record owned by one user**; another user's id resolves to
  **404**, never 403 — telling a caller that somebody else's view exists is an
  enumeration oracle and the id is useless to them either way (the F-48
  convention, and ``api/alerts.py::_get_owned_alert`` before it);
* the store is durable (``persistence/saved_view_store.py``), refuses
  ``:memory:``, and carries a **revision** so two writers cannot silently
  overwrite each other;
* a caller may only store filters and columns the resource actually honours —
  a saved view is a query the platform runs later, unattended, on somebody's
  behalf;
* the response for a write is the stored record read back, not the request
  echoed, so "saved" means the row exists.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role
from persistence.saved_view_store import (
    RESOURCE_COLUMNS,
    RESOURCE_FILTERS,
    DurableSavedViewStore,
    SavedViewConflict,
    SavedViewInvalid,
    SavedViewStorageUnavailable,
)

router = APIRouter(prefix="/api/saved-views", tags=["Saved views"])

_STORE: DurableSavedViewStore | None = None


def saved_view_store() -> DurableSavedViewStore:
    """The store, built once per process from the environment."""
    global _STORE
    if _STORE is None:
        _STORE = DurableSavedViewStore.from_env()
    return _STORE


def reset_store() -> None:
    """Drop the process-wide handle. Tests use this; production builds once."""
    global _STORE
    _STORE = None


def _trader(user: TokenPayload = Depends(require_role("trader"))) -> TokenPayload:
    return user


class SavedViewCreate(BaseModel):
    """Everything a view needs, validated against the resource before storage."""

    resource: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=64)
    filters: dict[str, Any] = Field(default_factory=dict)
    columns: list[str] | None = None
    sort: str | None = Field(default=None, max_length=32)
    is_default: bool = False


class SavedViewUpdate(BaseModel):
    """A partial update. ``revision`` is optimistic concurrency, not decoration."""

    revision: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=64)
    filters: dict[str, Any] | None = None
    columns: list[str] | None = None
    sort: str | None = Field(default=None, max_length=32)
    is_default: bool | None = None


def _refuse(message: str, *, status_code: int) -> HTTPException:
    """A refusal that names the gate, so the caller knows what to fix."""
    return HTTPException(status_code=status_code, detail=message)


def _invalid(exc: Exception) -> HTTPException:
    return _refuse(f"invalid_saved_view: {exc}", status_code=status.HTTP_400_BAD_REQUEST)


def _unavailable(exc: Exception) -> HTTPException:
    return _refuse(
        f"saved_view_store_unavailable: {exc}; this is not a claim that you have no views",
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.get("", summary="This caller's saved views")
async def list_saved_views(
    user: TokenPayload = Depends(_trader),
    resource: str | None = Query(None, max_length=32),
) -> dict[str, Any]:
    """The caller's own views. Never anyone else's, and never a shared default."""
    if resource is not None and resource not in RESOURCE_FILTERS:
        raise _refuse(
            f"unknown_resource: {resource!r} is not filterable here; this surface covers {sorted(RESOURCE_FILTERS)}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        views = saved_view_store().list_for(user.sub, resource)
    except SavedViewStorageUnavailable as exc:
        raise _unavailable(exc) from exc
    return {
        "views": views,
        "total": len(views),
        "owner": user.sub,
        "scope": "your own saved views; they are not shared and are not visible to operators",
        "resources": {
            name: {"filters": sorted([*filters, "symbol"]), "columns": list(RESOURCE_COLUMNS[name])}
            for name, filters in RESOURCE_FILTERS.items()
        },
    }


@router.post("", status_code=status.HTTP_201_CREATED, summary="Save a view")
async def create_saved_view(body: SavedViewCreate, user: TokenPayload = Depends(_trader)) -> dict[str, Any]:
    try:
        view = saved_view_store().create(
            user_id=user.sub,
            resource=body.resource,
            name=body.name,
            filters=body.filters,
            columns=body.columns,
            sort=body.sort,
            is_default=body.is_default,
        )
    except SavedViewInvalid as exc:
        raise _invalid(exc) from exc
    except SavedViewStorageUnavailable as exc:
        raise _unavailable(exc) from exc
    return {"view": view, "created": True}


@router.get("/{view_id}", summary="One of this caller's views")
async def get_saved_view(view_id: str, user: TokenPayload = Depends(_trader)) -> dict[str, Any]:
    try:
        view = saved_view_store().get(user.sub, view_id)
    except SavedViewStorageUnavailable as exc:
        raise _unavailable(exc) from exc
    if view is None:
        raise _refuse(
            f"no saved view {view_id!r} belongs to this account; that is not a claim it does not exist",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return {"view": view}


@router.patch("/{view_id}", summary="Change one of this caller's views")
async def update_saved_view(
    view_id: str, body: SavedViewUpdate, user: TokenPayload = Depends(_trader)
) -> dict[str, Any]:
    try:
        view = saved_view_store().update(
            user_id=user.sub,
            view_id=view_id,
            revision=body.revision,
            name=body.name,
            filters=body.filters,
            columns=body.columns,
            sort=body.sort,
            is_default=body.is_default,
        )
    except SavedViewConflict as exc:
        raise _refuse(f"revision_conflict: {exc}", status_code=status.HTTP_409_CONFLICT) from exc
    except SavedViewInvalid as exc:
        raise _invalid(exc) from exc
    except SavedViewStorageUnavailable as exc:
        raise _unavailable(exc) from exc
    if view is None:
        raise _refuse(
            f"no saved view {view_id!r} belongs to this account",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return {"view": view, "updated": True}


@router.delete("/{view_id}", summary="Delete one of this caller's views")
async def delete_saved_view(view_id: str, user: TokenPayload = Depends(_trader)) -> dict[str, Any]:
    try:
        deleted = saved_view_store().delete(user_id=user.sub, view_id=view_id)
    except SavedViewStorageUnavailable as exc:
        raise _unavailable(exc) from exc
    if not deleted:
        raise _refuse(
            f"no saved view {view_id!r} belongs to this account",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return {"deleted": True, "view_id": view_id}
