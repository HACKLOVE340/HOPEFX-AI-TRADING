# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""ai/frontier: research simulations for crosswalk section 3.13. Each test fails if
the behaviour it names is removed (e.g. STDP update, envelope gate, alignment term)."""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import numpy as np
import pytest

from ai.frontier import alife, breadth, neuro, quantum
from ai.frontier import neuromorphic as nm
from ai.frontier import swarm_robotics as sr
from ai.frontier.embodied import EmbodiedAgent, GridWorld
from ai.hri.envelope import SafetyEnvelope, Zone

PKG = Path(__file__).resolve().parents[2] / "ai" / "frontier"

# ── neuromorphic ────────────────────────────────────────────────────


def test_lif_rate_matches_closed_form_and_subthreshold_is_silent():
    spikes = nm.lif_constant_current(1.5, 1000)
    period = nm.lif_analytic_period(1.5)
    assert period is not None
    assert abs(len(spikes) - 1000 / period) <= 2
    assert nm.lif_constant_current(0.9, 1000) == []
    assert nm.lif_analytic_period(0.9) is None


def _timing_raster() -> np.ndarray:
    r = np.zeros((400, 3), bool)
    for t in range(20, 400, 40):
        r[t, 0] = True  # strong driver makes the post neuron fire now
        r[t - 5, 1] = True  # causal: pre before post
        r[t + 5, 2] = True  # anti-causal: pre after post
    return r


def test_stdp_potentiates_causal_and_depresses_anticausal():
    layer = nm.SpikingLayer(3, 1, seed=0)
    layer.weights[:] = [[1.0, 0.3, 0.3]]
    out = layer.run_raster(_timing_raster())
    assert out["output_spikes"][0] == 10
    assert layer.weights[0, 1] > 0.3
    assert layer.weights[0, 2] < 0.3


def test_no_learning_leaves_weights_unchanged():
    layer = nm.SpikingLayer(3, 1, seed=0)
    layer.weights[:] = [[1.0, 0.3, 0.3]]
    layer.run_raster(_timing_raster(), learn=False)
    assert np.allclose(layer.weights, [[1.0, 0.3, 0.3]])


def test_spiking_run_is_seeded():
    a, b = nm.SpikingLayer(5, 2, seed=1), nm.SpikingLayer(5, 2, seed=1)
    a.run(np.full(5, 0.1), 500, seed=3)
    b.run(np.full(5, 0.1), 500, seed=3)
    assert np.array_equal(a.weights, b.weights)


# ── neuroscience-inspired ───────────────────────────────────────────


def test_oja_rule_finds_first_principal_component():
    x = np.random.default_rng(0).normal(size=(500, 3)) @ np.diag([3.0, 1.0, 0.5])
    w = neuro.oja_component(x)
    top = np.linalg.eigh(np.cov(x.T))[1][:, -1]
    assert abs(float(w @ top)) > 0.99


def test_predictive_coding_reduces_prediction_error():
    rng = np.random.default_rng(0)
    data = rng.normal(size=(200, 2)) @ rng.normal(size=(6, 2)).T
    pc = neuro.PredictiveCoder(6, 2)
    before = pc.prediction_error(data)
    hist = pc.fit(data, epochs=10)
    assert hist[-1] < 0.05 * before


# ── artificial life ─────────────────────────────────────────────────


def test_life_glider_translates_and_blinker_oscillates():
    g = np.zeros((8, 8), np.uint8)
    for y, x in ((0, 1), (1, 2), (2, 0), (2, 1), (2, 2)):
        g[y, x] = 1
    s = g
    for _ in range(4):
        s = alife.life_step(s)
    assert np.array_equal(s, np.roll(np.roll(g, 1, 0), 1, 1))


def test_rule30_known_row_and_entropy():
    rows = alife.elementary_ca(30, 11, 2)
    assert rows[1].tolist() == [0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0]
    assert alife.binary_entropy(np.array([0, 1])) == pytest.approx(1.0)
    assert alife.binary_entropy(np.zeros(4)) == 0.0


def test_selection_beats_drift_control():
    target = np.random.default_rng(5).integers(0, 2, 64)
    sel = alife.evolve(target, seed=0)
    drift = alife.evolve(target, seed=0, selection=False)
    assert sel.stats[-1].mean_fitness > 0.85
    assert drift.stats[-1].mean_fitness < 0.6
    assert sel.stats[-1].diversity < sel.stats[0].diversity


# ── embodied ────────────────────────────────────────────────────────


def _envelope(**kw) -> SafetyEnvelope:
    return SafetyEnvelope(
        max_speed=0.5,
        workspace=Zone("ws", (0, 0, -1), (9, 9, 1)),
        zones=(Zone("keepout", (3, 0, -1), (3, 6, 1), forbidden=True),),
        **kw,
    )


def test_agent_never_executes_a_move_the_envelope_refuses():
    world = GridWorld(10, 10)
    log = EmbodiedAgent(world, _envelope()).run((0, 2), (6, 2))
    assert log.reached_goal
    assert all(not (c[0] == 3 and c[1] <= 6) for c in log.trajectory)
    assert any("target_in_forbidden_zone(keepout)" in v for _, v in log.refusals)


def test_missing_human_sensing_halts_fail_closed():
    agent = EmbodiedAgent(GridWorld(10, 10), _envelope(), human_sensor=lambda _c: None)
    log = agent.run((0, 0), (5, 5))
    assert not log.reached_goal
    assert log.halted_reason == "sensing_or_command_invalid"
    assert log.trajectory == ((0, 0),)


def test_overspeed_command_is_refused():
    agent = EmbodiedAgent(GridWorld(10, 10), _envelope(), speed=2.0)
    log = agent.run((0, 0), (1, 0))
    assert not log.reached_goal and log.trajectory == ((0, 0),)


# ── swarm robotics ──────────────────────────────────────────────────


def test_alignment_produces_polarised_flock():
    with_align = sr.simulate_flock(seed=0)
    no_align = sr.simulate_flock(seed=0, params=sr.BoidsParams(w_alignment=0.0))
    assert with_align.polarization[0] < 0.2
    assert with_align.polarization[-1] > 0.9
    assert no_align.polarization[-1] < 0.5


def test_robust_consensus_rejects_faulty_robot():
    c = sr.sensor_consensus(1.0, 9, faulty={3: 50.0})
    assert c.faulty_rejected == (3,)
    assert abs(c.estimate.value - 1.0) < 0.1
    assert abs(c.naive_mean - 1.0) > 1.0


# ── quantum (classical simulation) ──────────────────────────────────


def test_is_labelled_classical_simulation():
    assert quantum.CLASSICAL_SIMULATION is True
    assert "classical" in quantum.LABEL


def test_bell_state_and_sampling():
    sv = quantum.Statevector(2).apply(quantum.H, 0).cnot(0, 1)
    assert np.allclose(sv.probabilities(), [0.5, 0, 0, 0.5])
    counts = sv.sample(1000, seed=0)
    assert set(counts) == {"00", "11"}


def test_parameter_shift_matches_finite_difference():
    m = quantum.VariationalClassifier(2, seed=3)
    x = np.array([0.4, 1.1])
    g = m.parameter_shift_grad(x)
    eps = 1e-6
    p = m.params.copy()
    p[0, 1] += eps
    fd = (m.circuit_expectation(x, p) - m.circuit_expectation(x, m.params)) / eps
    assert g[0, 1] == pytest.approx(fd, abs=1e-4)


def test_variational_classifier_learns_held_out():
    rng = np.random.default_rng(1)
    xs = rng.uniform(0, np.pi, (60, 2))
    ys = np.where(xs[:, 0] > xs[:, 1], 1, -1)
    m = quantum.VariationalClassifier(2, layers=2, seed=0)
    before = (m.predict(xs[40:]) == ys[40:]).mean()
    m.fit(xs[:40], ys[:40], epochs=15)
    after = (m.predict(xs[40:]) == ys[40:]).mean()
    assert after >= 0.85 and after > before


# ── breadth harness (never AGI) ─────────────────────────────────────


def test_breadth_suite_runs_and_never_claims_agi():
    r = breadth.evaluate(breadth.default_suite())
    assert r.pass_rate == 1.0 and r.domains_covered == 5
    assert r.is_agi is False
    assert "does not measure or demonstrate general intelligence" in r.statement
    assert "is_agi" not in {f.name for f in dataclasses.fields(r) if f.init}


def test_breadth_records_errors_and_non_true_as_failures():
    def boom() -> bool:
        raise RuntimeError("x")

    r = breadth.evaluate(
        [breadth.BreadthTask("e", "d", boom), breadth.BreadthTask("f", "d", lambda: 1)]  # type: ignore[arg-type,return-value]
    )
    assert [o.status for o in r.outcomes] == ["error", "fail"]
    assert r.pass_rate == 0.0


# ── boundary ────────────────────────────────────────────────────────

BANNED = {
    "risk", "execution", "brokers", "backtesting", "backtest", "strategies", "strategy",
    "core", "api", "trading", "market_data", "data_layer", "data", "ml",
    "socket", "requests", "httpx", "urllib", "aiohttp", "subprocess", "http",
}  # fmt: skip


def test_frontier_imports_nothing_trading_or_network():
    files = sorted(PKG.glob("*.py"))
    assert len(files) >= 8
    for f in files:
        for node in ast.walk(ast.parse(f.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for n in names:
                assert n.split(".")[0] not in BANNED, f"{f.name} imports {n}"


def test_rotation_gates_refuse_a_non_finite_angle():
    import math

    from ai.frontier import quantum

    for bad in (float("nan"), math.inf):
        with pytest.raises(ValueError, match="finite"):
            quantum.rz(bad)
        with pytest.raises(ValueError, match="finite"):
            quantum.ry(bad)
