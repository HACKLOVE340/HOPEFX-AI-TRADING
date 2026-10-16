# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Wire contracts for the bounded runner. Standard library only, on purpose.

The runner is a **separate trust domain** from the application. Everything here
therefore depends on nothing from ``api/``, ``ai/`` or ``core/``: no FastAPI, no
Pydantic, no httpx, no settings object, no ORM. If the runner shared a dependency
with the control plane, "the runner refuses" would be a statement about code the
control plane could change, which is not a boundary — it is a convention.

The shapes below are the runner's half of the contract that
``ai/job_runner_client.py`` implements the other end of:

    POST /v1/jobs              {payload..., "signature": hex}
    GET  /v1/jobs/{job_id}
    POST /v1/jobs/{job_id}/cancel
    GET  /v1/catalog

Validation is hand-written rather than declarative, and that is a deliberate
trade: the rules the runner enforces are about *identity* (does this digest match
the bytes, is this kit one of mine, has this request's deadline passed) and each
one names the exact thing it rejected. A schema error message that says
"validation error for JobRequest" would not.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

#: The runner's own catalogue of what it implements. A kit version that is not in
#: here cannot run, whatever the control plane's catalogue says — the two
#: catalogues are separate authorities and this is the one that decides execution.
RUNNER_CATALOG_SCHEMA = 1

#: Job states, in the order they are reached. ``verified`` and ``dispatched`` are
#: distinct from ``running`` because the gap between them is where the interesting
#: failures live (a handler that cannot be loaded, a digest that stopped matching).
STATE_RECEIVED = "received"
STATE_VERIFIED = "verified"
STATE_REFUSED = "refused"
STATE_RUNNING = "running"
STATE_SUCCEEDED = "succeeded"
STATE_FAILED = "failed"
STATE_CANCELLED = "cancelled"
STATE_TIMED_OUT = "timed_out"

TERMINAL_STATES = frozenset({STATE_REFUSED, STATE_SUCCEEDED, STATE_FAILED, STATE_CANCELLED, STATE_TIMED_OUT})

#: The refusal reasons this runner can produce. Closed set: a reason that is not
#: here is a bug, and ``tests`` asserts the surface against it.
REFUSAL_SECRET_MISSING = "runner_secret_missing"  # noqa: S105  # pragma: allowlist secret
REFUSAL_SIGNATURE_INVALID = "signature_invalid"
REFUSAL_REQUEST_MALFORMED = "request_malformed"
REFUSAL_EXPIRED = "request_expired"
REFUSAL_KIT_UNKNOWN = "kit_not_in_runner_catalog"
REFUSAL_KIT_REVOKED = "kit_revoked"
REFUSAL_HANDLER_DIGEST_MISMATCH = "handler_digest_mismatch"
REFUSAL_HANDLER_ABSENT = "handler_absent"
REFUSAL_SECURITY_REVIEW_PENDING = "security_review_pending"
REFUSAL_NETWORK_REQUESTED = "network_not_disabled"
REFUSAL_ENVIRONMENT_NOT_PAPER = "environment_stronger_than_paper"
REFUSAL_DATASET_UNKNOWN = "dataset_not_resolvable"
REFUSAL_DATASET_DIGEST_MISMATCH = "dataset_digest_mismatch"
REFUSAL_DATASET_ABSENT = "dataset_absent"
#: Reading back what a job produced. These are refusals with distinct names rather
#: than one 404 because each names a different fault and an operator acting on the
#: wrong one looks in the wrong place: the job is unknown, the job declares no such
#: artifact, or the file is there and its bytes are no longer the bytes the record
#: measured — the last being the only one that means "this evidence was altered".
REFUSAL_JOB_NOT_FOUND = "job_not_found"
REFUSAL_ARTIFACT_ABSENT = "artifact_not_in_record"
REFUSAL_ARTIFACT_CHANGED = "artifact_bytes_changed_since_measurement"

REFUSAL_REASONS = frozenset(
    {
        REFUSAL_SECRET_MISSING,
        REFUSAL_SIGNATURE_INVALID,
        REFUSAL_REQUEST_MALFORMED,
        REFUSAL_EXPIRED,
        REFUSAL_KIT_UNKNOWN,
        REFUSAL_KIT_REVOKED,
        REFUSAL_HANDLER_DIGEST_MISMATCH,
        REFUSAL_HANDLER_ABSENT,
        REFUSAL_SECURITY_REVIEW_PENDING,
        REFUSAL_NETWORK_REQUESTED,
        REFUSAL_ENVIRONMENT_NOT_PAPER,
        REFUSAL_DATASET_UNKNOWN,
        REFUSAL_DATASET_DIGEST_MISMATCH,
        REFUSAL_DATASET_ABSENT,
        REFUSAL_JOB_NOT_FOUND,
        REFUSAL_ARTIFACT_ABSENT,
        REFUSAL_ARTIFACT_CHANGED,
    }
)

#: Hard ceilings. A request may ask for LESS than these and never more: the caps
#: are the runner's, not the caller's, and they are read from the release record
#: so a kit can narrow them but no caller can widen them.
MAX_TIMEOUT_SECONDS = 900
MAX_OUTPUT_BYTES = 1_000_000
MAX_ARTIFACT_BYTES = 16_000_000
#: One artifact's name may not escape the job's artifact directory.
MAX_ARTIFACTS_PER_JOB = 32
MAX_ARTIFACT_NAME = 128
#: Ceiling on a dispatch body. A job manifest is a few kilobytes; anything above
#: this is not a manifest and is rejected before it is parsed.
MAX_REQUEST_BYTES = 1_000_000
#: Progress events are bounded too. An unbounded event stream is a denial of
#: service against the runner's own store, and the console cannot render it.
MAX_PROGRESS_EVENTS = 2000


class RequestRefused(Exception):
    """A refusal with a reason from :data:`REFUSAL_REASONS` and a readable detail.

    Refusals travel as values rather than as exceptions all the way to the HTTP
    layer — this type exists so that the *verification* step can raise and have its
    reason preserved verbatim, not so that a route can catch it and invent a
    message.
    """

    def __init__(self, reason: str, detail: str) -> None:
        if reason not in REFUSAL_REASONS:
            raise ValueError(f"{reason!r} is not a runner refusal reason; add it to REFUSAL_REASONS first")
        super().__init__(detail)
        self.reason = reason
        self.detail = detail

    def as_dict(self) -> dict[str, str]:
        return {"reason": self.reason, "detail": self.detail}


def canonical_bytes(payload: dict[str, Any]) -> bytes:
    """The exact bytes the signature covers.

    ``sort_keys``, ``separators`` and ``ensure_ascii=False`` are spelled out
    because the other end of this contract (``ai/job_runner_client.py::_signed``)
    signs ``json.dumps(payload, sort_keys=True, separators=(",", ":"))``. A
    different default here — an added space, a different key order, an escaped
    non-ASCII character — would make every dispatch fail signature verification,
    and the failure would look like a wrong secret.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _is_hex(value: object, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and all(c in "0123456789abcdef" for c in value.lower())


@dataclass(frozen=True)
class DatasetBinding:
    """The dataset, resolved by the runner against its own root.

    ``file`` is a repository-relative path recorded by the control plane as part of
    the pinned identity. The runner does **not** open that path directly: it maps
    the *basename* under its own read-only datasets root, so a manifest naming
    ``../../etc/passwd`` resolves to a file that does not exist inside the root
    rather than to one outside it. The digest is then measured, and a mismatch is a
    refusal — a path that traversal-resolved to some other file would fail there
    too, which is the point of measuring rather than trusting.
    """

    ref: str
    file: str
    sha256: str | None
    rows: int | None
    path: str
    measured_sha256: str

    @property
    def digest_agrees(self) -> bool:
        return self.sha256 is not None and self.sha256 == self.measured_sha256


@dataclass(frozen=True)
class JobRequest:
    """A dispatch as the runner receives it, after signature verification."""

    job_id: str
    job_type: str
    requested_by: str
    approval_ref: str
    created_at: int
    expires_at: int
    nonce: str
    environment: str
    network: str
    execution: dict[str, Any]
    parameters: dict[str, Any]
    resources: dict[str, Any]
    signature: str = ""

    @classmethod
    def parse(cls, payload: dict[str, Any]) -> JobRequest:
        if not isinstance(payload, dict):
            raise RequestRefused(REFUSAL_REQUEST_MALFORMED, "the request body is not a JSON object")

        required = ("job_id", "job_type", "requested_by", "approval_ref", "created_at", "expires_at", "execution")
        missing = [key for key in required if key not in payload]
        if missing:
            raise RequestRefused(REFUSAL_REQUEST_MALFORMED, f"the request is missing {missing}")
        if not _is_hex(payload.get("nonce"), 32):
            raise RequestRefused(REFUSAL_REQUEST_MALFORMED, "nonce must be 32 hex characters")
        execution = payload.get("execution")
        if not isinstance(execution, dict):
            raise RequestRefused(REFUSAL_REQUEST_MALFORMED, "execution must be an object carrying the kit identity")

        for key in ("created_at", "expires_at"):
            if not isinstance(payload.get(key), int) or isinstance(payload.get(key), bool):
                raise RequestRefused(REFUSAL_REQUEST_MALFORMED, f"{key} must be an integer unix timestamp")

        return cls(
            job_id=str(payload["job_id"]),
            job_type=str(payload["job_type"]),
            requested_by=str(payload["requested_by"]),
            approval_ref=str(payload["approval_ref"]),
            created_at=int(payload["created_at"]),
            expires_at=int(payload["expires_at"]),
            nonce=str(payload["nonce"]),
            environment=str(payload.get("environment") or ""),
            network=str(payload.get("network") or ""),
            execution=dict(execution),
            parameters=dict(payload.get("parameters") or {}),
            resources=dict(payload.get("resources") or {}),
            signature=str(payload.get("signature") or ""),
        )


@dataclass
class Artifact:
    name: str
    kind: str
    sha256: str
    bytes: int
    media_type: str
    path: str


@dataclass
class JobRecord:
    """What the runner knows about a job, and the whole of what it reports.

    ``progress`` is an append-only list. There is no percentage: the runner cannot
    know what fraction of a handler's work is done, and a progress bar that invents
    one is the defect the console-side design notes call out by name.
    """

    job_id: str
    job_type: str
    requested_by: str
    approval_ref: str
    state: str
    created_at: int
    expires_at: int
    kit: str | None = None
    kit_version: str | None = None
    handler_digest: str | None = None
    dataset_ref: str | None = None
    dataset_sha256: str | None = None
    started_at: float | None = None
    finished_at: float | None = None
    summary: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    unavailable: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    refusals: list[dict[str, str]] = field(default_factory=list)
    progress: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    cancellation_requested: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "job_type": self.job_type,
            "requested_by": self.requested_by,
            "approval_ref": self.approval_ref,
            "state": self.state,
            "terminal": self.state in TERMINAL_STATES,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "kit": self.kit,
            "kit_version": self.kit_version,
            "handler_digest": self.handler_digest,
            "dataset_ref": self.dataset_ref,
            "dataset_sha256": self.dataset_sha256,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "summary": self.summary,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "unavailable": self.unavailable,
            "artifacts": [
                {
                    "name": a.name,
                    "kind": a.kind,
                    "sha256": a.sha256,
                    "bytes": a.bytes,
                    "media_type": a.media_type,
                }
                for a in self.artifacts
            ],
            "refusals": self.refusals,
            "progress": self.progress,
            "error": self.error,
            "cancellation_requested": self.cancellation_requested,
        }
