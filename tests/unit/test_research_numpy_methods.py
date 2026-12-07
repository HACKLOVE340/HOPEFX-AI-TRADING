"""ml/research: small numpy methods that genuinely train, on SYNTHETIC data, each beating a baseline."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest

from ml.research import adversarial as adv
from ml.research import diffusion, federated, meta_learning, moe, nas, self_supervised, transfer, world_model

ROOT = Path(__file__).resolve().parents[2]


def test_moe_beats_single_linear_on_piecewise_data():
    rng = np.random.default_rng(0)
    X = rng.uniform(-2, 2, size=(400, 1))
    y = np.where(X[:, 0] < 0, -3 * X[:, 0], 2 * X[:, 0] + 1)
    m = moe.fit_moe(X, y, n_experts=2, lr=0.2, epochs=3000)
    Xa = np.hstack([X, np.ones((len(X), 1))])
    w, *_ = np.linalg.lstsq(Xa, y, rcond=None)
    assert moe.mse(m.predict(X), y) < 0.25 * moe.mse(Xa @ w, y)
    load = m.expert_load(X)
    assert load.min() > 0.2  # router did not collapse onto one expert
    assert m.predict(X, top_k=1).shape == y.shape
    assert m.data == "synthetic"
    with pytest.raises(ValueError):
        m.predict(X, top_k=3)


def test_diffusion_samples_match_bimodal_data_not_noise():
    rng = np.random.default_rng(1)
    data = np.concatenate([rng.normal(-2, 0.3, 500), rng.normal(2, 0.3, 500)])
    model = diffusion.fit_diffusion(data, seed=1)
    s = model.sample(2000, seed=2)
    assert np.isfinite(s).all()
    # bimodal: few samples near 0, most near +-2; pure N(0,1) noise would put ~38% within 0.5 of 0
    assert np.mean(np.abs(s) < 0.5) < 0.15
    assert abs(np.mean(np.abs(s)) - 2.0) < 0.4
    with pytest.raises(ValueError):
        diffusion.fit_diffusion(np.array([1.0, np.nan] * 10))


def test_world_model_learns_dynamics_and_planning_beats_random():
    env = world_model.PointMassEnv(seed=0)
    S, A, S2 = world_model.collect(env, 500, seed=0)
    wm = world_model.fit_world_model(S, A, S2)
    pred = np.array([wm.predict(s, a) for s, a in zip(S, A, strict=True)])
    assert np.mean((pred - S2) ** 2) < 1e-8
    goal = 1.0
    rng = np.random.default_rng(3)
    planned = world_model.run_episode(
        world_model.PointMassEnv(), lambda s: world_model.plan_random_shooting(wm, s, goal, rng=rng), goal
    )
    rng2 = np.random.default_rng(4)
    random = world_model.run_episode(world_model.PointMassEnv(), lambda s: rng2.uniform(-1, 1), goal)
    assert planned < 0.2 < random


def _ssl_data(n, rng):
    y = rng.integers(0, 2, n)
    signal = np.stack([np.where(y == 1, 1.5, -1.5), np.where(y == 1, -1.5, 1.5)], 1) + 0.3 * rng.normal(size=(n, 2))
    nuisance = 4.0 * rng.normal(size=(n, 6))
    return np.hstack([signal, nuisance]), y


def test_contrastive_features_beat_random_projection_on_probe():
    rng = np.random.default_rng(0)
    X, y = _ssl_data(600, rng)

    def augment(Xb, r):  # resample nuisance: the invariance the encoder should learn
        out = Xb.copy()
        out[:, 2:] = 4.0 * r.normal(size=(len(Xb), 6))
        out[:, :2] += 0.1 * r.normal(size=(len(Xb), 2))
        return out

    enc, losses = self_supervised.fit_contrastive(X, augment, dim=2, seed=0)
    assert np.mean(losses[-20:]) < np.mean(losses[:20]) - 0.5
    tr, te = slice(0, 400), slice(400, None)
    Z = enc.encode(X)
    acc_ssl = self_supervised.linear_probe_accuracy(Z[tr], y[tr], Z[te], y[te])
    R = np.random.default_rng(9).normal(size=(2, 8))
    Zr = X @ R.T
    acc_rand = self_supervised.linear_probe_accuracy(Zr[tr], y[tr], Zr[te], y[te])
    assert acc_ssl > 0.9 and acc_ssl > acc_rand + 0.1


def test_transfer_beats_scratch_with_few_target_labels():
    rng = np.random.default_rng(0)
    w_true = rng.normal(size=10)
    Xs = rng.normal(size=(2000, 10))
    ys = (Xs @ w_true > 0).astype(float)
    w_tgt = w_true + 0.2 * rng.normal(size=10)
    Xt, Xtest = rng.normal(size=(15, 10)), rng.normal(size=(2000, 10))
    yt, ytest = (Xt @ w_tgt > 0).astype(float), (Xtest @ w_tgt > 0).astype(float)
    w_tr = transfer.transfer((Xs, ys), (Xt, yt))
    w_sc = transfer.fit_logistic(Xt, yt, epochs=100)
    assert transfer.accuracy(w_tr, Xtest, ytest) > transfer.accuracy(w_sc, Xtest, ytest) + 0.05


def _clients(rng, w):
    out = []
    for i in range(4):
        X = rng.normal(loc=0.5 * i, size=(50, 3))
        out.append(federated.Client(f"c{i}", X, X @ w[:3] + w[3]))
    return out


def test_fedavg_masked_aggregate_equals_plain_weighted_average_and_hides_updates():
    rng = np.random.default_rng(0)
    w = np.array([1.0, -2.0, 0.5, 0.3])
    clients = _clients(rng, w)
    cohort = [c.client_id for c in clients]
    w0 = np.zeros(4)
    locals_ = [federated.local_update(w0, c) for c in clients]
    ups = [federated.mask_update(lw, c, cohort, 7) for lw, c in zip(locals_, clients, strict=True)]
    plain = sum(len(c.y) * lw for lw, c in zip(locals_, clients, strict=True)) / sum(len(c.y) for c in clients)
    assert np.allclose(federated.aggregate(ups, cohort), plain)
    for u, lw, c in zip(ups, locals_, clients, strict=True):
        assert not np.allclose(u.payload, len(c.y) * lw)  # server never sees a raw update
    with pytest.raises(federated.AggregationRefused):
        federated.aggregate(ups[:-1], cohort)


def test_fedavg_converges_to_generating_weights():
    rng = np.random.default_rng(1)
    w = np.array([1.0, -2.0, 0.5, 0.3])
    res = federated.fedavg(_clients(rng, w), rounds=200)
    assert np.allclose(res.weights, w, atol=0.05) and res.data == "synthetic"


def test_reptile_init_adapts_faster_than_zero_init():
    def sampler(r):
        a, b = 3.0 + 0.3 * r.normal(), -2.0 + 0.3 * r.normal()
        X = r.uniform(-1, 1, size=(10, 1))
        return X, a * X[:, 0] + b

    w_meta = meta_learning.reptile(sampler, 1, seed=0)
    rng = np.random.default_rng(99)
    tasks = [sampler(rng) for _ in range(20)]
    meta = np.mean([meta_learning.task_loss(meta_learning.adapt(w_meta, t), t) for t in tasks])
    zero = np.mean([meta_learning.task_loss(meta_learning.adapt(np.zeros(2), t), t) for t in tasks])
    assert meta < 0.2 * zero


def test_fgsm_adversarial_training_improves_robust_accuracy():
    rng = np.random.default_rng(0)
    n = 1000
    y = rng.integers(0, 2, n)
    strong = np.where(y == 1, 2.0, -2.0) + rng.normal(size=n)  # robust feature
    weak = np.where(y == 1, 0.3, -0.3)[:, None] + 0.1 * rng.normal(size=(n, 10))  # brittle features
    X = np.hstack([strong[:, None], weak])
    eps = 0.5
    w0, b0 = adv.fit_adversarial(X, y, eps=0.0)
    w1, b1 = adv.fit_adversarial(X, y, eps=eps)
    assert adv.robust_accuracy(w1, b1, X, y, eps) > adv.robust_accuracy(w0, b0, X, y, eps) + 0.15
    assert np.allclose(adv.fgsm(w0, b0, X, y, 0.0), X)
    with pytest.raises(ValueError):
        adv.fgsm(w0, b0, X, y, -1)


def test_evolutionary_search_beats_median_random_arch_and_keeps_history():
    rng = np.random.default_rng(0)
    X = rng.uniform(-2, 2, size=(300, 1))
    y = np.sin(2 * X[:, 0])
    tr, va = slice(0, 200), slice(200, None)
    res = nas.evolve(X[tr], y[tr], X[va], y[va], seed=0)
    rand = [nas.evaluate(nas._random_arch(rng), X[tr], y[tr], X[va], y[va]) for _ in range(20)]
    assert res.best_fitness < np.median(rand)
    assert len(res.history) >= 8 and all(f >= res.best_fitness for _, f in res.history)
    assert res.best.activation != "identity"  # a linear readout cannot fit sin
    again = nas.evolve(X[tr], y[tr], X[va], y[va], seed=0)
    assert again.best == res.best


def test_new_packages_do_not_import_trading_or_network():
    banned = ("risk", "execution", "brokers", "backtesting", "strategies", "core", "requests", "httpx", "socket")
    for pkg in ("ml/research", "ai/compute", "ai/perception", "ml/governed_training"):
        files = list((ROOT / pkg).glob("*.py"))
        assert files, pkg
        for f in files:
            for node in ast.walk(ast.parse(f.read_text())):
                mods = []
                if isinstance(node, ast.ImportFrom):
                    mods = [node.module or ""]
                elif isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                for m in mods:
                    assert m.split(".")[0] not in banned and not m.startswith("urllib"), f"{f}: {m}"


def test_info_nce_refuses_a_non_positive_temperature():
    z = np.eye(3)
    for bad in (0.0, -0.5, float("nan")):
        with pytest.raises(ValueError, match="tau"):
            self_supervised.info_nce(z, z, bad)


def test_diffusion_refuses_betas_that_make_the_sampler_divide_by_zero():
    n = 4
    for betas in (np.array([0.0, 0.1]), np.array([0.1, 1.0]), np.array([0.1, np.nan])):
        with pytest.raises(ValueError, match="betas"):
            diffusion.Diffusion1D(betas, np.zeros((1, n)), np.zeros((1, n)), np.zeros((len(betas), n + 2)))
