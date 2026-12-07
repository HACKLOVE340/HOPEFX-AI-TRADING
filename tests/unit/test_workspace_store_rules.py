# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Rules of ``ai.workspace.store.WorkspaceStore``.

Provenance is mandatory, reads are tenant-isolated by ``operator_id``, and the
store is bounded. Two regression tests below pin defects that were in the
bounding code: a drifting total counter that made one agent's per-agent overflow
evict other agents' entries, and ``clear()`` dropping the per-agent ``maxlen``.
"""

from __future__ import annotations

import threading

import pytest

from ai.workspace.store import EvidenceEnvelope, WorkspaceStore

pytestmark = pytest.mark.unit


def _put(store: WorkspaceStore, agent: str = "a1", task: str = "t1", **kw):
    kw.setdefault("finding", f"finding from {agent} on {task}")
    return store.deposit(agent_id=agent, task_id=task, **kw)


class TestEvidenceEnvelope:
    def test_requires_agent_and_task(self):
        with pytest.raises(ValueError, match="agent_id"):
            EvidenceEnvelope(agent_id="", task_id="t")
        with pytest.raises(ValueError, match="task_id"):
            EvidenceEnvelope(agent_id="a", task_id="")

    @pytest.mark.parametrize("bad", [-0.01, 1.01, 5.0])
    def test_confidence_must_be_a_probability(self, bad):
        with pytest.raises(ValueError, match="confidence"):
            EvidenceEnvelope(agent_id="a", task_id="t", confidence=bad)

    @pytest.mark.parametrize("edge", [0.0, 1.0])
    def test_confidence_bounds_are_inclusive(self, edge):
        assert EvidenceEnvelope(agent_id="a", task_id="t", confidence=edge).confidence == edge

    def test_to_dict_round_trips_the_fields(self):
        env = EvidenceEnvelope(agent_id="a", task_id="t", operator_id="o", timestamp=3.0, confidence=0.25)
        assert env.to_dict() == {
            "agent_id": "a",
            "task_id": "t",
            "operator_id": "o",
            "timestamp": 3.0,
            "confidence": 0.25,
        }


class TestDeposit:
    @pytest.mark.parametrize(
        ("kwargs", "missing"),
        [
            ({"agent_id": "", "task_id": "t", "finding": "f"}, "agent_id"),
            ({"agent_id": "a", "task_id": "", "finding": "f"}, "task_id"),
            ({"agent_id": "a", "task_id": "t", "finding": ""}, "finding"),
        ],
    )
    def test_entry_without_provenance_or_finding_is_refused(self, kwargs, missing):
        store = WorkspaceStore()
        with pytest.raises(ValueError, match=missing):
            store.deposit(**kwargs)
        assert store.stats()["total_entries"] == 0

    def test_out_of_range_confidence_is_refused_and_nothing_is_stored(self):
        store = WorkspaceStore()
        with pytest.raises(ValueError, match="confidence"):
            _put(store, confidence=1.5)
        assert store.stats()["total_entries"] == 0

    def test_deposited_entry_carries_provenance_and_starts_unverified(self):
        store = WorkspaceStore()
        entry = _put(store, division="research", operator_id="op-9", disagreements=("x",), confidence=0.8)
        assert entry.verified is False
        assert entry.evidence.agent_id == "a1"
        assert entry.evidence.task_id == "t1"
        assert entry.evidence.operator_id == "op-9"
        assert entry.created_at == entry.evidence.timestamp > 0
        assert entry.division == "research"
        assert entry.disagreements == ("x",)

    def test_entry_ids_are_unique(self):
        store = WorkspaceStore()
        assert len({_put(store).entry_id for _ in range(20)}) == 20

    def test_to_dict_is_json_ready(self):
        entry = _put(WorkspaceStore(), disagreements=("d",))
        d = entry.to_dict()
        assert d["disagreements"] == ["d"]
        assert d["evidence"]["agent_id"] == "a1"
        assert d["verified"] is False


class TestBounds:
    def test_per_agent_cap_keeps_only_the_newest_entries_of_that_agent(self):
        store = WorkspaceStore(max_per_agent=3, max_total=1000)
        for i in range(5):
            _put(store, finding=f"f{i}")
        kept = {e.finding for e in store.read(agent_id="a1", limit=10)}
        assert kept == {"f2", "f3", "f4"}

    # Regression: deposit() added 1 to the total even when the per-agent deque silently
    # evicted its oldest entry, so the counter drifted above the real size and the
    # global-bound loop then evicted OTHER agents' entries far below max_total.
    def test_one_busy_agent_does_not_evict_another_agents_entries(self):
        store = WorkspaceStore(max_per_agent=2, max_total=10)
        _put(store, agent="quiet", finding="keep me")
        for i in range(12):
            _put(store, agent="busy", finding=f"b{i}")
        # Real size is 3, well under max_total=10, so the quiet agent's entry must survive.
        assert [e.finding for e in store.read(agent_id="quiet")] == ["keep me"]
        assert store.stats()["total_entries"] == 3

    def test_per_agent_overflow_never_evicts_another_agent_below_the_global_cap(self):
        store = WorkspaceStore(max_per_agent=3, max_total=9)
        for a in ("a", "b"):
            _put(store, agent=a, finding=f"{a}-keep")
        # Churn agent "c" far past its own cap, with clears in between: real size stays
        # at most 2 + 3 = 5 <= 9, so "a" and "b" must keep every entry.
        for round_ in range(5):
            for i in range(20):
                _put(store, agent="c", finding=f"c{round_}-{i}", operator_id=f"op-{round_ % 2}")
            store.clear(f"op-{round_ % 2}")
            for i in range(7):
                _put(store, agent="c", finding=f"c{round_}x{i}", operator_id="op-x")
        assert [e.finding for e in store.read(agent_id="a")] == ["a-keep"]
        assert [e.finding for e in store.read(agent_id="b")] == ["b-keep"]
        assert len(store.read(agent_id="c", operator_id="op-x", limit=100)) == 3
        assert store.stats()["total_entries"] == 5

    def test_global_cap_evicts_the_oldest_agents_first_and_keeps_the_total_bounded(self):
        store = WorkspaceStore(max_per_agent=100, max_total=5)
        for i in range(4):
            _put(store, agent="first", finding=f"first{i}")
        for i in range(4):
            _put(store, agent="second", finding=f"second{i}")
        assert store.stats()["total_entries"] == 5
        # Eviction takes from the first-created agent's queue, oldest entry first.
        assert [e.finding for e in store.read(agent_id="first", limit=10)] == ["first3"]
        assert len(store.read(agent_id="second", limit=10)) == 4

    def test_a_zero_total_cap_stores_nothing_and_does_not_hang(self):
        store = WorkspaceStore(max_per_agent=5, max_total=0)
        _put(store)
        assert store.stats()["total_entries"] == 0


class TestRead:
    def _seeded(self) -> WorkspaceStore:
        store = WorkspaceStore()
        _put(store, agent="a1", task="t1", division="research", operator_id="op-1", finding="one")
        _put(store, agent="a1", task="t2", division="quality", operator_id="op-1", finding="two")
        _put(store, agent="a2", task="t1", division="research", operator_id="op-2", finding="three")
        return store

    def test_filters_combine(self):
        store = self._seeded()
        assert {e.finding for e in store.read(agent_id="a1")} == {"one", "two"}
        assert {e.finding for e in store.read(task_id="t1")} == {"one", "three"}
        assert {e.finding for e in store.read(division="research")} == {"one", "three"}
        assert {e.finding for e in store.read(agent_id="a1", task_id="t1")} == {"one"}

    def test_operator_filter_isolates_tenants(self):
        store = self._seeded()
        assert {e.finding for e in store.read(operator_id="op-1")} == {"one", "two"}
        assert {e.finding for e in store.read(operator_id="op-2")} == {"three"}
        assert store.read(operator_id="op-3") == []

    def test_newest_first_and_limit(self):
        store = WorkspaceStore()
        entries = [_put(store, finding=f"f{i}") for i in range(4)]
        for i, e in enumerate(entries):
            e.created_at = float(i)  # deterministic regardless of clock resolution
        assert [e.finding for e in store.read(limit=2)] == ["f3", "f2"]


class TestMarkVerifiedAndStats:
    def test_mark_verified_flips_the_flag_both_ways_and_reports_unknown(self):
        store = WorkspaceStore()
        entry = _put(store)
        assert store.mark_verified(entry.entry_id) is True
        assert entry.verified is True
        assert store.mark_verified(entry.entry_id, False) is True
        assert entry.verified is False
        assert store.mark_verified("missing") is False

    def test_stats_report_agents_divisions_and_verification(self):
        store = WorkspaceStore(max_per_agent=7, max_total=70)
        a = _put(store, agent="a1", division="research")
        _put(store, agent="a1", division="research")
        _put(store, agent="a2", division="quality")
        _put(store, agent="a3")  # no division: not counted in divisions
        store.mark_verified(a.entry_id)
        assert store.stats() == {
            "total_entries": 4,
            "agents": 3,
            "verified_entries": 1,
            "unverified_entries": 3,
            "divisions": {"research": 2, "quality": 1},
            "max_per_agent": 7,
            "max_total": 70,
        }


class TestClear:
    def test_clear_removes_only_that_operators_entries(self):
        store = WorkspaceStore()
        _put(store, agent="a1", operator_id="op-1")
        _put(store, agent="a1", operator_id="op-2")
        _put(store, agent="a2", operator_id="op-1")

        assert store.clear("op-1") == 2

        remaining = store.read()
        assert [e.evidence.operator_id for e in remaining] == ["op-2"]
        # An agent whose queue is emptied disappears from the stats.
        assert store.stats()["agents"] == 1

    def test_clear_defaults_to_the_default_operator(self):
        store = WorkspaceStore()
        _put(store)  # operator "default"
        _put(store, operator_id="other")
        assert store.clear() == 1
        assert [e.evidence.operator_id for e in store.read()] == ["other"]

    def test_clear_of_an_unknown_operator_removes_nothing(self):
        store = WorkspaceStore()
        _put(store)
        assert store.clear("nobody") == 0
        assert store.stats()["total_entries"] == 1

    def test_clear_keeps_the_global_counter_consistent(self):
        store = WorkspaceStore(max_per_agent=100, max_total=3)
        _put(store, operator_id="op-1")
        _put(store, operator_id="op-1")
        store.clear("op-1")
        for _ in range(3):
            _put(store, operator_id="op-2")
        assert store.stats()["total_entries"] == 3

    # Regression: clear() rebuilt a surviving agent's queue as a plain deque(...) with no
    # maxlen, so after any clear the per-agent bound (max_per_agent) was silently lost.
    def test_per_agent_cap_still_applies_after_a_clear(self):
        store = WorkspaceStore(max_per_agent=3, max_total=1000)
        _put(store, operator_id="op-1")
        _put(store, operator_id="op-2")
        store.clear("op-1")
        for _ in range(10):
            _put(store, operator_id="op-2")
        assert len(store.read(agent_id="a1", limit=100)) <= 3


class TestThreadSafety:
    def test_concurrent_deposits_all_land_under_the_caps(self):
        store = WorkspaceStore(max_per_agent=1000, max_total=10000)
        errors: list[BaseException] = []

        def worker(n: int) -> None:
            try:
                for i in range(50):
                    _put(store, agent=f"agent-{n}", finding=f"{n}-{i}")
            except BaseException as exc:  # pragma: no cover - only on a real race
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        assert store.stats()["total_entries"] == 400
        assert store.stats()["agents"] == 8
