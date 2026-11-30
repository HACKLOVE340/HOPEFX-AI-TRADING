"""Numpy PPO (actor-critic) for the existing trading environment (WP-5).

No torch, no stable-baselines3 required (SB3 is not installed here). The policy
is linear-softmax over the standardised observation, the critic linear; updates
use the clipped PPO objective with GAE and analytic gradients. CPU only, seeded.

Evaluation is out of sample: the policy is trained on the earlier bars and run
greedily on later bars it never saw, then compared with being flat and with
buy-and-hold in the SAME environment (same costs). Nothing is registered or
activated, and the policy never reaches an order path.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ml.trainers.hardware import detect

N_ACTIONS = 3  # 0 HOLD, 1 BUY, 2 SELL — ForexTradingEnv's action space


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=-1, keepdims=True)
    # max-subtracted, z <= 0
    e = np.exp(z)  # healer: ignore
    return e / e.sum(axis=-1, keepdims=True)


@dataclass
class PPOPolicy:
    W: np.ndarray  # (obs_dim, N_ACTIONS)
    b: np.ndarray
    v: np.ndarray  # (obs_dim,)
    c: float
    mean: np.ndarray
    std: np.ndarray
    hardware: dict[str, Any] = field(default_factory=dict)
    history: list[float] = field(default_factory=list)

    def _z(self, obs: np.ndarray) -> np.ndarray:
        return np.clip((np.asarray(obs, dtype=float) - self.mean) / self.std, -5.0, 5.0)

    def probs(self, obs: np.ndarray) -> np.ndarray:
        return _softmax(self._z(obs) @ self.W + self.b)

    def act(self, obs: np.ndarray) -> int:
        return int(np.argmax(self.probs(obs)))


def run_episode(env: Any, choose: Callable[[np.ndarray], int]) -> dict[str, float]:
    obs, _ = env.reset()
    done, start, equity = False, float(env.initial_balance), float(env.initial_balance)
    trades = 0
    prev = 0
    while not done:
        a = int(choose(obs))
        if a != 0 and a != prev:
            trades += 1
            prev = a
        obs, _r, done, _t, info = env.step(a)
        equity = float(info["equity"])
    return {"total_return": equity / start - 1.0, "trades": trades}


class PPOTrainer:
    """``fit(env) -> PPOPolicy`` and ``evaluate(policy, holdout_env) -> metrics``."""

    def __init__(
        self,
        *,
        iterations: int = 40,
        epochs: int = 4,
        lr: float = 0.01,
        gamma: float = 0.99,
        lam: float = 0.95,
        clip: float = 0.2,
        entropy: float = 0.01,
        seed: int = 0,
    ):
        self.iterations, self.epochs, self.lr = iterations, epochs, lr
        self.gamma, self.lam, self.clip, self.entropy, self.seed = gamma, lam, clip, entropy, seed

    def fit(self, env: Any) -> PPOPolicy:
        rng = np.random.default_rng(self.seed)
        obs0, _ = env.reset()
        dim = len(obs0)
        # Standardise from the TRAIN env's own feature rows only.
        feats = np.asarray(getattr(env, "_features", [obs0[: dim - 3]]), dtype=float)
        mean = np.zeros(dim)
        std = np.ones(dim)
        mean[: feats.shape[1]] = feats.mean(axis=0)
        std[: feats.shape[1]] = feats.std(axis=0) + 1e-8
        pol = PPOPolicy(
            W=rng.normal(0, 0.01, (dim, N_ACTIONS)),
            b=np.zeros(N_ACTIONS),
            v=np.zeros(dim),
            c=0.0,
            mean=mean,
            std=std,
            hardware=detect().as_dict(),
        )
        for _ in range(self.iterations):
            S, A, R, P = [], [], [], []
            obs, _ = env.reset()
            done = False
            while not done:
                z = pol._z(obs)
                p = _softmax(z @ pol.W + pol.b)
                a = int(rng.choice(N_ACTIONS, p=p))
                obs, r, done, _t, _i = env.step(a)
                S.append(z)
                A.append(a)
                R.append(r)
                P.append(p[a])
            S, A, R, P = np.array(S), np.array(A), np.array(R, dtype=float), np.array(P)
            R = R / (np.std(R) + 1e-8)
            V = S @ pol.v + pol.c
            nxt = np.append(V[1:], 0.0)
            delta = R + self.gamma * nxt - V
            adv = np.zeros_like(R)
            run = 0.0
            for t in range(len(R) - 1, -1, -1):
                run = delta[t] + self.gamma * self.lam * run
                adv[t] = run
            ret = adv + V
            adv = (adv - adv.mean()) / (adv.std() + 1e-8)
            onehot = np.eye(N_ACTIONS)[A]
            for _e in range(self.epochs):
                pr = _softmax(S @ pol.W + pol.b)
                ratio = pr[np.arange(len(A)), A] / (P + 1e-12)
                active = ((adv >= 0) & (ratio < 1 + self.clip)) | ((adv < 0) & (ratio > 1 - self.clip))
                # d(ratio*adv)/dlogits = ratio*adv*(onehot - pr) where unclipped
                g = (active * ratio * adv)[:, None] * (onehot - pr)
                # pr >= 0, offset 1e-12
                ent = -(pr * np.log(pr + 1e-12)).sum(axis=1)  # healer: ignore
                # pr >= 0, offset 1e-12
                g_ent = -pr * (np.log(pr + 1e-12) + ent[:, None])  # healer: ignore
                g = g + self.entropy * g_ent
                pol.W += self.lr * S.T @ g / len(A)
                pol.b += self.lr * g.mean(axis=0)
                err = ret - (S @ pol.v + pol.c)
                pol.v += self.lr * S.T @ err / len(A)
                pol.c += self.lr * float(err.mean())
            pol.history.append(float(np.sum(R)))
        return pol

    @staticmethod
    def evaluate(policy: PPOPolicy, holdout_env: Any) -> dict[str, Any]:
        """Greedy policy vs flat and buy-and-hold on the same unseen bars, same costs."""
        res = run_episode(holdout_env, policy.act)
        hold = run_episode(holdout_env, lambda _o: 1)
        flat = run_episode(holdout_env, lambda _o: 0)
        return {
            "oos_policy_return": round(res["total_return"], 6),
            "oos_policy_trades": res["trades"],
            "oos_buy_and_hold_return": round(hold["total_return"], 6),
            "oos_flat_return": round(flat["total_return"], 6),
            "beats_flat": res["total_return"] > flat["total_return"],
            "beats_buy_and_hold": res["total_return"] > hold["total_return"],
            "steps": len(getattr(holdout_env, "_features", [])),
        }


def development_candles(symbol: str = "XAUUSD") -> list[dict[str, Any]]:
    """Clean D1 candles for *symbol*, development rows only.

    Cut before ``ml.benchmark.data.FROZEN_TEST_START`` (2024-07-10; owner decision
    2026-11-29). The RL results recorded before this (WP-1, holdout 2024-11 to
    2026-10) were scored inside the frozen test split and are a disclosure only.
    """
    from ml.benchmark.data import FROZEN_TEST_START_TS
    from ml.cached_series import canonical_symbol, clean_since, load_cached_daily

    key = canonical_symbol(symbol)
    frame = load_cached_daily(key, since=clean_since(key), exclude_flat=True).frame
    frame = frame[frame.index < FROZEN_TEST_START_TS]
    return [
        {"timestamp": ts.isoformat(), **{k: float(row[k]) for k in ("open", "high", "low", "close", "volume")}}
        for ts, row in frame.iterrows()
    ]


def train_on_cached_xauusd(*, holdout_fraction: float = 0.3, seed: int = 0, iterations: int = 40) -> dict[str, Any]:
    """Train on the earlier clean D1 bars, evaluate on the later ones (needs gymnasium)."""
    from ml.rl_agent import ForexTradingEnv

    candles = development_candles("XAUUSD")
    cut = int(len(candles) * (1 - holdout_fraction))
    train_env = ForexTradingEnv(candles[:cut])
    # The holdout env needs its 50-bar feature window; those bars precede the cut and are
    # inputs only, so no holdout decision is trained on.
    test_env = ForexTradingEnv(candles[cut - 50 :])
    trainer = PPOTrainer(seed=seed, iterations=iterations)
    policy = trainer.fit(train_env)
    metrics = trainer.evaluate(policy, test_env)
    metrics.update(
        train_end=candles[cut - 1]["timestamp"][:10],
        oos_start=candles[cut]["timestamp"][:10],
        oos_end=candles[-1]["timestamp"][:10],
        seed=seed,
        iterations=iterations,
        hardware=policy.hardware,
    )
    return metrics
