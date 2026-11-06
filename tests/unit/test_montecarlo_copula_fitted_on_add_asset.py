"""The Monte Carlo risk engine must measure risk after assets are added.

Before this fix, add_asset() fitted the GARCH model but never the copula, so
calculate_portfolio_risk() hit its zero-risk guard and returned all zeros for
every portfolio. A risk engine that reports zero risk also cannot trip its
kill switch (see docs/ai/MASTER_OUTSTANDING.md §A8).
"""

from __future__ import annotations

import numpy as np

from core.risk.advanced_engine import MonteCarloRiskEngine


def _volatile_returns(seed: int, n: int = 400, scale: float = 0.02) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_t(df=4, size=n) * scale


def test_adding_assets_fits_the_copula_and_produces_nonzero_risk():
    engine = MonteCarloRiskEngine(n_sims=2000)
    engine.add_asset("EURUSD", _volatile_returns(1))
    engine.add_asset("XAUUSD", _volatile_returns(2))

    assert set(engine.copula.marginals) == {"EURUSD", "XAUUSD"}

    risk = engine.calculate_portfolio_risk({"EURUSD": 0.5, "XAUUSD": 0.5})
    assert risk.var_95 != 0.0
    assert risk.volatility > 0.0


def test_var_99_is_at_least_as_severe_as_var_95():
    engine = MonteCarloRiskEngine(n_sims=2000)
    engine.add_asset("EURUSD", _volatile_returns(3))
    risk = engine.calculate_portfolio_risk({"EURUSD": 1.0})
    assert risk.var_99 <= risk.var_95  # losses are negative: the 99% tail is no better


def test_a_portfolio_with_no_assets_still_reports_zero_by_design():
    engine = MonteCarloRiskEngine(n_sims=500)
    risk = engine.calculate_portfolio_risk({})
    assert risk.var_95 == 0.0


def test_kill_switch_can_fire_on_a_real_var_breach():
    from decimal import Decimal

    from core.risk.advanced_engine import RealTimeRiskMonitor

    engine = MonteCarloRiskEngine(n_sims=2000)
    engine.add_asset("EURUSD", _volatile_returns(4, scale=0.15))
    monitor = RealTimeRiskMonitor(engine)
    violations = monitor.update_portfolio(
        positions={"EURUSD": Decimal("100")},
        prices={"EURUSD": Decimal("1.10")},
    )
    assert violations, "a high-volatility position must breach a risk limit"
    assert monitor.kill_switch_triggered is True
