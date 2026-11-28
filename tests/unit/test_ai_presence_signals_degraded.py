"""Every presence signal must say 'absent' with a reason when its source cannot be read.

The presence reads real platform state. When a source fails, the honest answer is
`status: "absent"` and `value: None` with the reason, never a default that looks like
a measurement. These tests break each source in turn and check that answer.
"""

from __future__ import annotations

import asyncio
import sys
import types
from types import SimpleNamespace

import pytest

from api import ai_presence_signals as ps
from api.auth import TokenPayload


def _broken_module(monkeypatch, name: str, **attrs):
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


def _raise(*_a, **_k):
    raise RuntimeError("source down")


def _assert_absent(block, reason_fragment):
    assert block["status"] == "absent"
    assert block["value"] is None
    assert reason_fragment in block["reason"]


@pytest.mark.parametrize(
    ("iso", "expected_none"),
    [(None, True), ("", True), ("not-a-date", True), ("2026-11-23T10:00:00+00:00", False)],
)
def test_epoch_parses_only_real_timestamps(iso, expected_none):
    assert (ps._epoch(iso) is None) is expected_none


def test_unreadable_ledger_makes_refusals_and_latest_event_absent(monkeypatch):
    import ai.ledger as ledger_pkg

    broken = SimpleNamespace(entries=_raise, backend_is_durable=_raise)
    monkeypatch.setattr(ledger_pkg, "decisions", broken, raising=False)
    monkeypatch.setitem(sys.modules, "ai.ledger.decisions", broken)
    _assert_absent(ps.read_refusals(0.0), "could not be read: RuntimeError")
    _assert_absent(ps.read_latest_event(0.0), "could not be read: RuntimeError")


def test_latest_event_reports_kind_and_age(monkeypatch):
    import ai.ledger as ledger_pkg

    entry = SimpleNamespace(at="2026-11-23T10:00:00+00:00", refused=False, actor="engine")
    fake = SimpleNamespace(entries=lambda limit=1: [entry])
    monkeypatch.setattr(ledger_pkg, "decisions", fake, raising=False)
    monkeypatch.setitem(sys.modules, "ai.ledger.decisions", fake)
    now = ps._epoch(entry.at) + 2.5
    block = ps.read_latest_event(now)
    assert block["status"] == "measured"
    assert block["value"] == {"kind": "decision", "actor": "engine"}
    assert block["age_ms"] == 2500


def test_unreadable_perception_registry_makes_vision_absent(monkeypatch):
    _broken_module(monkeypatch, "ai.perception.contract", process_registry=_raise)
    _assert_absent(ps.read_vision(), "perception registry could not be read")


def test_a_registered_provider_makes_vision_available(monkeypatch):
    registry = SimpleNamespace(provider_names=lambda: ["ocr"])
    _broken_module(monkeypatch, "ai.perception.contract", process_registry=lambda: registry)
    block = ps.read_vision()
    assert block["value"] == {"available": True, "providers": ["ocr"]}
    assert block["reason"] == ""


def test_learning_loop_absent_when_unreadable_or_empty(monkeypatch):
    _broken_module(monkeypatch, "ai.learning.decision_capture", learning_loop_status=_raise)
    _assert_absent(ps.read_learning_loop(), "decision capture store could not be read")
    _broken_module(monkeypatch, "ai.learning.decision_capture", learning_loop_status=lambda: None)
    _assert_absent(ps.read_learning_loop(), "no signal-engine decision has been captured")


def test_learning_loop_measured_carries_its_timestamp(monkeypatch):
    status = {"captured": 3, "last_cycle_at": "2026-11-23T09:00:00+00:00"}
    _broken_module(monkeypatch, "ai.learning.decision_capture", learning_loop_status=lambda: status)
    block = ps.read_learning_loop()
    assert block["status"] == "measured"
    assert block["at"] == status["last_cycle_at"]


def test_risk_absent_when_the_reader_fails_or_headroom_is_unmeasured(monkeypatch):
    user = TokenPayload(sub="root", role="superadmin")

    async def failing(_user):
        raise RuntimeError("risk down")

    _broken_module(monkeypatch, "api.ai_core", _read_presence_risk=failing)
    _assert_absent(asyncio.run(ps.read_risk(user)), "risk could not be read: RuntimeError")

    async def unmeasured(_user):
        return "unknown", {"headroom": None}, ["no equity"], "src"

    _broken_module(monkeypatch, "api.ai_core", _read_presence_risk=unmeasured)
    _assert_absent(asyncio.run(ps.read_risk(user)), "no equity")


def test_risk_measured_reports_headroom(monkeypatch):
    user = TokenPayload(sub="root", role="superadmin")

    async def ok(_user):
        return "ok", {"headroom": 0.4}, [], "src"

    _broken_module(monkeypatch, "api.ai_core", _read_presence_risk=ok)
    block = asyncio.run(ps.read_risk(user))
    assert block["status"] == "measured"
    assert block["value"] == {"headroom": 0.4, "status": "ok"}


def test_a_decision_that_is_not_a_refusal_pushes_nothing(monkeypatch):
    called = []
    monkeypatch.setattr(ps, "spawn", lambda *a, **k: called.append(a), raising=False)
    ps._on_ledger_entry(SimpleNamespace(refused=False))
    assert called == []
