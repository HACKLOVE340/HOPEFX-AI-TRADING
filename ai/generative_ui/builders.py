# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tool outcome → UI descriptor. Pure functions; no I/O, no model.

Each builder reads ONE read-only tool's validated result (the same dict the
model was shown, fenced) and lays it out as a catalogue component. Every
figure on a card is a value from that result; a field the route did not
measure is ``value=None`` with the reason, never a number. A result this
module does not recognise yields ``None`` and the chat shows text only.

The drill-down for each tool is a page from the generated catalogue
(``routes.is_catalogued``), and the page fetches its own data through its own
authenticated routes: the card never hands the page a figure.
"""

from __future__ import annotations

import hashlib
import logging
import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ai.generative_ui import routes
from ai.generative_ui.schema import (
    Action,
    ActionId,
    CardState,
    ComponentId,
    Drilldown,
    Metric,
    Provenance,
    Tone,
    UIDescriptor,
)

logger = logging.getLogger(__name__)

#: tool → (title, drill-down page, data component)
TOOLS: dict[str, tuple[str, str, ComponentId]] = {
    "market_chart": ("Market chart", "/trading-terminal", ComponentId.CHART_PANEL),
    "risk_status": ("Account risk", "/portfolio", ComponentId.METRIC_CARD),
    "account_balance": ("Account balance", "/wallet", ComponentId.METRIC_CARD),
    "platform_status": ("Platform status", "/system-status", ComponentId.STATUS_PANEL),
    "recent_incidents": ("Recent incidents", "/system-status", ComponentId.DATA_TABLE),
    "internal_research": ("Research", "/research", ComponentId.REPORT_VIEWER),
    "model_health": ("Prediction model", "/signals", ComponentId.STATUS_PANEL),
    "trade_history": ("Your recent trades", "/orders", ComponentId.DATA_TABLE),
    "equity_curve": ("Your equity curve", "/performance", ComponentId.CHART_PANEL),
}

#: The timeframes ``assistant.market_chart`` accepts (``CHART_TIMEFRAMES``).
CHART_TIMEFRAMES = ("15m", "1h", "4h", "1d", "1w")
CHART_SYMBOLS = ("XAUUSD", "XAGUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD")

_MS = 10**11


def tool_name(raw: str) -> str:
    return str(raw or "").rsplit(".", 1)[-1]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _id(tool: str, index: int, read_at: str) -> str:
    digest = hashlib.sha256(f"{tool}|{index}|{read_at}".encode()).hexdigest()[:10]
    return f"{tool}-{index}-{digest}"


def _num(value: Any) -> float | int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _epoch(value: Any) -> int | None:
    try:
        if isinstance(value, int | float) and not isinstance(value, bool):
            seconds = value / 1000 if value > _MS else value
            return int(seconds)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        parsed = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return int(parsed.timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _tone(value: float | int | None) -> Tone:
    if value is None or value == 0:
        return Tone.NEUTRAL
    return Tone.GAIN if value > 0 else Tone.LOSS


def _drill(tool: str, query: dict[str, str] | None = None) -> Drilldown | None:
    _title, route, _c = TOOLS[tool]
    if not routes.is_catalogued(route):
        return None
    return Drilldown(route=route, label=f"Open {routes.label(route)}", query=query or {})


def _base_actions(tool: str) -> list[Action]:
    return [
        Action(id=ActionId.OPEN_DRILLDOWN, label="Open the page"),
        Action(id=ActionId.PIN_TO_WORKSPACE, label="Pin"),
        Action(id=ActionId.COPY_VALUES, label="Copy values"),
    ]


def _provenance(tool: str, data: dict[str, Any], read_at: str, **extra: Any) -> Provenance:
    endpoint = data.get("endpoint") if isinstance(data.get("endpoint"), str) else None
    if endpoint is not None and not endpoint.startswith("/api/"):
        endpoint = None
    status = data.get("status") if isinstance(data.get("status"), int) else None
    return Provenance(tool=f"assistant.{tool}", endpoint=endpoint, status=status, read_at=read_at, **extra)


# ── unavailable: the same card slot, saying why ─────────────────────────────


def unavailable(tool: str, reason: str, data: Any, *, read_at: str, index: int) -> UIDescriptor:
    title = TOOLS[tool][0]
    data = data if isinstance(data, dict) else {}
    why = str(reason or "the lookup returned no result")[:200]
    return UIDescriptor(
        id=_id(tool, index, read_at),
        component=ComponentId.METRIC_CARD,
        title=title,
        state=CardState.UNAVAILABLE,
        state_reason=f"Unavailable, because {why}",
        provenance=_provenance(tool, data, read_at),
        props={"metrics": [{"key": "value", "label": title, "value": None, "unavailable_reason": why}]},
        actions=[Action(id=ActionId.OPEN_DRILLDOWN, label="Open the page")],
        drilldown=_drill(tool),
    )


# ── market_chart → ChartPanel ───────────────────────────────────────────────


def _chart(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor:
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    bars = data.get("bars") if isinstance(data.get("bars"), list) else []
    candles: dict[int, dict[str, Any]] = {}
    dropped = 0
    for bar in bars:
        if not isinstance(bar, dict):
            dropped += 1
            continue
        t = _epoch(bar.get("timestamp"))
        o, h, low, c = (_num(bar.get(k)) for k in ("open", "high", "low", "close"))
        if t is None or None in (o, h, low, c):
            dropped += 1
            continue
        candles[t] = {"t": t, "o": o, "h": h, "l": low, "c": c}  # a repeated time keeps the later bar
    ordered = [candles[t] for t in sorted(candles)]
    symbol = str(summary.get("symbol") or "")[:12] or None
    timeframe = str(summary.get("timeframe") or "")[:8] or None
    prov = summary.get("provenance") if isinstance(summary.get("provenance"), dict) else {}
    klass = str(prov.get("class") or "unknown")
    synthetic = klass == "synthetic"
    warnings: list[str] = []
    if dropped:
        warnings.append(f"{dropped} bar(s) without a full open/high/low/close were left out")
    if isinstance(prov.get("warning"), str):
        warnings.append(prov["warning"][:200])
    if not prov.get("counts_as_live_price"):
        warnings.append(f"Source class '{klass}': not a live price")
    stale = bool(summary.get("stale"))
    as_of = summary.get("as_of") if isinstance(summary.get("as_of"), str) else None
    if not ordered:
        return unavailable("market_chart", "the endpoint returned no complete bars", data, read_at=read_at, index=index)
    change = _num(summary.get("change_pct"))
    metrics = [
        Metric(
            key="last_close",
            label="Last close",
            value=_num(summary.get("last_close")),
            unavailable_reason=None if _num(summary.get("last_close")) is not None else "no close in the bars",
        ),
        Metric(
            key="change_pct",
            label="Change over the window",
            value=change,
            format="percent",
            tone=_tone(change),
            unavailable_reason=None if change is not None else "fewer than two closes",
        ),
        Metric(key="high", label="High", value=_num(summary.get("high"))),
        Metric(key="low", label="Low", value=_num(summary.get("low"))),
        Metric(key="bars", label="Bars", value=len(ordered), format="integer"),
    ]
    return UIDescriptor(
        id=_id("market_chart", index, read_at),
        component=ComponentId.CHART_PANEL,
        title=f"{symbol or 'Market'} · {timeframe or ''}".strip(" ·"),
        state=CardState.STALE if stale else CardState.READY,
        state_reason=(
            f"The last bar is from {as_of}; older than this timeframe's freshness window." if stale else None
        ),
        provenance=_provenance(
            "market_chart",
            data,
            read_at,
            as_of=as_of,
            stale=stale,
            note=f"source: {prov.get('source', 'unknown')} ({klass})"[:400],
        ),
        props={
            "series": [
                {
                    "id": "price",
                    "label": f"{symbol or ''} {timeframe or ''}".strip(),
                    "kind": "candlestick",
                    "candles": ordered,
                }
            ],
            "symbol": symbol,
            "timeframe": timeframe,
            "controls": {
                "timeframes": list(CHART_TIMEFRAMES),
                "symbols": sorted({*CHART_SYMBOLS, *([symbol] if symbol else [])}),
                "selected_timeframe": timeframe,
                "selected_symbol": symbol,
            },
            "summary": [m.model_dump(mode="json") for m in metrics],
            "warnings": warnings[:8],
            "synthetic": synthetic,
        },
        actions=[
            Action(id=ActionId.RERUN_TOOL, label="Change timeframe or symbol"),
            Action(id=ActionId.OPEN_FULLSCREEN, label="Full screen"),
            *_base_actions("market_chart"),
        ],
        drilldown=_drill("market_chart", {"symbol": symbol} if symbol else None),
    )


# ── risk_status / account_balance → MetricCard ──────────────────────────────

_RISK_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("balance", "Balance", "currency"),
    ("equity", "Equity", "currency"),
    ("daily_pnl", "Today's P&L", "currency"),
    ("daily_pnl_pct", "Today's P&L (% of balance)", "percent"),
    ("max_drawdown", "Max drawdown", "percent"),
    ("open_positions", "Open positions", "integer"),
    ("margin_used", "Margin used", "currency"),
    ("open_risk_pct", "Margin / equity", "percent"),
    ("risk_score", "Risk score (0-100)", "number"),
    ("kill_switch", "Kill switch active", "bool"),
)

_BALANCE_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("balance", "Balance", "currency"),
    ("ledger_balance", "Wallet ledger", "currency"),
    ("frozen", "Frozen", "currency"),
    ("pending", "Pending", "currency"),
    ("sources_agree", "Sources agree", "bool"),
    ("needs_reconciliation", "Needs reconciliation", "bool"),
)

_SIGNED = {"daily_pnl", "daily_pnl_pct"}


def _metrics(
    result: dict[str, Any], fields: tuple[tuple[str, str, str], ...], unit: str | None, unmeasured: dict[str, str]
) -> list[Metric]:
    out: list[Metric] = []
    for key, label, fmt in fields:
        if key not in result:
            continue
        raw = result[key]
        if key in unmeasured:
            out.append(Metric(key=key, label=label, value=None, format=fmt, unavailable_reason=unmeasured[key]))
            continue
        if fmt == "bool":
            if isinstance(raw, bool):
                out.append(
                    Metric(
                        key=key,
                        label=label,
                        text="Yes" if raw else "No",
                        format="bool",
                        tone=Tone.WARN if (raw and key in {"kill_switch", "needs_reconciliation"}) else Tone.NEUTRAL,
                    )
                )
            continue
        value = _num(raw)
        if value is None:
            if raw is None:
                continue  # the route did not report this field at all
            out.append(Metric(key=key, label=label, value=None, format=fmt, unavailable_reason="not a number"))
            continue
        # A money string from the route (a Decimal on the wire) is shown exactly as sent;
        # the float is only for sorting and tone (hopefx-money-precision).
        exact = raw.strip()[:40] if fmt == "currency" and isinstance(raw, str) else None
        out.append(
            Metric(
                key=key,
                label=label,
                value=value,
                text=exact,
                format=fmt,
                unit=unit if fmt == "currency" else None,
                tone=_tone(value) if key in _SIGNED else Tone.NEUTRAL,
            )
        )
    return out


def _risk(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    unmeasured: dict[str, str] = {}
    if result.get("drawdown_measured") is False:
        unmeasured["max_drawdown"] = "fewer than two equity readings; drawdown is not measured"
    metrics = _metrics(result, _RISK_FIELDS, "USD", unmeasured)
    if not metrics:
        return None
    note = (
        "Isolated paper account"
        if result.get("isolated") is True
        else ("Shared venue account" if result.get("isolated") is False else None)
    )
    return UIDescriptor(
        id=_id("risk_status", index, read_at),
        component=ComponentId.METRIC_CARD,
        title="Account risk",
        provenance=_provenance(
            "risk_status",
            data,
            read_at,
            note=f"provider: {result['provider']}"[:400] if isinstance(result.get("provider"), str) else None,
        ),
        props={"metrics": [m.model_dump(mode="json") for m in metrics], "note": note},
        actions=_base_actions("risk_status"),
        drilldown=_drill("risk_status"),
    )


def _balance(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    currency = str(result.get("currency") or "")[:12] or None
    metrics = _metrics(result, _BALANCE_FIELDS, currency, {})
    if not metrics:
        return None
    source = result.get("source") if isinstance(result.get("source"), str) else None
    note = f"Figure source: {source}" if source else None
    if result.get("sources_agree") is False:
        note = (note + ". " if note else "") + "The wallet ledger and the account disagree; the page shows both."
    return UIDescriptor(
        id=_id("account_balance", index, read_at),
        component=ComponentId.METRIC_CARD,
        title="Account balance",
        provenance=_provenance("account_balance", data, read_at),
        props={"metrics": [m.model_dump(mode="json") for m in metrics], "note": note},
        actions=_base_actions("account_balance"),
        drilldown=_drill("account_balance"),
    )


# ── platform_status → StatusPanel ───────────────────────────────────────────

_STATE = {
    "healthy": "operational",
    "degraded": "degraded",
    "unhealthy": "down",
    "unknown": "unknown",
    "maintenance": "maintenance",
    "operational": "operational",
    "down": "down",
}


def _status(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    overall = _STATE.get(str(result.get("status") or "").lower(), "unknown")
    components = []
    raw = result.get("components") if isinstance(result.get("components"), dict) else {}
    for name, check in list(raw.items())[:60]:
        if not isinstance(check, dict):
            continue
        components.append(
            {
                "name": str(name).replace("_", " ")[:80],
                "state": _STATE.get(str(check.get("status") or "").lower(), "unknown"),
                "detail": str(check.get("message") or "")[:300] or None,
                "latency_ms": _num(check.get("response_time_ms")),
            }
        )
    uptime = _num(result.get("uptime_seconds"))
    metrics = (
        [Metric(key="uptime_seconds", label="Process uptime", value=uptime, format="duration_s")]
        if uptime is not None
        else []
    )
    counts = {s: sum(1 for c in components if c["state"] == s) for s in ("operational", "degraded", "down", "unknown")}
    headline = (
        (
            f"{counts['operational']} of {len(components)} components operational"
            + (f", {counts['degraded']} degraded" if counts["degraded"] else "")
            + (f", {counts['down']} down" if counts["down"] else "")
            + (f", {counts['unknown']} unknown" if counts["unknown"] else "")
        )
        if components
        else "No component checks were reported"
    )
    checked = result.get("checked_at") if isinstance(result.get("checked_at"), str) else None
    return UIDescriptor(
        id=_id("platform_status", index, read_at),
        component=ComponentId.STATUS_PANEL,
        title="Platform status",
        provenance=_provenance("platform_status", data, read_at, as_of=checked),
        props={
            "overall": overall,
            "headline": headline[:200],
            "components": components,
            "metrics": [m.model_dump(mode="json") for m in metrics],
        },
        actions=_base_actions("platform_status"),
        drilldown=_drill("platform_status"),
    )


# ── recent_incidents → DataTable ────────────────────────────────────────────


def _incidents(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    raw = result.get("incidents")
    if not isinstance(raw, list):
        return None
    rows = []
    for item in raw[:500]:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "date": str(item.get("date") or "")[:40] or None,
                "severity": str(item.get("severity") or "")[:40] or None,
                "title": str(item.get("title") or "")[:300] or None,
                "uptime_pct": _num(item.get("uptime_pct")),
                "resolved": item.get("resolved") if isinstance(item.get("resolved"), bool) else None,
            }
        )
    empty = "No incidents among the days that have an uptime measurement; unmeasured days are not counted as clean."
    return UIDescriptor(
        id=_id("recent_incidents", index, read_at),
        component=ComponentId.DATA_TABLE,
        title="Recent incidents",
        state=CardState.READY if rows else CardState.EMPTY,
        state_reason=None if rows else empty,
        provenance=_provenance("recent_incidents", data, read_at),
        props={
            "columns": [
                {"key": "date", "label": "Date", "format": "text"},
                {"key": "severity", "label": "Severity", "format": "text"},
                {"key": "title", "label": "What happened", "format": "text", "sortable": False},
                {"key": "uptime_pct", "label": "Uptime", "format": "percent"},
                {"key": "resolved", "label": "Resolved", "format": "bool"},
            ],
            "rows": rows,
            "total": int(result["total"]) if isinstance(result.get("total"), int) else len(rows),
            "empty_text": empty,
        },
        actions=_base_actions("recent_incidents"),
        drilldown=_drill("recent_incidents"),
    )


# ── internal_research → ReportViewer ────────────────────────────────────────


def _research(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    items = data.get("items")
    if not isinstance(items, list):
        return None
    sections = []
    for item in items[:20]:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        locator = item.get("locator")
        sections.append(
            {
                "heading": str(item["title"])[:200],
                "body": str(item.get("summary") or "No summary was supplied by the source.")[:4000],
                "citations": [
                    {
                        "label": str(item.get("source") or "unknown source")[:200],
                        "ref": str(locator)[:300] if locator else "no locator supplied (partial citation)",
                        "as_of": str(item.get("as_of"))[:40] if item.get("as_of") else None,
                    }
                ],
            }
        )
    freshness = str(data.get("freshness") or "unknown")
    query = str(data.get("query") or "")[:120] or None
    if not sections:
        return UIDescriptor(
            id=_id("internal_research", index, read_at),
            component=ComponentId.REPORT_VIEWER,
            title="Research",
            state=CardState.EMPTY,
            state_reason="Nothing in the platform's own sources matched this question.",
            provenance=_provenance("internal_research", data, read_at, as_of=data.get("retrieved_at")),
            props={
                "sections": [{"heading": "No matches", "body": "The bounded internal search returned no items."}],
                "scope": query,
            },
            actions=[Action(id=ActionId.OPEN_DRILLDOWN, label="Open Research")],
            drilldown=_drill("internal_research"),
        )
    return UIDescriptor(
        id=_id("internal_research", index, read_at),
        component=ComponentId.REPORT_VIEWER,
        title="Research",
        state=CardState.STALE if freshness == "stale" else CardState.READY,
        state_reason="The newest source item is older than the freshness window." if freshness == "stale" else None,
        provenance=_provenance(
            "internal_research",
            data,
            read_at,
            as_of=data.get("retrieved_at") if isinstance(data.get("retrieved_at"), str) else None,
            note=("partial: " + str(data.get("reason")))[:400] if data.get("partial") else None,
        ),
        props={"sections": sections, "scope": query},
        actions=_base_actions("internal_research"),
        drilldown=_drill("internal_research"),
    )


# ── trade_history → DataTable ───────────────────────────────────────────────


def _trades(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    raw = result.get("trades")
    if not isinstance(raw, list):
        return None
    rows = []
    for item in raw[:500]:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").lower()[:20] or None
        closed = status == "closed"
        rows.append(
            {
                "trade_id": str(item.get("trade_id") or item.get("id") or "")[:60] or None,
                "symbol": str(item.get("symbol") or "")[:20] or None,
                "side": str(item.get("side") or "")[:10] or None,
                "quantity": _num(item.get("quantity")),
                "entry_price": _num(item.get("entry_price")),
                "exit_price": _num(item.get("exit_price")),
                # The route sends 0.0 for a trade that is still open; that is
                # not a realised zero, so it is shown as absent.
                "realized_pnl": _num(item.get("realized_pnl")) if closed else None,
                "status": status,
                "opened_at": str(item.get("entry_time") or item.get("opened_at") or "")[:40] or None,
                "closed_at": (str(item.get("exit_time") or item.get("closed_at") or "")[:40] or None)
                if closed
                else None,
            }
        )
    empty = "No trades on record for this account."
    return UIDescriptor(
        id=_id("trade_history", index, read_at),
        component=ComponentId.DATA_TABLE,
        title="Your recent trades",
        state=CardState.READY if rows else CardState.EMPTY,
        state_reason=None if rows else empty,
        provenance=_provenance("trade_history", data, read_at),
        props={
            "columns": [
                {"key": "trade_id", "label": "Trade", "format": "text", "sortable": False},
                {"key": "symbol", "label": "Symbol", "format": "text"},
                {"key": "side", "label": "Side", "format": "text"},
                {"key": "quantity", "label": "Size", "format": "number"},
                {"key": "entry_price", "label": "Entry", "format": "number"},
                {"key": "exit_price", "label": "Exit", "format": "number"},
                {"key": "realized_pnl", "label": "Realised P&L", "format": "currency"},
                {"key": "status", "label": "Status", "format": "text"},
                {"key": "opened_at", "label": "Opened", "format": "datetime"},
                {"key": "closed_at", "label": "Closed", "format": "datetime"},
            ],
            "rows": rows,
            "total": int(result["count"]) if isinstance(result.get("count"), int) else len(rows),
            "empty_text": empty,
        },
        actions=_base_actions("trade_history"),
        drilldown=_drill("trade_history"),
    )


# ── equity_curve → ChartPanel (line) ────────────────────────────────────────


def _equity(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    raw = data.get("result")
    if not isinstance(raw, list):
        return None
    points: dict[int, float] = {}
    drawdowns: list[float] = []
    for item in raw[:5000]:
        if not isinstance(item, dict):
            continue
        t, v = _epoch(item.get("timestamp")), _num(item.get("equity"))
        if t is None or v is None:
            continue
        points[t] = float(v)  # the last reading in a second wins; times must be strictly increasing
        dd = _num(item.get("drawdown"))
        if dd is not None:
            drawdowns.append(float(dd))
    if not points:
        why = "No equity readings on record for this account yet."
        return UIDescriptor(
            id=_id("equity_curve", index, read_at),
            component=ComponentId.METRIC_CARD,
            title="Your equity curve",
            state=CardState.EMPTY,
            state_reason=why,
            provenance=_provenance("equity_curve", data, read_at),
            props={"metrics": [{"key": "last_equity", "label": "Equity", "value": None, "unavailable_reason": why}]},
            actions=_base_actions("equity_curve"),
            drilldown=_drill("equity_curve"),
        )
    ordered = sorted(points.items())
    last_t, last_v = ordered[-1]
    summary = [
        Metric(key="last_equity", label="Latest equity", value=last_v, format="currency", unit="USD"),
        Metric(key="first_equity", label="First reading", value=ordered[0][1], format="currency", unit="USD"),
        Metric(key="readings", label="Readings", value=len(ordered), format="integer"),
    ]
    if drawdowns:
        summary.append(
            Metric(
                key="max_drawdown", label="Max drawdown", value=round(abs(min(drawdowns)) * 100, 4), format="percent"
            )
        )
    warnings = []
    if len(ordered) == 1:
        warnings.append("One reading only: there is no curve yet.")
    as_of = datetime.fromtimestamp(last_t, tz=UTC).isoformat()
    return UIDescriptor(
        id=_id("equity_curve", index, read_at),
        component=ComponentId.CHART_PANEL,
        title="Your equity curve",
        provenance=_provenance("equity_curve", data, read_at, as_of=as_of),
        props={
            "series": [
                {"id": "equity", "label": "Equity", "kind": "line", "points": [{"t": t, "v": v} for t, v in ordered]}
            ],
            "summary": [m.model_dump(mode="json") for m in summary],
            "warnings": warnings,
            "synthetic": False,
        },
        actions=_base_actions("equity_curve"),
        drilldown=_drill("equity_curve"),
    )


# ── model_health → StatusPanel ──────────────────────────────────────────────

#: The serving pointer's state → a status-panel state. Anything not listed is "unknown".
_POINTER_STATE = {
    "promoted": "operational",
    "active": "operational",
    "serving": "operational",
    "candidate": "degraded",
    "shadow": "degraded",
    "quarantined": "degraded",
    "retired": "down",
    "absent": "down",
}


def _model_health(data: dict[str, Any], *, read_at: str, index: int) -> UIDescriptor | None:
    result = data.get("result") if isinstance(data.get("result"), dict) else {}
    if not result:
        return None
    overall = _STATE.get(str(result.get("status") or "").lower(), "unknown")
    model_id = str(result.get("model_id") or "")[:80] or None
    loaded = result.get("model_loaded")
    components: list[dict[str, Any]] = [
        {
            "name": "Inference engine",
            "state": overall,
            "detail": (
                (f"Model {model_id} loaded" if loaded is True else "No model loaded")
                if isinstance(loaded, bool)
                else "Load state not reported"
            ),
            "latency_ms": None,
        }
    ]
    serving = result.get("serving") if isinstance(result.get("serving"), dict) else {}
    messages: list[str] = []
    headline = f"Model {model_id}" if model_id else "No model is named"
    if serving:
        pointer = str(serving.get("pointer") or "")[:80] or None
        pointer_state = str(serving.get("pointer_state") or "").lower() or None
        components.append(
            {
                "name": "Serving pointer",
                "state": _POINTER_STATE.get(pointer_state or "", "unknown"),
                "detail": (
                    f"{pointer or 'none'}: {pointer_state or 'state not reported'}. " + str(serving.get("reason") or "")
                ).strip()[:300],
                "latency_ms": None,
            }
        )
        headline = f"Serving pointer {pointer or 'none'} is {pointer_state or 'in an unreported state'}"
        paper = serving.get("paper") if isinstance(serving.get("paper"), dict) else {}
        for key in ("label", "caveat"):
            text = paper.get(key)
            if isinstance(text, str) and text.strip():
                messages.append(text.strip()[:300])
        if serving.get("promoted") is None and "promoted" in serving:
            messages.append("No model version is promoted.")
    else:
        messages.append("The route reported no serving state.")
    metrics: list[Metric] = []
    accuracy = _num(result.get("oos_accuracy"))
    metrics.append(
        Metric(
            key="oos_accuracy",
            label="Recorded out-of-sample accuracy",
            value=None if accuracy is None else round(accuracy * 100, 4),
            format="percent",
            unavailable_reason=None if accuracy is not None else "not recorded for this model",
        )
    )
    trained = result.get("last_trained_at")
    metrics.append(
        Metric(
            key="last_trained_at",
            label="Last trained",
            text=str(trained)[:40] if isinstance(trained, str) and trained else None,
            format="datetime",
            unavailable_reason=None if isinstance(trained, str) and trained else "not recorded for this model",
        )
    )
    for key, label, fmt in (
        ("predict_count", "Predictions this process", "integer"),
        ("fallback_count", "Fallbacks this process", "integer"),
    ):
        value = _num(result.get(key))
        if value is not None:
            metrics.append(Metric(key=key, label=label, value=value, format=fmt))
    rate = _num(result.get("fallback_rate"))
    if rate is not None:
        metrics.append(Metric(key="fallback_rate", label="Fallback rate", value=round(rate * 100, 4), format="percent"))
    checked = result.get("checked_at") if isinstance(result.get("checked_at"), str) else None
    return UIDescriptor(
        id=_id("model_health", index, read_at),
        component=ComponentId.STATUS_PANEL,
        title="Prediction model",
        provenance=_provenance("model_health", data, read_at, as_of=checked),
        props={
            "overall": overall,
            "headline": headline[:200],
            "components": components,
            "metrics": [m.model_dump(mode="json") for m in metrics[:12]],
            "messages": messages[:20],
        },
        actions=_base_actions("model_health"),
        drilldown=_drill("model_health"),
    )


_BUILDERS: dict[str, Callable[..., UIDescriptor | None]] = {
    "market_chart": _chart,
    "risk_status": _risk,
    "account_balance": _balance,
    "platform_status": _status,
    "recent_incidents": _incidents,
    "internal_research": _research,
    "model_health": _model_health,
    "trade_history": _trades,
    "equity_curve": _equity,
}


def build(outcome: dict[str, Any], *, index: int = 0, read_at: str | None = None) -> dict[str, Any] | None:
    """One tool outcome → one validated descriptor (as JSON), or ``None`` for text only.

    Never raises: a builder or validation failure is logged and the chat
    falls back to text, which is what the owner spec asks for an invalid card.
    """
    if not isinstance(outcome, dict):
        return None
    tool = tool_name(outcome.get("tool", ""))
    if tool not in _BUILDERS:
        return None
    read_at = read_at or _now()
    data = outcome.get("data")
    try:
        if not outcome.get("ok") or not isinstance(data, dict) or data.get("available") is False:
            reason = outcome.get("error") or (data.get("reason") if isinstance(data, dict) else None)
            descriptor = unavailable(tool, str(reason or "no result"), data, read_at=read_at, index=index)
        else:
            descriptor = _BUILDERS[tool](data, read_at=read_at, index=index)
        return descriptor.model_dump(mode="json") if descriptor is not None else None
    except Exception as exc:  # pydantic ValidationError or a malformed result
        logger.warning("generative_ui: no card for %s (%s)", tool, type(exc).__name__)
        return None


def build_council_card(
    synthesis: dict[str, Any],
    *,
    title: str = "Council synthesis",
    read_at: str | None = None,
    index: int = 0,
) -> dict[str, Any]:
    """Build a validated ``STATUS_PANEL`` descriptor from a council synthesis dict."""
    ts = read_at or _now()
    readings = list(synthesis.get("readings") or [])
    disagreements = list(synthesis.get("disagreements") or [])
    overall = "degraded" if disagreements else ("operational" if readings else "unknown")
    headline = str(synthesis.get("summary") or f"{len(readings)} readings, {len(disagreements)} disagreements")[:200]
    components = [
        {
            "name": str(r.get("department") or r.get("action") or f"reading-{i}"),
            "state": "degraded" if str(r.get("stance", "")).lower() in {"concern", "block", "warn"} else "operational",
            "detail": str(r.get("summary") or r.get("stance") or "")[:200],
        }
        for i, r in enumerate(readings[:60])
        if isinstance(r, dict)
    ]
    metrics = [
        Metric(key="readings", label="Readings", value=len(readings), format="integer"),
        Metric(key="disagreements", label="Disagreements", value=len(disagreements), format="integer"),
    ]
    messages = [str(d)[:200] for d in disagreements[:20]]
    descriptor = UIDescriptor(
        id=_id("council_synthesis", index, ts),
        component=ComponentId.STATUS_PANEL,
        title=title[:120],
        provenance=Provenance(tool="council_synthesis", read_at=ts, endpoint="/api/ai-core/presence/orchestrate"),
        props={
            "overall": overall,
            "headline": headline,
            "components": components,
            "metrics": [m.model_dump(mode="json") for m in metrics],
            "messages": messages,
        },
        actions=[
            Action(id=ActionId.PIN_TO_WORKSPACE, label="Pin"),
            Action(id=ActionId.COPY_VALUES, label="Copy values"),
        ],
    )
    return descriptor.model_dump(mode="json")


def build_agent_roster_card(
    agents: list[dict[str, Any]],
    *,
    title: str = "Governed agent roster",
    read_at: str | None = None,
    index: int = 0,
) -> dict[str, Any]:
    """Build a validated ``DATA_TABLE`` descriptor from a list of governed agent dicts."""
    ts = read_at or _now()
    columns = [
        {"key": "agent_id", "label": "Agent", "format": "text"},
        {"key": "department", "label": "Department", "format": "text"},
        {"key": "role", "label": "Role", "format": "text"},
        {"key": "status", "label": "Status", "format": "text"},
        {"key": "tool_count", "label": "Tools", "format": "integer"},
    ]
    rows: list[dict[str, Any]] = []
    for a in agents[:500]:
        if not isinstance(a, dict):
            continue
        rows.append(
            {
                "agent_id": str(a.get("agent_id", "")),
                "department": str(a.get("department") or "—"),
                "role": str(a.get("role") or "—"),
                "status": str(a.get("status") or "unknown"),
                "tool_count": int(a.get("tool_count") or len(a.get("allowed_tools") or ())),
            }
        )
    descriptor = UIDescriptor(
        id=_id("agent_roster", index, ts),
        component=ComponentId.DATA_TABLE,
        title=title[:120],
        provenance=Provenance(tool="agent_roster", read_at=ts, endpoint="/api/ai-core/agents"),
        props={
            "columns": columns,
            "rows": rows,
            "filterable": True,
            "total": len(rows),
            "empty_text": "No governed agents registered.",
        },
        actions=[
            Action(id=ActionId.PIN_TO_WORKSPACE, label="Pin"),
            Action(id=ActionId.COPY_VALUES, label="Copy values"),
        ],
    )
    return descriptor.model_dump(mode="json")


__all__ = [
    "CHART_TIMEFRAMES",
    "TOOLS",
    "build",
    "build_agent_roster_card",
    "build_council_card",
    "tool_name",
    "unavailable",
]
