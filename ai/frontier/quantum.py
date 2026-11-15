# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (qubit counts and array ranks)
"""Quantum machine-learning research: a numpy statevector simulator and a variational classifier.

THIS IS A CLASSICAL SIMULATION. No quantum hardware or quantum SDK is used; the
state vector is a numpy array of 2**n amplitudes, so it scales exponentially and
offers no quantum advantage. Trained only on tiny synthetic data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

CLASSICAL_SIMULATION = True
LABEL = "classical numpy simulation of a quantum circuit; no quantum hardware"

H = np.array([[1, 1], [1, -1]], dtype=complex) / np.sqrt(2)
X = np.array([[0, 1], [1, 0]], dtype=complex)


def _finite_angle(theta: float) -> float:
    if not math.isfinite(theta):
        raise ValueError("rotation angle must be finite")
    return theta


def ry(theta: float) -> np.ndarray:
    theta = _finite_angle(theta)
    c, s = np.cos(theta / 2), np.sin(theta / 2)
    return np.array([[c, -s], [s, c]], dtype=complex)


def rz(theta: float) -> np.ndarray:
    theta = _finite_angle(theta)
    # exp of a purely imaginary argument has modulus 1, so it cannot overflow.
    return np.array([[np.exp(-1j * theta / 2), 0], [0, np.exp(1j * theta / 2)]], dtype=complex)  # healer: ignore


class Statevector:
    """n-qubit register; qubit 0 is the most significant bit of the basis index."""

    def __init__(self, n_qubits: int) -> None:
        if not 1 <= n_qubits <= 12:
            raise ValueError("1..12 qubits supported (classical memory grows as 2**n)")
        self.n = n_qubits
        self.state = np.zeros(2**n_qubits, dtype=complex)
        self.state[0] = 1.0

    def apply(self, gate: np.ndarray, qubit: int) -> Statevector:
        psi = self.state.reshape([2] * self.n)
        psi = np.moveaxis(np.tensordot(gate, psi, axes=([1], [qubit])), 0, qubit)
        self.state = psi.reshape(-1)
        return self

    def cnot(self, control: int, target: int) -> Statevector:
        if control == target:
            raise ValueError("control and target must differ")
        psi: np.ndarray = self.state.reshape([2] * self.n).copy()
        idx: list[Any] = [slice(None)] * self.n
        idx[control] = 1
        sub = psi[tuple(idx)]
        t_axis = target if target < control else target - 1
        psi[tuple(idx)] = np.flip(sub, axis=t_axis)
        self.state = psi.reshape(-1)
        return self

    def probabilities(self) -> np.ndarray:
        return np.abs(self.state) ** 2

    def expect_z(self, qubit: int) -> float:
        probs = self.probabilities().reshape([2] * self.n)
        p = np.moveaxis(probs, qubit, 0)
        # sums of probabilities, no division
        return float(p[0].sum() - p[1].sum())  # healer: ignore

    def sample(self, shots: int, seed: int = 0) -> dict[str, int]:
        rng = np.random.default_rng(seed)
        out = rng.choice(2**self.n, size=shots, p=self.probabilities())
        vals, counts = np.unique(out, return_counts=True)
        return {format(int(v), f"0{self.n}b"): int(c) for v, c in zip(vals, counts, strict=True)}


@dataclass
class VariationalClassifier:
    """Angle-encode each feature on its own qubit with RY, then ``layers`` of
    trainable RY rotations + a CNOT ring; the score is <Z> on qubit 0 in [-1, 1].
    Gradients use the exact parameter-shift rule."""

    n_qubits: int
    layers: int = 2
    seed: int = 0

    def __post_init__(self) -> None:
        rng = np.random.default_rng(self.seed)
        self.params = rng.uniform(-0.1, 0.1, size=(self.layers, self.n_qubits))
        self.bias = 0.0

    def circuit_expectation(self, x: np.ndarray, params: np.ndarray) -> float:
        sv = Statevector(self.n_qubits)
        for q in range(self.n_qubits):
            sv.apply(ry(float(x[q])), q)
        for layer in params:
            for q in range(self.n_qubits):
                sv.apply(ry(float(layer[q])), q)
            if self.n_qubits == 2:
                sv.cnot(0, 1)
            elif self.n_qubits > 2:
                for q in range(self.n_qubits):
                    sv.cnot(q, (q + 1) % self.n_qubits)
        return sv.expect_z(0)

    def score(self, x: np.ndarray) -> float:
        return self.circuit_expectation(x, self.params) + self.bias

    def predict(self, xs: np.ndarray) -> np.ndarray:
        return np.array([1 if self.score(x) >= 0 else -1 for x in np.asarray(xs, dtype=float)])

    def parameter_shift_grad(self, x: np.ndarray) -> np.ndarray:
        g = np.zeros_like(self.params)
        for idx in np.ndindex(self.params.shape):
            plus, minus = self.params.copy(), self.params.copy()
            plus[idx] += np.pi / 2
            minus[idx] -= np.pi / 2
            g[idx] = 0.5 * (self.circuit_expectation(x, plus) - self.circuit_expectation(x, minus))
        return g

    def fit(self, xs: np.ndarray, ys: np.ndarray, *, epochs: int = 30, lr: float = 0.2) -> list[float]:
        """Square loss on labels in {-1, +1}; returns mean loss per epoch."""
        xs, ys = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
        if xs.ndim != 2 or xs.shape[1] != self.n_qubits or set(np.unique(ys)) - {-1.0, 1.0}:
            raise ValueError("xs must have n_qubits columns and ys must be -1/+1")
        rng = np.random.default_rng(self.seed)
        hist: list[float] = []
        for _ in range(epochs):
            for i in rng.permutation(len(xs)):
                err = self.score(xs[i]) - ys[i]
                self.params -= lr * 2 * err * self.parameter_shift_grad(xs[i])
                self.bias -= lr * 2 * err * 0.1
            hist.append(float(np.mean([(self.score(x) - y) ** 2 for x, y in zip(xs, ys, strict=True)])))
        return hist
