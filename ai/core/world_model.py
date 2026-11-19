"""
HOPEFX AI Operating System — World Model (§X)

An internal model of the environment the system operates in:

- Market state: price, regime, volatility, liquidity conditions
- Operational state: services, data freshness, model versions
- Capability state: what the system knows it can and cannot do
- Assumption tracking: beliefs that must be re-validated
- Prediction and expectation management

The world model never asserts certainty it does not have. Every belief
carries a confidence and a freshness timestamp. Stale beliefs are
flagged, not silently trusted.

Extends ai/core/semantic_retrieval.py and ai/core/operational_intelligence.py.
"""

from __future__ import annotations

import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class BeliefKind(str, Enum):
    MARKET = "market"
    OPERATIONAL = "operational"
    CAPABILITY = "capability"
    ASSUMPTION = "assumption"
    CONSTRAINT = "constraint"


class Freshness(str, Enum):
    FRESH = "fresh"          # within expected update window
    AGING = "aging"          # approaching staleness
    STALE = "stale"          # beyond useful window
    UNKNOWN = "unknown"


@dataclass
class Belief:
    """A single stateful belief about the world."""

    belief_id: str
    kind: BeliefKind
    subject: str
    value: Any
    confidence: float = 0.5
    source: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0
    max_age_seconds: float = 3600.0
    evidence: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        now = time.time()
        if self.created_at == 0.0:
            self.created_at = now
        if self.updated_at == 0.0:
            self.updated_at = now

    @property
    def age_seconds(self) -> float:
        return time.time() - self.updated_at

    @property
    def freshness(self) -> Freshness:
        age = self.age_seconds
        if age <= self.max_age_seconds * 0.5:
            return Freshness.FRESH
        if age <= self.max_age_seconds:
            return Freshness.AGING
        return Freshness.STALE

    @property
    def is_stale(self) -> bool:
        return self.freshness == Freshness.STALE

    def update(self, value: Any, confidence: float | None = None,
               source: str = "", evidence: str = "") -> None:
        """Refresh this belief with new information."""
        self.value = value
        if confidence is not None:
            self.confidence = max(0.0, min(1.0, confidence))
        if source:
            self.source = source
        if evidence:
            self.evidence.append(evidence)
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "belief_id": self.belief_id,
            "kind": self.kind.value,
            "subject": self.subject,
            "value": self.value,
            "confidence": round(self.confidence, 3),
            "freshness": self.freshness.value,
            "age_seconds": round(self.age_seconds, 1),
            "source": self.source,
        }


@dataclass
class MarketSnapshot:
    """A point-in-time market observation."""

    symbol: str
    price: float
    regime: str = "unknown"  # trending_up, trending_down, ranging, volatile, unknown
    volatility: float = 0.0
    liquidity: str = "unknown"
    captured_at: float = 0.0
    is_synthetic: bool = False
    source: str = ""

    def __post_init__(self) -> None:
        if self.captured_at == 0.0:
            self.captured_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "price": self.price,
            "regime": self.regime,
            "volatility": round(self.volatility, 4),
            "liquidity": self.liquidity,
            "is_synthetic": self.is_synthetic,
            "source": self.source,
            "age_seconds": round(time.time() - self.captured_at, 1),
        }


@dataclass
class CapabilityState:
    """What the system knows it can and cannot currently do."""

    name: str
    available: bool
    confidence: float = 1.0
    constraints: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "confidence": round(self.confidence, 3),
            "constraints": self.constraints,
        }


class WorldModel:
    """
    Maintains the system's internal model of its environment.

    Usage:
        wm = WorldModel()
        wm.set_market(symbol="XAUUSD", price=2650.0, regime="trending_up")
        wm.set_capability("live_trading", available=False,
                          constraints=["owner approval required"])
        wm.observe("position_count", 0, kind=BeliefKind.OPERATIONAL)
        print(wm.stale_beliefs())     # what must be re-validated
        print(wm.summary())           # current understanding
    """

    def __init__(self) -> None:
        self._beliefs: dict[str, Belief] = {}
        self._market: dict[str, MarketSnapshot] = {}
        self._capabilities: dict[str, CapabilityState] = {}

    # ── Beliefs ───────────────────────────────────────────────────────

    def observe(
        self,
        subject: str,
        value: Any,
        kind: BeliefKind = BeliefKind.OPERATIONAL,
        confidence: float = 0.8,
        source: str = "",
        max_age_seconds: float = 3600.0,
        evidence: str = "",
    ) -> Belief:
        """Record or refresh an observation about the world."""
        existing = self._beliefs.get(subject)
        if existing is not None and existing.kind == kind:
            existing.value = value
            existing.confidence = max(0.0, min(1.0, confidence))
            existing.updated_at = time.time()
            if source:
                existing.source = source
            if evidence:
                existing.evidence.append(evidence)
            return existing

        belief = Belief(
            belief_id=f"belief_{subject}",
            kind=kind,
            subject=subject,
            value=value,
            confidence=confidence,
            source=source,
            max_age_seconds=max_age_seconds,
            evidence=[evidence] if evidence else [],
        )
        self._beliefs[subject] = belief
        return belief

    def assume(
        self,
        subject: str,
        value: Any,
        confidence: float = 0.5,
        max_age_seconds: float = 900.0,
    ) -> Belief:
        """Record an assumption that must be re-validated."""
        return self.observe(
            subject=subject,
            value=value,
            kind=BeliefKind.ASSUMPTION,
            confidence=confidence,
            source="assumption",
            max_age_seconds=max_age_seconds,
        )

    def belief(self, subject: str) -> Belief | None:
        return self._beliefs.get(subject)

    def beliefs(self, kind: BeliefKind | None = None) -> list[Belief]:
        values = list(self._beliefs.values())
        if kind:
            values = [b for b in values if b.kind == kind]
        return values

    def stale_beliefs(self) -> list[Belief]:
        """Beliefs that have exceeded their useful lifetime."""
        return [b for b in self._beliefs.values() if b.is_stale]

    def low_confidence_beliefs(self, threshold: float = 0.5) -> list[Belief]:
        return [b for b in self._beliefs.values() if b.confidence < threshold]

    def invalidate(self, subject: str) -> bool:
        """Explicitly invalidate a belief (it is no longer trusted)."""
        return self._beliefs.pop(subject, None) is not None

    # ── Market state ──────────────────────────────────────────────────

    def set_market(
        self,
        symbol: str,
        price: float,
        regime: str = "unknown",
        volatility: float = 0.0,
        liquidity: str = "unknown",
        is_synthetic: bool = False,
        source: str = "",
    ) -> MarketSnapshot:
        """Record a market observation."""
        snap = MarketSnapshot(
            symbol=symbol,
            price=price,
            regime=regime,
            volatility=volatility,
            liquidity=liquidity,
            is_synthetic=is_synthetic,
            source=source,
        )
        self._market[symbol] = snap
        return snap

    def market(self, symbol: str) -> MarketSnapshot | None:
        return self._market.get(symbol)

    def market_snapshot(self) -> dict[str, dict[str, Any]]:
        return {s: m.to_dict() for s, m in self._market.items()}

    def synthetic_markets(self) -> list[MarketSnapshot]:
        """Markets currently backed by synthetic data — critical to flag."""
        return [m for m in self._market.values() if m.is_synthetic]

    # ── Capabilities ──────────────────────────────────────────────────

    def set_capability(
        self,
        name: str,
        available: bool,
        confidence: float = 1.0,
        constraints: list[str] | None = None,
        notes: str = "",
    ) -> CapabilityState:
        """Record what the system can and cannot currently do."""
        cap = CapabilityState(
            name=name,
            available=available,
            confidence=confidence,
            constraints=constraints or [],
            notes=notes,
        )
        self._capabilities[name] = cap
        return cap

    def can(self, name: str) -> bool:
        """Check whether a capability is currently available."""
        cap = self._capabilities.get(name)
        return bool(cap and cap.available)

    def capability(self, name: str) -> CapabilityState | None:
        return self._capabilities.get(name)

    def capabilities(self) -> list[CapabilityState]:
        return list(self._capabilities.values())

    def unavailable_capabilities(self) -> list[CapabilityState]:
        return [c for c in self._capabilities.values() if not c.available]

    # ── Summary ───────────────────────────────────────────────────────

    def summary(self) -> dict[str, Any]:
        """Summarise the current world model."""
        return {
            "beliefs": len(self._beliefs),
            "stale_beliefs": len(self.stale_beliefs()),
            "low_confidence_beliefs": len(self.low_confidence_beliefs()),
            "assumptions": len([b for b in self._beliefs.values()
                                if b.kind == BeliefKind.ASSUMPTION]),
            "markets": len(self._market),
            "synthetic_markets": len(self.synthetic_markets()),
            "capabilities": len(self._capabilities),
            "unavailable_capabilities": [
                c.name for c in self.unavailable_capabilities()
            ],
            "needs_revalidation": [b.subject for b in self.stale_beliefs()],
        }

    def consistency_check(self) -> list[str]:
        """Detect internal inconsistencies that must be surfaced."""
        issues: list[str] = []

        if self.synthetic_markets():
            symbols = ", ".join(m.symbol for m in self.synthetic_markets())
            issues.append(f"Synthetic market data in use for: {symbols}")

        for b in self.stale_beliefs():
            issues.append(f"Belief '{b.subject}' is stale ({b.age_seconds:.0f}s old)")

        live = self._capabilities.get("live_trading")
        if live is not None and live.available:
            issues.append(
                "live_trading is marked available — this requires explicit owner "
                "authorisation and is expected to be disabled"
            )

        return issues

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "beliefs": [b.to_dict() for b in self._beliefs.values()],
            "market": self.market_snapshot(),
            "capabilities": [c.to_dict() for c in self._capabilities.values()],
            "issues": self.consistency_check(),
        }
