"""The auth-gap probe must not lose confirmed gaps when one part changes."""

import pytest

from scripts import correction_register as register


@pytest.mark.parametrize(
    "clone_source,expected",
    [
        ("def _clone_request_with_price():\n    return replace(request, price=price)\n", "clone"),
        ("def _clone_request_with_price():\n    return ExecutionRequest(symbol=request.symbol)\n", "clone"),
        ("def renamed_method():\n    pass\n", "clone"),
    ],
)
def test_remaining_independent_gaps_still_reported_open(monkeypatch, clone_source, expected):
    monkeypatch.setattr(register, "_grep", lambda *args, **kwargs: ["source marker"])
    monkeypatch.setattr(register, "_code", lambda path: clone_source)
    status, evidence = register._p_live_execution_authorisation_gaps()
    assert status == register.OPEN
    assert "opt-in" in evidence and expected in evidence.lower()


def test_missing_independent_markers_remains_unverified(monkeypatch):
    monkeypatch.setattr(register, "_grep", lambda *args, **kwargs: [])
    monkeypatch.setattr(register, "_code", lambda path: "")
    assert register._p_live_execution_authorisation_gaps()[0] == register.UNVERIFIED
