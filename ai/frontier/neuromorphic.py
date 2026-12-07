# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (array-rank checks)
"""Leaky integrate-and-fire (LIF) spiking network with pair-based STDP.

Research simulation in software (Euler integration). There is no neuromorphic
hardware here; this is the computational model such hardware would run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

LABEL = "simulation: software LIF/STDP model, no neuromorphic hardware"


@dataclass(frozen=True)
class LIFParams:
    tau_m: float = 20.0  # membrane time constant (ms)
    v_rest: float = 0.0
    v_reset: float = 0.0
    v_th: float = 1.0
    r_m: float = 1.0  # membrane resistance (arbitrary units)
    refractory: float = 2.0  # ms
    dt: float = 1.0  # ms

    def __post_init__(self) -> None:
        if self.tau_m <= 0 or self.dt <= 0 or self.v_th <= self.v_reset or self.refractory < 0:
            raise ValueError("invalid LIF parameters")


def lif_constant_current(current: float, duration_ms: float, p: LIFParams = LIFParams()) -> list[float]:
    """Simulate one LIF neuron under constant input; return spike times (ms)."""
    v, t, ref_until = p.v_rest, 0.0, -1.0
    spikes: list[float] = []
    while t < duration_ms:
        if t >= ref_until:
            v += p.dt / p.tau_m * (-(v - p.v_rest) + p.r_m * current)
            if v >= p.v_th:
                spikes.append(t)
                v = p.v_reset
                ref_until = t + p.refractory
        t += p.dt
    return spikes


def lif_analytic_period(current: float, p: LIFParams = LIFParams()) -> float | None:
    """Closed-form inter-spike interval (continuous time, v_rest = v_reset); None if subthreshold."""
    drive = p.r_m * current - p.v_rest
    gap = p.v_th - p.v_rest
    if drive <= gap:
        return None
    return p.tau_m * math.log(drive / (drive - gap)) + p.refractory


@dataclass(frozen=True)
class STDPParams:
    a_plus: float = 0.01
    a_minus: float = 0.012
    tau_plus: float = 20.0
    tau_minus: float = 20.0
    w_max: float = 1.0


@dataclass
class SpikingLayer:
    """``n_in`` Poisson inputs fully connected to ``n_out`` LIF neurons."""

    n_in: int
    n_out: int
    seed: int = 0
    lif: LIFParams = field(default_factory=LIFParams)
    stdp: STDPParams = field(default_factory=STDPParams)
    input_gain: float = 1.0
    weights: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        if self.n_in <= 0 or self.n_out <= 0:
            raise ValueError("layer sizes must be positive")
        rng = np.random.default_rng(self.seed)
        self.weights = rng.uniform(0.3, 0.5, size=(self.n_out, self.n_in))

    def run(self, rates: np.ndarray, steps: int, *, learn: bool = True, seed: int = 0) -> dict[str, np.ndarray]:
        """Drive the layer with Poisson inputs at per-step ``rates`` (probability of a spike per step).

        Returns input and output spike counts. With ``learn`` the weights change by STDP:
        a pre spike followed by a post spike potentiates, the reverse depresses.
        """
        rates = np.asarray(rates, dtype=float)
        if rates.shape != (self.n_in,) or np.any((rates < 0) | (rates > 1)):
            raise ValueError("rates must be a probability per input")
        rng = np.random.default_rng(seed)
        return self.run_raster(rng.random((steps, self.n_in)) < rates, learn=learn)

    def run_raster(self, raster: np.ndarray, *, learn: bool = True) -> dict[str, np.ndarray]:
        """Drive the layer with an explicit boolean (steps, n_in) input spike raster."""
        raster = np.asarray(raster, dtype=bool)
        if raster.ndim != 2 or raster.shape[1] != self.n_in:
            raise ValueError("raster must be (steps, n_in)")
        p, s = self.lif, self.stdp
        v = np.full(self.n_out, p.v_rest)
        ref = np.zeros(self.n_out)
        x_pre = np.zeros(self.n_in)
        y_post = np.zeros(self.n_out)
        in_counts = np.zeros(self.n_in, dtype=int)
        out_counts = np.zeros(self.n_out, dtype=int)
        decay_pre = math.exp(-p.dt / s.tau_plus)
        decay_post = math.exp(-p.dt / s.tau_minus)
        for pre in raster:
            in_counts += pre
            current = self.input_gain * (self.weights @ pre.astype(float))
            active = ref <= 0
            v[active] += p.dt / p.tau_m * (-(v[active] - p.v_rest)) + current[active]
            post = (v >= p.v_th) & active
            v[post] = p.v_reset
            ref[post] = p.refractory
            ref -= p.dt
            out_counts += post
            x_pre = x_pre * decay_pre + pre
            y_post = y_post * decay_post + post
            if learn:
                # potentiation: post spike now, scaled by recent pre activity
                self.weights += s.a_plus * np.outer(post, x_pre)
                # depression: pre spike now, scaled by recent post activity
                self.weights -= s.a_minus * np.outer(y_post, pre)
                np.clip(self.weights, 0.0, s.w_max, out=self.weights)
        return {"input_spikes": in_counts, "output_spikes": out_counts}
