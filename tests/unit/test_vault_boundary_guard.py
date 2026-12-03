"""Directive 63.7 in the vault: nothing leaves our boundary without a per-run approval.

Run with: pytest --noconftest tests/unit/test_vault_boundary_guard.py
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ai.data_platform import placement as pl
from ai.data_platform.placement import (
    BoundaryApproval,
    BoundaryViolation,
    HfPrivateRepoBackend,
    LocalVolumeBackend,
    Placement,
    default_zones,
)

RESTRICTED = ("trading_data", "user_data", "credentials", "dukascopy", "candor")
NOW = 1000.0


class FakeHf:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def upload_file(self, path_in_repo: str, data: bytes) -> None:
        self.files[path_in_repo] = data

    def download_file(self, path_in_repo: str) -> bytes:
        return self.files[path_in_repo]

    def list_files(self) -> list[str]:
        return list(self.files)

    def repo_size(self) -> int:
        return sum(len(v) for v in self.files.values())

    def delete_file(self, path_in_repo: str) -> None:
        del self.files[path_in_repo]


def approval(**kw) -> BoundaryApproval:
    base = {
        "run_id": "run-1",
        "proposer": "agent",
        "approver": "owner",
        "reason": "owner approved this run",
        "expires_at": NOW + 3600,
        "max_uses": 1,
        "byte_budget": None,
    }
    base.update(kw)
    return BoundaryApproval(**base)


def make(tmp_path: Path, extra_local: bool = False, audit: Path | None = None):
    hf = FakeHf()
    backends = {
        "local": LocalVolumeBackend(tmp_path / "vol", capacity_bytes=10_000),
        "hf": HfPrivateRepoBackend(hf, 10_000),
    }
    if extra_local:
        backends["local2"] = LocalVolumeBackend(tmp_path / "vol2", capacity_bytes=10_000)
    return Placement(backends, default_zones({}), now=lambda: NOW, audit_path=audit), hf


def put(p: Placement, data: bytes, **kw):
    return p.put(data, zone="raw_documents", kind="document", actor="a", **kw)


# --------------------------------------------------------- the closed set itself
def test_restricted_set_is_exactly_the_five_classes_and_exportable_is_disjoint():
    assert frozenset(RESTRICTED) == pl.RESTRICTED_CLASSES
    assert not pl.RESTRICTED_CLASSES & pl.EXPORTABLE_CLASSES


def test_guard_reads_no_environment_variable_or_flag():
    tree = ast.parse(Path("ai/data_platform/placement.py").read_text())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert "os" not in imported and "sys" not in imported
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    assert not names & {"environ", "getenv", "environb"}
    # the restricted set is a literal in the module, not built from configuration
    assign = next(
        n for n in tree.body if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "RESTRICTED_CLASSES"
    )
    assert isinstance(assign.value, ast.Call) and isinstance(assign.value.args[0], ast.Set)


# ------------------------------------------------------- restricted: always refused
@pytest.mark.parametrize("cls", RESTRICTED)
def test_restricted_class_refused_on_external_even_with_valid_approval(tmp_path, cls):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation, match="restricted"):
        put(p, b"secret", backend="hf", boundary_class=cls, approval=approval(max_uses=5))
    assert not hf.files and p.audit_entries() == ()


@pytest.mark.parametrize("cls", ["Trading-Data", " USER DATA ", "Credentials"])
def test_class_names_are_normalised_before_the_check(tmp_path, cls):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation):
        put(p, b"secret", backend="hf", boundary_class=cls, approval=approval())
    assert not hf.files


def test_restricted_with_an_approval_never_auto_routes_out(tmp_path):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation):  # raw_documents defaults to hf; an approval does not change that
        put(p, b"t", boundary_class="trading_data", approval=approval(max_uses=5))
    assert not hf.files


def test_restricted_without_approval_stays_local_when_reproducible(tmp_path):
    p, hf = make(tmp_path)
    loc = p.put(b"idx", zone="derived_indexes", kind="embedding_index", actor="a", boundary_class="candor")
    assert loc.backend == "local" and loc.boundary_class == "candor" and not hf.files


# ----------------------------------------------------- missing / unknown: fail closed
def test_missing_boundary_class_refused_on_external(tmp_path):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation, match="missing boundary_class"):
        put(p, b"x", backend="hf", approval=approval())
    assert not hf.files


@pytest.mark.parametrize("cls", ["misc", "dukascopy_ticks", "TRADING", ""])
def test_unknown_boundary_class_refused_on_external(tmp_path, cls):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation):
        put(p, b"x", backend="hf", boundary_class=cls, approval=approval())
    assert not hf.files


def test_default_is_not_allowed_to_leave(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"plain")  # raw_documents prefers hf, but nothing leaves without approval
    assert loc.backend == "local" and not hf.files
    with pytest.raises(BoundaryViolation, match="no BoundaryApproval"):
        put(p, b"plain2", backend="hf", boundary_class="public_reference")


# ------------------------------------------------------------------- approvals
def test_exportable_class_with_valid_approval_is_stored_and_audited(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"public doc", boundary_class="public_reference", approval=approval())
    assert loc.backend == "hf" and hf.files
    rel = [e for e in p.audit_entries() if e.kind == "boundary_release"]
    assert (
        len(rel) == 1 and rel[0].detail["run_id"] == "run-1" and rel[0].detail["boundary_class"] == "public_reference"
    )
    assert rel[0].actor == "owner" and rel[0].detail["proposer"] == "agent"


def test_approver_equal_to_proposer_refused(tmp_path):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation, match="approver must differ"):
        put(p, b"x", backend="hf", boundary_class="public_reference", approval=approval(approver="agent"))
    assert not hf.files


def test_expired_approval_refused(tmp_path):
    p, hf = make(tmp_path)
    with pytest.raises(BoundaryViolation, match="expired"):
        put(p, b"x", backend="hf", boundary_class="public_reference", approval=approval(expires_at=NOW - 1))
    assert not hf.files


def test_unbounded_approval_refused(tmp_path):
    p, _ = make(tmp_path)
    with pytest.raises(BoundaryViolation, match="bounded"):
        put(p, b"x", backend="hf", boundary_class="public_reference", approval=approval(max_uses=None))


def test_single_use_approval_is_exhausted_after_one_write(tmp_path):
    p, hf = make(tmp_path)
    ap = approval()
    put(p, b"one", backend="hf", boundary_class="public_reference", approval=ap)
    with pytest.raises(BoundaryViolation, match="exhausted"):
        put(p, b"two", backend="hf", boundary_class="public_reference", approval=ap)
    assert len(hf.files) == 1


def test_byte_budget_bounds_the_run(tmp_path):
    p, hf = make(tmp_path)
    ap = approval(max_uses=None, byte_budget=10)
    put(p, b"123456", backend="hf", boundary_class="public_reference", approval=ap)
    with pytest.raises(BoundaryViolation, match="byte_budget"):
        put(p, b"abcdef", backend="hf", boundary_class="public_reference", approval=ap)
    put(p, b"abcd", backend="hf", boundary_class="public_reference", approval=ap)  # 6 + 4 == 10
    assert len(hf.files) == 2


def test_exhausted_approval_stays_exhausted_after_restart(tmp_path):
    log = tmp_path / "audit.jsonl"
    p, _ = make(tmp_path, audit=log)
    ap = approval()
    put(p, b"one", backend="hf", boundary_class="public_reference", approval=ap)
    q, _ = make(tmp_path, audit=log)
    with pytest.raises(BoundaryViolation, match="exhausted"):
        put(q, b"two", backend="hf", boundary_class="public_reference", approval=ap)


# --------------------------------------------------------------------- moves
def test_move_to_external_is_a_put_and_goes_through_the_guard(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"movable", backend="local", boundary_class="public_reference")
    with pytest.raises(BoundaryViolation, match="no BoundaryApproval"):
        p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r")
    assert p.location(loc.sha256).backend == "local" and not hf.files
    new = p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r", approval=approval())
    assert new.backend == "hf" and hf.files


@pytest.mark.parametrize("cls", [*RESTRICTED, None])
def test_move_of_restricted_or_unclassified_to_external_refused(tmp_path, cls):
    p, hf = make(tmp_path)
    loc = p.put(b"stay home", zone="derived_indexes", kind="embedding_index", actor="a", boundary_class=cls)
    with pytest.raises(BoundaryViolation):
        p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r", approval=approval(max_uses=9))
    assert p.location(loc.sha256).backend == "local" and not hf.files


# -------------------------------------------------------------------- backups
def test_restricted_irreplaceable_with_no_non_external_backup_fails_the_write(tmp_path):
    p, hf = make(tmp_path)  # only local + hf
    with pytest.raises(BoundaryViolation, match="never leave"):
        put(p, b"fills", boundary_class="trading_data")
    assert not hf.files and p.audit_entries() == ()
    assert p.location(pl.sha256_of(b"fills")) is None


def test_restricted_irreplaceable_backup_is_routed_to_the_non_external_backend(tmp_path):
    p, hf = make(tmp_path, extra_local=True)
    loc = put(p, b"fills", boundary_class="trading_data")
    assert loc.backend == "local"
    assert p.backup(loc.sha256, actor="ops") == "verified"
    assert p.backends["local2"].exists(loc.sha256, area="backups")
    assert not hf.files


def test_unclassified_backup_to_external_is_reported_not_skipped(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"no class")
    res = p.backup_pending(actor="ops")
    assert res[loc.sha256].startswith("refused:") and "boundary_class" in res[loc.sha256]
    assert p.backup_state(loc.sha256) == "pending" and not hf.files
    assert not p.verify().ok  # still a failure until a verified backup exists


def test_classified_backup_to_external_needs_approval_and_uses_the_puts_one(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"public", backend="local", boundary_class="own_research", approval=approval(max_uses=2))
    assert p.backup(loc.sha256, actor="ops") == "verified"
    assert any("/backups/" in k for k in hf.files)
    rel = [e.detail["op"] for e in p.audit_entries() if e.kind == "boundary_release"]
    assert rel == ["backup"]  # the local put spent nothing; the leaving backup spent one use


def test_restore_from_external_is_allowed_without_new_approval(tmp_path):
    p, hf = make(tmp_path)
    loc = put(p, b"keep me", backend="local", boundary_class="own_research", approval=approval(max_uses=1))
    p.backup(loc.sha256, actor="ops")
    p.backends["local"].delete(loc.sha256, audit_ref="test")
    again = p.restore(loc.sha256, proposer="ops", reason="disk died")
    assert again.backend == "local" and p.get(loc.sha256) == b"keep me"


def test_registry_snapshot_to_external_needs_approval_and_refuses_when_restricted_exist(tmp_path):
    p, hf = make(tmp_path)
    p.put(b"idx", zone="derived_indexes", kind="embedding_index", actor="a", boundary_class="candor")
    with pytest.raises(BoundaryViolation, match="restricted"):
        p.snapshot_registry(actor="ops", approval=approval())
    assert not hf.files
    q, hf2 = make(tmp_path / "other")
    with pytest.raises(BoundaryViolation, match="no BoundaryApproval"):
        q.snapshot_registry(actor="ops")
    assert q.snapshot_registry(actor="ops", approval=approval()).backend == "hf" and hf2.files


# --------------------------------------------------------------- mutation check
def _restricted_refused_on_external(tmp_path: Path) -> bool:
    p, hf = make(tmp_path)
    try:
        put(p, b"secret", backend="hf", boundary_class="trading_data", approval=approval(max_uses=3))
    except BoundaryViolation:
        return not hf.files
    return False


def test_mutation_disabling_the_restricted_refusal_is_detected(tmp_path, monkeypatch):
    assert _restricted_refused_on_external(tmp_path / "real")
    # Mutant: the restricted class is no longer restricted and counts as exportable.
    monkeypatch.setattr(pl, "RESTRICTED_CLASSES", frozenset())
    monkeypatch.setattr(pl, "EXPORTABLE_CLASSES", pl.EXPORTABLE_CLASSES | {"trading_data"})
    assert not _restricted_refused_on_external(tmp_path / "mutant")
