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


def test_reduce_only_variants_never_exceed_the_unscaled_book():
    c = _closes(seed=3)
    base = P.equal_risk(c).abs()
    for w in (P.equal_risk(c, 0.10, clip_hi=1.0), P.equal_risk_cov_target(c, 0.10)):
        both = pd.concat([w.abs().stack(), base.stack()], axis=1, join="inner").dropna()
        assert len(both) > 0
        assert (both.iloc[:, 0] <= both.iloc[:, 1] + 1e-12).all()


def test_cov_target_is_causal():
    _causal(lambda x: P.equal_risk_cov_target(x, 0.10), _closes(seed=4))


def test_equal_risk_combination_survives_flat_warm_up():
    idx = pd.date_range("2015-01-01", periods=600, freq="B", tz="UTC")
    rng = np.random.default_rng(1)
    a = pd.Series(np.r_[np.zeros(300), rng.normal(0, 0.01, 300)], index=idx)  # flat warm-up, then live
    b = pd.Series(rng.normal(0, 0.02, 600), index=idx)
    out = P.combine_equal_risk(pd.DataFrame({"a": a, "b": b}))
    assert np.isfinite(out.dropna()).all()
    assert out.dropna().std() > 0
    # causal: the scale at t uses returns before t only
    b2 = b.copy()
    b2.iloc[500:] *= 10
    out2 = P.combine_equal_risk(pd.DataFrame({"a": a, "b": b2}))
    cut = idx[500]
    assert np.allclose(out[out.index < cut], out2[out2.index < cut])  # day t itself carries its own return


def test_reduce_only_overlay_never_levers_up_and_is_causal():
    c = _closes(k=4, seed=3)
    w = P.tsmom(c, 12)
    o = P.reduce_only_cov_overlay(w, c, 0.10)
    ratio = (o.abs() / w.abs()).replace([np.inf, -np.inf], np.nan).stack().dropna()
    assert len(ratio) and (ratio <= 1.0 + 1e-12).all()
    _causal(lambda x: P.reduce_only_cov_overlay(P.tsmom(x, 12), x, 0.10), c)
