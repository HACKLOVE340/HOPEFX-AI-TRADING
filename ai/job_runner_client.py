"""Narrow client for the private bounded HOPEFX AI Job Runner.

The browser and model never receive the shared secret. This client creates only
fixed job manifests and forwards status/artifacts back to AI Core.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field


class RunnerJobRequest(BaseModel):
    job_type: Literal["report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check"]
    approval_ref: str = Field(..., min_length=1, max_length=128)
    requested_by: str = Field(..., min_length=1, max_length=128)
    profile: Literal["smoke", "standard", "extended"] = "smoke"
    dataset_ref: Literal["approved_local_snapshot"] = "approved_local_snapshot"
    strategy_ref: str | None = Field(default=None, max_length=128)
    years: Literal["8", "20", "50"] = "8"
    runs: Literal["200", "1000"] = "200"

    def payload(self) -> dict[str, Any]:
        now = int(time.time())
        return {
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
            "resources": {"timeout_seconds": 900, "max_output_bytes": 1_000_000, "max_artifact_bytes": 16_000_000},
        }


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
