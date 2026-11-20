"""Emergency rollback is the one path that skips the promotion gates.

That is the point of it: a model that was qualified and has since misbehaved has
to be replaceable at 3am without re-running a Sharpe gate. But "skips the gates"
is also a hole, and on 2026-11-05 it was open: four registry rows share one
artifact (`sha dc7454d8…`) whose evaluation is recorded as leakage-contaminated,
three of them carry a `promoted_at` timestamp, and all three were eligible
rollback candidates. One authenticated call would have set `active` on the
contaminated bytes — a promotion in everything but name, by the route that
exists precisely to avoid asking.

The rule now: a rollback candidate is a version that was previously promoted,
whose evaluation is not recorded as contaminated, and whose evidence is not
recorded as `none`. With the current registry that leaves no candidate at all,
which is the honest answer — the platform has no qualified model to restore.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "ml" / "saved_models" / "registry.json"
# The quarantined bytes are the ones the registry names for the active row
# (sha dc7454d8...), read from the registry rather than assumed by filename.
# This used to hard-code `advanced_oos.pkl`, which was a DIFFERENT artifact
# (sha 900b33a9...) and was retired in OD-07; see
# ml/saved_models/README_RETIRED_ARTIFACTS.md.
_QUARANTINED = json.loads(REGISTRY.read_text(encoding="utf-8"))["versions"]["xgb_horizon5_v3"]
ARTIFACT = ROOT / _QUARANTINED["file"]


def _candidate(name: str, info: dict, active: str | None = None) -> bool:
    from api.superadmin.ml_ai import _is_rollback_candidate

    return _is_rollback_candidate(name, info, active=active)


def _temp_registry(tmp_path: Path, mutate=None) -> Path:
    manifest = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if mutate:
        mutate(manifest)
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


# ── the rule ────────────────────────────────────────────────────────────────


def test_a_contaminated_evaluation_is_not_a_rollback_candidate():
    """The whole defect in one assertion: these rows all share the quarantined bytes."""
    manifest = json.loads(REGISTRY.read_text(encoding="utf-8"))
    for name in ("advanced_oos_v1", "advanced_oos_v2", "xgb_horizon5_v1"):
        info = manifest["versions"][name]
        assert info["oos_leakage_contaminated"] is True
        assert _candidate(name, info, active="xgb_horizon5_v3") is False


def test_a_version_with_no_measured_evidence_is_not_a_candidate():
    info = {"state": "retired", "promoted_at": "2026-05-12T00:00:00+00:00", "evidence": "none"}
    assert _candidate("rf_gcf_v1", info) is False


def test_a_staging_version_is_not_a_candidate():
    assert _candidate("c", {"state": "staging", "promoted_at": "2026-05-12T00:00:00+00:00"}) is False


def test_the_current_pointer_is_not_a_candidate():
    info = {"state": "active", "promoted_at": "2026-05-12T00:00:00+00:00"}
    assert _candidate("current", info, active="current") is False


def test_a_clean_retired_version_is_still_a_candidate():
    """The emergency path has to keep working for a model that earned its place."""
    info = {"state": "retired", "promoted_at": "2026-05-12T00:00:00+00:00", "oos_accuracy": 0.61}
    assert _candidate("xgb_horizon5_v9", info, active="current") is True


def test_the_committed_registry_has_no_rollback_candidate():
    manifest = json.loads(REGISTRY.read_text(encoding="utf-8"))
    active = manifest.get("active_version")
    candidates = [n for n, i in manifest["versions"].items() if _candidate(n, i, active=active)]
    assert candidates == [], f"rollback could restore: {candidates}"


# ── the registry refuses too, not only the endpoint ─────────────────────────


def test_rollback_raises_and_leaves_the_manifest_alone(tmp_path):
    from ml.model_registry import ModelRegistry

    path = _temp_registry(tmp_path)
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="leakage-contaminated"):
        ModelRegistry(path).rollback("advanced_oos_v1")
    assert path.read_bytes() == before, "a refused rollback rewrote the manifest"


def test_rollback_refuses_a_retired_version_with_no_evidence(tmp_path):
    from ml.model_registry import ModelRegistry

    def mutate(manifest):
        manifest["versions"]["evidence_free"] = {
            "name": "evidence_free",
            "file": str(ARTIFACT.relative_to(ROOT)),
            "sha256": manifest["versions"]["xgb_horizon5_v3"]["sha256"],
            "state": "retired",
            "promoted_at": "2026-05-12T00:00:00+00:00",
            "evidence": "none",
            "authoritative": False,
        }

    path = _temp_registry(tmp_path, mutate)
    with pytest.raises(RuntimeError, match="no evaluation evidence"):
        ModelRegistry(path).rollback("evidence_free")


# ── the endpoint's answer when nothing qualifies ────────────────────────────


def test_the_endpoint_says_why_nothing_can_be_rolled_back():
    from fastapi import HTTPException

    from api.superadmin.ml_ai import rollback_model

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(rollback_model("xgb_horizon5_v3", user="test-superadmin"))
    assert excinfo.value.status_code == 404
    detail = str(excinfo.value.detail)
    assert "No previous version available for rollback" in detail
    assert "contaminated evidence" in detail
    assert "advanced_oos_v1" in detail


def test_the_registry_file_is_untouched_by_the_refusal():
    """Belt and braces: the endpoint must not have written anything."""
    before = REGISTRY.read_bytes()
    from fastapi import HTTPException

    from api.superadmin.ml_ai import rollback_model

    with pytest.raises(HTTPException):
        asyncio.run(rollback_model("xgb_horizon5_v3", user="test-superadmin"))
    assert REGISTRY.read_bytes() == before


@pytest.fixture(scope="module", autouse=True)
def _artifact_present():
    import hashlib

    assert ARTIFACT.exists(), "the quarantined artifact this file reasons about is missing"
    assert hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() == _QUARANTINED["sha256"], (
        "the file the registry names is not the bytes it records; this file would be "
        "reasoning about a different artifact than the one that is quarantined"
    )
    assert _QUARANTINED["oos_leakage_contaminated"] is True
