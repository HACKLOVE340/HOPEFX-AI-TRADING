from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ModelEligibility:
    allowed: bool
    code: str
    reason: str
    model: str | None = None


def _canon(value: Any) -> str:
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def active_model_eligibility(
    symbol: str,
    *,
    expected_path: Path | str | None = None,
) -> ModelEligibility:
    """Fail closed unless the active artifact is valid for this live target."""
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        entry = registry.active_version()
    except Exception as exc:
        return ModelEligibility(False, "REGISTRY_UNAVAILABLE", f"model registry unavailable: {exc}")

    if not entry:
        return ModelEligibility(False, "NO_ACTIVE_MODEL", "no active model is registered")

    name = str(entry.get("name") or "model")

    try:
        integrity_ok, integrity_reason = registry.verify_active()
    except Exception as exc:
        return ModelEligibility(False, "INTEGRITY_UNPROVEN", f"active integrity check failed: {exc}", name)
    if not integrity_ok:
        return ModelEligibility(False, "INTEGRITY_UNPROVEN", str(integrity_reason), name)

    if expected_path is not None:
        declared = Path(str(entry.get("file") or ""))
        if not declared.is_absolute():
            declared = Path(__file__).resolve().parent.parent / declared
        if declared.resolve() != Path(expected_path).resolve():
            return ModelEligibility(
                False,
                "ARTIFACT_IDENTITY_MISMATCH",
                f"active registry points to {declared.name}, predictor opened {Path(expected_path).name}",
                name,
            )

    if entry.get("oos_leakage_contaminated") is True:
        return ModelEligibility(
            False,
            "LEAKAGE_CONTAMINATED",
            "active model is explicitly marked as trained/evaluated on leakage-contaminated evidence",
            name,
        )

    declared_symbols: list[str] = []
    if entry.get("symbol"):
        declared_symbols.append(str(entry["symbol"]))
    if isinstance(entry.get("symbols"), list):
        declared_symbols.extend(str(value) for value in entry["symbols"] if value)

    if not declared_symbols:
        return ModelEligibility(
            False,
            "INSTRUMENT_CONTRACT_MISSING",
            "active model registry entry does not declare the instrument it was validated on",
            name,
        )

    requested = _canon(symbol)
    allowed = {_canon(value) for value in declared_symbols}
    if requested not in allowed:
        return ModelEligibility(
            False,
            "INSTRUMENT_MISMATCH",
            f"requested {symbol!r} but active model was validated for {declared_symbols!r}",
            name,
        )

    try:
        from ml.component_skill import registry_model_weight

        skill = registry_model_weight(entry, name=name)
    except Exception as exc:
        return ModelEligibility(False, "SKILL_UNPROVEN", f"skill gate unavailable: {exc}", name)

    if not skill.passed or skill.weight <= 0.0:
        return ModelEligibility(False, "SKILL_UNPROVEN", skill.reason, name)

    return ModelEligibility(True, "ELIGIBLE", "integrity, instrument, leakage, and OOS skill gates passed", name)


__all__ = ["ModelEligibility", "active_model_eligibility"]
