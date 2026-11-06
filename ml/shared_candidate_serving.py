"""Review-gated serving seam for shared PPO candidates.

This module is deliberately not a registry, route, order, or execution adapter.  It
creates an immutable activation manifest after review, then exposes a small,
versioned state/prediction surface for a candidate artifact whose bytes and
provenance have been checked.  Candidate training manifests and files are never
rewritten and no method in this module places or submits a trade.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

UTC = timezone.utc
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
OBSERVATION_SCHEMA = "hopefx.shared_rl_observation.v2"
ACTIVATION_SCHEMA = "hopefx.shared_rl_activation_manifest.v1"
CANDIDATE_MANIFEST_TYPE = "shared_rl_candidate"
DATASET_MANIFEST_TYPE = "shared_ml_rl_dataset"
ACTIVATION_MANIFEST_TYPE = "shared_rl_activation"
OBSERVATION_DIMENSIONS = 38
TECHNICAL_DIMENSIONS = 32


class SharedCandidateServingError(RuntimeError):
    """Base class for fail-closed serving seam errors."""


class ManifestValidationError(SharedCandidateServingError, ValueError):
    """A tenant, hash, schema, provenance, or review invariant failed."""


class SignalValidationError(SharedCandidateServingError, ValueError):
    """A live signal cannot be proven current and causally available."""


class ArtifactIntegrityError(SharedCandidateServingError):
    """The exact local candidate artifact is missing, ambiguous, or tampered."""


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
        raise ManifestValidationError("value is not finite canonical JSON") from exc


def _digest_without_id(manifest: Mapping[str, Any]) -> str:
    core = {key: value for key, value in manifest.items() if key != "manifest_id"}
    return hashlib.sha256(_canonical(core).encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _timestamp(value: Any, field: str) -> datetime:
    if isinstance(value, datetime):
        stamp = value
    elif isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise SignalValidationError(f"{field} must be ISO-8601") from exc
    else:
        raise SignalValidationError(f"{field} is required")
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise SignalValidationError(f"{field} must be timezone-aware")
    return stamp.astimezone(UTC)


def _stored_timestamp(value: Any, field: str) -> datetime:
    """Normalize a store-returned timestamp (SQLite may drop tzinfo)."""
    if isinstance(value, datetime) and (value.tzinfo is None or value.utcoffset() is None):
        value = value.replace(tzinfo=UTC)
    return _timestamp(value, field)


def _hash(value: Any, field: str) -> str:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ManifestValidationError(f"{field} must be a lowercase SHA-256 digest")
    return value


def _nonempty(value: Any, field: str) -> Any:
    if value is None or value == "" or value == [] or value == {}:
        raise ManifestValidationError(f"{field} is required and cannot be empty")
    if isinstance(value, str) and not value.strip():
        raise ManifestValidationError(f"{field} is required and cannot be empty")
    return value


def _finite(value: Any, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise SignalValidationError(f"{field} must be finite") from exc
    if not math.isfinite(result):
        raise SignalValidationError(f"{field} must be finite")
    return result


def _normalized_binary_entropy(probability: float) -> float:
    if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be finite and within [0, 1]")
    if probability in (0.0, 1.0):
        return 0.0
    return float(-(probability * math.log2(probability) + (1.0 - probability) * math.log2(1.0 - probability)))


def _check_state_contract(value: Any, field: str = "rl_state") -> None:
    if not isinstance(value, Mapping):
        raise ManifestValidationError(f"{field} is missing")
    if (
        type(value.get("version")) is not int
        or type(value.get("dimensions")) is not int
        or value.get("version") != 2
        or value.get("dimensions") != OBSERVATION_DIMENSIONS
    ):
        raise ManifestValidationError("only shared RL state schema v2 with 38 dimensions is activatable")


@dataclass(frozen=True)
class ActivationManifest:
    """The immutable store record created by a successful approval."""

    manifest_id: str
    candidate_manifest_id: str
    source_manifest_id: str
    artifact_path: str
    artifact_sha256: str
    source_model_sha256s: tuple[str, ...]
    tenant_id: str


@dataclass(frozen=True)
class LiveStateSignal:
    """A point-in-time supervised signal consumed by the shared PPO state."""

    source_dataset_id: str
    model_sha256: str
    sample_id: str
    source_bar_at: datetime
    decision_bar_at: datetime
    available_at: datetime
    probability_up: float
    normalized_entropy: float

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> LiveStateSignal:
        if not isinstance(value, Mapping):
            raise SignalValidationError("live signal must be a mapping")
        dataset_id = value.get("source_dataset_id", value.get("dataset_id", value.get("manifest_id")))
        return cls(
            source_dataset_id=_hash(dataset_id, "signal source dataset ID"),
            model_sha256=_hash(value.get("model_sha256"), "signal model hash"),
            sample_id=_hash(value.get("sample_id"), "signal sample ID"),
            source_bar_at=_timestamp(value.get("source_bar_at", value.get("source_timestamp")), "signal source bar"),
            decision_bar_at=_timestamp(
                value.get("decision_bar_at", value.get("decision_timestamp", value.get("timestamp"))),
                "signal decision bar",
            ),
            available_at=_timestamp(value.get("available_at"), "signal availability"),
            probability_up=_finite(value.get("probability_up", value.get("probability")), "signal probability"),
            normalized_entropy=_finite(value.get("normalized_entropy", value.get("uncertainty")), "signal uncertainty"),
        )


@dataclass(frozen=True)
class PredictionSuggestion:
    """Bounded model output; intentionally contains no order or execution fields."""

    action: int
    probability: float | None


# A loader seam makes integrity and lifecycle tests independent of an installed SB3.
ModelLoader = Callable[[Path], Any]


class SharedCandidateServingAdapter:
    """Approve and read one exact shared PPO candidate without mutating production.

    ``experience_store`` must be the tenant-scoped ``DurableExperienceStore``
    described by the shared-learning contract.  ``candidate_root`` is the only
    filesystem root searched; a candidate path outside it is never accepted.
    """

    def __init__(
        self,
        experience_store: Any,
        candidate_root: str | Path,
        *,
        max_signal_age: timedelta = timedelta(days=1),
        model_loader: ModelLoader | None = None,
    ) -> None:
        if experience_store is None or not isinstance(getattr(experience_store, "tenant_id", None), str):
            raise ValueError("a tenant-scoped durable experience store is required")
        if not isinstance(candidate_root, (str, Path)):
            raise ValueError("candidate_root is required")
        if max_signal_age <= timedelta(0):
            raise ValueError("max_signal_age must be positive")
        self.store = experience_store
        self.tenant_id = experience_store.tenant_id
        self.candidate_root = Path(candidate_root).expanduser().resolve()
        self.max_signal_age = max_signal_age
        self._model_loader = model_loader
        self._activation: ActivationManifest | None = None
        self._model: Any | None = None

    # ---- immutable manifest and artifact approval -------------------------

    def _get_manifest(self, manifest_id: str, expected_type: str) -> tuple[dict[str, Any], dict[str, Any]]:
        manifest_id = _hash(manifest_id, "manifest ID")
        record = self.store.get_manifest(manifest_id)
        if not isinstance(record, Mapping):
            raise ManifestValidationError("manifest is absent from the tenant-scoped store")
        if record.get("tenant_id") != self.tenant_id:
            raise ManifestValidationError("manifest belongs to another tenant")
        if record.get("manifest_type") != expected_type:
            raise ManifestValidationError("manifest type does not match the requested lifecycle")
        if record.get("manifest_id") != manifest_id or record.get("manifest_sha256") != manifest_id:
            raise ManifestValidationError("manifest identity or content hash is invalid")
        manifest = record.get("manifest")
        if not isinstance(manifest, Mapping):
            raise ManifestValidationError("stored manifest JSON is invalid")
        if manifest.get("manifest_id") != manifest_id or manifest.get("tenant_id") != self.tenant_id:
            raise ManifestValidationError("stored manifest identity or tenant is invalid")
        if _digest_without_id(manifest) != manifest_id:
            raise ManifestValidationError("manifest content hash does not match its ID")
        return dict(record), dict(manifest)

    def _validate_candidate(self, candidate_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        candidate_record, candidate = self._get_manifest(candidate_id, CANDIDATE_MANIFEST_TYPE)
        if candidate.get("promotion_state") != "candidate_requires_review":
            raise ManifestValidationError("candidate is not in immutable review-only state")
        if candidate.get("serving_state") != "not_serving":
            raise ManifestValidationError("candidate serving state is not review-only")
        _check_state_contract(candidate.get("rl_state"), "candidate rl_state")
        source_id = candidate.get("source_manifest_id")
        if not isinstance(source_id, str) or not source_id:
            raise ManifestValidationError("candidate source manifest ID is missing")
        if candidate_record.get("source_manifest_id") != source_id:
            raise ManifestValidationError("candidate source link is inconsistent")
        source_record, source = self._get_manifest(source_id, DATASET_MANIFEST_TYPE)
        if source.get("manifest_id") != source_id or source_record.get("manifest_id") != source_id:
            raise ManifestValidationError("candidate source dataset identity is inconsistent")
        _check_state_contract(source.get("rl_state"), "source rl_state")
        if candidate.get("source_data_sha256") != source.get("source_data_sha256"):
            raise ManifestValidationError("candidate source data hash does not match dataset")
        if candidate.get("source_candles_sha256") != source.get("source_candles_sha256"):
            raise ManifestValidationError("candidate candle hash does not match dataset")
        evaluation = candidate.get("evaluation")
        if not isinstance(evaluation, Mapping):
            raise ManifestValidationError("final-OOS evaluation evidence is missing")
        if (
            evaluation.get("role") != "final_oos"
            or type(evaluation.get("evaluation_passes")) is not int
            or evaluation.get("evaluation_passes") != 1
        ):
            raise ManifestValidationError("candidate lacks exactly one final-OOS evaluation")
        if type(evaluation.get("signal_count")) is not int or evaluation["signal_count"] < 1:
            raise ManifestValidationError("final-OOS signal evidence is missing")
        metrics = evaluation.get("metrics")
        if not isinstance(metrics, Mapping) or not metrics:
            raise ManifestValidationError("final-OOS metrics are missing")
        if any(not math.isfinite(float(value)) for value in metrics.values()):
            raise ManifestValidationError("final-OOS metrics must be finite")
        training = candidate.get("training")
        if not isinstance(training, Mapping) or training.get("training_role") != "oof":
            raise ManifestValidationError("candidate does not prove OOF-only training")
        artifact = candidate.get("artifact")
        if not isinstance(artifact, Mapping):
            raise ArtifactIntegrityError("candidate artifact identity is missing")
        filename = artifact.get("filename")
        if not isinstance(filename, str) or not filename or Path(filename).name != filename:
            raise ArtifactIntegrityError("candidate artifact filename is not a local basename")
        _hash(artifact.get("sha256"), "candidate artifact hash")
        return candidate_record, candidate, source

    @staticmethod
    def _source_model_hashes(source: Mapping[str, Any]) -> tuple[str, ...]:
        """Collect the ML model identities that can author a live signal."""
        hashes: set[str] = set()
        for key in ("model_sha256", "source_model_sha256"):
            value = source.get(key)
            if isinstance(value, str) and SHA256_RE.fullmatch(value):
                hashes.add(value)
        for item in source.get("fold_models", ()):
            if (
                isinstance(item, Mapping)
                and isinstance(item.get("model_sha256"), str)
                and SHA256_RE.fullmatch(item["model_sha256"])
            ):
                hashes.add(item["model_sha256"])
        final = source.get("final_oos_model")
        if (
            isinstance(final, Mapping)
            and isinstance(final.get("model_sha256"), str)
            and SHA256_RE.fullmatch(final["model_sha256"])
        ):
            hashes.add(final["model_sha256"])
        for item in source.get("source_model_sha256s", ()):
            if isinstance(item, str) and SHA256_RE.fullmatch(item):
                hashes.add(item)
        return tuple(sorted(hashes))

    def _resolve_artifact(self, candidate_id: str, candidate: Mapping[str, Any]) -> Path:
        artifact_name = str(candidate["artifact"]["filename"])
        if not self.candidate_root.exists() or not self.candidate_root.is_dir():
            raise ArtifactIntegrityError("configured candidate root is absent")
        candidates: list[Path] = []
        # Candidate training writes a sidecar in the leaf directory.  Matching
        # that sidecar prevents a same-named artifact from another candidate.
        for sidecar in self.candidate_root.rglob("candidate_manifest.json"):
            try:
                if sidecar.is_symlink():
                    continue
                local = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if local.get("manifest_id") == candidate_id and _digest_without_id(local) == candidate_id:
                candidates.append(sidecar.parent / artifact_name)
        if not candidates:
            # A durable manifest is authoritative; a candidate-id directory is
            # still an exact, confined lookup for deployments that omit sidecars.
            exact_dir = self.candidate_root / candidate_id
            if exact_dir.is_dir():
                candidates = list(exact_dir.rglob(artifact_name))
        candidates = [path for path in candidates if path.is_file() and not path.is_symlink()]
        unique = {path.resolve() for path in candidates}
        if len(unique) != 1:
            raise ArtifactIntegrityError("exact candidate artifact is absent or ambiguous")
        path = next(iter(unique))
        try:
            path.relative_to(self.candidate_root)
        except ValueError as exc:
            raise ArtifactIntegrityError("candidate artifact escapes configured root") from exc
        expected = str(candidate["artifact"]["sha256"])
        if _sha256_file(path) != expected:
            raise ArtifactIntegrityError("candidate artifact SHA-256 does not match its manifest")
        return path

    @staticmethod
    def _review_value(references: Mapping[str, Any], *names: str) -> Any:
        for name in names:
            if name in references and references[name] not in (None, "", [], {}):
                return references[name]
        raise ManifestValidationError(f"review reference is missing: {names[0]}")

    def approve_candidate(
        self,
        candidate_manifest_id: str,
        *,
        reviewer_identity: Mapping[str, Any] | None = None,
        review_references: Mapping[str, Any] | None = None,
        baseline_comparison: Any = None,
        state_compatibility: Any = None,
        final_oos_evidence: Any = None,
        approval_id: str | None = None,
        role: str | None = None,
        two_factor_verified: Any = None,
    ) -> ActivationManifest:
        """Create or replay one immutable activation manifest after review.

        The approval request is intentionally stricter than a role check: the
        identity is explicit, the role is exactly ``superadmin``, and the 2FA
        value must be the literal boolean ``True`` (not truthy text or ``1``).
        """
        if not isinstance(reviewer_identity, Mapping):
            raise ManifestValidationError("explicit superadmin identity is required")
        identity = dict(reviewer_identity)
        identity_id = identity.get("user_id", identity.get("id", identity.get("identity")))
        if not isinstance(identity_id, str) or not identity_id.strip():
            raise ManifestValidationError("explicit superadmin identity is required")
        actual_role = identity.get("role", role)
        verified = identity.get("two_factor_verified", two_factor_verified)
        if actual_role != "superadmin":
            raise ManifestValidationError("superadmin role is required")
        if verified is not True:
            raise ManifestValidationError("verified 2FA must be the literal True")
        refs = dict(review_references or {})
        if final_oos_evidence is not None:
            refs["final_oos_evidence"] = final_oos_evidence
        if baseline_comparison is not None:
            refs["baseline_comparison"] = baseline_comparison
        if state_compatibility is not None:
            refs["state_compatibility"] = state_compatibility
        final_ref = self._review_value(refs, "final_oos_evidence", "final_oos", "final_oos_reference")
        baseline_ref = self._review_value(refs, "baseline_comparison", "baseline", "baseline_reference")
        state_ref = self._review_value(refs, "state_compatibility", "state", "state_compatibility_reference")
        candidate_record, candidate, source = self._validate_candidate(candidate_manifest_id)
        artifact_path = self._resolve_artifact(candidate_manifest_id, candidate)
        artifact_hash = str(candidate["artifact"]["sha256"])
        source_model_hashes = self._source_model_hashes(source)
        if not source_model_hashes:
            raise ManifestValidationError("source dataset has no hash-bound ML prediction model identities")

        if approval_id is not None and (not isinstance(approval_id, str) or not approval_id.strip()):
            raise ManifestValidationError("approval_id cannot be empty")
        stable_approval = (
            approval_id
            or "review:"
            + hashlib.sha256(_canonical({"identity": identity_id, "refs": refs}).encode("utf-8")).hexdigest()
        )
        activation_core: dict[str, Any] = {
            "schema_version": ACTIVATION_SCHEMA,
            "tenant_id": self.tenant_id,
            "candidate_manifest_id": candidate_manifest_id,
            # The database source link is also passed below as candidate_id;
            # keep the dataset link explicit in the immutable JSON payload.
            "source_manifest_id": candidate_manifest_id,
            "dataset_manifest_id": str(candidate["source_manifest_id"]),
            "candidate_manifest_sha256": candidate_manifest_id,
            "source_manifest_sha256": str(source["manifest_id"]),
            "source_model_sha256s": list(source_model_hashes),
            "artifact_sha256": artifact_hash,
            "artifact_filename": artifact_path.name,
            "state": {"version": 2, "dimensions": OBSERVATION_DIMENSIONS},
            "approval": {
                "approval_id": stable_approval,
                "identity": identity_id,
                "role": "superadmin",
                "two_factor_verified": True,
                "final_oos_evidence": final_ref,
                "baseline_comparison": baseline_ref,
                "state_compatibility": state_ref,
            },
            "activation_state": "approved",
            "production_registry_unchanged": True,
        }
        activation_id = _digest_without_id(activation_core)
        activation_manifest = {**activation_core, "manifest_id": activation_id}
        # register_manifest is content-addressed/idempotent and links the new
        # activation to the candidate.  No candidate row or registry pointer is
        # updated.
        self.store.register_manifest(
            activation_manifest,
            manifest_type=ACTIVATION_MANIFEST_TYPE,
            source_manifest_id=candidate_manifest_id,
        )
        self._activation = ActivationManifest(
            manifest_id=activation_id,
            candidate_manifest_id=candidate_manifest_id,
            source_manifest_id=str(candidate["source_manifest_id"]),
            artifact_path=str(artifact_path),
            artifact_sha256=artifact_hash,
            source_model_sha256s=source_model_hashes,
            tenant_id=self.tenant_id,
        )
        self._model = None
        del candidate_record
        return self._activation

    # Common spelling used by callers that treat approval as activation.
    activate_candidate = approve_candidate
    approve = approve_candidate
    activate = approve_candidate

    @property
    def activation(self) -> ActivationManifest | None:
        return self._activation

    def load_activation(self, activation_manifest_id: str) -> ActivationManifest:
        """Rehydrate one approved activation from the tenant store after restart."""
        _record, activation = self._get_manifest(activation_manifest_id, ACTIVATION_MANIFEST_TYPE)
        if activation.get("activation_state") != "approved":
            raise ManifestValidationError("activation manifest is not approved")
        if activation.get("production_registry_unchanged") is not True:
            raise ManifestValidationError("activation manifest violates the review-only serving boundary")
        state = activation.get("state")
        _check_state_contract(state, "activation state")
        candidate_id = _hash(activation.get("candidate_manifest_id"), "candidate manifest ID")
        if activation.get("source_manifest_id") != candidate_id:
            raise ManifestValidationError("activation candidate source link is inconsistent")
        if _record.get("source_manifest_id") != candidate_id:
            raise ManifestValidationError("activation store source link is inconsistent")
        _candidate_record, candidate, source = self._validate_candidate(candidate_id)
        if activation.get("dataset_manifest_id") != candidate.get("source_manifest_id"):
            raise ManifestValidationError("activation dataset link is inconsistent")
        if activation.get("candidate_manifest_sha256") != candidate_id:
            raise ManifestValidationError("activation candidate hash is inconsistent")
        artifact_path = self._resolve_artifact(candidate_id, candidate)
        artifact_hash = str(candidate["artifact"]["sha256"])
        if activation.get("artifact_sha256") != artifact_hash:
            raise ArtifactIntegrityError("activation artifact hash does not match candidate")
        source_models = self._source_model_hashes(source)
        if not source_models or activation.get("source_model_sha256s") != list(source_models):
            raise ManifestValidationError("activation ML model provenance is inconsistent")
        revoked = self.store.list_events(
            dataset_id=activation_manifest_id,
            event_type="shared_rl_activation_revoked",
            limit=20_000,
        )
        if revoked:
            raise ManifestValidationError("activation has been revoked")
        self._activation = ActivationManifest(
            manifest_id=activation_manifest_id,
            candidate_manifest_id=candidate_id,
            source_manifest_id=str(candidate["source_manifest_id"]),
            artifact_path=str(artifact_path),
            artifact_sha256=artifact_hash,
            source_model_sha256s=source_models,
            tenant_id=self.tenant_id,
        )
        self._model = None
        return self._activation

    def revoke_activation(
        self,
        activation_manifest_id: str,
        *,
        reviewer_identity: Mapping[str, Any],
        reason_code: str,
        occurred_at: datetime | None = None,
    ) -> str:
        """Append a verified-superadmin revocation event; history stays immutable."""
        activation_record, activation = self._get_manifest(activation_manifest_id, ACTIVATION_MANIFEST_TYPE)
        if not isinstance(reviewer_identity, Mapping):
            raise ManifestValidationError("explicit superadmin identity is required")
        reviewer_id = reviewer_identity.get("user_id")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise ManifestValidationError("explicit superadmin identity is required")
        if reviewer_identity.get("role") != "superadmin":
            raise ManifestValidationError("superadmin role is required")
        if reviewer_identity.get("two_factor_verified") is not True:
            raise ManifestValidationError("verified 2FA must be the literal True")
        if activation_record.get("source_manifest_id") != activation.get("candidate_manifest_id"):
            raise ManifestValidationError("activation store source link is inconsistent")
        if not isinstance(reason_code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", reason_code):
            raise ManifestValidationError("reason_code must be a bounded lowercase code")
        stamp = occurred_at or datetime.now(UTC)
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ManifestValidationError("occurred_at must be timezone-aware")
        identity = {
            "activation_manifest_id": activation_manifest_id,
            "reviewer_id": reviewer_id,
            "reason_code": reason_code,
        }
        existing = self.store.list_events(
            dataset_id=activation_manifest_id,
            event_type="shared_rl_activation_revoked",
            limit=20_000,
        )
        if existing:
            if self._activation and self._activation.manifest_id == activation_manifest_id:
                self._activation = None
                self._model = None
            return existing[0].event_id
        event = self.store.append(
            event_type="shared_rl_activation_revoked",
            idempotency_key="shared-rl-revocation:v1:"
            + hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest(),
            occurred_at=stamp,
            available_at=stamp,
            dataset_id=activation_manifest_id,
            payload={
                "record_type": "shared_rl_activation_revocation",
                "activation_manifest_id": activation_manifest_id,
                "reviewer_id": reviewer_id,
                "reviewer_role": "superadmin",
                "two_factor_verified": True,
                "reason_code": reason_code,
            },
        )
        if self._activation and self._activation.manifest_id == activation_manifest_id:
            self._activation = None
            self._model = None
        return event.event_id

    # ---- versioned state and signal seam -----------------------------------

    def validate_signal(
        self,
        signal: LiveStateSignal | Mapping[str, Any],
        *,
        decision_bar_at: datetime | str,
        preceding_source_bar_at: datetime | str,
        now: datetime | str | None = None,
    ) -> LiveStateSignal:
        if self._activation is None:
            raise SignalValidationError("no approved candidate activation is loaded")
        parsed = signal if isinstance(signal, LiveStateSignal) else LiveStateSignal.from_mapping(signal)
        decision = _timestamp(decision_bar_at, "decision bar")
        preceding = _timestamp(preceding_source_bar_at, "preceding source bar")
        if parsed.decision_bar_at != decision:
            raise SignalValidationError("signal decision timestamp mismatches decision bar")
        if parsed.source_bar_at != preceding or parsed.source_bar_at >= decision:
            raise SignalValidationError("signal source bar is not strictly before decision bar")
        if parsed.available_at > parsed.source_bar_at:
            raise SignalValidationError("signal was not available by the preceding source bar")
        reference_now = _timestamp(now, "now") if now is not None else decision
        if reference_now < parsed.available_at:
            raise SignalValidationError("signal availability is in the future")
        if reference_now - parsed.available_at > self.max_signal_age:
            raise SignalValidationError("signal is stale")
        if parsed.source_dataset_id != self._activation.source_manifest_id:
            raise SignalValidationError("signal source dataset mismatches activation")
        if parsed.model_sha256 not in self._activation.source_model_sha256s:
            raise SignalValidationError("signal model hash mismatches activated source model")
        list_events = getattr(self.store, "list_events", None)
        if callable(list_events):
            events = list_events(
                dataset_id=parsed.source_dataset_id,
                event_type="ml_prediction",
                limit=20_000,
            )
            matching = [
                event
                for event in events
                if getattr(event, "sample_id", None) == parsed.sample_id
                and getattr(event, "model_sha256", None) == parsed.model_sha256
            ]
            if not matching:
                raise SignalValidationError("signal sample is not a persisted source prediction")
            if not any(
                _stored_timestamp(event.occurred_at, "source prediction timestamp") == parsed.source_bar_at
                and event.available_at is not None
                and _stored_timestamp(event.available_at, "source prediction availability") <= parsed.source_bar_at
                for event in matching
            ):
                raise SignalValidationError("signal sample timestamp is not bound to its source prediction")
        try:
            expected_entropy = _normalized_binary_entropy(parsed.probability_up)
        except ValueError as exc:
            raise SignalValidationError("signal probability is outside [0, 1]") from exc
        if not 0.0 <= parsed.probability_up <= 1.0 or not math.isclose(
            parsed.normalized_entropy, expected_entropy, rel_tol=0.0, abs_tol=1e-6
        ):
            raise SignalValidationError("signal probability or uncertainty is invalid")
        return parsed

    @staticmethod
    def build_observation(
        technical_features: Sequence[float],
        *,
        position: float,
        unrealized_pnl: float,
        steps_held: float,
        probability_up: float,
    ) -> np.ndarray:
        """Build exactly ``[32 technical, position, PnL, held, p, entropy, 1]``."""
        try:
            technical = np.asarray(list(technical_features), dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise SignalValidationError("technical features must be numeric") from exc
        if technical.shape != (TECHNICAL_DIMENSIONS,) or not np.isfinite(technical).all():
            raise SignalValidationError("technical features must be finite and exactly 32-dimensional")
        pos = _finite(position, "position")
        pnl = _finite(unrealized_pnl, "unrealized_pnl")
        held = _finite(steps_held, "steps_held")
        probability = _finite(probability_up, "probability_up")
        if not 0.0 <= probability <= 1.0:
            raise SignalValidationError("probability_up must be within [0, 1]")
        if held < 0.0:
            raise SignalValidationError("steps_held cannot be negative")
        if not -1.0 <= pos <= 1.0:
            raise SignalValidationError("position must be within [-1, 1]")
        vector = np.concatenate(
            [
                technical,
                np.asarray(
                    [
                        pos,
                        float(np.clip(pnl, -1.0, 1.0)),
                        min(held / 100.0, 1.0),
                        probability,
                        _normalized_binary_entropy(probability),
                        1.0,
                    ],
                    dtype=np.float64,
                ),
            ]
        )
        if vector.shape != (OBSERVATION_DIMENSIONS,) or not np.isfinite(vector).all():
            raise SignalValidationError("shared observation violates the 38-dimensional finite contract")
        return vector.astype(np.float32)

    def build_live_observation(
        self,
        technical_features: Sequence[float],
        *,
        position: float,
        unrealized_pnl: float,
        steps_held: float,
        signal: LiveStateSignal | Mapping[str, Any],
        decision_bar_at: datetime | str,
        preceding_source_bar_at: datetime | str,
        now: datetime | str | None = None,
    ) -> np.ndarray:
        parsed = self.validate_signal(
            signal,
            decision_bar_at=decision_bar_at,
            preceding_source_bar_at=preceding_source_bar_at,
            now=now,
        )
        return self.build_observation(
            technical_features,
            position=position,
            unrealized_pnl=unrealized_pnl,
            steps_held=steps_held,
            probability_up=parsed.probability_up,
        )

    # ---- bounded, non-executing model suggestion --------------------------

    def _load(self) -> Any:
        if self._activation is None:
            raise SharedCandidateServingError("candidate must be approved before loading")
        path = Path(self._activation.artifact_path)
        if _sha256_file(path) != self._activation.artifact_sha256:
            raise ArtifactIntegrityError("activated artifact changed after approval")
        if self._model_loader is not None:
            self._model = self._model_loader(path)
        else:
            try:
                PPO = importlib.import_module("stable_baselines3").PPO
            except ImportError as exc:
                raise SharedCandidateServingError("stable-baselines3 is required to load PPO") from exc
            self._model = PPO.load(str(path), device="cpu")
        return self._model

    def predict_suggestion(
        self,
        technical_features: Sequence[float],
        *,
        position: float,
        unrealized_pnl: float,
        steps_held: float,
        signal: LiveStateSignal | Mapping[str, Any],
        decision_bar_at: datetime | str,
        preceding_source_bar_at: datetime | str,
        now: datetime | str | None = None,
    ) -> PredictionSuggestion:
        observation = self.build_live_observation(
            technical_features,
            position=position,
            unrealized_pnl=unrealized_pnl,
            steps_held=steps_held,
            signal=signal,
            decision_bar_at=decision_bar_at,
            preceding_source_bar_at=preceding_source_bar_at,
            now=now,
        )
        return self.predict_observation(observation)

    def predict_observation(self, observation: Sequence[float] | np.ndarray) -> PredictionSuggestion:
        """Score one prevalidated v2 state without rebuilding or changing it."""
        try:
            observation = np.asarray(observation, dtype=np.float32)
        except (TypeError, ValueError) as exc:
            raise SignalValidationError("observation must be numeric") from exc
        if observation.shape != (OBSERVATION_DIMENSIONS,) or not np.isfinite(observation).all():
            raise SignalValidationError("observation must be finite and exactly 38-dimensional")
        model = self._model or self._load()
        try:
            raw_action, _ = model.predict(observation, deterministic=True)
            action = int(np.asarray(raw_action).reshape(-1)[0])
        except Exception as exc:
            raise SharedCandidateServingError("candidate prediction failed") from exc
        if action not in (0, 1, 2):
            raise SharedCandidateServingError("candidate returned an unbounded action suggestion")
        probability: float | None = None
        # SB3 policy probabilities are optional; absence stays explicit rather
        # than being reported as a fabricated neutral confidence.
        try:
            torch = importlib.import_module("torch")

            obs_tensor = model.policy.obs_to_tensor(observation[None])[0]
            with torch.no_grad():
                dist = model.policy.get_distribution(obs_tensor)
                probabilities = np.asarray(dist.distribution.probs.detach().cpu().numpy()).reshape(-1)
            if probabilities.size != 3 or not np.isfinite(probabilities).all() or np.any(probabilities < 0):
                raise ValueError("invalid action probabilities")
            total = float(probabilities.sum())
            if total <= 0:
                raise ValueError("invalid action probability sum")
            probability = float(np.clip(probabilities[action] / total, 0.0, 1.0))
        except Exception:
            probability = None
        return PredictionSuggestion(action=action, probability=probability)

    # Friendly aliases for integrations that call the seam by its domain name.
    build_state = build_live_observation
    predict = predict_suggestion


# Public function aliases keep the observation contract usable without creating
# an adapter or loading a model.
build_shared_observation = SharedCandidateServingAdapter.build_observation
SharedCandidateServing = SharedCandidateServingAdapter
SharedCandidateActivationAdapter = SharedCandidateServingAdapter
SharedPPOCandidateServingAdapter = SharedCandidateServingAdapter

__all__ = [
    "ACTIVATION_MANIFEST_TYPE",
    "ACTIVATION_SCHEMA",
    "ActivationManifest",
    "ArtifactIntegrityError",
    "LiveStateSignal",
    "ManifestValidationError",
    "OBSERVATION_DIMENSIONS",
    "OBSERVATION_SCHEMA",
    "PredictionSuggestion",
    "SharedCandidateServing",
    "SharedCandidateActivationAdapter",
    "SharedCandidateServingAdapter",
    "SharedCandidateServingError",
    "SharedPPOCandidateServingAdapter",
    "SignalValidationError",
    "build_shared_observation",
]
