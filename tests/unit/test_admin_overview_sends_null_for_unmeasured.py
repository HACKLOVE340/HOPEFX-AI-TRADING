"""``GET /admin/overview`` sends ``None`` and a reason for every figure it did not measure.

Before: every KPI started at ``0`` / ``0.0`` and kept it when its source was
missing or raised. ``ml_model_accuracy`` read ``SignalFilter().get_stats()["accuracy"]``
— a key ``get_stats`` has never returned, from a filter constructed empty on the
spot — so it was 0.0 on every call, and the admin page showed "ML ACCURACY 0.0%"
as a measurement. ``flagged_accounts``, ``pending_withdrawals`` and
``ws_connections`` are not measured at all and were sent as 0, flagged only by a
side list.

After: an unmeasured figure is ``None``; ``unmeasured`` names it and
``unmeasured_reasons`` says why. A measured zero stays a zero.
"""

from __future__ import annotations

import sys
import types

import pytest

from api import admin
from api.auth import TokenPayload
from core.app_state import app_state

ADMIN = TokenPayload(sub="admin-test", role="admin")


@pytest.fixture
def no_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_state, "hopefx_engine", None, raising=False)


def test_never_measured_figures_are_none_with_a_reason(no_engine):
    r = admin.get_admin_overview(user=ADMIN)
    for k in ("ml_model_accuracy", "flagged_accounts", "pending_withdrawals", "ws_connections"):
        assert r[k] is None, k
        assert k in r["unmeasured"], k
        assert r["unmeasured_reasons"][k], k


def test_engine_absent_means_trades_and_positions_unmeasured(no_engine):
    r = admin.get_admin_overview(user=ADMIN)
    assert r["total_trades_today"] is None
    assert r["open_positions"] is None
    assert "total_trades_today" in r["unmeasured"]


def test_a_failing_source_is_none_not_zero(monkeypatch, no_engine):
    broken = types.ModuleType("monetization.analytics")

    class _Boom:
        def get_revenue_by_period(self, *a, **k):
            raise RuntimeError("analytics down")

    broken.revenue_analytics = _Boom()
    monkeypatch.setitem(sys.modules, "monetization.analytics", broken)
    r = admin.get_admin_overview(user=ADMIN)
    assert r["revenue_today_usd"] is None and r["revenue_mtd_usd"] is None
    assert "RuntimeError" in r["unmeasured_reasons"]["revenue_today_usd"]


def test_a_running_engine_with_no_fills_is_a_measured_zero(monkeypatch):
    class Engine:
        _fill_history: list = []
        _open_positions: dict = {}

    monkeypatch.setattr(app_state, "hopefx_engine", Engine(), raising=False)
    r = admin.get_admin_overview(user=ADMIN)
    assert r["total_trades_today"] == 0
    assert r["open_positions"] == 0
    assert "total_trades_today" not in r["unmeasured"]
