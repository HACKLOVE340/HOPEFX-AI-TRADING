"""Owner decision 2026-12-04: pinned Qwen weights are ALSO backed up to the private HF repo.

Default is unchanged (pinned weights are reproducible, no backup). The policy is opt-in:
`build_placement(..., hf_backup_classes=("third_party_pinned",))`. Every HF upload still
needs its own BoundaryApproval (directive 63); nothing here uploads anything real.
"""

from __future__ import annotations

import pytest

from ai.data_platform import placement as pl
from ai.data_platform.placement import BoundaryApproval, BoundaryViolation, HfPrivateRepoBackend
from ai.data_platform import volume as vol
from tests.unit.test_vault_volume_layer import _FakeHf, _group

META = {"origin": "third_party_pinned", "manifest_sha256": "a" * 64}
OK = BoundaryApproval(run_id="r", proposer="a", approver="b", reason="t", expires_at=5000.0, max_uses=10)


def _p(tmp_path, *, opt_in):
    backends = {
        "A": _group(tmp_path, "A", [10_000]),
        "B": _group(tmp_path, "B", [10_000]),
        "hf": HfPrivateRepoBackend(_FakeHf(), 10_000),
    }
    extra = (
        {
            "classifier": pl.criticality_requiring_backup(["third_party_pinned"]),
            "class_backup_partner": {"third_party_pinned": "hf"},
        }
        if opt_in
        else {}
    )
    return pl.Placement(
        backends=backends,
        zones=vol.volume_zones(list(backends)),
        backup_partner=vol.backup_partners(list(backends)),
        now=lambda: 1000.0,
        **extra,
    )


def _put(p):
    return p.put(
        b"w" * 40,
        zone="model_artifacts",
        kind="model_weights",
        actor="o",
        meta=META,
        boundary_class="third_party_pinned",
    )


def test_default_is_unchanged_pinned_weights_need_no_backup(tmp_path):
    loc = _put(_p(tmp_path, opt_in=False))
    assert loc.criticality == pl.REPRODUCIBLE and loc.backup == "none"


def test_opt_in_makes_the_backup_required_and_it_goes_only_to_hf(tmp_path):
    p = _p(tmp_path, opt_in=True)
    loc = _put(p)
    assert loc.criticality == pl.IRREPLACEABLE and loc.backup == "pending"
    assert p.backup(loc.sha256, actor="o", approval=OK) == "verified"
    assert p.backends["hf"].exists(loc.sha256, area="backups")
    assert not p.backends["B"].exists(loc.sha256, area="backups")


def test_opt_in_backup_without_an_approval_is_refused_not_redirected(tmp_path):
    p = _p(tmp_path, opt_in=True)
    loc = _put(p)
    with pytest.raises(BoundaryViolation):
        p.backup(loc.sha256, actor="o")
    assert not p.backends["B"].exists(loc.sha256, area="backups")


def test_a_restricted_class_may_not_name_an_external_partner(tmp_path):
    backends = {"A": _group(tmp_path, "A", [100]), "hf": HfPrivateRepoBackend(_FakeHf(), 100)}
    with pytest.raises(ValueError):
        pl.Placement(
            backends=backends,
            zones=vol.volume_zones(list(backends)),
            class_backup_partner={"dukascopy": "hf"},
        )


def test_build_placement_option_requires_an_hf_backend(tmp_path):
    plan = vol.VolumePlan(
        (
            vol.LocationSpec("A", (vol.RootSpec(str(tmp_path / "a"), 10**9),), vol.Reserve()),
            vol.LocationSpec("B", (vol.RootSpec(str(tmp_path / "b"), 10**9),), vol.Reserve()),
        )
    )
    with pytest.raises(ValueError):
        vol.build_placement(plan, hf_backup_classes=("third_party_pinned",))
