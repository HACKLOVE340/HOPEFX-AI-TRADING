"""Rule checks for ml/benchmark/premia.py on synthetic prices (no market data)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.benchmark import premia as P


def _closes(n=900, k=4, seed=0, drift=0.0):
    idx = pd.date_range("2015-01-01", periods=n, freq="B", tz="UTC")
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, 0.01, (n, k))
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=[f"S{i}" for i in range(k)])


def _causal(fn, c):
    w = fn(c)
    c2 = c.copy()
    c2.iloc[600:] *= 1.5
    w2 = fn(c2)
    a, b = w.iloc[:600], w2.iloc[:600]
    assert np.allclose(a.fillna(0).to_numpy(), b.fillna(0).to_numpy())


def test_every_rule_is_causal():
    c = _closes()
    for fn in (
        lambda x: P.tsmom(x, 12),
        lambda x: P.tsmom(x, 1),
        P.xsmom,
        P.macd_trend,
        P.faber,
        lambda x: P.vol_managed(x)[0],
        lambda x: P.equal_risk(x, 0.10),
    ):
        _causal(fn, c)


def test_tsmom_profits_on_a_planted_trend_and_portfolio_costs():
    c = _closes(drift=0.002)
    port, sleeve, turn = P.portfolio(P.tsmom(c, 12), c)
    assert port.mean() > 0 and (turn.dropna() >= 0).all() and sleeve.shape[1] == 4
    st = P.stats(port)
    assert st["sharpe_ann"] > 1 and st["max_drawdown_logret"] <= 0


def test_xsmom_is_long_short_and_faber_is_long_flat():
    c = _closes(k=8)
    w = P.xsmom(c).dropna(how="all")
    last = w.iloc[-1]
    assert (last > 0).sum() == 3 and (last < 0).sum() == 3
    f = P.faber(c).dropna(how="all")
    assert set(np.unique(f.to_numpy()[np.isfinite(f.to_numpy())])) <= {0.0, 1.0}
