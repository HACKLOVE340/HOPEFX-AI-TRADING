"""CPU trainers for the learning loop (WP-5, docs/ai/AI_UNIFICATION_AUDIT.md §9).

Every trainer runs on a plain CPU. Hardware is optional, never required:
:func:`ml.trainers.hardware.detect` reports CUDA when torch and CUDA are both
present and the trainers record that report; nothing refuses without it.

* :func:`get_trainers` — the trainers ``ml.loop.interfaces.discover_trainers``
  finds (``fit(dataset, *, workdir, seed) -> Candidate``).
* :mod:`ml.trainers.direction` — XAUUSD D1 direction model with purged walk-forward.
* :mod:`ml.trainers.rl_policy` — numpy PPO on ``ml.rl_agent.ForexTradingEnv``.

Trainers write artifacts and metrics only. They never register, promote or
activate anything, and nothing here reaches an order path.
"""

from ml.trainers.hardware import HardwareReport, detect


def get_trainers() -> list:
    from ml.trainers.loop import NumpyRewardCriticTrainer, SklearnDirectionTrainer

    return [SklearnDirectionTrainer("hgb"), SklearnDirectionTrainer("logistic"), NumpyRewardCriticTrainer()]


__all__ = ["HardwareReport", "detect", "get_trainers"]
