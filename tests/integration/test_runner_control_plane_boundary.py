from __future__ import annotations

import importlib
import os
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

RUNNER_ROOT = Path(os.getenv("HOPEFX_RUNNER_REPO", "/home/ubuntu/audit-work/hopefx-ai-job-runner"))


@pytest.mark.skipif(not (RUNNER_ROOT / "runner").is_dir(), reason="job-runner checkout is not available")
def test_control_plane_contract_accepts_paper_only_and_refuses_network_opt_in() -> None:
    """The two repositories share a signed, paper-only execution boundary."""
    sys.path.insert(0, str(RUNNER_ROOT))
    try:
        manifest_module = importlib.import_module("runner.manifest")
        payload = {
            "job_type": manifest_module.JobType.REPORT,
            "requested_by": "hopefx-control-plane",
            "approval_ref": "approval-cross-repo",
            "created_at": int(time.time()),
            "expires_at": int(time.time()) + 60,
            "nonce": "control-plane-boundary-12345",
            "environment": "paper",
            "network": "disabled",
            "parameters": {"dataset_ref": "approved_local_snapshot"},
        }
        signed = manifest_module.sign_manifest(payload, "cross-repository-secret")

        assert signed.verify("cross-repository-secret")[0] is True
        assert signed.model_copy(update={"network": "enabled"}).verify("cross-repository-secret")[0] is False
        assert signed.model_copy(update={"environment": "live"}).verify("cross-repository-secret")[0] is False
    finally:
        sys.path.remove(str(RUNNER_ROOT))
        sys.modules.pop("runner.manifest", None)
        sys.modules.pop("runner", None)
