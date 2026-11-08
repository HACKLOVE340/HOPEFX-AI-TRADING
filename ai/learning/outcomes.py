# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Outcome resolver: label stored decisions with what the market then did (WP-2).

A decision a component made at ``decided_at`` with a ``horizon`` is labelled
only once ``decided_at + horizon`` has passed, and only from bars timestamped
STRICTLY AFTER ``decided_at`` and AT OR BEFORE the horizon end. Bars at or
before the decision, and bars after the horizon, are never read, so a label
cannot carry information the decision could not have had (no look-ahead) nor
information from after the horizon it was scored on.

* The verifier (the identity that resolves) must differ from the producer.
* Resolution is idempotent: resolving the same decision again returns the
  stored record; a resolution that disagrees with the stored one is refused.
* Everything is tenant-scoped: a ledger read names its tenant.

Places no order and imports nothing from trading, risk or execution.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc

#: A bar source returns the bars for ``symbol`` in ``(start, end]``. The
#: resolver re-filters whatever it is given, so a sloppy source cannot leak.
BarSource = Callable[[str, datetime, datetime], Sequence["Bar"]]

#: An entry bar and an exit bar.
_MIN_BARS = 2


class OutcomeError(ValueError):
    """A decision cannot be labelled as asked (refused, not deferred)."""


def _aware(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise OutcomeError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(_canon(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Bar:
    ts: datetime
    close: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "ts", _aware(self.ts, "bar.ts"))
        if not isinstance(self.close, (int, float)) or not math.isfinite(self.close) or self.close <= 0:
            raise OutcomeError(f"bar close must be a positive finite number, got {self.close!r}")


@dataclass(frozen=True)
class StoredDecision:
    """What a component said, when, and about which horizon."""

    tenant_id: str
    decision_id: str
    producer: str
    component_name: str
    component_kind: str
    symbol: str
    decided_at: datetime
    horizon: timedelta
    direction: int  # +1 long / -1 short / 0 abstain
    p_up: float | None = None
    features: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("tenant_id", "decision_id", "producer", "component_name", "component_kind", "symbol"):
            if not str(getattr(self, name) or "").strip():
                raise OutcomeError(f"{name} is required")
        object.__setattr__(self, "decided_at", _aware(self.decided_at, "decided_at"))
        if not isinstance(self.horizon, timedelta) or self.horizon <= timedelta(0):
            raise OutcomeError("horizon must be a positive timedelta")
        if self.direction not in (-1, 0, 1):
            raise OutcomeError("direction must be -1, 0 or +1")
        if self.p_up is not None and not (0.0 <= float(self.p_up) <= 1.0):
            raise OutcomeError("p_up must be in [0, 1]")
        object.__setattr__(self, "features", {str(k): float(v) for k, v in dict(self.features).items()})

    @property
    def horizon_end(self) -> datetime:
        return self.decided_at + self.horizon


@dataclass(frozen=True)
class ResolvedOutcome:
    """A verified label. ``record_sha256`` binds every field below it."""

    tenant_id: str
    decision_id: str
    producer: str
    verifier: str
    component_name: str
    component_kind: str
    symbol: str
    decided_at: datetime
    horizon_end: datetime
    direction: int
    p_up: float | None
    features: Mapping[str, float]
    entry_ts: datetime
    entry_price: float
    exit_ts: datetime
    exit_price: float
    forward_return: float
    label: str  # "up" | "down" | "flat"
    correct: bool | None  # None when the component abstained
    bars_sha256: str
    record_sha256: str = ""

    def payload(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("record_sha256", None)
        d["features"] = dict(self.features)
        return d

    def as_dict(self) -> dict[str, Any]:
        return self.payload() | {"record_sha256": self.record_sha256}


@dataclass(frozen=True)
class Pending:
    decision_id: str
    reason: str


class OutcomeResolver:
    """Resolve decisions against bars, as a verifier who is not the producer."""

    def __init__(
        self,
        *,
        verifier: str,
        bars: BarSource,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        flat_band: float = 0.0,
    ) -> None:
        if not verifier.strip():
            raise OutcomeError("verifier is required")
        if flat_band < 0:
            raise OutcomeError("flat_band must be >= 0")
        self.verifier = verifier
        self._bars = bars
        self._clock = clock
        self.flat_band = float(flat_band)

    def resolve(self, decision: StoredDecision) -> ResolvedOutcome | Pending:
        if decision.producer.strip().lower() == self.verifier.strip().lower():
            raise OutcomeError("the verifier must differ from the producer of the decision")
        now = _aware(self._clock(), "clock()")
        end = decision.horizon_end
        if now < end:
            return Pending(decision.decision_id, f"horizon ends {end.isoformat()}; now {now.isoformat()}")
        # Re-filter: only (decided_at, horizon_end], and never beyond now.
        window = sorted(
            (b for b in self._bars(decision.symbol, decision.decided_at, end) if decision.decided_at < b.ts <= end),
            key=lambda b: b.ts,
        )
        if len(window) < _MIN_BARS:
            return Pending(
                decision.decision_id, f"fewer than two bars after the decision and within the horizon ({len(window)})"
            )
        entry, exit_ = window[0], window[-1]
        ret = exit_.close / entry.close - 1.0
        label = "flat" if abs(ret) <= self.flat_band else ("up" if ret > 0 else "down")
        correct: bool | None
        if decision.direction == 0:
            correct = None
        else:
            correct = (label == "up" and decision.direction > 0) or (label == "down" and decision.direction < 0)
        bars_hash = sha256_json([[b.ts.isoformat(), b.close] for b in window])
        out = ResolvedOutcome(
            tenant_id=decision.tenant_id,
            decision_id=decision.decision_id,
            producer=decision.producer,
            verifier=self.verifier,
            component_name=decision.component_name,
            component_kind=decision.component_kind,
            symbol=decision.symbol,
            decided_at=decision.decided_at,
            horizon_end=end,
            direction=decision.direction,
            p_up=decision.p_up,
            features=dict(decision.features),
            entry_ts=entry.ts,
            entry_price=float(entry.close),
            exit_ts=exit_.ts,
            exit_price=float(exit_.close),
            forward_return=round(ret, 12),
            label=label,
            correct=correct,
            bars_sha256=bars_hash,
        )
        return ResolvedOutcome(**{**out.payload(), "record_sha256": sha256_json(out.payload())})


class OutcomeLedger:
    """Tenant-scoped, idempotent store of resolved outcomes (optional JSONL file)."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._rows: dict[tuple[str, str], ResolvedOutcome] = {}
        if self.path is not None and self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = _from_dict(json.loads(line))
                    self._rows[(rec.tenant_id, rec.decision_id)] = rec

    def record(self, outcome: ResolvedOutcome) -> ResolvedOutcome:
        if outcome.record_sha256 != sha256_json(outcome.payload()):
            raise OutcomeError("outcome record hash does not match its fields")
        key = (outcome.tenant_id, outcome.decision_id)
        existing = self._rows.get(key)
        if existing is not None:
            if existing.label != outcome.label or existing.bars_sha256 != outcome.bars_sha256:
                raise OutcomeError(
                    f"decision {outcome.decision_id!r} is already resolved differently; refusing to relabel"
                )
            return existing
        self._rows[key] = outcome
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(_canon(outcome.as_dict()) + "\n")
        return outcome

    def get(self, tenant_id: str, decision_id: str) -> ResolvedOutcome | None:
        return self._rows.get((tenant_id, decision_id))

    def labelled(self, tenant_id: str) -> list[ResolvedOutcome]:
        if not tenant_id.strip():
            raise OutcomeError("tenant_id is required")
        return sorted(
            (r for (t, _), r in self._rows.items() if t == tenant_id), key=lambda r: (r.decided_at, r.decision_id)
        )


def _from_dict(d: Mapping[str, Any]) -> ResolvedOutcome:
    vals = dict(d)
    for k in ("decided_at", "horizon_end", "entry_ts", "exit_ts"):
        vals[k] = datetime.fromisoformat(str(vals[k]))
    return ResolvedOutcome(**vals)


@dataclass
class ResolutionReport:
    resolved: list[ResolvedOutcome] = field(default_factory=list)
    pending: list[Pending] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)


def resolve_all(
    resolver: OutcomeResolver, ledger: OutcomeLedger, decisions: Iterable[StoredDecision]
) -> ResolutionReport:
    report = ResolutionReport()
    for d in decisions:
        try:
            res = resolver.resolve(d)
            if isinstance(res, Pending):
                report.pending.append(res)
            else:
                report.resolved.append(ledger.record(res))
        except OutcomeError as exc:
            report.refused.append((d.decision_id, str(exc)))
    return report


def bars_from_series(series: Sequence[Bar]) -> BarSource:
    """A BarSource over an in-memory series (any symbol)."""
    ordered = sorted(series, key=lambda b: b.ts)

    def source(_symbol: str, start: datetime, end: datetime) -> list[Bar]:
        return [b for b in ordered if start < b.ts <= end]

    return source
