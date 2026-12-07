#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""P1-7: governed-task evidence and live-data provenance.

Two properties carry this suite:

* a run that produced no usable observation is recorded as `no_evidence`, never
  as `completed` — the difference between "I did the task" and "I said something
  plausible";
* provenance cannot be improved by combining it — one synthetic input makes the
  whole result synthetic, and a single real input never lifts a mixed set.
"""

from __future__ import annotations

import inspect

import pytest

from ai.governed_tasks import (
    GovernedTask,
    GovernedTaskJournal,
    Observation,
    classify_run,
    from_loop_run,
)
from ai.live_provenance import classify, combine, describe, from_bars


# ── provenance vocabulary ────────────────────────────────────────────────────


def test_live_feed_is_the_only_real_and_current_source():
    assert classify("live_feed") == "real"
    assert classify("live_feed", historical_only=True) == "derived"


def test_classification_is_case_and_marker_insensitive():
    assert classify("LIVE_FEED") == "real"
    assert classify("paper_broker_synthetic") == "synthetic"
    assert classify("some Synthetic feed") == "synthetic"


def test_an_undeclared_source_is_unknown_not_real():
    """The fail-closed default: silence about provenance is not a claim of real."""
    assert classify(None) == "unknown"
    assert classify("") == "unknown"
    assert classify("something_nobody_declared") == "unknown"


def test_combining_provenance_is_pessimistic():
    assert combine(["real", "synthetic"]) == "synthetic"
    assert combine(["real", "real"]) == "real"
    assert combine(["real", "derived"]) == "derived"
    assert combine(["real", "unknown"]) == "unknown"
    assert combine(["derived", "synthetic"]) == "synthetic"
    assert combine([]) == "unknown"


def test_a_synthetic_set_is_never_counted_as_a_live_price():
    block = from_bars([{"source": "paper_broker_synthetic", "historical_only": False}])
    assert block["class"] == "synthetic"
    assert block["counts_as_live_price"] is False
    assert "synthetic" in block["warning"].lower()


def test_bundled_history_is_flagged_as_not_current():
    block = from_bars([{"source": "bundled_history", "historical_only": True}], as_of="2026-10-30")
    assert block["class"] == "derived"
    assert block["historical_only"] is True
    assert block["counts_as_live_price"] is False
    assert block["as_of"] == "2026-10-30"


def test_bars_that_declare_nothing_are_unknown():
    block = from_bars([{"open": 1.0, "close": 1.0}])
    assert block["class"] == "unknown"
    assert block["counts_as_live_price"] is False


def test_a_genuine_live_feed_does_count():
    block = describe("live_feed", as_of="2026-11-14T10:00:00+00:00")
    assert block["class"] == "real"
    assert block["counts_as_live_price"] is True
    assert "warning" not in block


# ── the outcome distinction ──────────────────────────────────────────────────


def _task(**kwargs):
    defaults = dict(
        task_id="t1",
        correlation_id="c1",
        department="assistant",
        goal="report status",
        operator="owner",
    )
    defaults.update(kwargs)
    return GovernedTask(**defaults)


def test_a_run_with_no_successful_observation_is_no_evidence():
    """The probe that motivated this: loop.completed True, zero usable results."""
    task = _task(
        tools_called=["assistant.platform_status"],
        observations=[Observation(tool="assistant.platform_status", available=False)],
        stopped_reason="planner_finished",
    )
    assert classify_run(task) == "no_evidence"


def test_a_run_whose_tools_returned_nothing_is_completed():
    task = _task(
        tools_called=["assistant.platform_status"],
        observations=[Observation(tool="assistant.platform_status", available=True)],
    )
    assert classify_run(task) == "completed"


def test_a_governance_refusal_is_refused_not_failed():
    task = _task(stopped_reason="agent_not_approved")
    assert classify_run(task) == "refused"
    task = _task(stopped_reason="agent_tool_not_permitted")
    assert classify_run(task) == "refused"


def test_a_run_that_called_nothing_at_all_is_no_evidence():
    assert classify_run(_task()) == "no_evidence"


# ── journal: chain, durability, honesty ──────────────────────────────────────


def test_the_journal_chains_every_entry():
    journal = GovernedTaskJournal()
    for i in range(3):
        journal.append(_task(task_id=f"t{i}"))
    report = journal.verify_chain()
    assert report["intact"] is True
    assert report["entries"] == 3
    entries = journal.recent()
    assert entries[1]["prev_hash"] == entries[0]["entry_hash"]
    assert entries[2]["prev_hash"] == entries[1]["entry_hash"]


def test_a_rewritten_entry_breaks_the_chain():
    """The point of chaining: tampering is detectable, not merely discouraged."""
    journal = GovernedTaskJournal()
    journal.append(_task(task_id="t0"))
    journal.append(_task(task_id="t1"))
    assert journal.verify_chain()["intact"] is True

    journal.recent()[0]["goal"] = "something else entirely"
    report = journal.verify_chain()
    assert report["intact"] is False
    assert report["broken_at"] == 0


def test_an_unconfigured_journal_reports_itself_as_not_durable():
    """Honest reporting: a process-local journal is a trace, not a record."""
    journal = GovernedTaskJournal()
    journal.append(_task())
    assert journal.stats()["durable"] is False


def test_a_backend_that_declines_is_reported_at_error_not_silently_dropped(caplog):
    class Declining:
        def append(self, entry):
            return False

    journal = GovernedTaskJournal()
    journal.set_backend(Declining())
    with caplog.at_level("ERROR"):
        journal.append(_task())
    assert "NOT durably recorded" in caplog.text
    assert journal.backend_is_durable() is True


def test_a_backend_that_raises_does_not_fail_the_task():
    class Exploding:
        def append(self, entry):
            raise RuntimeError("store down")

    journal = GovernedTaskJournal()
    journal.set_backend(Exploding())
    task = journal.append(_task())  # must not raise
    assert task.entry_hash  # the in-process record is still made


def test_outcomes_are_counted_for_the_summary():
    journal = GovernedTaskJournal()
    journal.append(_task(stopped_reason="agent_not_approved"))
    journal.append(_task(stopped_reason="planner_finished"))
    journal.append(
        _task(
            tools_called=["t"],
            observations=[Observation(tool="t", available=True, provenance_class="real")],
        )
    )
    counts = journal.stats()["outcomes"]
    assert counts == {"refused": 1, "no_evidence": 1, "completed": 1}


def test_provenance_summary_reports_synthetic_in_the_mix():
    task = _task(
        observations=[
            Observation(tool="a", available=True, provenance_class="real"),
            Observation(tool="b", available=True, provenance_class="synthetic"),
        ]
    )
    summary = task.provenance_summary()
    assert summary["combined_class"] == "synthetic"
    assert summary["counts_as_live_price"] is False
    assert summary["contains_synthetic"] is True


def test_from_loop_run_reads_a_loop_run_without_changing_it():
    class Step:
        def __init__(self, phase, detail):
            self.phase, self.detail = phase, detail

    class Run:
        department = "assistant"
        goal = "g"
        tools_called = ["assistant.platform_status"]
        stopped_reason = "planner_finished"
        steps = [
            Step("govern", "agent 'x' v1 approved; bounds: 2 tool call(s), 5s"),
            Step("execute", "called assistant.platform_status"),
            Step("govern", "refused: x may not call 'markets_execution.place_order'"),
        ]

    task = from_loop_run(Run(), observations=[Observation(tool="assistant.platform_status", available=False)])
    assert task.tools_called == ["assistant.platform_status"]
    assert task.refusals and "place_order" in task.refusals[0]["detail"]
    assert task.outcome == "no_evidence"


# ── standing constraints ─────────────────────────────────────────────────────


@pytest.mark.parametrize("module", ["ai.governed_tasks", "ai.live_provenance"])
def test_nothing_in_the_evidence_path_can_promote_or_trade(module):
    import importlib

    source = inspect.getsource(importlib.import_module(module))
    for forbidden in ("place_order", "set_live_mode", "enable_live_trading", "promote(", "serving.promoted ="):
        assert forbidden not in source, f"{module} must not contain {forbidden}"


def test_market_chart_carries_provenance_instead_of_stripping_it():
    """The defect this fixed: provenance existed at the route and was dropped."""
    import ai.departments.assistant_ops as ops

    source = inspect.getsource(ops.market_chart)
    assert '"source"' in source, "market_chart no longer copies `source` off each bar"
    assert "historical_only" in source
    assert "provenance" in source, "market_chart does not attach a provenance block"


# ── the extraction bug this suite exists to prevent ─────────────────────────


def test_provenance_is_read_from_inside_the_tool_summary():
    """Tools return `{summary: {provenance: ...}}`; reading only the top level
    recorded every observation as `unknown` — silently discarding the one field
    the evidence is for. Caught by running the real task, pinned here."""
    import inspect as _inspect

    from ai.agent import loop as loop_module

    source = _inspect.getsource(loop_module._journal)
    assert 'value.get("summary")' in source, "provenance is no longer read from the summary"

    # And the shape it expects is the one market_chart actually produces.
    import ai.departments.assistant_ops as ops

    chart_source = _inspect.getsource(ops.market_chart)
    assert 'summary["provenance"]' in chart_source
