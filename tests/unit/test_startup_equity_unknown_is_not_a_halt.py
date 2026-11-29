"""Three callers could hand equity 0 to RiskManager.update_equity, which halts.

`hopefx_engine._init_mt5` passed `acct.get("equity", 0)`, the OANDA init passed
`account.equity` (0 for an empty account) and `trader_full.RiskManager.approve_trade`
passed its argument. A halt from "unknown" equity is indistinguishable from a
100% loss. The halt itself is unchanged; these callers now refuse instead.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", [0, 0.0, -1, None, "x", float("nan"), math.inf])
def test_an_unusable_equity_raises_equity_unknown(value):
    import hopefx_engine as he

    with pytest.raises(he.EquityUnknownError):
        he._reported_equity(value)


def test_a_positive_equity_passes_unchanged():
    import hopefx_engine as he

    assert he._reported_equity(1234.5) == 1234.5


def test_mt5_startup_with_no_equity_refuses_instead_of_halting(monkeypatch):
    import hopefx_engine as he

    calls = []

    class Bridge:
        def connect(self):
            return True

        def get_account(self):
            return {"balance": 0}  # no equity field

    class RM:
        def update_equity(self, e):
            calls.append(e)

    import brokers.mt5_bridge as br

    monkeypatch.setattr(br.MT5Bridge, "from_env", classmethod(lambda cls, *a, **k: Bridge()))
    engine = he.HopeFXEngine.__new__(he.HopeFXEngine)
    engine._risk_manager = RM()
    with pytest.raises(he.EquityUnknownError):
        engine._init_mt5()
    assert calls == []
