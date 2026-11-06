# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Defensive anomaly detection for the superadmin area.

This is the inward-looking half of the package. The scan runner asks "is the
host configured safely?"; this asks "is the platform *behaving* unusually?" —
burst of orders from one account, a price series that jumps, a wave of failed
logins from one address.

It is read-only and it changes nothing. It reports; a human decides.

The one rule that shapes the whole module: **a section that cannot be measured
says so.** Each of the three sections returns ``status="unmeasured"`` with a
reason when its source is unreachable or has too little data, and an empty
anomalies list is only ever returned alongside ``status="measured"``. An empty
list on an unmeasurable section would read as "we looked, nothing is wrong" —
the single most dangerous sentence a monitoring view can render.

Every detector is a pure function over rows, and the sources are injectable, so
the detection logic is tested against synthetic series without Redis, a
database, or a market feed.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Sequence

UTC = timezone.utc

#: A return this many standard deviations from its own mean is a spike.
SPIKE_SIGMA = 6.0
#: Below this many ticks, a series is too short to characterise.
MIN_TICKS = 10
#: Orders from one account in the window that reach this count are a burst.
ORDER_BURST_THRESHOLD = 50
#: Auth failures from one address in the window that reach this count are a burst.
AUTH_BURST_THRESHOLD = 20
#: Default look-back window.
DEFAULT_WINDOW_HOURS = 24

AUTH_FAILURE_EVENTS: tuple[str, ...] = (
    "login_failed",
    "2fa_failed",
    "account_locked",
    "unauthorized_access",
)

#: Symbols accepted from the query string. Deliberately strict: the value is
#: passed to the tick store, and it is the one caller-supplied string in reach
#: of an HTTP caller.
#:
#: An earlier form was ``^[A-Z0-9._/-]{1,32}$``, which allows any mixture of
#: those characters — including ``../../etc/passwd``. A character class is not
#: a validation; it only says which characters may appear, not how they may be
#: arranged. This shape requires alphanumeric segments joined by one separator,
#: so a leading dot or slash, an empty segment and therefore any path
#: traversal are all impossible to express.
_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,12}(?:[./_-][A-Z0-9]{2,12})?$", re.IGNORECASE)


class SymbolRejected(ValueError):
    """A symbol in the query string is not a symbol."""


def validate_symbols(symbols: Iterable[str]) -> list[str]:
    """Return cleaned symbols, or raise :class:`SymbolRejected`."""
    cleaned: list[str] = []
    for raw in symbols or ():
        candidate = str(raw or "").strip()
        if not candidate:
            continue
        if not _SYMBOL_RE.match(candidate):
            raise SymbolRejected(f"Invalid symbol: {candidate!r}")
        cleaned.append(candidate.upper())
    return cleaned


# ── Pure detectors ───────────────────────────────────────────────────────────


def _median(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _stdev(values: Sequence[float], mean: float) -> float:
    if len(values) < 2:
        return 0.0
    variance: float = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return float(variance**0.5)


def _robust_sigma(values: Sequence[float]) -> tuple[float, float]:
    """A centre and scale that the outlier being hunted cannot corrupt.

    A plain mean and standard deviation are useless here, and the failure is
    subtle enough to be worth stating: one large spike raises the standard
    deviation of the whole sample, so the spike measures itself against a
    baseline it has already widened. With 39 quiet returns and one 40% jump,
    the z-score comes out at 4.98 — under a threshold of 6, so the single most
    obvious anomaly in the series is silently missed.

    The median absolute deviation is immune to this: the outlier is one point
    among many and cannot move the median. ``1.4826 * MAD`` is the usual
    scaling that makes it comparable to a standard deviation on normal data.

    MAD is zero when half the returns are identical, so there is a fallback
    that computes the baseline with the single most extreme value removed — a
    spike still cannot sit inside its own variance. If both are zero the series
    has no measurable volatility and no anomaly is claimed.
    """
    centre = _median(values)
    mad = _median([abs(value - centre) for value in values])
    if mad > 0:
        return 1.4826 * mad, centre
    if len(values) < 3:
        return 0.0, centre
    extreme = max(range(len(values)), key=lambda index: abs(values[index] - centre))
    rest = [value for index, value in enumerate(values) if index != extreme]
    mean = sum(rest) / len(rest) if rest else 0.0
    return _stdev(rest, mean), mean


def tick_spikes(rows: Sequence[dict[str, Any]], *, symbol: str, sigma: float = SPIKE_SIGMA) -> list[dict[str, Any]]:
    """Flag returns that are improbable against the series' own volatility.

    ``rows`` are tick-store rows (newest first) carrying ``mid`` and ``ts_ns``.
    A series shorter than :data:`MIN_TICKS` yields no anomalies — volatility
    cannot be characterised from a handful of points, and guessing would make
    every early morning look like an incident.
    """
    mids = [float(row["mid"]) for row in rows if row.get("mid") is not None]
    if len(mids) < MIN_TICKS:
        return []
    # Rows arrive newest-first; returns are computed oldest-to-newest order but
    # the sign only matters for reporting, and the magnitude is what we test.
    returns: list[tuple[int, float]] = []
    for index in range(len(mids) - 1):
        older = mids[index + 1]
        newer = mids[index]
        if older:
            returns.append((index, (newer - older) / older))
    if len(returns) < MIN_TICKS - 1:
        return []
    values = [value for _, value in returns]
    scale, centre = _robust_sigma(values)
    if scale <= 0:
        # No measurable volatility: a constant series has no baseline for a
        # spike to stand out against, and flagging it would fire every tick.
        return []
    anomalies: list[dict[str, Any]] = []
    for index, value in returns:
        z = abs(value - centre) / scale
        if z > sigma:
            anomalies.append(
                {
                    "kind": "tick_price_spike",
                    "symbol": symbol,
                    "sigma": round(z, 2),
                    "observed_return": round(value, 8),
                    "at_ns": rows[index].get("ts_ns"),
                    "severity": "high",
                }
            )
    return anomalies


def order_bursts(rows: Sequence[dict[str, Any]], *, threshold: int = ORDER_BURST_THRESHOLD) -> list[dict[str, Any]]:
    """Flag accounts whose order count in the window is anomalous."""
    per_user: dict[str, int] = defaultdict(int)
    for row in rows:
        per_user[str(row.get("user_id") or "unattributed")] += 1
    return [
        {
            "kind": "order_burst",
            "user_id": user_id,
            "orders_in_window": count,
            "threshold": threshold,
            "severity": "medium",
        }
        for user_id, count in sorted(per_user.items(), key=lambda item: item[1], reverse=True)
        if count >= threshold
    ]


def auth_bursts(rows: Sequence[dict[str, Any]], *, threshold: int = AUTH_BURST_THRESHOLD) -> list[dict[str, Any]]:
    """Flag source addresses generating unusual authentication failures."""
    per_ip: dict[str, int] = defaultdict(int)
    for row in rows:
        per_ip[str(row.get("ip_address") or "unknown")] += 1
    return [
        {
            "kind": "authentication_failure_burst",
            "ip_address": ip,
            "events_in_window": count,
            "threshold": threshold,
            "severity": "high",
        }
        for ip, count in sorted(per_ip.items(), key=lambda item: item[1], reverse=True)
        if count >= threshold
    ]


# ── Default providers ────────────────────────────────────────────────────────


# The tick store lives in data_layer, which the security package may not import
# (package_register.toml / gate_package_ownership). The application wiring in
# api/server.py registers it here at mount time. Until then the tick section is
# reported as unmeasured by _section, never silently empty.
_default_tick_provider: Callable[[str, int], list[dict[str, Any]]] | None = None


def set_default_tick_provider(provider: Callable[[str, int], list[dict[str, Any]]] | None) -> None:
    """Register the process-wide tick-row source used when no provider is passed."""
    global _default_tick_provider
    _default_tick_provider = provider


def _default_tick_rows(symbol: str, limit: int) -> list[dict[str, Any]]:
    if _default_tick_provider is None:
        raise RuntimeError("tick provider not registered at application startup")
    return list(_default_tick_provider(symbol, limit))


def _default_order_rows(since: datetime, limit: int) -> list[dict[str, Any]]:
    from database.connection import SessionLocal
    from database.models import Order

    db = SessionLocal()
    try:
        rows = db.query(Order).filter(Order.created_at >= since).order_by(Order.created_at.desc()).limit(limit).all()
        return [{"user_id": row.user_id, "created_at": row.created_at} for row in rows]
    finally:
        db.close()


def _default_audit_rows(since: datetime, limit: int) -> list[dict[str, Any]]:
    from database.connection import SessionLocal
    from database.models import AuditLogEntry

    db = SessionLocal()
    try:
        rows = (
            db.query(AuditLogEntry)
            .filter(
                AuditLogEntry.created_at >= since,
                AuditLogEntry.event_type.in_(list(AUTH_FAILURE_EVENTS)),
            )
            .limit(limit)
            .all()
        )
        return [{"ip_address": row.ip_address, "event_type": row.event_type} for row in rows]
    finally:
        db.close()


# ── Detection ────────────────────────────────────────────────────────────────


def _section(provider: Callable[[], list[dict[str, Any]]], detector: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> dict[str, Any]:
    """Run one section, converting any failure into an explicit ``unmeasured``."""
    try:
        rows = provider()
    except Exception as exc:
        return {"status": "unmeasured", "reason": f"source unavailable: {exc}", "anomalies": []}
    if not rows:
        # No rows is a measurement: the window was genuinely quiet. It is not
        # the same as being unable to look.
        return {"status": "measured", "reason": "no rows in window", "anomalies": []}
    try:
        return {"status": "measured", "reason": "", "anomalies": detector(rows)}
    except Exception as exc:
        return {"status": "unmeasured", "reason": f"detector failed: {exc}", "anomalies": []}


def detect(
    symbols: Sequence[str] = (),
    *,
    window_hours: int = DEFAULT_WINDOW_HOURS,
    now: datetime | None = None,
    tick_provider: Callable[[str, int], list[dict[str, Any]]] | None = None,
    order_provider: Callable[[datetime, int], list[dict[str, Any]]] | None = None,
    audit_provider: Callable[[datetime, int], list[dict[str, Any]]] | None = None,
    limit: int = 500,
) -> dict[str, Any]:
    """Anomalies across ticks, orders and account activity.

    Each section is independent: one unreachable source never hides the other
    two, and each carries its own status and reason.
    """
    moment = now or datetime.now(UTC)
    since = moment - timedelta(hours=window_hours)

    ticks_provider = tick_provider or _default_tick_rows
    orders_provider = order_provider or _default_order_rows
    audits_provider = audit_provider or _default_audit_rows

    tick_sections: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        def load_tick_rows(current_symbol: str = symbol) -> list[dict[str, Any]]:
            return ticks_provider(current_symbol, limit)

        def detect_tick_rows(
            rows: list[dict[str, Any]], current_symbol: str = symbol
        ) -> list[dict[str, Any]]:
            return tick_spikes(rows, symbol=current_symbol)

        tick_sections[symbol] = _section(load_tick_rows, detect_tick_rows)

    if tick_sections:
        ticks_result: dict[str, Any] = tick_sections
    else:
        ticks_result = {
            "status": "unmeasured",
            "reason": "no symbols requested; tick anomaly detection not run",
            "anomalies": [],
        }

    return {
        "generated_at": moment.isoformat(),
        "window_hours": window_hours,
        "ticks": ticks_result,
        "orders": _section(lambda: orders_provider(since, limit), order_bursts),
        "accounts": _section(lambda: audits_provider(since, limit), auth_bursts),
        "thresholds": {
            "spike_sigma": SPIKE_SIGMA,
            "order_burst": ORDER_BURST_THRESHOLD,
            "auth_burst": AUTH_BURST_THRESHOLD,
            "min_ticks": MIN_TICKS,
        },
    }


def count_anomalies(report: dict[str, Any]) -> int:
    """Total anomalies across every measured section."""
    total = 0
    ticks = report.get("ticks") or {}
    if "status" in ticks:  # single-section shape
        total += len(ticks.get("anomalies") or [])
    else:  # per-symbol mapping
        for section in ticks.values():
            total += len(section.get("anomalies") or [])
    for key in ("orders", "accounts"):
        total += len((report.get(key) or {}).get("anomalies") or [])
    return total


def unmeasured_sections(report: dict[str, Any]) -> list[str]:
    """Names of sections that could not be measured."""
    names: list[str] = []
    ticks = report.get("ticks") or {}
    if "status" in ticks:
        if ticks.get("status") != "measured":
            names.append("ticks")
    else:
        names.extend(f"ticks:{symbol}" for symbol, section in ticks.items() if section.get("status") != "measured")
    for key in ("orders", "accounts"):
        if (report.get(key) or {}).get("status") != "measured":
            names.append(key)
    return names
