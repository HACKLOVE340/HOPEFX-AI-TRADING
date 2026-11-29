"""HFX-MARGIN-013: the engine's margin and leverage gates refused nothing with no broker.

`ExecutionEngine._check_margin` and `_check_leverage` began with
`if self._broker is None: return None` -- an unmeasured gate that answered "pass".
"""

from __future__ import annotations

import asyncio

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest

pytestmark = pytest.mark.unit


class _Risk:
    def check_pre_trade(self, *_a, **_k):
        return True, ""


def _engine():
    engine = ExecutionEngine(broker_manager=None, risk_manager=_Risk())
    engine._broker = None
    return engine


def _req():
    return ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0, order_type="MARKET", price=1950.0)


@pytest.mark.parametrize("gate", ["_check_margin", "_check_leverage"])
def test_no_broker_means_the_gate_refuses(gate):
    report = asyncio.run(getattr(_engine(), gate)(_req(), 0.0))
    assert report is not None, f"{gate} passed an order it could not measure"
    assert "no broker" in str(getattr(report, "error", None) or getattr(report, "message", "") or report).lower()
