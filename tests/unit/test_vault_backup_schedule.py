"""Periodic vault jobs: the backup sweep and the third-location export plan.

Everything runs on an injected clock and an injected third-location store, so
nothing here sleeps, schedules a real timer, or opens a socket.

Run with: pytest --noconftest tests/unit/test_vault_backup_schedule.py
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from ai.data_platform.backup_schedule import (
    ExportRefused,
    MemoryColdStore,
    PeriodicRunner,
    execute_third_location_export,
    plan_third_location_export,
    schedule_backups,
)
from ai.data_platform.placement import (
    IRREPLACEABLE,
    BoundaryApproval,
    LocalVolumeBackend,
    Placement,
    default_zones,
)


class Clock:
    def __init__(self, t: float = 1_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def _placement(tmp_path: Path, clock: Clock) -> Placement:
    return Placement(
        {
            "local": LocalVolumeBackend(tmp_path / "a", capacity_bytes=100_000),
            "hf": LocalVolumeBackend(tmp_path / "b", capacity_bytes=100_000),
        },
        default_zones({}),
        now=clock,
    )


def _put(p: Placement, data: bytes, bclass: str):
    return p.put(data, zone="raw_documents", kind="document", actor="ingest", boundary_class=bclass)


def approval(**kw) -> BoundaryApproval:
    base = dict(
        run_id="export-1",
        proposer="agent",
        approver="owner",
        reason="quarterly cold copy",
        expires_at=1e12,
        max_uses=None,
        byte_budget=10_000,
    )
    base.update(kw)
    return BoundaryApproval(**base)


# ---------------------------------------------------------------- PeriodicRunner


def test_runner_runs_once_per_interval_and_persists_across_restarts(tmp_path):
    clock = Clock()
    calls = []
    state = tmp_path / "state.json"
    r = PeriodicRunner("backup", interval_s=3600, state_path=state, now=clock)
    assert r.due()
    assert r.run_if_due(lambda: calls.append(clock()) or {"ok": 1}) is not None
    assert r.run_if_due(lambda: calls.append(clock())) is None  # not due again
    clock.t += 3599
    assert not PeriodicRunner("backup", interval_s=3600, state_path=state, now=clock).due()  # survives restart
    clock.t += 1
    assert PeriodicRunner("backup", interval_s=3600, state_path=state, now=clock).due()
    assert len(calls) == 1
    rec = json.loads(state.read_text())
    assert rec["job"] == "backup" and rec["last_finished"] == 1_000.0 and rec["last_result"] == {"ok": 1}


def test_a_run_that_crashed_is_retried_not_skipped(tmp_path):
    clock = Clock()
    state = tmp_path / "state.json"
    r = PeriodicRunner("backup", interval_s=3600, state_path=state, now=clock)

    def boom():
        raise RuntimeError("disk vanished")

    with pytest.raises(RuntimeError):
        r.run_if_due(boom)
    rec = json.loads(state.read_text())
    assert rec["last_started"] == 1_000.0 and rec["last_finished"] is None
    assert "disk vanished" in rec["last_error"]
    clock.t += 1  # still inside the interval: an unfinished run is due at once
    assert PeriodicRunner("backup", interval_s=3600, state_path=state, now=clock).due()


def test_a_corrupt_state_file_is_refused_not_reset(tmp_path):
    state = tmp_path / "state.json"
    state.write_text("{not json")
    with pytest.raises(ValueError):
        PeriodicRunner("backup", interval_s=60, state_path=state, now=Clock())


def test_state_written_for_another_job_is_refused(tmp_path):
    state = tmp_path / "state.json"
    PeriodicRunner("backup", interval_s=60, state_path=state, now=Clock()).run_if_due(dict)
    with pytest.raises(ValueError):
        PeriodicRunner("export", interval_s=60, state_path=state, now=Clock())


def test_interval_must_be_positive(tmp_path):
    with pytest.raises(ValueError):
        PeriodicRunner("x", interval_s=0, state_path=tmp_path / "s.json", now=Clock())


# ---------------------------------------------------------------- backups


def test_scheduled_backup_sweeps_pending_objects_and_is_idempotent(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    loc = _put(p, b"irreplaceable doc", "own_research")
    assert loc.criticality == IRREPLACEABLE
    r = PeriodicRunner("backup", interval_s=60, state_path=tmp_path / "s.json", now=clock)
    first = schedule_backups(r, p, actor="scheduler")
    assert first is not None and p.backup_state(loc.sha256) == "verified"
    clock.t += 60
    second = schedule_backups(r, p, actor="scheduler")
    assert second == {}  # nothing pending: a verified backup is not redone


# ---------------------------------------------------------------- third location


def test_plan_lists_only_irreplaceable_exportable_objects_and_names_every_refusal(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    ok = _put(p, b"research note", "own_research")
    restricted = _put(p, b"user row", "user_data")
    unclassified = _put(p, b"mystery", "")
    plan = plan_third_location_export(p, MemoryColdStore())
    assert [i.sha256 for i in plan.to_export] == [ok.sha256]
    refused = dict(plan.refused)
    assert "restricted" in refused[restricted.sha256]
    assert "unclassified" in refused[unclassified.sha256]
    assert plan.total_bytes == ok.size


def test_export_writes_verifies_and_resumes_without_rewriting(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    a = _put(p, b"aaaa", "own_research")
    b = _put(p, b"bbbbbb", "public_eval")
    store = MemoryColdStore()
    store.put(a.sha256, b"aaaa")  # a previous run got this far
    plan = plan_third_location_export(p, store)
    assert [i.sha256 for i in plan.to_export] == [b.sha256]
    assert [s for s, _ in plan.already_present] == [a.sha256]
    out = execute_third_location_export(plan, p, store, approval=approval(), now=clock)
    assert out == {b.sha256: "exported"}
    assert store.writes == [a.sha256, b.sha256]  # a was written once, by the seed
    again = plan_third_location_export(p, store)
    assert (
        again.to_export == () and execute_third_location_export(again, p, store, approval=approval(), now=clock) == {}
    )


def test_export_refuses_without_a_valid_approval_and_writes_nothing(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    _put(p, b"doc", "own_research")
    store = MemoryColdStore()
    plan = plan_third_location_export(p, store)
    for bad in (None, approval(approver="agent"), approval(expires_at=0.0), approval(max_uses=None, byte_budget=None)):
        with pytest.raises(ExportRefused):
            execute_third_location_export(plan, p, store, approval=bad, now=clock)
    assert store.writes == []


def test_export_stops_at_the_byte_budget_and_reports_the_rest(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    _put(p, b"x" * 6, "own_research")
    _put(p, b"y" * 6, "own_research")
    store = MemoryColdStore()
    out = execute_third_location_export(
        plan_third_location_export(p, store), p, store, approval=approval(byte_budget=8), now=clock
    )
    assert sorted(out.values()) == ["exported", "skipped: byte_budget"]
    assert len(store.writes) == 1


def test_a_plan_cannot_smuggle_a_restricted_object(tmp_path):
    """Re-checked at execution: a hand-built plan naming a restricted object is refused."""
    clock = Clock()
    p = _placement(tmp_path, clock)
    bad = _put(p, b"user row", "user_data")
    plan = plan_third_location_export(p, MemoryColdStore())
    forged = type(plan)(to_export=(type(plan).Item(bad.sha256, bad.size, "user_data"),), already_present=(), refused=())
    store = MemoryColdStore()
    out = execute_third_location_export(forged, p, store, approval=approval(), now=clock)
    assert out[bad.sha256].startswith("refused") and store.writes == []


def test_a_store_that_returns_different_bytes_is_reported_failed(tmp_path):
    clock = Clock()
    p = _placement(tmp_path, clock)
    a = _put(p, b"doc", "own_research")

    class Lossy(MemoryColdStore):
        def get(self, sha):
            return b"rot"

    store = Lossy()
    out = execute_third_location_export(plan_third_location_export(p, store), p, store, approval=approval(), now=clock)
    assert out[a.sha256].startswith("failed")


def test_module_opens_no_network():
    src = Path("ai/data_platform/backup_schedule.py").read_text()
    tree = ast.parse(src)
    mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not mods & {"huggingface_hub", "requests", "urllib", "socket", "httpx", "subprocess", "sched", "threading"}
    assert "token" not in src.lower()
