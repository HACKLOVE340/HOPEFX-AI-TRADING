# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Idempotency-Key header enforcement and deduplication store (Directive 78)."""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import Header, HTTPException, status


class IdempotencyStore:
    """Thread-safe TTL deduplication store for order/mutation Idempotency-Key values."""

    def __init__(self, *, ttl_s: float = 300.0) -> None:
        self._ttl_s = max(1.0, float(ttl_s))
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str], tuple[Any, float]] = {}

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, (_val, exp) in self._entries.items() if exp <= now]
        for k in expired:
            self._entries.pop(k, None)

    def get(self, scope: str, key: str) -> tuple[bool, Any]:
        with self._lock:
            now = time.monotonic()
            self._prune_locked(now)
            hit = self._entries.get((scope, key))
            if hit is None:
                return False, None
            return True, hit[0]

    def put(self, scope: str, key: str, value: Any) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune_locked(now)
            self._entries[(scope, key)] = (value, now + self._ttl_s)


def require_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str:
    """FastAPI dependency requiring a non-empty bounded ``Idempotency-Key`` header."""
    cleaned = (idempotency_key or "").strip()
    if not cleaned or len(cleaned) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid Idempotency-Key header (1-128 chars) is required.",
        )
    return cleaned


__all__ = ["IdempotencyStore", "require_idempotency_key"]
