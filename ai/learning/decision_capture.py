# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Production writer of ``StoredDecision`` rows for the learning loop.

Until this module the outcome resolver (``ai/learning/outcomes.py``), the
datasets (``ml/loop/datasets.py``) and the promotion desk had no production
input: nothing recorded what the live signal engine decided. This captures one
row per COMPONENT per signal-engine decision, all sharing one ``decided_at`` so
the dataset builder can use every other component's P(up) as a ``peer:``
feature:

* ``ml_model``       — the quality-gated model's P(up) (absent when refused)
* ``strategy_brain`` — the consensus direction (no P(up))
* ``signal_engine``  — the final decision: direction, P(up), score/grade, and
  the action actually taken (``executed`` / ``refused:<reason>`` /
  ``failed:<reason>``) — refusals are captured, not dropped.

It also records a PRICE MARK (symbol, ts, close) per decision. The resolver's
bar source over captured marks returns only marks strictly after a decision and
at or before its horizon end (``OutcomeResolver`` re-filters anyway), so a
label is built from prices observed later by the same engine — no look-ahead,
no external feed.

Storage: one stdlib SQLite file, append-only (no UPDATE/DELETE statements
exist here), every read names its tenant. Capture is called AFTER the trading
decision returned (``core.signal_engine._execute_and_capture``) and its caller
swallows and ERROR-logs any failure: it can never block or change trading.
Places no order and imports nothing from trading, risk or execution.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ai.learning.outcomes import (
    Bar,
    OutcomeLedger,
    OutcomeResolver,
    StoredDecision,
    resolve_all,
)

UTC = timezone.utc
PRODUCER = "signal_engine"
DEFAULT_TENANT = "platform"
DEFAULT_DB = "data/lineage/loop/captured_decisions.sqlite"
_NEUTRAL = 0.5
DEFAULT_OUTCOMES = "data/lineage/loop/outcomes.jsonl"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS captured_decisions (
    tenant_id TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    producer TEXT NOT NULL,
    component_name TEXT NOT NULL,
    component_kind TEXT NOT NULL,
    symbol TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    horizon_s REAL NOT NULL,
    direction INTEGER NOT NULL,
    p_up REAL,
    features TEXT NOT NULL,
    action TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, decision_id)
);
CREATE INDEX IF NOT EXISTS ix_capdec_tenant ON captured_decisions (tenant_id, decided_at);
CREATE TABLE IF NOT EXISTS price_marks (
    symbol TEXT NOT NULL,
    ts TEXT NOT NULL,
    close REAL NOT NULL,
    PRIMARY KEY (symbol, ts)
);
CREATE TABLE IF NOT EXISTS learning_cycles (
    tenant_id TEXT NOT NULL,
    ran_at TEXT NOT NULL,
    summary TEXT NOT NULL
);
"""


def _enabled() -> bool:
    return os.getenv("LEARNING_CAPTURE_ENABLED", "true").strip().lower() in ("1", "true", "yes")


def default_tenant() -> str:
    return os.getenv("LEARNING_CAPTURE_TENANT", DEFAULT_TENANT).strip() or DEFAULT_TENANT


def default_horizon() -> timedelta:
    return timedelta(seconds=float(os.getenv("LEARNING_CAPTURE_HORIZON_S", "3600")))


class DecisionCaptureStore:
    """Append-only, tenant-scoped SQLite store of captured decisions and marks."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as con:
            con.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=1.0)
        con.execute("PRAGMA journal_mode=WAL")
        return con

    # ── writes (INSERT only) ────────────────────────────────────────────────
    def append(
        self,
        decisions: Sequence[StoredDecision],
        *,
        action: str,
        mark: tuple[str, datetime, float] | None = None,
        event_id: str | None = None,
    ) -> str:
        event = event_id or uuid.uuid4().hex
        now = datetime.now(UTC).isoformat()
        rows = [
            (
                d.tenant_id,
                d.decision_id,
                event,
                d.producer,
                d.component_name,
                d.component_kind,
                d.symbol,
                d.decided_at.isoformat(),
                d.horizon.total_seconds(),
                d.direction,
                d.p_up,
                json.dumps(dict(d.features), sort_keys=True),
                action,
                now,
            )
            for d in decisions
        ]
        with self._lock, self._connect() as con:
            con.executemany("INSERT INTO captured_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            if mark is not None:
                sym, ts, close = mark
                con.execute(
                    "INSERT OR IGNORE INTO price_marks VALUES (?,?,?)",
                    (sym, ts.astimezone(UTC).isoformat(), float(close)),
                )
        return event

    def record_cycle(self, tenant_id: str, summary: Mapping[str, Any], *, ran_at: datetime | None = None) -> None:
        with self._lock, self._connect() as con:
            con.execute(
                "INSERT INTO learning_cycles VALUES (?,?,?)",
                (tenant_id, (ran_at or datetime.now(UTC)).isoformat(), json.dumps(dict(summary), default=str)),
            )

    # ── reads (tenant named) ────────────────────────────────────────────────
    def decisions(self, tenant_id: str) -> list[StoredDecision]:
        if not str(tenant_id).strip():
            raise ValueError("tenant_id is required")
        with self._connect() as con:
            cur = con.execute(
                "SELECT tenant_id, decision_id, producer, component_name, component_kind, symbol, decided_at,"
                " horizon_s, direction, p_up, features FROM captured_decisions WHERE tenant_id = ?"
                " ORDER BY decided_at, decision_id",
                (tenant_id,),
            )
            return [
                StoredDecision(
                    tenant_id=r[0],
                    decision_id=r[1],
                    producer=r[2],
                    component_name=r[3],
                    component_kind=r[4],
                    symbol=r[5],
                    decided_at=datetime.fromisoformat(r[6]),
                    horizon=timedelta(seconds=r[7]),
                    direction=int(r[8]),
                    p_up=r[9],
                    features=json.loads(r[10]),
                )
                for r in cur.fetchall()
            ]

    def actions(self, tenant_id: str) -> dict[str, int]:
        with self._connect() as con:
            cur = con.execute(
                "SELECT action, COUNT(DISTINCT event_id) FROM captured_decisions WHERE tenant_id = ? GROUP BY action",
                (tenant_id,),
            )
            return {a: int(n) for a, n in cur.fetchall()}

    def bars(self, symbol: str, start: datetime, end: datetime) -> list[Bar]:
        """BarSource over captured marks in ``(start, end]``."""
        with self._connect() as con:
            cur = con.execute(
                "SELECT ts, close FROM price_marks WHERE symbol = ? AND ts > ? AND ts <= ? ORDER BY ts",
                (symbol, start.astimezone(UTC).isoformat(), end.astimezone(UTC).isoformat()),
            )
            return [Bar(datetime.fromisoformat(t), c) for t, c in cur.fetchall()]

    def last_cycle(self, tenant_id: str) -> tuple[str, dict[str, Any]] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT ran_at, summary FROM learning_cycles WHERE tenant_id = ? ORDER BY ran_at DESC LIMIT 1",
                (tenant_id,),
            ).fetchone()
        return (row[0], json.loads(row[1])) if row else None


_STORE: DecisionCaptureStore | None = None
_STORE_LOCK = threading.Lock()


def get_capture_store() -> DecisionCaptureStore:
    global _STORE
    path = Path(os.getenv("LEARNING_CAPTURE_DB", DEFAULT_DB))
    with _STORE_LOCK:
        if _STORE is None or _STORE.path != path:
            _STORE = DecisionCaptureStore(path)
        return _STORE


def _sign(direction: Any) -> int:
    d = str(direction or "").upper()
    return 1 if d in ("BUY", "LONG", "UP") else -1 if d in ("SELL", "SHORT", "DOWN") else 0


def _finite01(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if 0.0 <= v <= 1.0 else None


def build_signal_decisions(
    payload: Mapping[str, Any],
    *,
    tenant_id: str,
    decided_at: datetime,
    horizon: timedelta,
    event_id: str,
) -> list[StoredDecision]:
    """One StoredDecision per component, all at the same instant."""
    symbol = str(payload.get("symbol") or "").upper()
    p_up = _finite01(payload.get("probability"))
    final_dir = _sign(payload.get("direction"))
    score = _finite01(payload.get("signal_strength_score"))
    conf = _finite01(payload.get("confidence"))
    common: dict[str, Any] = {
        "tenant_id": tenant_id,
        "producer": PRODUCER,
        "symbol": symbol,
        "decided_at": decided_at,
        "horizon": horizon,
    }
    out = [
        StoredDecision(
            decision_id=f"{event_id}:strategy_brain",
            component_name="strategy_brain",
            component_kind="strategy",
            direction=final_dir,
            p_up=None,
            features={"confidence": conf} if conf is not None else {},
            **common,
        )
    ]
    if p_up is not None:
        out.append(
            StoredDecision(
                decision_id=f"{event_id}:ml_model",
                component_name="ml_model",
                component_kind="ml",
                direction=1 if p_up > _NEUTRAL else -1 if p_up < _NEUTRAL else 0,
                p_up=p_up,
                **common,
            )
        )
    feats = {k: v for k, v in (("signal_strength_score", score), ("confidence", conf)) if v is not None}
    out.append(
        StoredDecision(
            decision_id=f"{event_id}:signal_engine",
            component_name="signal_engine",
            component_kind="final",
            direction=final_dir,
            p_up=p_up,
            features=feats,
            **common,
        )
    )
    return out


def capture_signal_decision(
    payload: Mapping[str, Any],
    action: str,
    *,
    data: Mapping[str, Any] | None = None,
    store: DecisionCaptureStore | None = None,
    tenant_id: str | None = None,
    now: datetime | None = None,
) -> str | None:
    """Record one signal-engine decision (executed OR refused). Returns its event id."""
    if not _enabled():
        return None
    store = store or get_capture_store()
    tenant = tenant_id or default_tenant()
    decided_at = (now or datetime.now(UTC)).astimezone(UTC)
    event = uuid.uuid4().hex
    rows = build_signal_decisions(
        payload, tenant_id=tenant, decided_at=decided_at, horizon=default_horizon(), event_id=event
    )
    mark = None
    close = (data or {}).get("close", payload.get("entry_price"))
    try:
        if close is not None and float(close) > 0:
            mark = (rows[0].symbol, decided_at, float(close))
    except (TypeError, ValueError):
        mark = None
    return store.append(rows, action=str(action or "unknown"), mark=mark, event_id=event)


def run_resolve_cycle(
    store: DecisionCaptureStore,
    *,
    tenant_id: str,
    ledger: OutcomeLedger,
    verifier: str = "outcome-resolver",
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Resolve captured decisions whose horizon has passed; record the cycle.

    Never trains, approves or promotes.
    """
    resolver = OutcomeResolver(
        verifier=verifier, bars=store.bars, clock=clock or (lambda: datetime.now(UTC))
    )
    decisions = store.decisions(tenant_id)
    rep = resolve_all(resolver, ledger, decisions)
    summary = {
        "captured": len(decisions),
        "resolved_now": len(rep.resolved),
        "pending": len(rep.pending),
        "refused": len(rep.refused),
        "labelled_total": len(ledger.labelled(tenant_id)),
    }
    store.record_cycle(tenant_id, summary, ran_at=clock() if clock else None)
    return summary


def learning_loop_status(
    tenant_id: str | None = None,
    *,
    store: DecisionCaptureStore | None = None,
) -> dict[str, Any] | None:
    """Real counts for the presence endpoint; ``None`` when nothing was captured."""
    tenant = tenant_id or default_tenant()
    store = store or get_capture_store()
    decisions = store.decisions(tenant)
    if not decisions:
        return None
    last = store.last_cycle(tenant)
    events = len({d.decision_id.split(":", 1)[0] for d in decisions})
    return {
        "tenant": tenant,
        "decisions_captured": events,
        "component_rows": len(decisions),
        "actions": store.actions(tenant),
        "resolved": (last[1].get("labelled_total") if last else 0),
        "pending": (last[1].get("pending") if last else None),
        "last_cycle_at": last[0] if last else None,
        "latest_decision_at": decisions[-1].decided_at.isoformat(),
    }
