"""The owner's storage volume: two locations, departments, capacity up to 70 TB.

Owner decisions (2026-12-04): the volume is on the owner's own computer and is
attached later; nothing real is stored from this container. Capacity target is
50-70 TB, split over TWO LOCATIONS (A and B) with DEPARTMENTS inside the vault.
These tests use temp directories and injected stat/statvfs only.
"""

from __future__ import annotations

import json
import os
import stat
import time
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai.data_platform import placement as pl
from ai.data_platform import volume as vol
from ai.data_platform import volume_setup as vs
from ai.data_platform.placement import BoundaryApproval, BoundaryViolation, HfPrivateRepoBackend

REPO = Path(__file__).resolve().parents[2]


# ── (a) units, capacity and reserves ─────────────────────────────────────────


def test_units_are_exact_and_decimal_and_binary_are_distinct():
    assert vol.parse_size("70TB") == 70 * 10**12
    assert vol.parse_size("50 TB") == 50_000_000_000_000
    assert vol.parse_size("1TiB") == 2**40
    assert vol.parse_size("1.5 GB") == 1_500_000_000
    assert vol.parse_size("123") == 123
    with pytest.raises(ValueError):
        vol.parse_size("0.5 B")  # not a whole number of bytes
    with pytest.raises(ValueError):
        vol.parse_size("10 XB")
    with pytest.raises(ValueError):
        vol.parse_size("-1 GB")


def test_a_reserve_is_the_larger_of_its_fraction_and_its_absolute_floor():
    r = vol.Reserve(fraction=Fraction(5, 100), absolute_bytes=vol.parse_size("1TB"))
    assert r.bytes_for(vol.parse_size("50TB")) == vol.parse_size("2.5TB")
    assert r.bytes_for(vol.parse_size("10TB")) == vol.parse_size("1TB")
    with pytest.raises(ValueError):
        vol.Reserve(fraction=Fraction(1, 1))


def _plan(tmp_path, *, a_tb="35TB", b_tb="35TB", reserve=None, hf=False):
    reserve = reserve or vol.Reserve(fraction=Fraction(5, 100))
    locs = [
        vol.LocationSpec("A", (vol.RootSpec(str(tmp_path / "a1"), vol.parse_size(a_tb)),), reserve),
        vol.LocationSpec("B", (vol.RootSpec(str(tmp_path / "b1"), vol.parse_size(b_tb)),), reserve),
    ]
    if hf:
        locs.append(vol.LocationSpec("hf", (), vol.Reserve(), external=True, capacity_bytes=vol.parse_size("100GB")))
    return vol.VolumePlan(tuple(locs))


def test_seventy_terabytes_is_accepted_and_more_is_refused(tmp_path):
    plan = _plan(tmp_path)
    assert plan.internal_capacity() == 70 * 10**12
    plan.validate()
    with pytest.raises(vol.CapacityTooLarge):
        _plan(tmp_path, a_tb="36TB").validate()


def test_reserves_that_exceed_capacity_are_refused(tmp_path):
    big = vol.Reserve(absolute_bytes=vol.parse_size("40TB"))
    with pytest.raises(vol.ReserveExceedsCapacity):
        _plan(tmp_path, reserve=big).validate()


def test_below_the_owner_target_is_a_warning_not_a_refusal(tmp_path):
    plan = _plan(tmp_path, a_tb="10TB", b_tb="10TB")
    assert any("below the 50 TB" in w for w in plan.validate())


# ── (b) locations A and B, free-space-aware placement, opposite LOCATION backups ─


def _group(tmp_path, name, caps):
    roots = [pl.LocalVolumeBackend(tmp_path / f"{name}{i}", capacity_bytes=c) for i, c in enumerate(caps)]
    return vol.LocationGroup(name, roots)


class _FakeHf:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def upload_file(self, path, data):
        self.files[path] = data

    def download_file(self, path):
        return self.files[path]

    def list_files(self):
        return list(self.files)

    def repo_size(self):
        return sum(map(len, self.files.values()))

    def delete_file(self, path):
        self.files.pop(path, None)


def _placement(tmp_path, *, hf=True, now=None):
    backends = {"A": _group(tmp_path, "A", [10_000, 10_000]), "B": _group(tmp_path, "B", [10_000, 10_000])}
    if hf:
        backends["hf"] = HfPrivateRepoBackend(_FakeHf(), 10_000)
    return pl.Placement(
        backends=backends,
        zones=vol.volume_zones(list(backends)),
        backup_partner=vol.backup_partners(list(backends)),
        now=now or time.time,
    )


def test_a_location_spreads_writes_over_its_roots_by_free_space(tmp_path):
    g = _group(tmp_path, "A", [100, 1000])
    data = b"x" * 50
    sha = pl.sha256_of(data)
    g.put(sha, data)
    assert g.roots[1].exists(sha), "the root with more free space takes the write"
    assert g.capacity_bytes == 1100
    big = b"y" * 900
    g.put(pl.sha256_of(big), big)
    assert g.exists(pl.sha256_of(big))


def test_a_write_is_read_back_and_re_hashed(tmp_path):
    g = _group(tmp_path, "A", [1000])

    class Rotten(pl.LocalVolumeBackend):
        def get(self, sha, *, area="objects"):
            return b"rotten"

    g.roots[0] = Rotten(tmp_path / "rot", capacity_bytes=1000)
    data = b"payload"
    with pytest.raises(pl.CorruptObject):
        g.put(pl.sha256_of(data), data)
    assert not g.roots[0].exists(pl.sha256_of(data)), "a copy that failed verification is not left behind"


def test_backups_go_to_the_opposite_location(tmp_path):
    p = _placement(tmp_path)
    loc = p.put(b"an eval set", zone="eval_sets", kind="eval_set", actor="owner")
    assert loc.backend == "A"
    assert p.backup(loc.sha256, actor="owner") == "verified"
    assert p.backends["B"].exists(loc.sha256, area="backups")
    assert not p.backends["hf"].exists(loc.sha256, area="backups")
    on_b = p.put(b"a checkpoint", zone="model_artifacts", kind="adapter", actor="owner", backend="B")
    p.backup(on_b.sha256, actor="owner")
    assert p.backends["A"].exists(on_b.sha256, area="backups")


def test_dukascopy_never_reaches_hf_even_with_an_approval(tmp_path):
    clock = SimpleNamespace(t=1000.0)
    p = _placement(tmp_path, now=lambda: clock.t)
    ok = BoundaryApproval(run_id="r1", proposer="a", approver="b", reason="test", expires_at=5000.0, max_uses=10)
    with pytest.raises(BoundaryViolation):
        p.put(b"ticks", zone="raw_documents", kind="document", actor="owner", backend="hf",
              boundary_class="dukascopy", approval=ok)  # fmt: skip
    with pytest.raises(BoundaryViolation):  # auto-routing with an approval must not consider hf either
        p.put(b"ticks", zone="raw_documents", kind="document", actor="owner", boundary_class="dukascopy", approval=ok)
    loc = p.put(b"ticks", zone="raw_documents", kind="document", actor="owner", boundary_class="dukascopy")
    assert loc.backend in ("A", "B")
    p.backup(loc.sha256, actor="owner", approval=ok)
    hf = p.backends["hf"]
    assert not hf.exists(loc.sha256) and not hf.exists(loc.sha256, area="backups")
    assert not any("ticks" in str(v) for v in hf._client.files.values())


@pytest.mark.parametrize("bclass", sorted(pl.RESTRICTED_CLASSES))
def test_every_restricted_class_stays_inside(tmp_path, bclass):
    p = _placement(tmp_path, now=lambda: 1000.0)
    ok = BoundaryApproval(run_id="r", proposer="a", approver="b", reason="t", expires_at=5000.0, max_uses=10)
    with pytest.raises(BoundaryViolation):
        p.put(bclass.encode(), zone="raw_documents", kind="document", actor="o", backend="hf",
              boundary_class=bclass, approval=ok)  # fmt: skip


def test_an_exportable_class_may_use_hf_as_a_third_location_with_an_approval(tmp_path):
    p = _placement(tmp_path, now=lambda: 1000.0)
    ok = BoundaryApproval(run_id="r", proposer="a", approver="b", reason="t", expires_at=5000.0, max_uses=10)
    loc = p.put(b"public paper", zone="raw_documents", kind="document", actor="o", backend="hf",
                boundary_class="public_reference", approval=ok)  # fmt: skip
    assert loc.backend == "hf"
    p.backup(loc.sha256, actor="o")
    assert p.backends["A"].exists(loc.sha256, area="backups"), "an hf primary is backed up inside, on A"


def test_without_a_partner_map_the_old_two_backend_rule_is_unchanged(tmp_path):
    local = pl.LocalVolumeBackend(tmp_path / "l", capacity_bytes=10_000)
    other = pl.LocalVolumeBackend(tmp_path / "m", capacity_bytes=10_000)
    zones = {n: pl.Zone(n, z.kinds, "local", ("m",)) for n, z in pl.default_zones().items()}
    p = pl.Placement(backends={"local": local, "m": other}, zones=zones)
    loc = p.put(b"doc", zone="eval_sets", kind="eval_set", actor="o")
    p.backup(loc.sha256, actor="o")
    assert other.exists(loc.sha256, area="backups")


def test_a_partner_map_naming_an_unknown_backend_is_refused(tmp_path):
    backends = {"A": _group(tmp_path, "A", [100]), "B": _group(tmp_path, "B", [100])}
    with pytest.raises(ValueError):
        pl.Placement(backends=backends, zones=vol.volume_zones(list(backends)), backup_partner={"A": "C"})


# ── (c) departments map onto zones and namespaces ────────────────────────────


def _depts(p):
    return vol.DepartmentRegistry(
        p,
        [
            vol.VaultDepartment(
                "market-archive", "owner", "raw_documents", "dukascopy", "dukascopy", 5_000, ("A", "B")
            ),
            vol.VaultDepartment(
                "models", "owner", "model_artifacts", "models", "third_party_pinned", 5_000, ("A", "B", "hf")
            ),
            vol.VaultDepartment("evals", "owner", "eval_sets", "evals", "own_research", 100, ("A",)),
        ],
    )


def test_a_department_writes_into_its_zone_and_namespace(tmp_path):
    p = _placement(tmp_path)
    d = _depts(p)
    loc = d.put("market-archive", b"tick file", kind="document", actor="owner")
    assert loc.zone == "raw_documents" and loc.boundary_class == "dukascopy"
    assert d.usage("market-archive") == len(b"tick file")
    assert d.department_of(loc.sha256) == "market-archive"


def test_a_department_quota_is_enforced(tmp_path):
    d = _depts(_placement(tmp_path))
    with pytest.raises(pl.QuotaExceeded):
        d.put("evals", b"e" * 101, kind="eval_set", actor="owner")


def test_a_department_cannot_use_a_location_it_is_not_allowed(tmp_path):
    d = _depts(_placement(tmp_path))
    with pytest.raises(PermissionError):
        d.put("evals", b"e", kind="eval_set", actor="owner", backend="B")


def test_a_restricted_department_may_not_list_an_external_location(tmp_path):
    p = _placement(tmp_path)
    with pytest.raises(vol.DepartmentConflict):
        vol.DepartmentRegistry(
            p, [vol.VaultDepartment("bad", "owner", "raw_documents", "bad", "trading_data", 10, ("A", "hf"))]
        )


def test_departments_must_name_real_zones_unique_namespaces_and_fit_capacity(tmp_path):
    p = _placement(tmp_path)
    mk = vol.VaultDepartment
    with pytest.raises(vol.DepartmentConflict):
        vol.DepartmentRegistry(p, [mk("x", "o", "nope", "x", "own_research", 1, ("A",))])
    with pytest.raises(vol.DepartmentConflict):
        vol.DepartmentRegistry(
            p, [mk("x", "o", "eval_sets", "same", "own_research", 1, ("A",)),
                mk("y", "o", "eval_sets", "same", "own_research", 1, ("A",))]
        )  # fmt: skip
    with pytest.raises(vol.DepartmentConflict):
        vol.DepartmentRegistry(p, [mk("x", "o", "eval_sets", "x", "own_research", 10**9, ("A",))])
    with pytest.raises(vol.DepartmentConflict):
        vol.DepartmentRegistry(p, [mk("x", "", "eval_sets", "x", "own_research", 1, ("A",))])


# ── (d) scrub and capacity report ─────────────────────────────────────────────


def test_the_scrub_finds_corruption_never_repairs_and_resumes(tmp_path):
    p = _placement(tmp_path)
    shas = [p.put(f"doc {i}".encode(), zone="eval_sets", kind="eval_set", actor="o").sha256 for i in range(5)]
    for s in shas:
        p.backup(s, actor="o")
    bad = sorted(shas)[3]
    root = next(r for r in p.backends["A"].roots if r.exists(bad))
    path = root._locate(bad, "objects")[1]
    path.write_bytes(b"bit rot")
    state = tmp_path / "scrub.json"
    first = vol.scrub(p, state_path=state, max_objects=2)
    assert not first.done and first.checked == 2
    second = vol.scrub(p, state_path=state)
    assert second.done and second.checked == 5, "the second call resumes; nothing is checked twice"
    assert second.corrupt == (bad,)
    assert path.read_bytes() == b"bit rot", "the scrub never repairs"
    assert json.loads(state.read_text())["done"] is True


def test_a_corrupt_scrub_state_is_refused_not_reset(tmp_path):
    p = _placement(tmp_path)
    state = tmp_path / "scrub.json"
    state.write_text("{not json")
    with pytest.raises(ValueError):
        vol.scrub(p, state_path=state)


def test_the_capacity_report_counts_backups_twice_for_irreplaceable_data(tmp_path):
    p = _placement(tmp_path)
    loc = p.put(b"z" * 100, zone="eval_sets", kind="eval_set", actor="o")
    p.backup(loc.sha256, actor="o")
    r = vol.capacity_report(p)
    assert r["irreplaceable_bytes"] == 100
    assert r["backup_bytes"] == 100
    assert r["locations"]["A"]["used_bytes"] == 100 and r["locations"]["B"]["used_bytes"] == 100


def test_the_capacity_planner_states_its_limits_honestly():
    text = vol.capacity_plan_text(vol.parse_size("50TB"))
    assert "150" in text and "200 GB" in text
    assert "twice" in text.lower()
    assert "$" not in text and "price" in text.lower() and "not estimated" in text.lower()


# ── (e) volume setup and verify ──────────────────────────────────────────────


def _fake_os(devices: dict[str, int], free: int = 80 * 10**12, mounts=()):
    def stat_fn(p):
        p = str(p)
        dev = next((d for prefix, d in devices.items() if p.startswith(prefix)), 1)
        return SimpleNamespace(st_dev=dev)

    def statvfs_fn(_p):
        return SimpleNamespace(f_bavail=free // 4096, f_frsize=4096)

    return dict(stat_fn=stat_fn, statvfs_fn=statvfs_fn, ismount_fn=lambda p: str(p) in mounts)


def test_setup_is_a_dry_run_by_default_and_writes_nothing(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    plan = _plan(tmp_path)
    res = vs.setup(plan, apply=False, **_fake_os({str(tmp_path / "a1"): 1, str(tmp_path / "b1"): 2}))
    assert res.ok and not res.applied
    assert not (tmp_path / "a1" / vs.VAULT_DIR).exists()


def test_setup_apply_writes_a_private_layout_config_and_manifest(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    plan = _plan(tmp_path)
    fake = _fake_os({str(tmp_path / "a1"): 1, str(tmp_path / "b1"): 2})
    res = vs.setup(plan, apply=True, **fake)
    assert res.ok and res.applied
    for root in ("a1", "b1"):
        base = tmp_path / root / vs.VAULT_DIR
        for d in (base, base / "store", base / "store" / "objects", base / "store" / "backups"):
            assert stat.S_IMODE(os.stat(d).st_mode) == 0o700, d
        assert stat.S_IMODE(os.stat(base / vs.CONFIG_NAME).st_mode) == 0o600
        assert stat.S_IMODE(os.stat(base / vs.MANIFEST_NAME).st_mode) == 0o600
    report = vs.verify(plan_roots=[str(tmp_path / "a1"), str(tmp_path / "b1")], **fake)
    assert report.ok, report.problems


def test_verify_notices_a_tampered_config_and_loose_permissions(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    plan = _plan(tmp_path)
    fake = _fake_os({str(tmp_path / "a1"): 1, str(tmp_path / "b1"): 2})
    vs.setup(plan, apply=True, **fake)
    base = tmp_path / "a1" / vs.VAULT_DIR
    cfg = base / vs.CONFIG_NAME
    cfg.write_text(cfg.read_text().replace("35000000000000", "70000000000000"))
    os.chmod(base / "store", 0o755)  # noqa: S103 - deliberately loosened to prove verify notices
    report = vs.verify(plan_roots=[str(tmp_path / "a1"), str(tmp_path / "b1")], **fake)
    assert not report.ok
    assert any("manifest" in p for p in report.problems)
    assert any("0o755" in p for p in report.problems)


def test_same_disk_for_a_and_b_is_warned(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    res = vs.setup(_plan(tmp_path), apply=False, **_fake_os({str(tmp_path): 7}))
    assert any("same device" in w for w in res.warnings)


def test_not_a_mount_point_is_warned_and_a_mount_point_is_not(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    fake = _fake_os({str(tmp_path / "a1"): 1, str(tmp_path / "b1"): 2}, mounts=(str(tmp_path / "a1"),))
    res = vs.setup(_plan(tmp_path), apply=False, **fake)
    assert any("b1" in w and "mount point" in w for w in res.warnings)
    assert not any("a1" in w and "mount point" in w for w in res.warnings)


def test_too_little_free_space_refuses_apply(tmp_path):
    (tmp_path / "a1").mkdir()
    (tmp_path / "b1").mkdir()
    fake = _fake_os({str(tmp_path / "a1"): 1, str(tmp_path / "b1"): 2}, free=10**12)
    res = vs.setup(_plan(tmp_path), apply=True, **fake)
    assert not res.ok and not res.applied
    assert any("free" in e for e in res.errors)
    assert not (tmp_path / "a1" / vs.VAULT_DIR).exists()


@pytest.mark.parametrize(
    "bad", ["/", "/etc/vault", "/usr/local/vault", "/var/lib/x", "/boot", "/proc/x", "relative/dir"]
)
def test_system_and_relative_paths_are_refused(bad):
    assert vs.path_problems(bad), bad


def test_a_path_inside_the_repository_is_refused():
    assert any("repository" in p for p in vs.path_problems(str(REPO / "data" / "vault")))


def test_the_home_directory_itself_is_refused():
    assert vs.path_problems(str(Path.home()))


def test_the_scripts_are_dry_run_by_default():
    for name in ("vault_volume_setup.py", "vault_volume_verify.py", "vault_capacity_plan.py"):
        text = (REPO / "scripts" / name).read_text()
        assert "import requests" not in text and "urllib" not in text and "huggingface" not in text.lower()
    assert '"--apply"' in (REPO / "scripts" / "vault_volume_setup.py").read_text()


def test_the_partner_map_not_alphabetical_order_picks_the_backup_location(tmp_path):
    """With a third internal store whose name sorts first, the old rule would pick it."""
    backends = {
        "A": _group(tmp_path, "A", [10_000]),
        "B": _group(tmp_path, "B", [10_000]),
        "0scratch": pl.LocalVolumeBackend(tmp_path / "scratch", capacity_bytes=10_000),
    }
    p = pl.Placement(
        backends=backends,
        zones=vol.volume_zones(list(backends)),
        backup_partner={"A": "B", "B": "A", "0scratch": "A"},
    )
    loc = p.put(b"own research", zone="eval_sets", kind="eval_set", actor="o", backend="A")
    p.backup(loc.sha256, actor="o")
    assert backends["B"].exists(loc.sha256, area="backups")
    assert not backends["0scratch"].exists(loc.sha256, area="backups")
