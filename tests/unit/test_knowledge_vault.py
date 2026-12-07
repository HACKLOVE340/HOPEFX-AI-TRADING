# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
from __future__ import annotations

import ast
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ai.data_platform.placement import (
    AuditTampered,
    CapacityExceeded,
    CorruptObject,
    BoundaryApproval,
    HfPrivateRepoBackend,
    LocalVolumeBackend,
    BackupFailed,
    BackupUnavailable,
    MoveFailed,
    Placement,
    RestoreFailed,
    QuotaExceeded,
    UnsafePath,
    ZoneConflict,
    Zone,
    ZoneKindError,
    default_zones,
)
from ai.knowledge import (
    Asset,
    AssetState,
    KnowledgeRegistry,
    LicenceReview,
    Source,
    SourceType,
)
from ai.knowledge.lifecycle import PIPELINE
from ai.knowledge.ingest import IngestRefused, Provenance, index_asset, ingest_document

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class FakeHf:
    """In-memory stand-in for an injected Hugging Face client."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.fail_upload = False
        self.corrupt_download = False

    def upload_file(self, path_in_repo: str, data: bytes) -> None:
        if self.fail_upload:
            raise OSError("network down")
        self.files[path_in_repo] = data

    def download_file(self, path_in_repo: str) -> bytes:
        d = self.files[path_in_repo]
        return b"corrupt" if self.corrupt_download else d

    def list_files(self) -> list[str]:
        return list(self.files)

    def repo_size(self) -> int:
        return sum(len(v) for v in self.files.values())

    def delete_file(self, path_in_repo: str) -> None:
        del self.files[path_in_repo]


APPROVAL = BoundaryApproval(
    run_id="run-1",
    proposer="agent",
    approver="owner",
    reason="test run",
    expires_at=4e9,
    max_uses=None,
    byte_budget=10**6,
)
PUB = {"boundary_class": "public_reference", "approval": APPROVAL}


def make(tmp_path: Path, local_cap=1000, hf_cap=1000, reserved=None, clock_start=0.0):
    hf = FakeHf()
    local = LocalVolumeBackend(tmp_path / "vol", capacity_bytes=local_cap)
    hfb = HfPrivateRepoBackend(hf, capacity_bytes=hf_cap)
    p = Placement({"local": local, "hf": hfb}, default_zones(reserved or {}), now=lambda: clock_start)
    return p, local, hfb, hf


# ---------------------------------------------------------------- placement
def test_put_get_and_exactly_one_backend(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    data = b"gold notes"
    loc = p.put(data, zone="raw_documents", kind="document", actor="alice", **PUB)
    assert loc.sha256 == sha(data)
    holders = [n for n, b in (("local", local), ("hf", hfb)) if b.exists(loc.sha256)]
    assert holders == [loc.backend]  # exactly one
    assert p.get(loc.sha256) == data


def test_reput_is_idempotent_and_never_duplicates(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    a = p.put(b"same", zone="raw_documents", kind="document", actor="a", **PUB)
    n = len(p.audit_entries())
    b = p.put(
        b"same", zone="raw_documents", kind="document", actor="a", backend="local" if a.backend == "hf" else "hf", **PUB
    )
    assert b == a
    assert len(p.audit_entries()) == n
    assert sum(x.exists(a.sha256) for x in (local, hfb)) == 1


def test_same_hash_other_zone_refused(tmp_path):
    p, *_ = make(tmp_path)
    p.put(b"x1", zone="raw_documents", kind="document", actor="a", **PUB)
    with pytest.raises(ZoneConflict):
        p.put(b"x1", zone="eval_sets", kind="eval_set", actor="a", **PUB)


def test_kind_must_belong_to_zone(tmp_path):
    p, *_ = make(tmp_path)
    with pytest.raises(ZoneKindError):
        p.put(b"w", zone="raw_documents", kind="model_weights", actor="a", **PUB)


def test_zone_set_is_fixed_and_reserved_must_fit(tmp_path):
    zones = default_zones({})
    assert set(zones) == {
        "raw_documents", "derived_indexes", "eval_sets", "distillation_data", "model_artifacts", "backups",
    }  # fmt: skip
    both = {
        "local": LocalVolumeBackend(tmp_path / "v", capacity_bytes=5),
        "hf": HfPrivateRepoBackend(FakeHf(), capacity_bytes=5),
    }
    with pytest.raises(ValueError, match="fixed"):
        Placement(both, {"raw_documents": zones["raw_documents"]})
    with pytest.raises(ValueError, match="reserved"):
        Placement(both, default_zones({"raw_documents": 11}))
    Placement(both, default_zones({"raw_documents": 10}))  # exactly the total is fine


def test_total_capacity_is_the_sum(tmp_path):
    p, *_ = make(tmp_path, local_cap=60, hf_cap=40)
    assert p.total_capacity() == 100


PINNED = {"origin": "third_party_pinned", "manifest_sha256": "ab" * 32}


def test_zone_can_borrow_but_cannot_starve_reserved(tmp_path):
    p, *_ = make(tmp_path, local_cap=60, hf_cap=40, reserved={"derived_indexes": 30, "model_artifacts": 30})
    # reproducible content only (no backups): pool = 100 - 60 = 40; a zone may use 30 + 40 = 70
    for i in range(7):
        p.put(bytes([i]) * 10, zone="derived_indexes", kind="embedding_index", actor="a", **PUB)
    with pytest.raises(QuotaExceeded):
        p.put(b"z" * 5, zone="derived_indexes", kind="embedding_index", actor="a", **PUB)
    for i in range(3):  # the other zone's reserved minimum is intact
        p.put(bytes([100 + i]) * 10, zone="model_artifacts", kind="model_weights", actor="a", meta=PINNED, **PUB)
    with pytest.raises(QuotaExceeded):
        p.put(b"q", zone="model_artifacts", kind="model_weights", actor="a", meta=PINNED, **PUB)


def test_backend_capacity_refused(tmp_path):
    p, *_ = make(tmp_path, local_cap=10, hf_cap=5)
    with pytest.raises(CapacityExceeded):
        p.put(b"0123456789AB", zone="derived_indexes", kind="embedding_index", actor="a", **PUB)
    assert p.audit_entries() == ()


def test_local_backend_rejects_traversal_and_symlinks(tmp_path):
    local = LocalVolumeBackend(tmp_path / "vol", capacity_bytes=100)
    with pytest.raises(UnsafePath):
        local.get("../../etc/passwd")
    with pytest.raises(UnsafePath):
        local.exists("a" * 63 + "/")
    data = b"escape"
    h = sha(data)
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "vol" / "objects").mkdir(exist_ok=True)
    (tmp_path / "vol" / "objects" / h[:2]).symlink_to(outside, target_is_directory=True)
    with pytest.raises(UnsafePath):
        local.put(h, data)
    assert list(outside.iterdir()) == []
    # symlinked object file
    local2 = LocalVolumeBackend(tmp_path / "vol2", capacity_bytes=100)
    (tmp_path / "vol2" / "objects" / h[:2]).mkdir(parents=True)
    target = tmp_path / "secret.txt"
    target.write_bytes(data)
    (tmp_path / "vol2" / "objects" / h[:2] / h).symlink_to(target)
    with pytest.raises(UnsafePath):
        local2.get(h)


def test_backend_rejects_wrong_hash(tmp_path):
    local = LocalVolumeBackend(tmp_path / "v", capacity_bytes=100)
    with pytest.raises(CorruptObject):
        local.put(sha(b"a"), b"b")


def test_delete_needs_audit_ref_and_two_people(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"del me", zone="raw_documents", kind="document", actor="a", **PUB)
    backend = {"local": local, "hf": hfb}[loc.backend]
    with pytest.raises(ValueError):
        backend.delete(loc.sha256, audit_ref="")
    pid = p.propose_delete(loc.sha256, proposer="alice", reason="obsolete")
    with pytest.raises(PermissionError):
        p.approve_delete(pid, approver="alice")
    with pytest.raises(ValueError):
        p.propose_delete(loc.sha256, proposer="alice", reason=" ")
    assert backend.exists(loc.sha256)
    p.approve_delete(pid, approver="bob")
    assert not backend.exists(loc.sha256)
    assert p.location(loc.sha256) is None
    kinds = [e.kind for e in p.audit_entries() if e.kind != "boundary_release"]
    assert kinds == ["put", "delete_proposed", "delete_intent", "delete"]
    assert p.verify_audit()


def test_move_copies_verifies_then_deletes(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"mover", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    with pytest.raises(PermissionError):
        p.move(loc.sha256, "hf", proposer="a", approver="a", reason="r", approval=APPROVAL)
    new = p.move(loc.sha256, "hf", proposer="a", approver="b", reason="free local space", approval=APPROVAL)
    assert new.backend == "hf"
    assert not local.exists(loc.sha256) and hfb.exists(loc.sha256)
    assert p.get(loc.sha256) == b"mover"
    assert [e.kind for e in p.audit_entries()][-3:] == ["move", "delete_intent", "delete"]
    assert p.verify_audit()


def test_move_failure_mid_copy_leaves_original(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    loc = p.put(b"stay", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    hf.fail_upload = True
    with pytest.raises(MoveFailed):
        p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r", approval=APPROVAL)
    assert local.exists(loc.sha256) and not hfb.exists(loc.sha256)
    assert p.location(loc.sha256).backend == "local"
    assert p.get(loc.sha256) == b"stay"


def test_move_with_bad_readback_removes_copy_keeps_original(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    loc = p.put(b"stay2", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    hf.corrupt_download = True
    with pytest.raises(MoveFailed):
        p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r", approval=APPROVAL)
    hf.corrupt_download = False
    assert not hfb.exists(loc.sha256)
    assert local.exists(loc.sha256)
    assert p.location(loc.sha256).backend == "local"


def test_move_refuses_corrupt_source(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"rot", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    (tmp_path / "vol" / "objects" / loc.sha256[:2] / loc.sha256).write_bytes(b"rotten")
    with pytest.raises(MoveFailed):
        p.move(loc.sha256, "hf", proposer="a", approver="b", reason="r", approval=APPROVAL)
    assert not hfb.exists(loc.sha256)


def test_audit_tamper_detected_in_memory_and_on_disk(tmp_path):
    log = tmp_path / "audit.jsonl"
    hf = FakeHf()
    mk = lambda: Placement(  # noqa: E731
        {"local": LocalVolumeBackend(tmp_path / "vol", capacity_bytes=1000), "hf": HfPrivateRepoBackend(hf, 1000)},
        default_zones({}),
        audit_path=log,
    )
    p = mk()
    p.put(b"one", zone="raw_documents", kind="document", actor="a", **PUB)
    p.put(b"two", zone="raw_documents", kind="document", actor="a", **PUB)
    assert p.verify_audit()
    # restart: state is replayed from the audit
    q = mk()
    assert q.location(sha(b"one")) is not None and q.verify_audit()
    lines = log.read_text().splitlines()
    rec = json.loads(lines[0])
    rec["actor"] = "mallory"
    lines[0] = json.dumps(rec)
    log.write_text("\n".join(lines) + "\n")
    with pytest.raises(AuditTampered):
        mk()


def test_verify_reports_missing_and_corrupt_without_repair(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    a = p.put(b"aaa", zone="raw_documents", kind="document", actor="x", backend="local", **PUB)
    b = p.put(b"bbb", zone="raw_documents", kind="document", actor="x", backend="hf", **PUB)
    c = p.put(b"ccc", zone="raw_documents", kind="document", actor="x", backend="local", **PUB)
    path = tmp_path / "vol" / "objects" / a.sha256[:2] / a.sha256
    path.write_bytes(b"AAA")
    hf.files.clear()
    rep = p.verify()
    assert rep.corrupt == (a.sha256,)
    assert rep.missing == (b.sha256,)
    assert rep.ok_count == 1 and c.sha256 not in rep.corrupt
    assert path.read_bytes() == b"AAA"  # never repaired
    assert rep.audit_ok and not rep.ok


def test_hf_module_has_no_hub_import_or_token_handling():
    src = Path("ai/data_platform/placement.py").read_text()
    tree = ast.parse(src)
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module.split(".")[0])
    assert not mods & {"huggingface_hub", "requests", "urllib", "socket", "httpx", "os"}
    assert "HF_TOKEN" not in src and "environ" not in src


# ------------------------------------------------------------------- ingest
def reg_with_source(**kw):
    reg = KnowledgeRegistry()
    reg.add_source(
        Source(
            id="s1",
            provider="p",
            canonical_url="https://example.org",
            source_type=SourceType.DOCUMENTATION,
            owner="o",
            **kw,
        )
    )
    return reg


PROV = Provenance(origin="https://example.org/a", retrieved_by="crawler-1", retrieved_at=NOW)


def test_ingest_requires_registered_source_and_provenance(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    with pytest.raises(IngestRefused, match="not registered"):
        ingest_document(registry=reg, placement=p, source_id="nope", data=b"d", actor="a", provenance=PROV, now=NOW)
    with pytest.raises(IngestRefused, match="provenance"):
        ingest_document(
            registry=reg,
            placement=p,
            source_id="s1",
            data=b"d",
            actor="a",
            provenance=Provenance("", "x", NOW),
            now=NOW,
        )
    assert p.audit_entries() == ()


def test_ingest_refuses_secrets_and_stores_nothing(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    with pytest.raises(IngestRefused, match="secret"):
        ingest_document(
            registry=reg,
            placement=p,
            source_id="s1",
            data=b"key AKIAIOSFODNN7EXAMPLE here",
            actor="a",
            provenance=PROV,
            now=NOW,
        )
    assert p.audit_entries() == ()
    assert reg.find_by_hash(sha(b"key AKIAIOSFODNN7EXAMPLE here")) is None


def test_ingest_never_flips_flags_and_does_not_index_by_default(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    called = []
    res = ingest_document(
        registry=reg, placement=p, source_id="s1", data=b"hello", actor="a", provenance=PROV, now=NOW,
        indexer=lambda aid, text: called.append(aid),
    )  # fmt: skip
    src = reg.get_source("s1")
    assert res.action == "stored" and res.zone == "raw_documents"
    assert res.backup_state == "pending"  # irreplaceable: not safe until a backup verifies
    assert src.retrieval_allowed is False and src.training_allowed is False
    assert reg.flag_history("s1") == []
    assert called == [] and res.indexed is False and res.can_train is False
    assert p.location(sha(b"hello")).zone == "raw_documents"
    assert reg.get_asset(res.asset_id).state is AssetState.DISCOVERED


def test_ingest_dedupes_by_content_hash(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    a = ingest_document(registry=reg, placement=p, source_id="s1", data=b"dup", actor="a", provenance=PROV, now=NOW)
    n = len(p.audit_entries())
    b = ingest_document(registry=reg, placement=p, source_id="s1", data=b"dup", actor="a", provenance=PROV, now=NOW)
    assert a.action == "stored" and b.action == "duplicate" and b.asset_id == a.asset_id
    assert len(p.audit_entries()) == n


def test_dry_run_returns_plan_and_changes_nothing(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    plan = ingest_document(
        registry=reg, placement=p, source_id="s1", data=b"plan", actor="a", provenance=PROV, now=NOW, dry_run=True
    )
    assert plan.action == "would_store" and plan.dry_run
    assert p.audit_entries() == () and reg.find_by_hash(sha(b"plan")) is None
    secret = ingest_document(
        registry=reg, placement=p, source_id="s1", data=b"AKIAIOSFODNN7EXAMPLE", actor="a", provenance=PROV, now=NOW,
        dry_run=True,
    )  # fmt: skip
    assert secret.action == "refused" and "secret" in secret.reasons[0]


def test_indexing_only_when_can_retrieve_and_can_train_is_separate(tmp_path):
    p, *_ = make(tmp_path)
    reg = reg_with_source()
    res = ingest_document(
        registry=reg, placement=p, source_id="s1", data=b"index me", actor="a", provenance=PROV, now=NOW
    )
    seen: list[tuple[str, str]] = []
    idx = lambda aid, text: seen.append((aid, text))  # noqa: E731
    out = index_asset(registry=reg, placement=p, asset_id=res.asset_id, indexer=idx)
    assert out.indexed is False and seen == []
    # owner-side process: flags via the existing audited path, then the lifecycle
    reg.update_source_flags(
        "s1", "owner", "reviewed", retrieval_allowed=True, licence_review_status=LicenceReview.APPROVED
    )
    asset: Asset = reg.get_asset(res.asset_id)
    for st in PIPELINE[1 : PIPELINE.index(AssetState.APPROVED) + 1]:
        asset.transition(st, reason="ok", actor="owner")
    out = index_asset(registry=reg, placement=p, asset_id=res.asset_id, indexer=idx)
    assert out.indexed is True and seen == [(res.asset_id, "index me")]
    assert out.can_train is False  # training never implied by retrieval
    reg.update_source_flags("s1", "owner", "ok to train", training_allowed=True)
    assert index_asset(registry=reg, placement=p, asset_id=res.asset_id, indexer=idx).can_train is True


# ------------------------------------------------------------------ backups
def objpath(tmp_path, sha_, area="objects"):
    return tmp_path / "vol" / area / sha_[:2] / sha_


def test_classification_and_pending_backup_on_put(tmp_path):
    p, *_ = make(tmp_path)
    doc = p.put(b"doc", zone="raw_documents", kind="document", actor="a", **PUB)
    idx = p.put(b"idx", zone="derived_indexes", kind="embedding_index", actor="a", **PUB)
    own = p.put(b"mine", zone="model_artifacts", kind="model_weights", actor="a", **PUB)
    third = p.put(b"theirs", zone="model_artifacts", kind="model_weights", actor="a", meta=PINNED, **PUB)
    ev = p.put(b"ev", zone="eval_sets", kind="eval_set", actor="a", **PUB)
    di = p.put(b"di", zone="distillation_data", kind="distillation_pair", actor="a", **PUB)
    assert [x.backup for x in (doc, own, ev, di)] == ["pending"] * 4
    assert [x.criticality for x in (doc, own, ev, di)] == ["irreplaceable"] * 4
    assert idx.backup == "none" and third.backup == "none" and third.criticality == "reproducible"


def test_backup_copies_to_opposite_backend_and_verify_fails_until_then(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"precious", zone="raw_documents", kind="document", actor="a", **PUB)
    rep = p.verify()
    assert not rep.ok and rep.backup_failures == (loc.sha256,)  # a failure, not a warning
    assert p.backup(loc.sha256, actor="ops") == "verified"
    opp, prim = (local, hfb) if loc.backend == "hf" else (hfb, local)
    assert opp.exists(loc.sha256, area="backups") and not prim.exists(loc.sha256, area="backups")
    assert prim.exists(loc.sha256) and not opp.exists(loc.sha256)  # primary still in exactly one backend
    assert p.location(loc.sha256).backup == "verified"
    assert p.verify().ok


def test_reproducible_needs_no_backup(tmp_path):
    p, *_ = make(tmp_path)
    p.put(b"idx", zone="derived_indexes", kind="embedding_index", actor="a", **PUB)
    assert p.verify().ok


def test_stale_backup_is_reported_and_repaired_by_backup(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    loc = p.put(b"stale me", zone="raw_documents", kind="document", actor="a", **PUB)
    p.backup(loc.sha256, actor="ops")
    hf_is_backup = loc.backend == "local"
    if hf_is_backup:
        key = next(k for k in hf.files if "/backups/" in k)
        hf.files[key] = b"bitrot"
    else:
        objpath(tmp_path, loc.sha256, "backups").write_bytes(b"bitrot")
    assert p.backup_state(loc.sha256, check=True) == "stale"
    rep = p.verify()
    assert not rep.ok and rep.backup_failures == (loc.sha256,)
    assert p.backup(loc.sha256, actor="ops") == "verified"
    assert p.verify().ok


def test_backup_failure_leaves_pending(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    loc = p.put(b"net", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    hf.fail_upload = True
    with pytest.raises(BackupFailed):
        p.backup(loc.sha256, actor="ops")
    assert p.backup_state(loc.sha256) == "pending"
    res = p.backup_pending(actor="ops")
    assert res[loc.sha256].startswith("failed")


def test_restore_recovers_lost_and_corrupt_primary(tmp_path):
    p, local, hfb, hf = make(tmp_path)
    lost = p.put(b"lost primary", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    bad = p.put(b"bad primary", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    p.backup(lost.sha256, actor="ops")
    p.backup(bad.sha256, actor="ops")
    objpath(tmp_path, lost.sha256).unlink()
    objpath(tmp_path, bad.sha256).write_bytes(b"garbage")
    assert set(p.verify().missing) == {lost.sha256} and set(p.verify().corrupt) == {bad.sha256}
    p.restore(lost.sha256, proposer="ops", reason="disk failure")
    p.restore(bad.sha256, proposer="ops", reason="bitrot")
    assert p.get(lost.sha256) == b"lost primary" and p.get(bad.sha256) == b"bad primary"
    assert p.verify().ok
    kinds = [e.kind for e in p.audit_entries() if e.kind != "boundary_release"]
    assert kinds.count("restore") == 2 and kinds.count("restore_intent") == 2 and p.verify_audit()


def test_restore_over_healthy_primary_needs_second_person(tmp_path):
    p, *_ = make(tmp_path)
    loc = p.put(b"healthy", zone="raw_documents", kind="document", actor="a", **PUB)
    p.backup(loc.sha256, actor="ops")
    with pytest.raises(PermissionError):
        p.restore(loc.sha256, proposer="ops", reason="refresh")
    with pytest.raises(PermissionError):
        p.restore(loc.sha256, proposer="ops", reason="refresh", approver="ops")
    p.restore(loc.sha256, proposer="ops", reason="refresh", approver="boss")
    assert p.get(loc.sha256) == b"healthy"


def test_restore_without_verified_backup_refused(tmp_path):
    p, *_ = make(tmp_path)
    loc = p.put(b"nobackup", zone="raw_documents", kind="document", actor="a", **PUB)
    with pytest.raises(RestoreFailed):
        p.restore(loc.sha256, proposer="ops", reason="r", approver="b")


def test_writes_that_leave_no_room_for_the_backup_are_refused(tmp_path):
    p, *_ = make(tmp_path, local_cap=10, hf_cap=100)
    p.put(b"123456", zone="raw_documents", kind="document", actor="a", **PUB)  # 6 + 6 reserved opposite
    with pytest.raises(CapacityExceeded):
        p.put(b"abcdef", zone="raw_documents", kind="document", actor="a", **PUB)
    # the same size of rebuildable data still fits where the reserved backup room is not needed
    assert p.put(b"abcdef", zone="derived_indexes", kind="embedding_index", actor="a", **PUB).backup == "none"


def test_irreplaceable_data_counts_twice_in_the_zone_quota(tmp_path):
    p, *_ = make(tmp_path, local_cap=50, hf_cap=50)
    with pytest.raises(QuotaExceeded):
        p.put(b"x" * 60, zone="raw_documents", kind="document", actor="a", **PUB)  # 60 + 60 backup > 100
    p.put(b"y" * 50, zone="raw_documents", kind="document", actor="a", **PUB)  # 50 + 50 == 100


def test_single_backend_cannot_hold_irreplaceable(tmp_path):
    zones = default_zones({})
    one = {"local": LocalVolumeBackend(tmp_path / "v", capacity_bytes=100)}
    only_local = {n: Zone(n, z.kinds, "local") for n, z in zones.items()}
    with pytest.raises(BackupUnavailable):
        Placement(one, only_local).put(b"d", zone="raw_documents", kind="document", actor="a", **PUB)


def test_move_rehomes_a_backup_that_would_sit_beside_its_primary(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"rehome", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    p.backup(loc.sha256, actor="ops")  # backup on hf
    assert hfb.exists(loc.sha256, area="backups")
    p.move(loc.sha256, "hf", proposer="a", approver="b", reason="rebalance", approval=APPROVAL)
    assert not hfb.exists(loc.sha256, area="backups")
    assert p.backup_state(loc.sha256) == "pending" and not p.verify().ok
    p.backup(loc.sha256, actor="ops")
    assert local.exists(loc.sha256, area="backups") and p.verify().ok


def test_delete_removes_the_backup_copy_too(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    loc = p.put(b"bye", zone="raw_documents", kind="document", actor="a", **PUB)
    p.backup(loc.sha256, actor="ops")
    p.approve_delete(p.propose_delete(loc.sha256, proposer="a", reason="gdpr"), approver="b")
    assert not any(b.exists(loc.sha256, area=ar) for b in (local, hfb) for ar in ("objects", "backups"))
    assert p.location(loc.sha256) is None and p.verify().ok and p.verify_audit()


def test_registry_snapshot_lands_opposite_the_live_log(tmp_path):
    p, local, hfb, _ = make(tmp_path)
    p.put(b"one", zone="raw_documents", kind="document", actor="a", **PUB)
    snap = p.snapshot_registry(actor="ops", audit_home="local", approval=APPROVAL)
    assert snap.zone == "backups" and snap.backend == "hf" and snap.backup == "none"
    rows = [json.loads(x) for x in p.get(snap.sha256).decode().splitlines()]
    assert [r["kind"] for r in rows] == ["boundary_release", "put"]


def test_backup_state_survives_restart_via_audit_replay(tmp_path):
    log = tmp_path / "audit.jsonl"
    hf = FakeHf()
    mk = lambda: Placement(  # noqa: E731
        {"local": LocalVolumeBackend(tmp_path / "vol", capacity_bytes=1000), "hf": HfPrivateRepoBackend(hf, 1000)},
        default_zones({}),
        audit_path=log,
    )
    p = mk()
    a = p.put(b"keep", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    b = p.put(b"keep2", zone="raw_documents", kind="document", actor="a", backend="local", **PUB)
    p.backup(a.sha256, actor="ops")
    q = mk()
    assert q.location(a.sha256).backup == "verified" and q.location(b.sha256).backup == "pending"
    assert q.verify().backup_failures == (b.sha256,)
