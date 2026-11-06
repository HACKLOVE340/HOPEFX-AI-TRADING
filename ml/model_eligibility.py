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
    expected_timeframe_s: int | None = None,
) -> ModelEligibility:
    """Fail closed unless the active artifact is valid for this live target."""
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        symbol_lookup = getattr(registry, "active_version_for_symbol", None)
        if callable(symbol_lookup):
            entry = symbol_lookup(symbol)
        else:
            entry = registry.active_version()
    except Exception as exc:
        return ModelEligibility(False, "REGISTRY_UNAVAILABLE", f"model registry unavailable: {exc}")

    if not entry:
        return ModelEligibility(False, "NO_ACTIVE_MODEL", "no active model is registered")

    name = str(entry.get("name") or "model")

    try:
        verify_version = getattr(registry, "verify", None)
        if callable(verify_version):
            integrity_ok, integrity_reason = verify_version(name)
        else:
            integrity_ok, integrity_reason = registry.verify_active()
    except Exception as exc:
        return ModelEligibility(False, "INTEGRITY_UNPROVEN", f"active integrity check failed: {exc}", name)
    if not integrity_ok:
        return ModelEligibility(False, "INTEGRITY_UNPROVEN", str(integrity_reason), name)

    if _canon(symbol) not in {
        _canon(value)
        for value in [
            *([entry["symbol"]] if entry.get("symbol") else []),
            *(entry.get("symbols") if isinstance(entry.get("symbols"), list) else []),
        ]
    }:
        return ModelEligibility(
            False,
            "INSTRUMENT_MISMATCH",
            f"requested {symbol!r} is not declared by the selected active model",
            name,
        )

    recency_check = getattr(registry, "_data_recency_check", None)
    if callable(recency_check):
        try:
            fresh, freshness_reason = recency_check(entry)
        except Exception as exc:
            return ModelEligibility(
                False,
                "FRESHNESS_UNPROVEN",
                f"model freshness check failed: {exc}",
                name,
            )
        if not fresh:
            return ModelEligibility(False, "STALE_MODEL", str(freshness_reason), name)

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

    raw_timeframe = entry.get("timeframe_s")
    if isinstance(raw_timeframe, bool):
        raw_timeframe = None
    try:
        declared_timeframe_s = int(raw_timeframe) if raw_timeframe is not None else None
    except (TypeError, ValueError):
        declared_timeframe_s = None
    if declared_timeframe_s is None or declared_timeframe_s <= 0:
        return ModelEligibility(
            False,
            "TIMEFRAME_CONTRACT_MISSING",
            "active model registry entry does not declare a positive timeframe_s",
            name,
        )

    if expected_timeframe_s is not None:
        if isinstance(expected_timeframe_s, bool) or expected_timeframe_s <= 0:
            return ModelEligibility(
                False,
                "SERVING_TIMEFRAME_UNPROVEN",
                f"serving timeframe {expected_timeframe_s!r} is not a positive measured interval",
                name,
            )
        if int(expected_timeframe_s) != declared_timeframe_s:
            return ModelEligibility(
                False,
                "TIMEFRAME_MISMATCH",
                f"serving bars are {int(expected_timeframe_s)}s but active model was validated on {declared_timeframe_s}s bars",
                name,
            )

    try:
        from ml.model_registry import resolve_target_horizon_bars

        target_horizon = resolve_target_horizon_bars(entry)
    except Exception as exc:
        return ModelEligibility(
            False,
            "TARGET_HORIZON_UNPROVEN",
            f"target-horizon provenance check failed: {exc}",
            name,
        )
    if target_horizon is None:
        return ModelEligibility(
            False,
            "TARGET_HORIZON_CONTRACT_MISSING",
            "active model target horizon is missing, invalid, or contradictory",
            name,
        )

    try:
        from ml.component_skill import registry_model_weight

        skill = registry_model_weight(entry, name=name)
    except Exception as exc:
        return ModelEligibility(False, "SKILL_UNPROVEN", f"skill gate unavailable: {exc}", name)

    if not skill.passed or skill.weight <= 0.0:
        return ModelEligibility(False, "SKILL_UNPROVEN", skill.reason, name)

    return ModelEligibility(
        True,
        "ELIGIBLE",
        "integrity, instrument, timeframe, target horizon, leakage, and OOS skill gates passed",
        name,
    )


__all__ = ["ModelEligibility", "active_model_eligibility"]
