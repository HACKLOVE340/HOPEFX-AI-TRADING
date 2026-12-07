# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/research_connector.py
===========================
Real connector dispatch for external research requests.

When the Safe Agent Platform's `/research/request` endpoint receives a
request with an authorized connector, it calls `dispatch_research()`
here. This dispatches the request through the ToolBus's registered
`research_intelligence.fetch_market_news` action and records a durable
acknowledgment in the shared config store.

The key difference from the previous "queued_for_connector" status:
this actually invokes the connector. If the ToolBus action is not
registered or fails, the acknowledgment records the failure reason
and the status is `dispatch_failed`, not `queued`.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from typing import Any

from core.config_store import config_store

logger = logging.getLogger(__name__)

#: Config store key for the research dispatch log.
_DISPATCH_LOG_KEY = "safe_platform:research_dispatches"

#: Maximum dispatch log entries retained.
_DISPATCH_LOG_LIMIT = 500


def dispatch_research(
    *,
    query: str,
    sources: list[str],
    connector_id: str,
    operator: str,
    task_id: str,
) -> dict[str, Any]:
    """Dispatch a research request through the ToolBus connector.

    Returns a dispatch record with:
    - `status`: ``dispatched``, ``dispatch_failed``, or ``connector_unavailable``
    - `dispatch_id`: a unique id for this dispatch
    - `acknowledged`: whether the connector acknowledged the request
    - `results`: connector results (empty when dispatch fails)
    - `error`: error reason when dispatch fails
    - `dispatched_at`: ISO timestamp

    The dispatch is recorded durably in the shared config store so
    any worker can read the acknowledgment.
    """
    dispatch_id = (
        f"rdispatch-{hashlib.sha256(repr([query, connector_id, operator, task_id]).encode()).hexdigest()[:12]}"
    )
    dispatched_at = datetime.now(UTC).isoformat()

    # Check that the connector is authorized
    connector_status = config_store.get("safe_platform:integrations", default=[])
    connector = (
        next(
            (c for c in connector_status if c.get("id") == connector_id),
            None,
        )
        if connector_status
        else None
    )

    if not connector or connector.get("status") not in {"authorized", "available"}:
        record = {
            "dispatch_id": dispatch_id,
            "status": "connector_unavailable",
            "acknowledged": False,
            "connector_id": connector_id,
            "query": query,
            "sources": sources,
            "operator": operator,
            "task_id": task_id,
            "error": f"Connector {connector_id} is not authorized or available",
            "dispatched_at": dispatched_at,
        }
        _record_dispatch(record)
        return record

    # Dispatch through the ToolBus's research_intelligence department.
    # The ToolBus has `research_intelligence.fetch_market_news` registered.
    # We invoke it through the bus with the operator scope and allowed
    # actions restricted to the research connector's scopes.
    try:
        from ai.departments import build_tool_bus

        bus = build_tool_bus(live_mode=False)
        if "research_intelligence.fetch_market_news" not in bus._tools:
            record = {
                "dispatch_id": dispatch_id,
                "status": "dispatch_failed",
                "acknowledged": False,
                "connector_id": connector_id,
                "query": query,
                "sources": sources,
                "operator": operator,
                "task_id": task_id,
                "error": "research_intelligence.fetch_market_news is not registered on the ToolBus",
                "dispatched_at": dispatched_at,
            }
            _record_dispatch(record)
            return record

        result = bus.invoke(
            "research_intelligence.fetch_market_news",
            operator=operator,
            allowed_actions={"research_intelligence.fetch_market_news"},
            query=query,
            sources=sources,
        )

        if result.allowed:
            record = {
                "dispatch_id": dispatch_id,
                "status": "dispatched",
                "acknowledged": True,
                "connector_id": connector_id,
                "query": query,
                "sources": sources,
                "operator": operator,
                "task_id": task_id,
                "results": result.value,
                "dispatched_at": dispatched_at,
            }
        else:
            record = {
                "dispatch_id": dispatch_id,
                "status": "dispatch_failed",
                "acknowledged": False,
                "connector_id": connector_id,
                "query": query,
                "sources": sources,
                "operator": operator,
                "task_id": task_id,
                "error": f"ToolBus refused: {result.reason or 'unknown'}",
                "dispatched_at": dispatched_at,
            }
    except Exception as exc:
        logger.error("research dispatch failed: %s", exc)
        record = {
            "dispatch_id": dispatch_id,
            "status": "dispatch_failed",
            "acknowledged": False,
            "connector_id": connector_id,
            "query": query,
            "sources": sources,
            "operator": operator,
            "task_id": task_id,
            "error": f"{type(exc).__name__}: {exc}",
            "dispatched_at": dispatched_at,
        }

    _record_dispatch(record)
    return record


def _record_dispatch(record: dict[str, Any]) -> None:
    """Append a dispatch record to the durable dispatch log."""
    log = config_store.get(_DISPATCH_LOG_KEY, default=[]) or []
    if not isinstance(log, list):
        log = []
    log.append(record)
    if len(log) > _DISPATCH_LOG_LIMIT:
        log = log[-_DISPATCH_LOG_LIMIT:]
    config_store.set(_DISPATCH_LOG_KEY, log, changed_by=record.get("operator", "system"))


def get_dispatch_log(limit: int = 50) -> list[dict[str, Any]]:
    """Return the most recent research dispatch records."""
    log = config_store.get(_DISPATCH_LOG_KEY, default=[]) or []
    if not isinstance(log, list):
        return []
    return list(reversed(log))[:limit]


def get_dispatch_by_id(dispatch_id: str) -> dict[str, Any] | None:
    """Return a specific dispatch record by id."""
    log = config_store.get(_DISPATCH_LOG_KEY, default=[]) or []
    if not isinstance(log, list):
        return None
    return next((r for r in log if r.get("dispatch_id") == dispatch_id), None)
