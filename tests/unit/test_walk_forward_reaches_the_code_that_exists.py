"""The walk-forward action must reach the code that exists.

`research.walk_forward_validate` is declared on the Research & Intelligence
department as a read-only action, permissioned, audited, and listed on the
departments page. Until 2026-11-05 every call returned:

    walk_forward_unavailable: No module named 'ml.walk_forward'

There is no `ml.walk_forward` in this repository and there never has been. The
implementation is `ml.training.walk_forward_validate`, it takes a frame rather
than a symbol, and it works. The import error was reported as "not installed in
this deployment", which is a reason to stop looking — so it was never looked at.

Two things are asserted here: that the handler reaches the real implementation
over the approved export (observation only, with the data's own end date in the
answer), and that "no symbol" is not answered with gold. The second is the same
defect the council had: a default of XAUUSD answered a question about the whole
universe.
"""

from __future__ import annotations

import pytest

from tests.unit._local_market_data import requires_local_dukascopy

pytestmark = [pytest.mark.unit, requires_local_dukascopy]


def test_no_symbol_asks_for_one_instead_of_answering_about_gold():
    from ai.departments.research import walk_forward_validate

    out = walk_forward_validate()
    assert out["available"] is False, "a universe question was answered for one instrument"
    assert "no_symbol_named" in out["reason"]
    assert "AUDUSD" in out["reason"] and "XAUUSD" in out["reason"]
    assert len(out["symbols"]) == 8
    assert "result" not in out, "an unavailable answer carried a result"


def test_a_symbol_with_no_export_is_named_rather_than_substituted():
    from ai.departments.research import walk_forward_validate

    out = walk_forward_validate(symbol="NZDUSD")
    assert out["available"] is False
    assert "no_approved_export" in out["reason"]
    assert "NZDUSD_H1.csv.gz" in out["reason"]


def test_the_answer_carries_the_end_of_the_data_it_came_from(cached_run):
    out = cached_run
    assert out["available"] is True
    assert out["observation_only"] is True
    assert out["bars"] >= 200
    # The export ends in the past; the answer says so instead of implying live.
    assert out["data_to"].startswith("2026-")
    assert out["data_to"] in out["note"]
    assert "rather than a live validation" in out["note"]


def test_it_runs_the_implementation_that_exists(cached_run):
    out = cached_run
    result = out["result"]
    assert result["n_folds_completed"] >= 1
    assert 0.0 <= result["mean_accuracy"] <= 1.0
    assert result["fold_results"], "folds were completed but not reported"


def test_a_missing_implementation_is_named_not_blamed_on_the_deployment(monkeypatch):
    """The old message said 'not installed' for a module that had never existed."""
    import importlib

    from ai.departments import research

    real = importlib.import_module

    def _fake(name, *a, **k):
        if name == "ml.training":
            raise ImportError("No module named 'sklearn'")
        return real(name, *a, **k)

    monkeypatch.setattr(research.importlib, "import_module", _fake)
    out = research.walk_forward_validate(symbol="XAUUSD", bars=160)
    assert out["available"] is False
    assert "walk_forward_unavailable" in out["reason"]
    assert "No module named 'sklearn'" in out["reason"], "the reason did not name what was missing"


def test_a_failing_run_is_reported_as_failed_and_names_the_error(monkeypatch):
    import ml.training

    from ai.departments import research

    def _boom(*_, **__):
        raise ValueError("Not enough data for 2 folds")

    monkeypatch.setattr(ml.training, "walk_forward_validate", _boom)
    out = research.walk_forward_validate(symbol="XAUUSD", bars=200)
    assert out["available"] is False
    assert "walk_forward_failed" in out["reason"]
    assert "Not enough data" in out["reason"]


def test_the_handler_never_reaches_the_live_router(monkeypatch):
    """Observation only: a validation on an export must not touch the live path."""
    import sys

    from ai.departments import research

    touched: list[str] = []

    class _Tripwire:
        def __getattr__(self, name):  # pragma: no cover - only on the failing path
            touched.append(name)
            raise AssertionError("walk_forward_validate imported the live router")

    monkeypatch.setitem(sys.modules, "core.regime_router", _Tripwire())
    out = research.walk_forward_validate(symbol="XAUUSD", bars=200)
    assert out["available"] is True
    assert touched == []


def test_bars_below_the_minimum_are_raised_to_a_workable_window():
    """160 bars completes no folds at all, so a short request is raised, not honoured."""
    from ai.departments.research import walk_forward_validate

    out = walk_forward_validate(symbol="XAUUSD", bars=5)
    assert out["available"] is True
    assert out["bars"] == 200


def test_a_window_that_completes_no_folds_is_unavailable_not_a_result(monkeypatch):
    """`available: True` wrapping "No folds completed" is a validation that never ran."""
    import ml.training

    from ai.departments import research

    monkeypatch.setattr(ml.training, "walk_forward_validate", lambda *a, **k: {"error": "No folds completed"})
    out = research.walk_forward_validate(symbol="XAUUSD", bars=200)
    assert out["available"] is False
    assert "walk_forward_no_folds" in out["reason"]
    assert "No folds completed" in out["reason"]
    assert "result" not in out


@pytest.fixture(scope="module")
def cached_run():
    """One real walk-forward on a small window, shared by the tests that need it."""
    from ai.departments.research import walk_forward_validate

    return walk_forward_validate(symbol="XAUUSD", bars=200, n_splits=2)
