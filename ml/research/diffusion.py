# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tiny 1-D denoising diffusion model (3.1.08), DDPM schedule, numpy only.

The noise predictor is a per-timestep ridge regression of the injected noise
on random Fourier features of x_t. Sampling runs the standard DDPM reverse
chain. This is a toy for distributions over scalars, labelled synthetic; it
generates no images and no prices.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ml.research import SYNTHETIC


@dataclass
class Diffusion1D:
    betas: np.ndarray
    freqs: np.ndarray
    phases: np.ndarray
    coefs: np.ndarray  # (T, n_features)
    data: str = SYNTHETIC

    def __post_init__(self) -> None:
        b = np.asarray(self.betas, dtype=float)
        if not (np.all(np.isfinite(b)) and np.all(b > 0) and np.all(b < 1)):
            raise ValueError("betas must be finite and strictly inside (0, 1)")

    @property
    def alphas_bar(self) -> np.ndarray:
        return np.cumprod(1.0 - self.betas)

    def _features(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, float).reshape(-1, 1)
        return np.hstack([np.ones_like(x), x, np.cos(x * self.freqs + self.phases)])

    def predict_noise(self, x_t: np.ndarray, t: int) -> np.ndarray:
        return self._features(x_t) @ self.coefs[t]

    def sample(self, n: int, *, seed: int = 0) -> np.ndarray:
        rng = np.random.default_rng(seed)
        a = 1.0 - self.betas
        ab = self.alphas_bar
        x = rng.normal(size=n)
        for t in range(len(self.betas) - 1, -1, -1):
            eps = self.predict_noise(x, t)
            # betas in (0, 1) (validated), so ab, 1-ab, a > 0
            x = (x - self.betas[t] / np.sqrt(1 - ab[t]) * eps) / np.sqrt(a[t])  # healer: ignore
            if t > 0:
                # betas > 0 (validated)
                x = x + np.sqrt(self.betas[t]) * rng.normal(size=n)  # healer: ignore
        return x


def fit_diffusion(
    data: np.ndarray,
    *,
    steps: int = 50,
    n_features: int = 64,
    ridge: float = 1e-3,
    copies: int = 20,
    seed: int = 0,
) -> Diffusion1D:
    x0 = np.asarray(data, float).ravel()
    if x0.size < 10 or not np.all(np.isfinite(x0)):
        raise ValueError("need at least 10 finite samples")
    rng = np.random.default_rng(seed)
    betas = np.linspace(1e-4, 0.2, steps)
    freqs = rng.normal(scale=1.5, size=(1, n_features))
    phases = rng.uniform(0, 2 * np.pi, size=(1, n_features))
    model = Diffusion1D(betas, freqs, phases, np.zeros((steps, n_features + 2)))
    ab = model.alphas_bar
    xs = np.tile(x0, copies)
    for t in range(steps):
        eps = rng.normal(size=xs.size)
        # 0 < ab < 1 (betas validated)
        x_t = np.sqrt(ab[t]) * xs + np.sqrt(1 - ab[t]) * eps  # healer: ignore
        F = model._features(x_t)
        model.coefs[t] = np.linalg.solve(F.T @ F + ridge * np.eye(F.shape[1]), F.T @ eps)
    return model
