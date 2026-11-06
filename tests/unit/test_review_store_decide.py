"""decide_task returns the decided record and leaves the loop variable intact.

Regression for ruff PLW2901 (2026-10-20): the decided copy used to overwrite the
loop variable. The behaviour is pinned here so a future refactor cannot change
what is returned or what is written.
"""

import pytest

from ai.core import review_store

pytestmark = pytest.mark.unit


def test_decide_task_returns_the_decided_record_and_writes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        {"id": "t1", "status": "open", "decision": None},
        {"id": "t2", "status": "open", "decision": None},
    ]
    written: list[list[dict]] = []

    monkeypatch.setattr(review_store, "_read", lambda operator: (rows, None))

    def _write(operator: str, updated: list[dict]) -> bool:
        written.append(updated)
        return True

    monkeypatch.setattr(review_store, "_write", _write)
    monkeypatch.setattr(review_store, "scan_output", lambda text: None)

    result = review_store.decide_task("op-1", "t1", decision="accepted", note="  ok  ")

    assert result is not None
    assert result["durable"] is True
    assert result["task"]["id"] == "t1"
    assert result["task"]["status"] == "completed"
    assert result["task"]["decision"] == "accepted"
    assert result["task"]["decision_note"] == "ok"
    # The other row is untouched, and the first row was written decided.
    assert written[0][0]["decision"] == "accepted"
    assert written[0][1] == {"id": "t2", "status": "open", "decision": None}
    # The source list was not mutated in place.
    assert rows[0]["decision"] is None


def test_decide_task_returns_none_for_an_unknown_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review_store, "_read", lambda operator: ([{"id": "t1"}], None))
    monkeypatch.setattr(review_store, "scan_output", lambda text: None)
    assert review_store.decide_task("op-1", "missing", decision="accepted", note="") is None
