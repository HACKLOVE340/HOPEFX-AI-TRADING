"""Narrow client for the private bounded HOPEFX AI Job Runner.

The browser and model never receive the shared secret. This client creates only
fixed job manifests and forwards status/artifacts back to AI Core.

## The one door to the runner, and what it now requires

`submit()` is the only call in this repository that can put a job in front of the
runner, so it is where the trust boundary is enforced rather than merely
documented: a request without a **verified kit manifest** is refused here, by
name, whatever path built it. Before this, a manifest carried no kit identity at
all — `dataset_ref` was the literal string ``"approved_local_snapshot"``, which
matches no file on disk — so nothing downstream could tell a reviewed job from a
guessed one.

The manifest is produced by `ai/hub/kit_verifier.py`, which is control-plane code
that never contacts the runner. Two callers produce one: the HTTP route in
`api/ai_core_jobs.py` and the device operative layer in `devices/execution.py`.

## What stays exactly as it was

`job_type`, `profile`, `years` and `runs` are still `Literal`s over the same
values, because `devices/catalog_defaults.py` and `devices/execution.py` read the
allowed choices out of this model at import time — the runner's own contract is
the allowlist, and widening it here would widen the device manifest with it.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from typing import Any, Final, Literal

import httpx
from pydantic import BaseModel, Field


class UnverifiedJobManifest(Exception):
    """Raised when a dispatch is attempted without a verified kit manifest.

    A distinct type rather than a bare ``RuntimeError``: the routes already map
    ``RuntimeError`` to 503 "the runner is not configured", and conflating "no
    runner" with "this manifest was never verified" would report the wrong
    problem to an operator and hide the refusal that actually happened.
    """


#: Parameters the runner's request model carries. The contract of each kit says
#: which of them it consumes; this tuple is the surface a caller may name.
RUNNER_PARAMETER_FIELDS: Final[tuple[str, ...]] = ("profile", "strategy_ref", "years", "runs")


class RunnerJobRequest(BaseModel):
    job_type: Literal["report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check"]
    approval_ref: str = Field(..., min_length=1, max_length=128)
    requested_by: str = Field(..., min_length=1, max_length=128)
    profile: Literal["smoke", "standard", "extended"] = "smoke"
    #: Widened from ``Literal["approved_local_snapshot"]``. That literal was one
    #: value matching no file: it could not be checked against anything. The alias
    #: is still accepted and still means "the control plane selects an approved
    #: snapshot", but it is now RESOLVED to a concrete registry entry whose
    #: measured digest is pinned into the manifest. An arbitrary URL is still
    #: impossible — the field is resolved against the approved-snapshot registry,
    #: and an unknown ref is refused by name.
    dataset_ref: str = Field(default="approved_local_snapshot", max_length=96)
    strategy_ref: str | None = Field(default=None, max_length=128)
    years: Literal["8", "20", "50"] = "8"
    runs: Literal["200", "1000"] = "200"

    # ── the identity pins (filled from the verified manifest) ─────────────────
    execution_kit: str | None = Field(default=None, max_length=64)
    execution_kit_version: str | None = Field(default=None, max_length=32)
    execution_kit_sha256: str | None = Field(default=None, max_length=64)
    dataset_sha256: str | None = Field(default=None, max_length=64)
    #: Paper is the default and the ceiling; a request asking for anything
    #: stronger is refused by name in the verifier (§11.6).
    environment: str = Field(default="paper", max_length=16)
    network: str = Field(default="disabled", max_length=16)
    #: The verified manifest. Its presence is what `submit()` requires.
    kit_manifest: dict[str, Any] | None = None

    def requested_parameters(self) -> dict[str, Any]:
        """Only the parameters this caller actually named.

        `model_fields_set` rather than the field values, because a default the
        caller never typed is not a parameter the caller requested — and the
        verifier must refuse only what was asked for.
        """
        named: dict[str, Any] = {}
        for field in RUNNER_PARAMETER_FIELDS:
            if field in self.model_fields_set:
                named[field] = getattr(self, field)
        return named

    def execution_block(self) -> dict[str, Any]:
        """The kit identity the runner re-checks, taken from the verified manifest."""
        manifest = self.kit_manifest or {}
        return {
            "kit": self.execution_kit,
            "kit_version": self.execution_kit_version,
            "kit_sha256": self.execution_kit_sha256,
            "contract": manifest.get("execution_kit_contract"),
            "effect_class": manifest.get("execution_kit_effect_class"),
            "handler_digest": manifest.get("handler_digest"),
            "security_review": manifest.get("security_review"),
            "dataset_ref": self.dataset_ref,
            "dataset_sha256": self.dataset_sha256,
            "dataset_file": manifest.get("dataset_file"),
            "dataset_rows": manifest.get("dataset_rows"),
            "verified_at": manifest.get("verified_at"),
            "expires_at": manifest.get("expires_at"),
            "source": manifest.get("execution_kit_source"),
        }

    def payload(self) -> dict[str, Any]:
        now = int(time.time())
        if self.kit_manifest:
            # The verified input surface, so the manifest and this payload cannot
            # describe two different jobs.
            parameters = dict(self.kit_manifest.get("parameters") or {})
        else:
            parameters = {
                "profile": self.profile,
                "dataset_ref": self.dataset_ref,
                "strategy_ref": self.strategy_ref,
                "years": self.years,
                "runs": self.runs,
            }
        return {
            "job_id": str(uuid.uuid4()),
            "job_type": self.job_type,
            "requested_by": self.requested_by,
            "approval_ref": self.approval_ref,
            "created_at": now,
            "expires_at": now + 300,
            "nonce": uuid.uuid4().hex,
            "environment": self.environment,
            "network": self.network,
            "execution": self.execution_block(),
            "parameters": parameters,
            "resources": {"timeout_seconds": 900, "max_output_bytes": 1_000_000, "max_artifact_bytes": 16_000_000},
        }


def verify_and_pin(request: RunnerJobRequest) -> tuple[Any, RunnerJobRequest]:
    """Verify a request against the approved-kit catalogue and return it pinned.

    Returns ``(verdict, pinned_request)``. The verdict may be a refusal — this
    function does not raise, because a refusal is an answer an operator needs to
    read, not an exception to be swallowed by a broad ``except``.

    Both dispatch paths call this one function (the HTTP route in
    ``api/ai_core_jobs.py`` and ``JobRunnerExecutor.build_request`` in
    ``devices/execution.py``), so a rule cannot be enforced on one route and
    forgotten on the other. Every pinned value is taken from the manifest, never
    from the caller.
    """
    from ai.hub import kit_verifier

    # Only an explicit pin is checked as a caller parameter: the default alias
    # means "the control plane decides", so the verifier must be free to resolve
    # it rather than be told what it says.
    dataset_ref = request.dataset_ref if "dataset_ref" in request.model_fields_set else None
    verdict = kit_verifier.verify_kit_request(
        job_type=request.job_type,
        parameters=request.requested_parameters(),
        approval_ref=request.approval_ref,
        execution_kit=request.execution_kit,
        execution_kit_version=request.execution_kit_version,
        execution_kit_sha256=request.execution_kit_sha256,
        dataset_ref=dataset_ref,
        dataset_sha256=request.dataset_sha256,
        environment=request.environment,
        network=request.network,
    )
    manifest = dict(verdict.manifest or {})
    pinned = request.model_copy(
        update={
            "dataset_ref": manifest.get("dataset_ref") or request.dataset_ref,
            "execution_kit": manifest.get("execution_kit"),
            "execution_kit_version": manifest.get("execution_kit_version"),
            "execution_kit_sha256": manifest.get("execution_kit_sha256"),
            "dataset_sha256": manifest.get("dataset_sha256"),
            "kit_manifest": manifest,
        }
    )
    return verdict, pinned


class RunnerClient:
    def __init__(self, *, base_url: str | None = None, secret: str | None = None, timeout_s: float = 20.0) -> None:
        # The private runner contract is not reviewed or deployed in this app.
        # Require an explicit URL from a reviewed caller rather than turning an
        # environment variable into an accidental external integration.
        self.base_url = (base_url or "").rstrip("/")
        self.secret = secret or os.getenv("AI_JOB_RUNNER_SECRET", "")
        self.timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        if not self.base_url or not self.secret:
            raise RuntimeError("AI job runner is not configured")
        return {"X-Runner-Secret": self.secret}

    def _signed(self, request: RunnerJobRequest) -> dict[str, Any]:
        payload = request.payload()
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        payload["signature"] = hmac.new(self.secret.encode(), canonical, hashlib.sha256).hexdigest()
        return payload

    async def catalog(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.get(f"{self.base_url}/v1/catalog", headers=self._headers())
            response.raise_for_status()
            return response.json()

    async def submit(self, request: RunnerJobRequest) -> dict[str, Any]:
        # The door. Every dispatch in this repository passes through here, so the
        # requirement lives here rather than in each caller: a job whose kit
        # identity was never verified does not go to the runner from ANY path,
        # including one added later by someone who did not read the blueprint.
        #
        # This is a structural check, not a cryptographic one, and it is not
        # claimed to be: the real enforcement is the runner verifying the signed
        # payload against its own catalog. What this catches is the defect that
        # actually happens — a new caller that never verified anything — and it
        # catches it before a socket is opened.
        manifest = request.kit_manifest or {}
        if not manifest:
            raise UnverifiedJobManifest(
                "This job carries no verified kit manifest, so the platform cannot say which code would run it "
                "or which approved dataset it would read. Verify the request against the approved-kit catalogue "
                "first (ai/hub/kit_verifier.py); nothing was sent."
            )
        if manifest.get("allowed") is not True:
            reasons = [str(r.get("reason")) for r in manifest.get("refusals") or [] if isinstance(r, dict)]
            raise UnverifiedJobManifest(
                "This job's kit manifest is not allowed by the control plane"
                + (f" ({', '.join(reasons)})" if reasons else "")
                + ". Nothing was sent."
            )
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.post(
                f"{self.base_url}/v1/jobs", headers=self._headers(), json=self._signed(request)
            )
            response.raise_for_status()
            return response.json()

    async def get(self, job_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.get(f"{self.base_url}/v1/jobs/{job_id}", headers=self._headers())
            response.raise_for_status()
            return response.json()

    async def cancel(self, job_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            response = await client.post(f"{self.base_url}/v1/jobs/{job_id}/cancel", headers=self._headers())
            response.raise_for_status()
            return response.json()
