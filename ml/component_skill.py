# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/component_skill.py
=====================
One rule for how much a prediction component may influence a decision.

Why this exists (docs/audit/2026-09-25-prediction-component-audit.md)
---------------------------------------------------------------------
The platform had five aggregation points and every one weighted its inputs by
fiat: ``StrategyBrain`` started each strategy at a 50% "win rate" and equal
weight, ``HOPEFXBrain`` gave ML 0.x and strategies 0.x by constant,
``InferenceEngine`` blended the online learner at 30%, the signal engine blended
the LSTM at an environment-variable weight, and the paper engine executed every
``NuclearStrategyAgent`` signal its own shadow backtest approved. None of those
weights was ever compared with what the component knows. Measured on clean
2018-2026 data (docs/audit/2026-09-25-a0-target-research.md), no directional
component on this platform beats the base rate.

The owner's instruction is that every component runs, is measured, and feeds
the decision layer **weighted by measured out-of-sample skill, zero until it
passes the base-rate skill check, never by fiat**. This module is that rule:

* :func:`skill_weight` — the weight a set of OOS metrics earns. It calls
  :func:`ml.oos_skill.skill_over_base_rate_check`, the same rule the model
  registry's promotion gate applies, so "skilled enough to promote" and
  "skilled enough to influence a decision" cannot disagree. A component that
  fails gets exactly 0.0. One that passes gets ``auc_ci_low - 0.5``: the
  conservative (95% lower-bound) excess ranking skill, so a component with a
  wider interval earns less.
* :class:`SkillLedger` — the measured record (``ml/component_skill_ledger.json``,
  written only by ``scripts/measure_component_skill.py``). Every entry is
  bound to an identity: the sha256 of the component's source file (strategies)
  or of its artifact (models). If the code or bytes change after measurement,
  the weight is 0 until it is measured again. A missing entry is 0. An
  unreadable ledger is an empty ledger — every weight 0 — never an error that
  a caller might swallow into a default.
* :func:`registry_model_weight` — ML models are weighted from the model
  registry's own recorded OOS metrics for the artifact (sha256-bound there),
  not from a second copy that could drift from it.
* :func:`aggregate` — the skill-weighted combination of component P(up)
  votes. With no weighted component it abstains and says why.

Heavy imports stay local so importing this module costs nothing.
"""

from __future__ import annotations

import contextlib
import hashlib
import inspect
import json
import logging
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ml.oos_skill import REQUIRED_KEYS, skill_over_base_rate_check

logger = logging.getLogger(__name__)

#: The committed, measured record. Written by scripts/measure_component_skill.py.
LEDGER_PATH = Path(__file__).with_name("component_skill_ledger.json")
LEDGER_SCHEMA = 1

#: Why a component with no record has no weight. Stated once so every caller
#: reports the same words.
UNMEASURED = "unmeasured: no out-of-sample skill record for this component"


def skill_weight(metrics: Mapping[str, Any] | None) -> tuple[float, bool, str]:
    """Return ``(weight, passed, reason)`` for a set of OOS metrics.

    ``weight`` is 0.0 unless :func:`skill_over_base_rate_check` passes; then it
    is ``oos_auc_ci_low - 0.5`` (strictly positive by the check itself).
    ``None`` metrics mean unmeasured, which is 0.0 — fail closed.
    """
    if metrics is None:
        return 0.0, False, UNMEASURED
    passed, reason = skill_over_base_rate_check(metrics)
    if not passed:
        return 0.0, False, reason
    return round(float(metrics["oos_auc_ci_low"]) - 0.5, 6), True, reason


def source_identity(obj: Any) -> str | None:
    """sha256 of the source file that defines ``obj`` (a class, function or module).

    A measured weight is only valid for the code that was measured; binding
    it to the defining file's bytes means an edit invalidates the weight
    instead of silently inheriting it. ``None`` when there is no source file.
    """
    try:
        target = obj if inspect.ismodule(obj) or inspect.isclass(obj) or inspect.isfunction(obj) else type(obj)
        path = inspect.getsourcefile(target)
    except (TypeError, OSError):
        return None
    if not path:
        return None
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


@dataclass(frozen=True)
class ComponentWeight:
    """The weight one component carries, and why."""

    name: str
    weight: float
    passed: bool
    reason: str
    identity: str | None = None
    measured_at: str | None = None
    metrics: dict[str, Any] | None = field(default=None, compare=False)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if out["metrics"] is not None:
            out["metrics"] = {k: out["metrics"].get(k) for k in _REPORTED_METRICS if k in out["metrics"]}
        return out


#: The metrics a report shows beside a weight: the gate's three inputs and the
#: context a reader needs to judge them.
_REPORTED_METRICS = (
    *REQUIRED_KEYS,
    "oos_n",
    "oos_auc",
    "oos_auc_ci_high",
    "oos_balanced_accuracy",
    "oos_predicted_up_rate",
)


class SkillLedger:
    """Measured OOS skill per component, bound to the identity that was measured."""

    def __init__(self, entries: Mapping[str, Mapping[str, Any]] | None = None, *, source: str = "in-memory") -> None:
        self._entries: dict[str, dict[str, Any]] = {k: dict(v) for k, v in (entries or {}).items()}
        self.source = source
        self.load_error: str | None = None

    @classmethod
    def load(cls, path: Path | str | None = None) -> SkillLedger:
        """Load the ledger. Unreadable or wrong-schema → an EMPTY ledger (all weights 0)."""
        p = Path(path) if path is not None else LEDGER_PATH
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if raw.get("schema") != LEDGER_SCHEMA or not isinstance(raw.get("components"), dict):
                raise ValueError(f"schema {raw.get('schema')!r} is not {LEDGER_SCHEMA} or 'components' is missing")
            ledger = cls(raw["components"], source=str(p))
            ledger.window = raw.get("window")
            return ledger
        except Exception as exc:
            ledger = cls({}, source=str(p))
            ledger.load_error = f"{type(exc).__name__}: {exc}"
            logger.error(
                "SkillLedger: could not load %s (%s) — every component weight is 0 until it is measured again",
                p,
                ledger.load_error,
            )
            return ledger

    window: Any = None

    def names(self) -> list[str]:
        return sorted(self._entries)

    def entry(self, name: str) -> dict[str, Any] | None:
        e = self._entries.get(name)
        return dict(e) if e is not None else None

    def weight(self, name: str, *, identity: str | None = None) -> ComponentWeight:
        """The weight ``name`` carries now. Fail closed on anything unproven."""
        entry = self._entries.get(name)
        if entry is None:
            reason = UNMEASURED if self.load_error is None else f"{UNMEASURED} (ledger unreadable: {self.load_error})"
            return ComponentWeight(name=name, weight=0.0, passed=False, reason=reason, identity=identity)
        recorded = entry.get("identity")
        if identity is not None and recorded is not None and identity != recorded:
            return ComponentWeight(
                name=name,
                weight=0.0,
                passed=False,
                reason=(
                    f"identity changed since measurement (measured {str(recorded)[:12]}, now {identity[:12]}) — "
                    "re-run scripts/measure_component_skill.py"
                ),
                identity=identity,
                measured_at=entry.get("measured_at"),
            )
        metrics = entry.get("metrics")
        w, passed, reason = skill_weight(metrics)
        if metrics is None and entry.get("reason"):
            reason = f"{UNMEASURED}: {entry['reason']}"
        return ComponentWeight(
            name=name,
            weight=w,
            passed=passed,
            reason=reason,
            identity=recorded,
            measured_at=entry.get("measured_at"),
            metrics=dict(metrics) if isinstance(metrics, Mapping) else None,
        )

    def weight_for(self, component: Any, *, name: str | None = None) -> ComponentWeight:
        """Weight for a live object, keyed by its class name and bound to its source file."""
        key = name or type(component).__name__
        return self.weight(key, identity=source_identity(component))

    def table(self) -> list[dict[str, Any]]:
        """Every recorded component and its current weight — what an API reports."""
        return [self.weight(n).to_dict() | {"kind": self._entries[n].get("kind")} for n in self.names()]


#: Shown whenever no verified model is active. Names the criterion, so an operator
#: reading status sees why the model weighs 0 and what would change that.
_NO_MODEL_REASON = (
    "no registered model: weight stays 0 until an active, integrity-verified model's oos_auc_ci_low clears the bar"
)


def registry_model_weight(entry: Mapping[str, Any] | None, *, name: str | None = None) -> ComponentWeight:
    """Weight for a registered model, from the registry's own recorded OOS metrics.

    The registry entry is sha256-bound to the artifact already, so the weight
    is bound to the bytes that were evaluated. ``None`` (no active model) → 0.
    """
    if not entry:
        return ComponentWeight(name=name or "model", weight=0.0, passed=False, reason=_NO_MODEL_REASON)
    raw_metrics = entry.get("metrics")
    metrics: Mapping[str, Any] = raw_metrics if isinstance(raw_metrics, Mapping) else entry
    w, passed, reason = skill_weight(metrics)
    return ComponentWeight(
        name=name or str(entry.get("name") or "model"),
        weight=w,
        passed=passed,
        reason=reason,
        identity=entry.get("sha256"),
        measured_at=entry.get("trained_at") or entry.get("registered_at"),
        metrics={k: metrics.get(k) for k in _REPORTED_METRICS if k in metrics},
    )


def active_model_weight() -> ComponentWeight:
    """Weight of the verified ACTIVE model; any integrity uncertainty → 0."""
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        entry = registry.active_version()
        if not entry:
            # "Nothing is registered" and "the registered record may not serve"
            # are different answers. A quarantined incumbent is a record with
            # evidence on file; collapsing it into _NO_MODEL_REASON sends the
            # operator hunting for a model the manifest already names (the
            # third caller declared_identity() documents).
            declared = registry.declared_identity()
            if declared is not None:
                declared_name, _path, record = declared
                record_metrics = record.get("metrics") if isinstance(record.get("metrics"), Mapping) else record
                return ComponentWeight(
                    name=str(declared_name or "model"),
                    weight=0.0,
                    passed=False,
                    reason=(
                        f"declared model is not serving (state={record.get('state')!r}): weight stays 0 "
                        f"until an active, integrity-verified model's oos_auc_ci_low clears the bar "
                        f"(recorded oos_auc_ci_low={record_metrics.get('oos_auc_ci_low')!r})"  # type: ignore[union-attr]
                    ),
                    identity=record.get("sha256"),
                )
            return ComponentWeight(name="model", weight=0.0, passed=False, reason=_NO_MODEL_REASON)

        integrity_ok, integrity_reason = registry.verify_active()
        if not integrity_ok:
            return ComponentWeight(
                name=str(entry.get("name") or "model"),
                weight=0.0,
                passed=False,
                reason=f"active model integrity not proven: {integrity_reason}",
                identity=entry.get("sha256"),
            )

        audit = registry.audit_manifest()
        active_name = audit.get("active_version") or entry.get("name")
        active_conflict = any(
            bool(item.get("active_among_them")) or active_name in item.get("versions", [])
            for item in audit.get("metric_conflicts", [])
            if isinstance(item, Mapping)
        )
        active_stale = any(
            item.get("version") == active_name for item in audit.get("stale_metrics", []) if isinstance(item, Mapping)
        )
        active_missing = active_name in set(audit.get("missing_artifacts", []))
        if active_conflict or active_stale or active_missing:
            return ComponentWeight(
                name=str(active_name or "model"),
                weight=0.0,
                passed=False,
                reason="active model manifest/provenance is inconsistent",
                identity=entry.get("sha256"),
            )

        return registry_model_weight(entry, name=entry.get("name"))
    except Exception as exc:
        return ComponentWeight(name="model", weight=0.0, passed=False, reason=f"registry unreadable: {exc}")


def signal_to_probability(signal: Any) -> float | None:
    """Map a strategy signal (Signal object or dict, any of the repo's shapes) to P(up).

    BUY with confidence c → 0.5 + c/2, SELL → 0.5 - c/2, HOLD / None → None
    (no view: an abstention, not a 50% forecast). Unknown shapes → None.
    """
    if signal is None:
        return None
    if isinstance(signal, Mapping):
        raw = signal.get("signal_type", signal.get("type", signal.get("direction", signal.get("signal"))))
        conf = signal.get("confidence", signal.get("strength", 0.0))
    else:
        raw = getattr(signal, "signal_type", getattr(signal, "direction", None))
        conf = getattr(signal, "confidence", 0.0)
    raw = getattr(raw, "value", raw)
    key = str(raw).strip().lower()
    try:
        c = float(conf)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(c):
        return None
    c = min(max(c, 0.0), 1.0)
    if key in ("buy", "long", "1"):
        return 0.5 + c / 2.0
    if key in ("sell", "short", "-1"):
        return 0.5 - c / 2.0
    return None


def aggregate(
    votes: Mapping[str, float | None],
    weights: Mapping[str, ComponentWeight],
) -> dict[str, Any]:
    """Skill-weighted P(up) from component votes.

    ``p = 0.5 + Σ shareᵢ · min(1, 2wᵢ) · (pᵢ − 0.5)`` over components that both
    voted and carry weight, where ``shareᵢ = wᵢ / Σw``. ``2wᵢ`` is the lower
    bound of the component's Gini coefficient (2·AUC − 1): each vote is shrunk
    toward 0.5 by how far its *proven* ranking skill is from perfect. Without
    the shrink, normalising the weights would hand a component that cleared
    the bar by 0.002 AUC its full, unshrunk vote whenever it was the only one
    with weight — the fiat weighting this module exists to remove, arriving by
    arithmetic.

    Every component is reported — its vote, its weight and why — whether or
    not it counted. With no weighted vote the result abstains: ``probability``
    is ``None``, never a 0.5 a threshold could still act on.
    """
    rows: list[dict[str, Any]] = []
    num = 0.0
    den = 0.0
    for name in sorted(set(votes) | set(weights)):
        p = votes.get(name)
        cw = weights.get(name) or ComponentWeight(name=name, weight=0.0, passed=False, reason=UNMEASURED)
        numeric_vote: float | None = None
        if isinstance(p, int | float) and not isinstance(p, bool):
            candidate = float(p)
            if math.isfinite(candidate) and 0.0 <= candidate <= 1.0:
                numeric_vote = candidate
        valid = numeric_vote is not None
        counted = bool(valid and cw.weight > 0.0)
        if numeric_vote is not None and cw.weight > 0.0:
            num += cw.weight * min(1.0, 2.0 * cw.weight) * (numeric_vote - 0.5)
            den += cw.weight
        rows.append(
            {
                "component": name,
                "vote": None if numeric_vote is None else round(numeric_vote, 4),
                "weight": cw.weight,
                "counted": counted,
                "reason": cw.reason if cw.weight <= 0.0 else ("abstained" if not valid else cw.reason),
            }
        )
    total = sum(r["weight"] for r in rows if r["counted"])
    if den <= 0.0:
        return {
            "probability": None,
            "abstain": True,
            "reason": "no component has measured out-of-sample skill over the base rate",
            "total_weight": 0.0,
            "components": rows,
        }
    prob = 0.5 + num / den
    for r in rows:
        r["share"] = round(r["weight"] / total, 4) if r["counted"] else 0.0
    return {
        "probability": round(min(max(prob, 0.0), 1.0), 6),
        "abstain": False,
        "reason": f"{sum(r['counted'] for r in rows)} skilled component(s)",
        "total_weight": round(total, 6),
        "components": rows,
    }


_DEFAULT_LEDGER: SkillLedger | None = None
#: Per-symbol ledgers other than XAUUSD, loaded on first use.
_LEDGERS: dict[str, SkillLedger] = {}


def ledger_path_for(symbol: str) -> Path:
    """Where *symbol*'s measured record lives.

    XAUUSD keeps :data:`LEDGER_PATH` (the committed ledger was measured on
    XAUUSD). Every other symbol has its own file beside it, written by
    ``scripts/measure_component_skill.py --symbol``. A weight measured on one
    symbol is never read for another (owner rule 2026-11-29).
    """
    key = symbol.upper().replace("_", "").replace("/", "")
    if key == "XAUUSD":
        return LEDGER_PATH
    return LEDGER_PATH.with_name(f"component_skill_ledger.{key}.json")


def default_ledger(*, reload: bool = False) -> SkillLedger:
    """Process-wide ledger, loaded once from :data:`LEDGER_PATH`."""
    global _DEFAULT_LEDGER
    if _DEFAULT_LEDGER is None or reload:
        _DEFAULT_LEDGER = SkillLedger.load()
    return _DEFAULT_LEDGER


def ledger_for(symbol: str | None) -> SkillLedger:
    """The ledger for *symbol*; ``None`` or XAUUSD is :func:`default_ledger`.

    A symbol with no ledger file gets an EMPTY ledger whose reason names the
    symbol, so every component weighs 0 there.
    """
    if symbol is None or ledger_path_for(symbol) == LEDGER_PATH:
        return default_ledger()
    key = ledger_path_for(symbol).name
    if key not in _LEDGERS:
        path = ledger_path_for(symbol)
        if path.exists():
            _LEDGERS[key] = SkillLedger.load(path)
        else:
            empty = SkillLedger({}, source=str(path))
            empty.load_error = f"no skill ledger has been measured for {symbol.upper()} ({path.name} absent)"
            _LEDGERS[key] = empty
    return _LEDGERS[key]


def component_weight(name: str, component: Any = None, *, symbol: str | None = None) -> ComponentWeight:
    """The weight for ``name`` on ``symbol`` (bound to ``component``'s source).

    ``symbol=None`` reads the default (XAUUSD) ledger, as before.
    """
    ledger = ledger_for(symbol)
    identity = None
    if component is not None:
        with contextlib.suppress(Exception):
            identity = source_identity(component)
    return ledger.weight(name, identity=identity)
