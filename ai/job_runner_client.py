"""Narrow client for the private bounded HOPEFX AI Job Runner.

The browser and model never receive the shared secret. This client creates only
fixed job manifests and forwards status/artifacts back to AI Core.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

RunnerJobType = Literal["report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check"]
KIT_JOB_TYPES: tuple[RunnerJobType, ...] = ("report", "backtest", "walk_forward", "monte_carlo")
LEGACY_JOB_TYPES: tuple[RunnerJobType, ...] = ("test_suite", "docs_check")
SOURCE_REPOSITORY = "HACKLOVE340/hopefx-ai-execution-kits"
SOURCE_REVISION = "2412e62056a82a0048049c63861196cc15131621"
SOURCE_TREE_SHA256 = "bf916e61c0288b22dbe743955c3f6a816d9e0935130aad255058c8d77257976e"
TRUST_ROOT_TYPE = "runner_commit_pinned_digest_allowlist"
TRUST_ROOT_VERSION = 1
# SHA-256 of sorted, compact JSON from runner/allowlist.json.
ALLOWLIST_SHA256 = "bf0a45c36617448341065c4361bfc39ff46ec393f6579ae7da22786fb4afb827"
# SHA-256 of the validated, normalized snapshot, shared with result provenance.
# Source commit/tree separately pins the original bundled fixture bytes.
FIXTURE_SHA256 = "ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578"

KIT_DEFINITIONS: dict[str, dict[str, Any]] = {
    "report": {
        "kit_id": "report:v1.0.0",
        "handler_sha256": "243adda9d14c65ba2073a0ddff2ab42605de7179dbf71009be610472c1976dde",
        "contract_sha256": "43bb78b59f4a11bc29d3953d21fab18141a8640094a47e6b85c85a53664c63bd",
        "artifact_name": "report-result.json",
        "parameters": {"periods": 12},
    },
    "backtest": {
        "kit_id": "backtest:v1.0.0",
        "handler_sha256": "98ad1dac0906d8ac782ebbf940507714f5a96988e64b79a91269b9a9cc2cfc45",
        "contract_sha256": "477d46459eb4a3d8c055497f3f2b2eb8e7835e01b8dbf4a0db107f2d8b7061b9",
        "artifact_name": "backtest-result.json",
        "parameters": {"lookback": 3, "fee_rate": 0.001},
    },
    "walk_forward": {
        "kit_id": "walk_forward:v1.0.0",
        "handler_sha256": "918d147bdf24290e62658ad9c15d6ecfc06b75b2d0b816cae99ff295f0bcd6bc",
        "contract_sha256": "01f78856d76aea589fd80ff7a93b8bf07d4ea9b563457feeb3021d951c1eae2b",
        "artifact_name": "walk-forward-result.json",
        "parameters": {"train_fraction": 0.6, "folds": 3},
    },
    "monte_carlo": {
        "kit_id": "monte_carlo:v1.0.0",
        "handler_sha256": "a6f0885f0d3945dc4debc83b63d9ce8b889788ddd7062093b11257d8a487078c",
        "contract_sha256": "0a7acac451fd45292b39574a8d4bdb5307ec7818a71221a948d30aca131c784c",
        "artifact_name": "monte-carlo-result.json",
        "parameters": {"runs": 200, "seed": 42},
    },
}


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _expected_commit(value: str | None = None) -> str | None:
    configured = os.getenv("AI_JOB_RUNNER_EXPECTED_COMMIT", "") if value is None else value
    # Do not normalize uppercase, whitespace, short hashes, or moving refs.
    return configured if re.fullmatch(r"[0-9a-f]{40}", configured) else None


def runner_wiring_from_env() -> tuple[str, str, str]:
    """Read the runner endpoint wiring, in exactly one place (the bridge).

    Matches ``RunnerClient.__init__`` (``AI_JOB_RUNNER_URL``,
    ``AI_JOB_RUNNER_SECRET``, and the 40-char hex
    ``AI_JOB_RUNNER_EXPECTED_COMMIT``) declared in ``.env.example`` and the
    Compose files. Returns ``(base_url, secret, remedy)``; ``base_url`` and
    ``secret`` are ``""`` when any required value is unset/invalid, and
    ``remedy`` is the operator-facing sentence for that state.
    """
    base_url = os.environ.get("AI_JOB_RUNNER_URL", "").strip()
    secret = os.environ.get("AI_JOB_RUNNER_SECRET", "").strip()
    commit = _expected_commit()
    available = bool(base_url and secret and commit)
    remedy = (
        ""
        if available
        else (
            "Set AI_JOB_RUNNER_URL, AI_JOB_RUNNER_SECRET, and a 40-character lowercase hex "
            "AI_JOB_RUNNER_EXPECTED_COMMIT to a reviewed runner and restart; "
            "until then this deployment can describe and refuse, but not operate."
        )
    )
    if not available:
        return "", "", remedy
    return base_url, secret, remedy


def trust_root(runner_commit: str | None = None) -> dict[str, Any]:
    return {
        "type": TRUST_ROOT_TYPE,
        "version": TRUST_ROOT_VERSION,
        "runner_commit": _expected_commit(runner_commit),
        "allowlist_sha256": ALLOWLIST_SHA256,
    }


def execution_kit(job_type: str) -> dict[str, Any]:
    """Return the immutable allowlisted identity, never caller-provided values."""
    definition = KIT_DEFINITIONS[job_type]
    return {
        "source_repository": SOURCE_REPOSITORY,
        "source_revision": SOURCE_REVISION,
        "source_tree_sha256": SOURCE_TREE_SHA256,
        "kit_id": definition["kit_id"],
        "job_type": job_type,
        "contract_version": 1,
        "input_schema_version": 1,
        "handler_sha256": definition["handler_sha256"],
        "contract_sha256": definition["contract_sha256"],
        "artifact_name": definition["artifact_name"],
        "environment": "paper",
        "network": "disabled",
    }


def expected_runner_kits(expected_commit: str | None = None) -> list[dict[str, Any]]:
    """Exact approved catalog rows, including build identity and revocation/readiness."""
    return [
        {
            **kit,
            "source_repository": SOURCE_REPOSITORY,
            "source_tree_sha256": SOURCE_TREE_SHA256,
            "snapshot_sha256": FIXTURE_SHA256,
            "status": "approved",
            "revoked": False,
            "runner_commit": _expected_commit(expected_commit),
            "available": True,
            "unavailable_reason": None,
        }
        for kit in local_execution_kits()
    ]


def local_execution_kits() -> list[dict[str, Any]]:
    return [
        {
            "job_type": job_type,
            "kit_id": KIT_DEFINITIONS[job_type]["kit_id"],
            "source_revision": SOURCE_REVISION,
            "source_tree_sha256": SOURCE_TREE_SHA256,
            "handler_sha256": KIT_DEFINITIONS[job_type]["handler_sha256"],
            "contract_sha256": KIT_DEFINITIONS[job_type]["contract_sha256"],
            "artifact_name": KIT_DEFINITIONS[job_type]["artifact_name"],
            "snapshot_id": "synthetic-demo-v1",
            "snapshot_sha256": FIXTURE_SHA256,
            "classification": "synthetic",
            "parameters": dict(KIT_DEFINITIONS[job_type]["parameters"]),
        }
        for job_type in KIT_JOB_TYPES
    ]


class RunnerJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_type: RunnerJobType
    approval_ref: str = Field(..., min_length=1, max_length=128)
    requested_by: str = Field(..., min_length=1, max_length=128)
    # These options survive for the legacy v1 test/docs families only. Kit
    # submissions must be exactly job_type + approval_ref + requested_by.
    profile: Literal["smoke", "standard", "extended"] = "smoke"
    dataset_ref: Literal["approved_local_snapshot"] = "approved_local_snapshot"
    strategy_ref: str | None = Field(default=None, max_length=128)
    years: Literal["8", "20", "50"] = "8"
    runs: Literal["200", "1000"] = "200"

    @model_validator(mode="after")
    def kit_requests_have_no_caller_options(self) -> RunnerJobRequest:
        if self.job_type in KIT_JOB_TYPES:
            forbidden = {
                "profile",
                "dataset_ref",
                "strategy_ref",
                "years",
                "runs",
            } & self.model_fields_set
            if forbidden:
                raise ValueError("kit jobs accept only job_type, approval_ref, and requested_by")
        return self

    def payload(self, *, expected_commit: str | None = None) -> dict[str, Any]:
        now = int(time.time())
        payload: dict[str, Any] = {
            "job_id": str(uuid.uuid4()),
            "job_type": self.job_type,
            "requested_by": self.requested_by,
            "approval_ref": self.approval_ref,
            "created_at": now,
            "expires_at": now + 300,
            "nonce": uuid.uuid4().hex,
            "environment": "paper",
            "network": "disabled",
            "parameters": {
                "profile": self.profile,
                "dataset_ref": self.dataset_ref,
                "strategy_ref": self.strategy_ref,
                "years": self.years,
                "runs": self.runs,
            },
            "resources": {
                "timeout_seconds": 900,
                "max_output_bytes": 1_000_000,
                "max_artifact_bytes": 16_000_000,
            },
        }
        if self.job_type in KIT_JOB_TYPES:
            kit = execution_kit(self.job_type)
            snapshot = {
                "dataset_ref": "synthetic-demo-v1",
                "schema_version": 1,
                "classification": "synthetic",
                "source": "synthetic_fixture",
                "sha256": FIXTURE_SHA256,
            }
            parameters = {
                "dataset_ref": "synthetic-demo-v1",
                "parameters": dict(KIT_DEFINITIONS[self.job_type]["parameters"]),
            }
            payload.update(
                {
                    "manifest_version": 2,
                    "trust_root": trust_root(expected_commit),
                    "execution_kit": kit,
                    "snapshot": snapshot,
                    "parameters": parameters,
                }
            )
            scope = {
                "job_type": self.job_type,
                "requested_by": self.requested_by,
                "approval_ref": self.approval_ref,
                "trust_root": payload["trust_root"],
                "execution_kit": kit,
                "snapshot": snapshot,
                "parameters": parameters,
                "resources": payload["resources"],
                "expires_at": payload["expires_at"],
            }
            payload["approval_scope_sha256"] = _canonical_sha256(scope)
        return payload


def _response_object(response: httpx.Response) -> dict[str, Any]:
    result = response.json()
    if not isinstance(result, dict):
        raise ValueError("runner response is not an object")
    return result


class RunnerClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        secret: str | None = None,
        expected_commit: str | None = None,
        timeout_s: float = 20.0,
    ) -> None:
        # Empty defaults keep this boundary inert until an operator explicitly
        # supplies a private endpoint, secret, and immutable runner build pin.
        self.base_url = (os.getenv("AI_JOB_RUNNER_URL", "") if base_url is None else base_url).rstrip("/")
        self.secret = os.getenv("AI_JOB_RUNNER_SECRET", "") if secret is None else secret
        self.expected_commit = _expected_commit(expected_commit)
        self.timeout_s = timeout_s

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.secret and self.expected_commit)

    def _headers(self) -> dict[str, str]:
        if not self.base_url or not self.secret:
            raise RuntimeError("AI job runner is not configured")
        return {"X-Runner-Secret": self.secret}

    def _signed(self, request: RunnerJobRequest) -> dict[str, Any]:
        if request.job_type in KIT_JOB_TYPES and not self.configured:
            raise RuntimeError("AI job runner is not configured: endpoint, secret, and valid expected commit required")
        payload = request.payload(expected_commit=self.expected_commit)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        payload["signature"] = hmac.new(self.secret.encode(), canonical, hashlib.sha256).hexdigest()
        return payload

    async def _live_catalog(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.get(f"{self.base_url}/v1/catalog", headers=self._headers())
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("runner catalog is not an object")
            return result

    def _catalog_matches(self, live: dict[str, Any]) -> bool:
        if not self.configured:
            return False
        live_trust = live.get("trust_root")
        live_kits = live.get("execution_kits")
        runtime = live.get("runtime")
        if (
            not isinstance(live_trust, dict)
            or not isinstance(live_kits, list)
            or not isinstance(runtime, dict)
            or runtime.get("available") is not True
            or live.get("terminal") is not False
            or live.get("arbitrary_arguments") is not False
        ):
            return False
        # The runner catalog emits these same local identity rows. Exact list
        # equality (including stable order and fixed presets) fails closed on
        # missing, extra, remapped, revoked, or changed identities. Canonical
        # JSON comparison also distinguishes booleans from integer versions.
        return _canonical_sha256(live_trust) == _canonical_sha256(
            trust_root(self.expected_commit)
        ) and _canonical_sha256(live_kits) == _canonical_sha256(expected_runner_kits(self.expected_commit))

    async def catalog(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "jobs": [],
            "runtime": {"configured": self.configured, "available": False},
            "trust_root": trust_root(self.expected_commit or ""),
            "execution_kits": local_execution_kits(),
        }
        if not self.configured:
            result["runtime"]["reason"] = "runner endpoint, secret, and valid expected commit are not configured"
            return result
        try:
            live = await self._live_catalog()
        except Exception as exc:
            result["runtime"]["reason"] = f"runner catalog unavailable: {type(exc).__name__}"
            return result
        if self._catalog_matches(live):
            result["runtime"]["available"] = True
        else:
            result["runtime"]["reason"] = (
                "live runner catalog does not match the approved trust root and kit identities"
            )
        return result

    async def submit(self, request: RunnerJobRequest) -> dict[str, Any]:
        if request.job_type in KIT_JOB_TYPES:
            if not self.configured:
                raise RuntimeError(
                    "AI job runner is not configured: endpoint, secret, and valid expected commit required"
                )
            try:
                live = await self._live_catalog()
            except Exception as exc:
                raise RuntimeError(f"runner catalog unavailable: {type(exc).__name__}") from None
            if not self._catalog_matches(live):
                raise RuntimeError(
                    "live runner catalog does not match the approved trust root, kit identities, and policy"
                )
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.post(
                f"{self.base_url}/v1/jobs", headers=self._headers(), json=self._signed(request)
            )
            response.raise_for_status()
            return _response_object(response)

    async def get(self, job_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.get(f"{self.base_url}/v1/jobs/{job_id}", headers=self._headers())
            response.raise_for_status()
            return _response_object(response)

    async def cancel(self, job_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.post(f"{self.base_url}/v1/jobs/{job_id}/cancel", headers=self._headers())
            response.raise_for_status()
            return _response_object(response)
