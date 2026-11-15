"""The typed record a prediction has to produce before anyone may trade on it.

`InferenceEngine.predict` returned an untyped ``dict``. Two things were wrong
with that as an interface for a system that spends money:

1. **Identity lived beside the prediction, not on it.** Provenance — model
   version, artefact digest, calibrator, feature schema, event time — was spread
   across the ``evidence`` blob, the Prometheus labels and the lineage store. A
   consumer that received a probability had no single object that said where it
   came from.
2. **The digest hashed a string.** ``evidence["model_checksum"]`` was
   ``sha256(model_version)`` — a digest of the word ``advanced_oos_v1``, which is
   identical for every artefact that ever carried that version string and says
   nothing about the bytes that produced the number. It looked like an integrity
   control and was a constant.

So the prediction now carries a :class:`PredictionContract`: frozen, validated at
construction, and self-digesting. :meth:`PredictionContract.from_result` is the
only sanctioned way to read one out of a prediction dict, and it rejects a dict
whose embedded record does not match either its own digest or the probability
beside it. That is what lets ``core/signal_engine.py`` refuse a probability that
did not come through the engine instead of falling back to strategy confidence:
"came through" is now a checkable property rather than a convention.

Fields, and why each is here rather than in a log line:

``model_version``       Which registered version scored the bar.
``artifact_digest``     SHA-256 of the bytes that were deserialised. Empty when no
                        artefact was loaded (the fallback path), never a hash of
                        the version string.
``provider_chain``      The stages that actually contributed, in order. A
                        calibrated blend and a raw model score are different
                        objects and used to look the same downstream.
``calibrator``          ``"isotonic"`` or ``"raw"`` — not inferred later from a
                        module-level flag that may have moved.
``feature_schema_digest``
                        Digest of the ordered column list the model scored. Two
                        runs with the same version and different schemas produce
                        incompatible probabilities; this is the only field that
                        can tell them apart.
``event_time``          UTC instant the prediction was made, not the time it was
                        written down.
``refusal_reason``      Empty on a served prediction, the cause otherwise. A
                        refusal with no reason is rejected at construction: a
                        caller cannot act on a silence.

The record is frozen. It is built once, by the engine, and either travels with
the prediction or is not trusted.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

__all__ = [
    "CONTRACT_KEY",
    "CONTRACT_DIGEST_KEY",
    "PredictionContract",
    "ContractViolation",
]

#: Key under which the engine places the record inside the prediction dict.
CONTRACT_KEY: Final = "contract"
#: Key carrying the record's own digest, so the pair can be checked without
#: trusting either half on its own.
CONTRACT_DIGEST_KEY: Final = "contract_digest"

_DIRECTIONS: Final = frozenset({"long", "short", "neutral"})
_CALIBRATORS: Final = frozenset({"isotonic", "raw"})
_UNSET_VERSIONS: Final = frozenset({"", "fallback", "reload_failed", "none"})


class ContractViolation(ValueError):
    """A prediction dict did not carry a record that can be trusted."""


def _canonical(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()


@dataclass(frozen=True, slots=True)
class PredictionContract:
    """Frozen provenance for one prediction. See the module docstring."""

    decision_id: str
    symbol: str
    event_time: datetime
    model_version: str
    artifact_digest: str
    provider_chain: tuple[str, ...]
    calibrator: str
    feature_schema_digest: str
    probability: float | None
    confidence: float | None
    direction: str
    refused: bool = False
    refusal_reason: str = ""
    quality_blocking: tuple[str, ...] = ()
    quality_unmeasured: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict, repr=False)

    # ── Construction guards ──────────────────────────────────────────────────

    def __post_init__(self) -> None:
        if not self.decision_id:
            raise ContractViolation("a contract without a decision_id cannot be traced")
        if not self.symbol:
            raise ContractViolation("a contract must name the symbol it scored")
        if not isinstance(self.event_time, datetime):
            raise ContractViolation("event_time must be a datetime")
        if self.event_time.tzinfo is None:
            raise ContractViolation("event_time must be timezone-aware (UTC)")
        if self.direction not in _DIRECTIONS:
            raise ContractViolation(f"unknown direction {self.direction!r}")
        if self.calibrator not in _CALIBRATORS:
            raise ContractViolation(f"unknown calibrator {self.calibrator!r}")
        for name, value in (("probability", self.probability), ("confidence", self.confidence)):
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ContractViolation(f"{name} must be a real number or None")
            if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
                raise ContractViolation(f"{name} outside [0, 1]: {value!r}")
        if self.refused and not self.refusal_reason:
            raise ContractViolation(
                "a refused prediction must carry refusal_reason; a silent refusal gives the caller nothing to act on"
            )
        if self.refused and self.probability is not None:
            raise ContractViolation("a refused prediction must not carry a probability — absence, never 0.5")

    # ── Derived state ────────────────────────────────────────────────────────

    @property
    def servable(self) -> bool:
        """True only for a measured prediction nothing measured as failing.

        Three independent reasons to withhold, each reported separately upstream
        so an operator can tell them apart:

        * ``refused`` — the engine declined to score (short window, drift, …);
        * ``quality_blocking`` — a signal was measured and failed its bound;
        * no usable identity — a probability with no model behind it is not a
          prediction, it is a number.
        """
        if self.refused or self.refusal_reason:
            return False
        if self.quality_blocking:
            return False
        if self.model_version in _UNSET_VERSIONS:
            return False
        return self.probability is not None

    @property
    def digest(self) -> str:
        """SHA-256 over the canonical form of this record."""
        return hashlib.sha256(_canonical(self.to_dict())).hexdigest()

    # ── Serialisation ────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "symbol": self.symbol,
            "event_time": self.event_time.astimezone(UTC).isoformat(),
            "model_version": self.model_version,
            "artifact_digest": self.artifact_digest,
            "provider_chain": list(self.provider_chain),
            "calibrator": self.calibrator,
            "feature_schema_digest": self.feature_schema_digest,
            "probability": self.probability,
            "confidence": self.confidence,
            "direction": self.direction,
            "refused": self.refused,
            "refusal_reason": self.refusal_reason,
            "quality_blocking": list(self.quality_blocking),
            "quality_unmeasured": list(self.quality_unmeasured),
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> PredictionContract:
        try:
            return cls(
                decision_id=str(payload["decision_id"]),
                symbol=str(payload["symbol"]),
                event_time=datetime.fromisoformat(str(payload["event_time"])),
                model_version=str(payload["model_version"]),
                artifact_digest=str(payload.get("artifact_digest") or ""),
                provider_chain=tuple(payload.get("provider_chain") or ()),
                calibrator=str(payload.get("calibrator") or "raw"),
                feature_schema_digest=str(payload.get("feature_schema_digest") or ""),
                probability=payload.get("probability"),
                confidence=payload.get("confidence"),
                direction=str(payload.get("direction") or "neutral"),
                refused=bool(payload.get("refused", False)),
                refusal_reason=str(payload.get("refusal_reason") or ""),
                quality_blocking=tuple(payload.get("quality_blocking") or ()),
                quality_unmeasured=tuple(payload.get("quality_unmeasured") or ()),
                extra=dict(payload.get("extra") or {}),
            )
        except KeyError as exc:
            raise ContractViolation(f"contract missing required field {exc}") from exc
        except (TypeError, ValueError) as exc:
            raise ContractViolation(f"contract is malformed: {exc}") from exc

    # ── The only sanctioned way in ───────────────────────────────────────────

    @classmethod
    def from_result(cls, result: Any) -> PredictionContract:
        """Read the record out of a prediction dict, verifying it.

        Raises :class:`ContractViolation` for anything that cannot be trusted:

        * not a mapping, or no embedded record — a bare dict of numbers is
          exactly the interface this module exists to close;
        * the record's digest disagreeing with ``result["contract_digest"]``, so
          a record cannot be transplanted onto a different prediction;
        * the record's probability disagreeing with the dict's, so the number
          that gets traded is the number the record describes (the dict rounds to
          four decimals; the comparison is at that precision, not at zero).
        """
        if not isinstance(result, Mapping):
            raise ContractViolation(f"expected a mapping, got {type(result).__name__}")
        payload = result.get(CONTRACT_KEY)
        if not isinstance(payload, Mapping):
            raise ContractViolation(
                "prediction carries no contract — a probability not produced by "
                "InferenceEngine.predict cannot be traded"
            )
        contract = cls.from_dict(payload)

        recorded = result.get(CONTRACT_DIGEST_KEY)
        if not isinstance(recorded, str) or not recorded:
            raise ContractViolation("prediction carries no contract_digest")
        if contract.digest != recorded:
            raise ContractViolation("contract digest does not match the prediction it was attached to")

        if contract.probability is not None:
            beside = result.get("probability")
            if beside is None or round(float(beside), 4) != round(float(contract.probability), 4):
                raise ContractViolation("the prediction's probability is not the one the contract describes")
        elif result.get("probability") is not None:
            raise ContractViolation("the prediction carries a probability the contract does not describe")
        return contract


def attach(result: dict[str, Any], contract: PredictionContract) -> dict[str, Any]:
    """Place a record and its digest into a prediction dict, in one step.

    Kept together so a caller cannot attach the record without the digest it is
    checked against — the two are only meaningful as a pair.
    """
    result[CONTRACT_KEY] = contract.to_dict()
    result[CONTRACT_DIGEST_KEY] = contract.digest
    return result
