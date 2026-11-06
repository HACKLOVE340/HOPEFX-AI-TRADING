"""Causal contract for combining supervised, RL, and NLP forecasts.

Every component must provide a timestamped probability for the same symbol and
horizon.  The ensemble never lets an RL or NLP component replace the
supervised forecast; those components are capped, freshness-checked, and
ignored when calibration or causal alignment is missing.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Sequence

import numpy as np

UTC = timezone.utc
ComponentName = Literal["supervised", "rl", "nlp"]


@dataclass(frozen=True)
class ComponentForecast:
    component: ComponentName
    symbol: str
    probability_up: float
    as_of: datetime
    decision_time: datetime
    horizon_end: datetime
    model_version: str
    feature_hash: str
    calibration_score: float
    quality_score: float = 1.0
    stale_after_seconds: int = 86_400

    def validate(self) -> None:
        if self.component not in {"supervised", "rl", "nlp"}:
            raise ValueError("unsupported ensemble component")
        if not self.symbol or not self.model_version or not self.feature_hash:
            raise ValueError("symbol, model_version, and feature_hash are required")
        if not all(isinstance(value, datetime) for value in (self.as_of, self.decision_time, self.horizon_end)):
            raise ValueError("forecast timestamps must be datetime values")
        if self.as_of.tzinfo is None or self.decision_time.tzinfo is None or self.horizon_end.tzinfo is None:
            raise ValueError("forecast timestamps must be timezone-aware")
        if self.as_of > self.decision_time:
            raise ValueError("forecast uses data from after the decision time")
        if self.horizon_end <= self.decision_time:
            raise ValueError("horizon_end must be after decision_time")
        if not math.isfinite(self.probability_up) or not 0.0 <= self.probability_up <= 1.0:
            raise ValueError("probability_up must be finite and within [0, 1]")
        if not math.isfinite(self.calibration_score) or not 0.0 <= self.calibration_score <= 1.0:
            raise ValueError("calibration_score must be within [0, 1]")
        if not math.isfinite(self.quality_score) or not 0.0 <= self.quality_score <= 1.0:
            raise ValueError("quality_score must be within [0, 1]")
        if self.stale_after_seconds <= 0:
            raise ValueError("stale_after_seconds must be positive")

    def is_usable(self) -> bool:
        self.validate()
        age = (self.decision_time - self.as_of).total_seconds()
        return (
            age >= 0 and age <= self.stale_after_seconds and self.calibration_score >= 0.70 and self.quality_score > 0.0
        )


@dataclass(frozen=True)
class CausalEnsembleConfig:
    supervised_weight: float = 0.70
    rl_weight: float = 0.15
    nlp_weight: float = 0.15
    auxiliary_weight_cap: float = 0.20
    minimum_calibration_score: float = 0.70
    minimum_confidence: float = 0.20
    maximum_disagreement: float = 0.25

    def validate(self) -> None:
        if self.supervised_weight <= 0:
            raise ValueError("supervised_weight must be positive")
        if self.auxiliary_weight_cap <= 0 or self.auxiliary_weight_cap > 0.5:
            raise ValueError("auxiliary_weight_cap must be in (0, 0.5]")
        if self.minimum_calibration_score < 0.5 or self.minimum_calibration_score > 1:
            raise ValueError("minimum_calibration_score must be in [0.5, 1]")
        if self.minimum_confidence < 0 or self.minimum_confidence > 1:
            raise ValueError("minimum_confidence must be in [0, 1]")
        if self.maximum_disagreement <= 0 or self.maximum_disagreement > 0.5:
            raise ValueError("maximum_disagreement must be in (0, 0.5]")


@dataclass(frozen=True)
class EnsembleDecision:
    symbol: str
    probability_up: float | None
    confidence: float
    direction: Literal["long", "short", "neutral"]
    abstain: bool
    reason: str
    used_components: tuple[str, ...]
    disagreement: float
    contract_hash: str

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["used_components"] = list(self.used_components)
        return data


def _contract_hash(config: CausalEnsembleConfig) -> str:
    payload = json.dumps(asdict(config), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def blend_causal_forecasts(
    forecasts: Sequence[ComponentForecast],
    *,
    symbol: str,
    decision_time: datetime,
    config: CausalEnsembleConfig | None = None,
) -> EnsembleDecision:
    """Blend only timestamp-valid, calibrated forecasts for one decision."""
    config = config or CausalEnsembleConfig()
    config.validate()
    if decision_time.tzinfo is None:
        raise ValueError("decision_time must be timezone-aware")

    candidates: dict[str, ComponentForecast] = {}
    for forecast in forecasts:
        try:
            forecast.validate()
        except ValueError:
            # Invalid, future-dated, or malformed auxiliary data must never
            # take down the signal engine; it is simply excluded and the
            # supervised-required gate below decides whether to abstain.
            continue
        if forecast.symbol != symbol or forecast.decision_time != decision_time:
            continue
        if forecast.calibration_score < config.minimum_calibration_score or not forecast.is_usable():
            continue
        # One forecast per component; duplicate sources are ambiguous and are
        # refused rather than silently averaged.
        if forecast.component in candidates:
            return EnsembleDecision(
                symbol, None, 0.0, "neutral", True, "duplicate_component", (), 1.0, _contract_hash(config)
            )
        candidates[forecast.component] = forecast

    supervised = candidates.get("supervised")
    if supervised is None:
        return EnsembleDecision(
            symbol, None, 0.0, "neutral", True, "supervised_forecast_unusable", (), 1.0, _contract_hash(config)
        )

    weights = {"supervised": config.supervised_weight}
    for component in ("rl", "nlp"):
        if component in candidates:
            weights[component] = min(getattr(config, f"{component}_weight"), config.auxiliary_weight_cap)
    total = sum(weights.values())
    weighted = sum(weights[name] * candidates[name].probability_up for name in weights) / total
    disagreement = sum(weights[name] * abs(candidates[name].probability_up - weighted) for name in weights) / total
    confidence = abs(weighted - 0.5) * 2.0
    confidence *= max(0.0, 1.0 - disagreement / config.maximum_disagreement)
    used = tuple(name for name in ("supervised", "rl", "nlp") if name in candidates)

    if disagreement > config.maximum_disagreement:
        return EnsembleDecision(
            symbol,
            weighted,
            confidence,
            "neutral",
            True,
            "component_disagreement",
            used,
            disagreement,
            _contract_hash(config),
        )
    if confidence < config.minimum_confidence:
        return EnsembleDecision(
            symbol,
            weighted,
            confidence,
            "neutral",
            True,
            "low_ensemble_confidence",
            used,
            disagreement,
            _contract_hash(config),
        )
    direction: Literal["long", "short"] = "long" if weighted > 0.5 else "short"
    return EnsembleDecision(
        symbol,
        weighted,
        confidence,
        direction,
        False,
        "causal_contract_passed",
        used,
        disagreement,
        _contract_hash(config),
    )


_COMPONENTS: tuple[str, ...] = ("supervised", "rl", "nlp")
_AUXILIARY: tuple[str, ...] = ("rl", "nlp")


def _finite_probability(value: Any) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and 0.0 <= number <= 1.0


def _component_present(row: dict[str, Any], name: str) -> bool:
    """A component is present in a row when its probability is valid and it is not flagged unavailable.

    ``{name}_available`` is optional. When it is absent the probability alone
    decides, so existing rows keep working. A missing NLP column is therefore
    treated as "not available for this row", not as a crash.
    """
    probability_ok = _finite_probability(row.get(f"{name}_probability"))
    flag = row.get(f"{name}_available")
    if flag is None or (isinstance(flag, float) and math.isnan(flag)):
        return probability_ok
    return bool(flag) and probability_ok


def _blend_row(row: dict[str, Any], weights: dict[str, float]) -> float:
    """Blend one row using only the components present in it, renormalising their weights."""
    total = 0.0
    accumulated = 0.0
    for name, weight in weights.items():
        if weight <= 0.0 or not _component_present(row, name):
            continue
        accumulated += weight * float(row[f"{name}_probability"])
        total += weight
    if total <= 0.0:
        raise ValueError("row has no present component with positive weight")
    return accumulated / total


def fit_causal_weights(
    rows: Sequence[dict[str, Any]],
    *,
    symbol: str,
    fit_end: datetime,
    validation_end: datetime,
    components: Sequence[str] = _COMPONENTS,
    declared_availability: dict[str, bool] | None = None,
    min_component_coverage: float = 0.8,
    min_rows: int = 30,
) -> dict[str, Any]:
    """Fit a bounded blend on past OOS rows and validate only later rows.

    Component availability is explicit at three levels:

    * ``components`` names the components this fit may use at all.
    * ``declared_availability`` marks a whole component unavailable (for
      example ``{"nlp": False}`` while no NLP feed exists). That component is
      excluded with reason ``declared_unavailable``, even if its columns exist.
    * Per row, ``{name}_available`` (optional) and the probability decide whether
      that row has the component. A row missing an auxiliary component is blended
      with the remaining weights, renormalised. A row missing the supervised
      forecast is dropped and counted, because the supervised forecast is required.

    An auxiliary component whose coverage in either window is below
    ``min_component_coverage`` is excluded with reason ``insufficient_coverage``.

    ``weights`` always has all three keys. Excluded components carry weight 0.
    The returned contract is evidence, not permission to promote; callers must
    apply the same held-out promotion gates as the supervised models.
    """
    if fit_end.tzinfo is None or validation_end.tzinfo is None or validation_end <= fit_end:
        raise ValueError("fit/validation boundaries must be ordered timezone-aware timestamps")
    unknown = sorted(set(components) - set(_COMPONENTS))
    if unknown:
        raise ValueError(f"unknown ensemble components: {unknown}")
    if "supervised" not in components:
        raise ValueError("the supervised forecast is required and cannot be left out")
    declared = dict(declared_availability or {})
    unknown_declared = sorted(set(declared) - set(_COMPONENTS))
    if unknown_declared:
        raise ValueError(f"unknown declared components: {unknown_declared}")
    if declared.get("supervised", True) is False:
        raise ValueError("the supervised forecast cannot be declared unavailable")
    if not 0.0 < min_component_coverage <= 1.0:
        raise ValueError("min_component_coverage must be in (0, 1]")

    parsed = [row for row in rows if row.get("symbol", symbol) == symbol and isinstance(row.get("as_of"), datetime)]
    usable = [row for row in parsed if _component_present(row, "supervised")]
    dropped_missing_supervised = len(parsed) - len(usable)
    fit = [row for row in usable if row["as_of"] < fit_end]
    validation = [row for row in usable if fit_end <= row["as_of"] < validation_end]
    if len(fit) < min_rows or len(validation) < min_rows:
        raise ValueError(f"causal ensemble needs at least {min_rows} fit and {min_rows} validation rows")

    included: list[str] = ["supervised"]
    excluded: dict[str, str] = {}
    coverage: dict[str, dict[str, float]] = {}
    for name in _AUXILIARY:
        if name not in components:
            excluded[name] = "not_requested"
            continue
        if declared.get(name, True) is False:
            excluded[name] = "declared_unavailable"
            continue
        fit_cov = sum(_component_present(row, name) for row in fit) / len(fit)
        val_cov = sum(_component_present(row, name) for row in validation) / len(validation)
        coverage[name] = {"fit": fit_cov, "validation": val_cov}
        if min(fit_cov, val_cov) < min_component_coverage:
            excluded[name] = "insufficient_coverage"
            continue
        included.append(name)

    aux_included = [name for name in included if name != "supervised"]
    grid = list(np.arange(0.0, 0.201, 0.05)) if aux_included else [0.0]
    labels_fit = np.array([float(row["label"]) for row in fit])
    candidates: list[tuple[float, dict[str, float]]] = []
    for aux in grid:
        weights = dict.fromkeys(_COMPONENTS, 0.0)
        weights["supervised"] = 1.0 - len(aux_included) * float(aux)
        if weights["supervised"] <= 0:
            continue
        for name in aux_included:
            weights[name] = float(aux)
        pred = np.array([_blend_row(row, weights) for row in fit])
        candidates.append((float(np.mean((pred - labels_fit) ** 2)), weights))
    _, best = min(candidates, key=lambda item: item[0])

    validation_pred = np.array([_blend_row(row, best) for row in validation])
    validation_labels = np.array([float(row["label"]) for row in validation])
    brier = float(np.mean((validation_pred - validation_labels) ** 2))
    return {
        "symbol": symbol,
        "fit_end": fit_end.isoformat(),
        "validation_end": validation_end.isoformat(),
        "weights": {name: float(best[name]) for name in _COMPONENTS},
        "included_components": included,
        "excluded_components": excluded,
        "component_coverage": coverage,
        "rows_dropped_missing_supervised": dropped_missing_supervised,
        "fit_samples": len(fit),
        "validation_samples": len(validation),
        "validation_brier": brier,
        "contract": "causal-v2",
        "brier_below_0_25": bool(brier < 0.25),
        "promotion_requires": "held-out promotion gates; this flag is not permission to promote",
    }
