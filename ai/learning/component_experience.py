"""Privacy-safe contribution bridge for heterogeneous AI component experience.

All components contribute immutable, tenant-scoped provenance records to the same
:class:`~ai.learning.experience_store.DurableExperienceStore`.  Components share
input manifests, sample/decision references, and explicit labels; they never
share raw prompts/responses, private data, credentials, serialized weights, or
optimizer state.  This module is deliberately a projection/contribution layer,
not a second persistence store.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable, Mapping

from ai.learning.experience_store import (
    DurableExperienceStore,
    ExperienceValidationError,
    IdempotencyConflict,
    StoredExperienceEvent,
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_EVENT_ID_LENGTH = 36
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SAFE_LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_SENSITIVE_KEY = re.compile(
    r"(?:secret|password|authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"credential|private[_-]?key|prompt|response|raw|text|content|weight|gradient|optimizer)",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = re.compile(
    r"(?:bearer\s+|sk-[A-Za-z0-9]|-----BEGIN|eyJ[A-Za-z0-9_-]{10,}\.|"
    r"(?:api[_-]?key|password|secret|token|credential)\s*[:=]|"
    r"\b(?:password|secret|credential)\b)",
    re.IGNORECASE,
)
_MAX_PROJECTION = 10_000
_MAX_LINEAGE_DEPTH = 32


class ComponentKind(str, Enum):
    """Closed vocabulary for contributors to the shared experience dataset."""

    ML = "ml"
    RL = "rl"
    LLM = "llm"
    AGENT = "agent"
    ASSISTANT_OFFLINE = "assistant_offline"


@dataclass(frozen=True)
class ComponentOutputRecord:
    """Persisted output metadata; the output itself is never retained."""

    event_id: str
    event_sha256: str
    output_sha256: str
    tenant_id: str
    component_kind: ComponentKind
    component_name: str
    component_version: str
    schema_version: str
    input_manifest_id: str
    input_sample_id: str | None
    input_event_id: str | None
    decision_id: str | None
    available_at: datetime
    symbol: str | None
    timeframe: str | None
    event: StoredExperienceEvent


@dataclass(frozen=True)
class ComponentFeedbackRecord:
    """A durable, explicit label linked to one exact component output event."""

    event_id: str
    event_sha256: str
    output_event_id: str
    decision_id: str | None
    label: str
    available_at: datetime
    event: StoredExperienceEvent


@dataclass(frozen=True)
class LabeledComponentExample:
    """Provenance-only training projection with no raw model or user content."""

    tenant_id: str
    output_event_id: str
    output_event_sha256: str
    outcome_event_id: str
    outcome_event_sha256: str
    component_kind: ComponentKind
    component_name: str
    component_version: str
    model_version: str | None
    prompt_template_sha256: str | None
    schema_version: str
    output_sha256: str
    input_manifest_id: str
    input_manifest_sha256: str
    input_sample_id: str | None
    input_event_id: str | None
    input_event_sha256: str | None
    decision_id: str
    label: str
    outcome_available_at: datetime
    symbol: str | None
    timeframe: str | None

    def as_dict(self) -> dict[str, Any]:
        """Return the safe provenance projection, never raw output/prompt text."""

        return {
            "tenant_id": self.tenant_id,
            "output_event_id": self.output_event_id,
            "output_event_sha256": self.output_event_sha256,
            "outcome_event_id": self.outcome_event_id,
            "outcome_event_sha256": self.outcome_event_sha256,
            "component_kind": self.component_kind.value,
            "component_name": self.component_name,
            "component_version": self.component_version,
            "model_version": self.model_version,
            "prompt_template_sha256": self.prompt_template_sha256,
            "schema_version": self.schema_version,
            "output_sha256": self.output_sha256,
            "input_manifest_id": self.input_manifest_id,
            "input_manifest_sha256": self.input_manifest_sha256,
            "input_sample_id": self.input_sample_id,
            "input_event_id": self.input_event_id,
            "input_event_sha256": self.input_event_sha256,
            "decision_id": self.decision_id,
            "label": self.label,
            "outcome_available_at": self.outcome_available_at,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
        }


def sha256_transient_content(raw_content: str | bytes) -> str:
    """Hash raw content transiently; raw text/content is never stored by this API."""

    if not isinstance(raw_content, (str, bytes)):
        raise TypeError("raw_content must be str or bytes")
    raw = raw_content.encode("utf-8") if isinstance(raw_content, str) else raw_content
    return hashlib.sha256(raw).hexdigest()


# Short alias kept explicit about the non-persistence contract for callers.
transient_sha256 = sha256_transient_content


def _canonical(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ExperienceValidationError("structured output must be finite JSON data") from exc


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _hash(value: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ExperienceValidationError("hash values must be lowercase SHA-256 digests")
    return value


def _utc(value: datetime | str, *, field: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ExperienceValidationError(f"{field} must be ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ExperienceValidationError(f"{field} must be timezone-aware UTC")
    return value.astimezone(timezone.utc)


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) or _SENSITIVE_VALUE.search(value):
        raise ExperienceValidationError(f"{field} must be a bounded identifier")
    return value


def _label(value: str) -> str:
    if not isinstance(value, str) or not _SAFE_LABEL.fullmatch(value):
        raise ExperienceValidationError("label must be a bounded non-free-text value")
    if _SENSITIVE_VALUE.search(value):
        raise ExperienceValidationError("secret-like label is prohibited")
    return value


def _component_kind(value: ComponentKind | str) -> ComponentKind:
    try:
        return value if isinstance(value, ComponentKind) else ComponentKind(value)
    except (TypeError, ValueError) as exc:
        raise ExperienceValidationError("unknown component kind") from exc


def _safe_output_summary(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an allowlisted, non-text summary; never pass raw output through."""

    allowed = {
        "action",
        "availability",
        "class_name",
        "confidence",
        "decision",
        "entropy",
        "label",
        "prediction",
        "probability",
        "reward",
        "status",
        "success",
        "value",
    }
    if not isinstance(value, Mapping):
        raise ExperienceValidationError("structured_output must be a mapping")
    result: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str) or key not in allowed or _SENSITIVE_KEY.search(key):
            raise ExperienceValidationError("unknown or free-text output key is prohibited")
        if isinstance(item, bool) or (isinstance(item, (int, float)) and math.isfinite(float(item))):
            result[key] = item
        elif isinstance(item, str) and key in {
            "action",
            "availability",
            "class_name",
            "decision",
            "label",
            "prediction",
            "status",
        }:
            result[key] = _label(item)
        else:
            raise ExperienceValidationError("output summary values must be bounded numeric, boolean, or labels")
    return result


def _key(prefix: str, values: Mapping[str, Any]) -> str:
    return f"{prefix}:v1:{_sha256_json(values)}"


class ComponentExperienceBridge:
    """Bridge heterogeneous components into one provenance-backed event store.

    The bridge is tenant-bound through ``DurableExperienceStore``.  It persists
    only immutable metadata, hashes, and allowlisted summaries.  It explicitly
    shares provenance/data/labels across ML, RL, LLM, agent, and offline
    assistant components, never raw prompts/responses or optimizer weights.
    """

    def __init__(self, store: DurableExperienceStore, *, max_examples: int = 1_000) -> None:
        if not isinstance(store, DurableExperienceStore):
            raise TypeError("store must be a DurableExperienceStore")
        if not 1 <= max_examples <= _MAX_PROJECTION:
            raise ValueError(f"max_examples must be between 1 and {_MAX_PROJECTION}")
        self.store = store
        self.max_examples = max_examples

    def record_output(
        self,
        *,
        component_kind: ComponentKind | str,
        component_name: str,
        component_version: str,
        occurred_at: datetime | str,
        input_manifest_id: str,
        input_sample_id: str | None = None,
        input_event_id: str | None = None,
        decision_id: str | None = None,
        structured_output: Mapping[str, Any],
        output_sha256: str | None = None,
        schema_version: str = "component_output.v1",
        model_version: str | None = None,
        prompt_template_sha256: str | None = None,
        available_at: datetime | str | None = None,
        symbol: str | None = None,
        timeframe: str | None = None,
        model_sha256: str | None = None,
        fold_id: int | None = None,
    ) -> ComponentOutputRecord:
        """Append a versioned output metadata record; raw output is never stored."""

        kind = _component_kind(component_kind)
        name = _identifier(component_name, "component_name")
        version = _identifier(component_version, "component_version")
        schema = _identifier(schema_version, "schema_version")
        manifest_id = _hash(input_manifest_id)
        manifest = self._manifest_with_lineage(manifest_id)
        summary = _safe_output_summary(structured_output)
        computed_output_hash = _sha256_json(structured_output)
        # ``output_sha256`` may be the digest of transient raw response/content
        # produced by ``sha256_transient_content``; only its digest is stored.
        output_digest = _hash(output_sha256) if output_sha256 is not None else computed_output_hash
        model_version = _identifier(model_version, "model_version") if model_version is not None else None
        if prompt_template_sha256 is not None:
            prompt_template_sha256 = _hash(prompt_template_sha256)
        elif kind in {ComponentKind.LLM, ComponentKind.AGENT, ComponentKind.ASSISTANT_OFFLINE}:
            raise ExperienceValidationError("text-capable components require prompt_template_sha256")
        if model_sha256 is not None:
            model_sha256 = _hash(model_sha256)
        if input_sample_id is not None:
            input_sample_id = _hash(input_sample_id)
        if input_event_id is not None:
            input_event = self._event(input_event_id)
            if input_event is None:
                raise ExperienceValidationError("input event is absent or belongs to another tenant")
            if input_event.dataset_id != manifest_id:
                raise ExperienceValidationError("input event does not belong to input manifest")
            if input_sample_id is not None and input_event.sample_id not in {
                None,
                input_sample_id,
            }:
                raise ExperienceValidationError("input event sample does not match input_sample_id")
            if decision_id is not None and input_event.decision_id not in {None, decision_id}:
                raise ExperienceValidationError("input event decision does not match decision_id")
            if decision_id is not None and input_event.event_type not in {"decision", "assistant_turn", "rl_state"}:
                raise ExperienceValidationError(
                    "decision_id must reference a durable decision, assistant-turn, or RL-state event"
                )
        if decision_id is not None:
            decision_id = _identifier(decision_id, "decision_id")
        if symbol is not None:
            symbol = _identifier(symbol, "symbol")
        if timeframe is not None:
            timeframe = _identifier(timeframe, "timeframe")
        occurred = _utc(occurred_at, field="occurred_at")
        available = _utc(available_at or occurred, field="available_at")
        if available < occurred:
            raise ExperienceValidationError("available_at cannot precede occurred_at")
        decision_event_id = None
        if input_event_id is not None:
            decision_event_id = (
                input_event.parent_event_id  # type: ignore[union-attr]
                if input_event.event_type == "rl_state" and input_event.parent_event_id  # type: ignore[union-attr]
                else input_event.event_id  # type: ignore[union-attr]
            )
        identity = {
            "component_kind": kind.value,
            "component_name": name,
            "component_version": version,
            "schema_version": schema,
            "input_manifest_id": manifest_id,
            "input_sample_id": input_sample_id,
            "input_event_id": input_event_id,
            "decision_event_id": decision_event_id,
            "decision_id": decision_id,
            "output_sha256": output_digest,
            "model_version": model_version,
            "model_sha256": model_sha256,
            "prompt_template_sha256": prompt_template_sha256,
            "fold_id": fold_id,
            "symbol": symbol,
            "timeframe": timeframe,
        }
        payload = {
            "record_type": "component_output",
            "record_schema_version": schema,
            "component_kind": kind.value,
            "component_name": name,
            "component_version": version,
            "model_version": model_version,
            "model_sha256": model_sha256,
            "prompt_template_sha256": prompt_template_sha256,
            "input_manifest_id": manifest_id,
            "input_manifest_sha256": manifest["manifest_sha256"],
            "input_sample_id": input_sample_id,
            "input_event_id": input_event_id,
            "decision_event_id": decision_event_id,
            "input_event_sha256": input_event.event_sha256 if input_event_id else None,  # type: ignore[union-attr]
            "output_sha256": output_digest,
            "output_summary": summary,
            "available_at": available.isoformat(),
            "symbol": symbol,
            "timeframe": timeframe,
            "decision_id": decision_id,
            "provenance_contract": "shared_data_labels_not_optimizer_state",
        }
        idempotency_key = _key("component-output", identity)
        get_by_key = getattr(self.store, "get_event_by_idempotency_key", None)
        existing = get_by_key(idempotency_key) if callable(get_by_key) else None
        if existing is not None:
            expected = {
                "component_kind": kind.value,
                "component_name": name,
                "component_version": version,
                "record_schema_version": schema,
                "model_version": model_version,
                "model_sha256": model_sha256,
                "prompt_template_sha256": prompt_template_sha256,
                "input_manifest_id": manifest_id,
                "input_sample_id": input_sample_id,
                "input_event_id": input_event_id,
                "decision_event_id": decision_event_id,
                "output_sha256": output_digest,
                "decision_id": decision_id,
                "symbol": symbol,
                "timeframe": timeframe,
            }
            if existing.event_type != "component_output" or any(
                existing.payload.get(key) != value for key, value in expected.items()
            ):
                raise IdempotencyConflict("component output idempotency key conflicts with different content")
            return ComponentOutputRecord(
                event_id=existing.event_id,
                event_sha256=existing.event_sha256,
                output_sha256=output_digest,
                tenant_id=self.store.tenant_id,
                component_kind=kind,
                component_name=name,
                component_version=version,
                schema_version=schema,
                input_manifest_id=manifest_id,
                input_sample_id=input_sample_id,
                input_event_id=input_event_id,
                decision_id=decision_id,
                available_at=existing.available_at,
                symbol=symbol,
                timeframe=timeframe,
                event=existing,
            )
        event = self.store.append(
            event_type="component_output",
            idempotency_key=idempotency_key,
            occurred_at=occurred,
            available_at=available,
            decision_id=decision_id,
            parent_event_id=input_event_id,
            dataset_id=manifest_id,
            sample_id=input_sample_id,
            symbol=symbol,
            timeframe=timeframe,
            model_sha256=model_sha256,
            fold_id=fold_id,
            payload=payload,
        )
        return ComponentOutputRecord(
            event_id=event.event_id,
            event_sha256=event.event_sha256,
            output_sha256=output_digest,
            tenant_id=self.store.tenant_id,
            component_kind=kind,
            component_name=name,
            component_version=version,
            schema_version=schema,
            input_manifest_id=manifest_id,
            input_sample_id=input_sample_id,
            input_event_id=input_event_id,
            decision_id=decision_id,
            available_at=available,
            symbol=symbol,
            timeframe=timeframe,
            event=event,
        )

    def record_feedback(
        self,
        *,
        output_event_id: str,
        label: str,
        occurred_at: datetime | str,
        available_at: datetime | str | None = None,
        outcome_value: float | int | None = None,
    ) -> ComponentFeedbackRecord:
        """Append one explicit label linked to the exact durable output event."""

        output = self._event(output_event_id)
        if output is None or output.event_type != "component_output":
            raise ExperienceValidationError("output event is absent or not a component output")
        clean_label = _label(label)
        occurred = _utc(occurred_at, field="occurred_at")
        available = _utc(available_at or occurred, field="available_at")
        if available < occurred:
            raise ExperienceValidationError("available_at cannot precede occurred_at")
        if outcome_value is not None and (
            isinstance(outcome_value, bool)
            or not isinstance(outcome_value, (int, float))
            or not math.isfinite(float(outcome_value))
        ):
            raise ExperienceValidationError("outcome_value must be finite numeric data")
        payload = {
            "record_type": "component_outcome",
            "record_schema_version": "component_outcome.v1",
            "output_event_id": output.event_id,
            "output_event_sha256": output.event_sha256,
            "label": clean_label,
            "outcome_value": outcome_value,
            "decision_id": output.decision_id,
            "decision_event_id": output.payload.get("decision_event_id", output.payload.get("input_event_id")),
            "provenance_contract": "explicit_label_only",
        }
        identity = {
            "output_event_id": output.event_id,
            "output_event_sha256": output.event_sha256,
            "label": clean_label,
            "outcome_value": outcome_value,
        }
        idempotency_key = _key("component-outcome", identity)
        get_by_key = getattr(self.store, "get_event_by_idempotency_key", None)
        existing = get_by_key(idempotency_key) if callable(get_by_key) else None
        if existing is not None:
            if (
                existing.event_type != "component_outcome"
                or existing.parent_event_id != output.event_id
                or existing.payload.get("output_event_sha256") != output.event_sha256
                or existing.payload.get("label") != clean_label
                or existing.payload.get("outcome_value") != outcome_value
            ):
                raise IdempotencyConflict("component feedback idempotency key conflicts with different content")
            return ComponentFeedbackRecord(
                event_id=existing.event_id,
                event_sha256=existing.event_sha256,
                output_event_id=output.event_id,
                decision_id=output.decision_id,
                label=clean_label,
                available_at=existing.available_at,
                event=existing,
            )
        event = self.store.append(
            event_type="component_outcome",
            idempotency_key=idempotency_key,
            occurred_at=occurred,
            available_at=available,
            decision_id=output.decision_id,
            parent_event_id=output.event_id,
            dataset_id=output.dataset_id,
            sample_id=output.sample_id,
            symbol=output.symbol,
            timeframe=output.timeframe,
            payload=payload,
        )
        return ComponentFeedbackRecord(
            event_id=event.event_id,
            event_sha256=event.event_sha256,
            output_event_id=output.event_id,
            decision_id=output.decision_id,
            label=clean_label,
            available_at=available,
            event=event,
        )

    record_outcome = record_feedback

    def get_output_event(self, output_event_id: str) -> StoredExperienceEvent | None:
        """Return one same-tenant component output for a feedback workflow."""
        event = self._event(output_event_id)
        if event is None or event.event_type != "component_output":
            return None
        return event

    def iter_labeled_examples(
        self,
        *,
        available_by: datetime | str,
        limit: int | None = None,
    ) -> Iterable[LabeledComponentExample]:
        """Yield only labeled, manifest-valid, same-tenant decision examples.

        This projection intentionally excludes every raw prompt, response,
        private value, and model weight.  An output is eligible only when its
        exact linked outcome is durable, explicitly labeled, has the same
        decision ID, and was available no later than the caller's UTC cutoff.
        """

        cutoff = _utc(available_by, field="available_by")
        bound = self.max_examples if limit is None else limit
        if not 1 <= bound <= self.max_examples:
            raise ValueError(f"limit must be between 1 and {self.max_examples}")
        outputs = self.store.list_events(event_type="component_output", limit=20_000)
        outcomes = self.store.list_events(event_type="component_outcome", limit=20_000)
        outcomes_by_output: dict[str, StoredExperienceEvent] = {}
        ambiguous_outputs: set[str] = set()
        for outcome in outcomes:
            if outcome.available_at is None or outcome.available_at > cutoff:
                continue
            payload = outcome.payload
            output_id = payload.get("output_event_id")
            label = payload.get("label")
            if (
                outcome.parent_event_id != output_id
                or not isinstance(output_id, str)
                or not isinstance(label, str)
                or not label
            ):
                continue
            if output_id in outcomes_by_output:
                ambiguous_outputs.add(output_id)
                continue
            outcomes_by_output[output_id] = outcome
        yielded = 0
        for output in outputs:
            outcome = outcomes_by_output.get(output.event_id)  # type: ignore[assignment]
            if (
                outcome is None
                or output.event_id in ambiguous_outputs
                or output.decision_id is None
                or outcome.decision_id != output.decision_id
            ):
                continue
            if output.available_at is None or output.available_at > cutoff:
                continue
            payload = output.payload
            manifest_id = payload.get("input_manifest_id")
            if not isinstance(manifest_id, str) or manifest_id != output.dataset_id:
                continue
            try:
                manifest = self._manifest_with_lineage(manifest_id)
                input_event_id = payload.get("input_event_id")
                input_event = self._event(input_event_id) if input_event_id else None
                if input_event_id and (
                    input_event is None
                    or input_event.dataset_id != manifest_id
                    or input_event.decision_id not in {None, output.decision_id}
                ):
                    continue
                item = LabeledComponentExample(
                    tenant_id=self.store.tenant_id,
                    output_event_id=output.event_id,
                    output_event_sha256=output.event_sha256,
                    outcome_event_id=outcome.event_id,
                    outcome_event_sha256=outcome.event_sha256,
                    component_kind=_component_kind(payload.get("component_kind")),  # type: ignore[arg-type]
                    component_name=_identifier(payload.get("component_name"), "component_name"),  # type: ignore[arg-type]
                    component_version=_identifier(payload.get("component_version"), "component_version"),  # type: ignore[arg-type]
                    model_version=payload.get("model_version"),
                    prompt_template_sha256=payload.get("prompt_template_sha256"),
                    schema_version=_identifier(payload.get("record_schema_version"), "schema_version"),  # type: ignore[arg-type]
                    output_sha256=_hash(payload.get("output_sha256")),  # type: ignore[arg-type]
                    input_manifest_id=manifest_id,
                    input_manifest_sha256=manifest["manifest_sha256"],
                    input_sample_id=payload.get("input_sample_id"),
                    input_event_id=input_event_id,
                    input_event_sha256=input_event.event_sha256 if input_event else None,
                    decision_id=output.decision_id,
                    label=_label(outcome.payload["label"]),
                    outcome_available_at=outcome.available_at,  # type: ignore[arg-type]
                    symbol=output.symbol,
                    timeframe=output.timeframe,
                )
            except (ExperienceValidationError, TypeError, KeyError):
                continue
            yield item
            yielded += 1
            if yielded >= bound:
                return

    def _event(self, event_id: str | None) -> StoredExperienceEvent | None:
        if not isinstance(event_id, str) or len(event_id) != _EVENT_ID_LENGTH:
            return None
        get_event = getattr(self.store, "get_event", None)
        if callable(get_event):
            event = get_event(event_id)
            if event is None or event.tenant_id != self.store.tenant_id:
                return None
            return event
        for event in self.store.list_events(limit=20_000):
            if event.event_id == event_id:
                return event
        return None

    def _manifest_with_lineage(self, manifest_id: str) -> dict[str, Any]:
        seen: set[str] = set()
        origin = self.store.get_manifest(manifest_id)
        if origin is None:
            raise ExperienceValidationError("input manifest is absent or belongs to another tenant")
        current_id: str | None = manifest_id
        for _ in range(_MAX_LINEAGE_DEPTH):
            if current_id is None or current_id in seen:
                raise ExperienceValidationError("manifest lineage is cyclic or incomplete")
            seen.add(current_id)
            current = self.store.get_manifest(current_id)
            if current is None:
                raise ExperienceValidationError("input manifest is absent or belongs to another tenant")
            source_id = current.get("source_manifest_id")
            if source_id is None:
                return origin
            if not isinstance(source_id, str) or not _SHA256.fullmatch(source_id):
                raise ExperienceValidationError("manifest lineage contains an invalid source reference")
            current_id = source_id
        raise ExperienceValidationError("manifest lineage exceeds bounded depth")


# Descriptive compatibility alias for callers that prefer a store-like name.
ComponentExperienceStore = ComponentExperienceBridge

__all__ = [
    "ComponentExperienceBridge",
    "ComponentExperienceStore",
    "ComponentFeedbackRecord",
    "ComponentKind",
    "ComponentOutputRecord",
    "LabeledComponentExample",
    "sha256_transient_content",
    "transient_sha256",
]
