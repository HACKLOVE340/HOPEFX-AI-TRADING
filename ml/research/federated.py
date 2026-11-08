# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Federated averaging with pairwise-masked aggregation (3.2.10), in-process simulation.

Each client trains locally on data that never leaves it, then uploads its
weighted update plus pairwise masks that cancel only in the SUM: the server
sees no individual update in the clear. If a client drops after masking,
the masks no longer cancel and ``aggregate`` refuses rather than returning a
corrupted model (real secure aggregation recovers dropped masks with secret
sharing; that is not implemented). No network: clients are function calls.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ml.research import SYNTHETIC


class AggregationRefused(RuntimeError):
    """The masked uploads cannot be combined into a correct average."""


@dataclass(frozen=True)
class Client:
    client_id: str
    X: np.ndarray
    y: np.ndarray


@dataclass(frozen=True)
class MaskedUpload:
    client_id: str
    payload: np.ndarray  # n_i * w_i + sum of signed pairwise masks
    n: int


def local_update(w: np.ndarray, c: Client, *, lr: float = 0.1, epochs: int = 20) -> np.ndarray:
    """Linear regression by gradient descent on the client's private data."""
    w = w.copy()
    Xa = np.hstack([c.X, np.ones((len(c.X), 1))])
    for _ in range(epochs):
        w -= lr * Xa.T @ (Xa @ w - c.y) / len(c.y)
    return w


def _pair_mask(a: str, b: str, round_seed: int, dim: int) -> np.ndarray:
    lo, hi = sorted((a, b))
    seed = int.from_bytes(hashlib.sha256(f"{lo}|{hi}|{round_seed}".encode()).digest()[:4], "big")
    return np.random.default_rng(seed).normal(scale=100.0, size=dim)


def mask_update(w_local: np.ndarray, client: Client, cohort: Sequence[str], round_seed: int) -> MaskedUpload:
    n = len(client.y)
    payload = n * w_local
    for other in cohort:
        if other == client.client_id:
            continue
        m = _pair_mask(client.client_id, other, round_seed, w_local.size)
        payload = payload + (m if client.client_id < other else -m)
    return MaskedUpload(client.client_id, payload, n)


def aggregate(uploads: Sequence[MaskedUpload], cohort: Sequence[str]) -> np.ndarray:
    got = {u.client_id for u in uploads}
    if got != set(cohort):
        missing = sorted(set(cohort) - got)
        raise AggregationRefused(f"clients dropped after masking: {missing}; masks would not cancel")
    total = sum(u.n for u in uploads)
    return sum(u.payload for u in uploads) / total


@dataclass
class FedAvgResult:
    weights: np.ndarray
    rounds: int
    data: str = SYNTHETIC


def fedavg(clients: Sequence[Client], *, rounds: int = 20, seed: int = 0) -> FedAvgResult:
    dim = clients[0].X.shape[1] + 1
    w = np.zeros(dim)
    cohort = [c.client_id for c in clients]
    for r in range(rounds):
        uploads = [mask_update(local_update(w, c), c, cohort, seed * 10_000 + r) for c in clients]
        w = aggregate(uploads, cohort)
    return FedAvgResult(w, rounds)
