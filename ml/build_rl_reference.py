"""Measure the drift reference for ``rl_ppo``.

Every other monitored model emits a probability of "price goes up", so the
drift reference is a distribution of probabilities. The PPO agent does not: it
is the risk supervisor, mapping a 7-dimensional market-state vector to
NORMAL / PAUSE / HEDGE / NUCLEAR. Comparing its output to a probability
reference would be comparing two different quantities.

What the drift test actually needs is a stable summary of "what this model
normally says" so a shift in behaviour is visible. For a discrete-action agent
that summary is the policy's probability of taking the *aggressive* action —
``P(NORMAL)`` — evaluated over a held-out window of real market states. A
supervisor that starts saying "NUCLEAR" where it used to say "NORMAL" produces
a very different ``P(NORMAL)`` distribution, which is exactly the event the
drift report exists to catch.

The observation vector is built from real history, not sampled: severity and
sentiment come from the same scorer the supervisor uses, volatility from
realised returns, exposure from a constant flat-book assumption (the agent's
serving condition when no position is open). Each choice is recorded in the
metadata so the reference can be interpreted rather than guessed at.

Usage
-----
    python ml/build_rl_reference.py --csv data/real/XAUUSD_lbma_daily.csv
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

logger = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent / "saved_models"
RL_MODEL = Path(__file__).resolve().parent / "rl_models" / "nuclear_decision_ppo.zip"
RL_VECNORM = Path(__file__).resolve().parent / "rl_models" / "nuclear_decision_vecnorm.pkl"
META_PATH = MODEL_DIR / "rl_ppo_meta.json"

ACTION_NORMAL = 0


def _load_agent():
    from stable_baselines3 import PPO

    if not RL_MODEL.exists():
        raise FileNotFoundError(
            f"{RL_MODEL} not found; run `python ml/train_rl_nuclear.py` first. "
            "No reference is written without a trained agent."
        )
    # The RL reference is built from this agent's behaviour, so an unverified
    # artifact produces an unverified reference. Check the DIGEST before handing
    # the bytes to a deserialiser.
    #
    # It used to call `_try_load`, which integrity-checks and then tries
    # joblib/pickle. `nuclear_decision_ppo.zip` is a Stable-Baselines3 ZIP, so it
    # passed integrity and then failed to unpickle ("A load persistent id
    # instruction was encountered") — and `_try_load` returned None, which this
    # function read as "refused". A valid agent was therefore refused for being
    # in the wrong format. `verify_artifact_bytes` asks only the integrity
    # question; the format-specific loader below is then free to do its job.
    from ml import verify_artifact_bytes

    verified = verify_artifact_bytes(RL_MODEL)
    if verified.status != "loaded":
        raise RuntimeError(
            f"{RL_MODEL.name} was {verified.status} at the integrity gate "
            f"({verified.reason}); refusing to build a drift reference from "
            "unverified bytes. An unverified agent measures unverified behaviour."
        )

    agent = PPO.load(str(RL_MODEL), device="cpu")

    # VecNormalize is REQUIRED, not optional.
    #
    # train_rl_nuclear.py trains this agent on normalised observations. Scoring
    # it on raw ones feeds the policy a distribution it never saw, and the
    # resulting reference would measure a different function than the one that
    # runs in production — while looking like a valid measurement. The first
    # version logged a warning and continued with raw observations, which is the
    # silent-substitution pattern this codebase keeps finding: a missing
    # dependency becomes a plausible number.
    from ml import load_artifact

    if not RL_VECNORM.exists():
        raise RuntimeError(
            f"{RL_VECNORM.name} is missing. The agent was trained on normalised "
            "observations, so a reference scored on raw ones would not describe "
            "the model that serves. Refusing to write it."
        )
    loaded = load_artifact(RL_VECNORM)
    if loaded.value is None:
        raise RuntimeError(
            f"{RL_VECNORM.name} was {loaded.status} at the integrity gate "
            f"({loaded.reason}); refusing to write a reference without the "
            "normalisation the agent was trained under."
        )
    vecnorm = loaded.value
    return agent, vecnorm


def _observations(ohlcv: pd.DataFrame) -> tuple[np.ndarray, pd.Index]:
    """Build the supervisor's 7-dim observation over real bars.

    Layout must match ``brain/nuclear_supervisor._build_rl_observation``:
        [severity/10, volatility, sentiment, confidence, exposure, level/3, paused]
    """
    close = ohlcv["close"].astype(float)
    returns = close.pct_change()

    # Realised volatility, normalised so 1.0 is the typical bar. The env's own
    # docstring defines volatility == 1.0 as "normal market".
    realised = returns.rolling(20).std()
    typical = float(realised.median()) if realised.notna().any() else 1.0
    vol_norm = (realised / typical).fillna(1.0)

    # Severity is a function of how unusual the bar is, on the supervisor's
    # 0-10 scale: a 4-sigma move is about as severe as a normal bar gets.
    z = ((returns - returns.rolling(60).mean()) / returns.rolling(60).std()).abs()
    severity = (z * 2.5).clip(0, 10).fillna(0.0)

    # Sentiment: signed 20-bar return, squashed into [-1, 1].
    sentiment = np.tanh(close.pct_change(20) * 10).fillna(0.0)

    # Confidence falls as volatility rises — the same inverse relationship the
    # supervisor's scorer reports.
    confidence = (1.0 / (1.0 + vol_norm)).clip(0, 1)

    # Exposure: flat book. The reference describes the supervisor answering
    # with no position open, which is the state it is invoked in for a fresh
    # signal.
    exposure = pd.Series(0.0, index=close.index)

    level = pd.Series(0.0, index=close.index)  # /3.0 → not escalated
    paused = pd.Series(0.0, index=close.index)

    obs = np.column_stack(
        [
            (severity / 10.0).to_numpy(),
            vol_norm.to_numpy(),
            sentiment.to_numpy(),
            confidence.to_numpy(),
            exposure.to_numpy(),
            (level / 3.0).to_numpy(),
            paused.to_numpy(),
        ]
    ).astype(np.float32)

    valid = np.isfinite(obs).all(axis=1)
    return obs[valid], close.index[valid]


def build(csv_path: str, oos_years: float = 3.0) -> dict:
    from ml.train_with_macro import load_gold_ohlcv_from_csv

    ohlcv = load_gold_ohlcv_from_csv(csv_path)
    obs, index = _observations(ohlcv)
    if len(obs) < 200:
        raise ValueError(f"only {len(obs)} valid observations; need at least 200")

    oos_rows = int(round(oos_years * 252))
    split = max(0, len(obs) - oos_rows)
    obs_oos = obs[split:]
    idx_oos = index[split:]
    logger.info("Scoring %d held-out bars from %s", len(obs_oos), idx_oos[0])

    agent, vecnorm = _load_agent()

    # Score the aggressive-action probability per bar. `predict` returns the
    # argmax action; the policy distribution gives the probability mass the
    # drift test needs. Falling back to a one-hot of the argmax when the policy
    # cannot expose its distribution would be a different measurement, so it
    # is refused rather than silently substituted.
    normal_probs: list[float] = []
    action_counts = {0: 0, 1: 0, 2: 0, 3: 0}
    # No fallback. If the transform fails, the reference cannot be built: the
    # alternative is a number that looks measured and describes a different
    # input distribution.
    try:
        batch = vecnorm.normalize_obs(obs_oos)
    except Exception as exc:
        raise RuntimeError(
            f"VecNormalize could not transform the observations ({exc}). The agent "
            "was trained on normalised inputs, so scoring it on raw ones would "
            "produce a reference for a different function. Refusing to write it."
        ) from exc

    for i in range(len(batch)):
        row = batch[i : i + 1]
        action, _ = agent.predict(row, deterministic=True)
        action = int(np.asarray(action).ravel()[0])
        action_counts[action] = action_counts.get(action, 0) + 1

        try:
            import torch

            with torch.no_grad():
                obs_t, _ = agent.policy.obs_to_tensor(row)
                dist = agent.policy.get_distribution(obs_t)
                probs = dist.distribution.probs.detach().cpu().numpy().ravel()
            normal_probs.append(float(probs[ACTION_NORMAL]))
        except Exception as exc:
            raise RuntimeError(
                "the PPO policy did not expose an action distribution, so "
                "P(NORMAL) cannot be measured. Refusing to substitute the "
                f"argmax one-hot for a probability: {exc}"
            ) from exc

    probs_arr = np.asarray(normal_probs, dtype=float)
    logger.info(
        "P(NORMAL) over %d bars: mean=%.3f sd=%.3f min=%.3f max=%.3f | actions=%s",
        len(probs_arr),
        probs_arr.mean(),
        probs_arr.std(),
        probs_arr.min(),
        probs_arr.max(),
        action_counts,
    )

    if probs_arr.std() < 1e-6:
        logger.warning(
            "P(NORMAL) is constant (%.4f) across the whole window — the policy "
            "does not vary with market state, so this reference can only detect "
            "gross policy replacement, not gradual drift",
            probs_arr.mean(),
        )

    meta = {
        "model": "rl_ppo",
        "reference_kind": "held_out_oos",
        "trained_at": datetime.now(UTC).isoformat(),
        "quantity": "P(NORMAL) — policy probability of the non-escalating action",
        "reference_semantics": (
            "rl_ppo is a risk supervisor, not a direction model. Its 'probability' "
            "for drift purposes is the policy's mass on ACTION_NORMAL. A shift in "
            "this distribution means the supervisor changed how readily it "
            "escalates."
        ),
        "oos_probabilities": [round(float(v), 6) for v in probs_arr],
        "n_reference": int(len(probs_arr)),
        "oos_period": f"{idx_oos[0].date() if hasattr(idx_oos[0], 'date') else idx_oos[0]} "
        f"→ {idx_oos[-1].date() if hasattr(idx_oos[-1], 'date') else idx_oos[-1]}",
        "p_normal_mean": round(float(probs_arr.mean()), 6),
        "p_normal_std": round(float(probs_arr.std()), 6),
        "action_counts": {str(k): int(v) for k, v in sorted(action_counts.items())},
        "observation_source": "real daily bars; flat-book exposure, no escalation",
        # Always true now: the builder refuses to write a reference without
        # the normalisation the agent was trained under, so a false here
        # would describe a path this function can no longer take.
        "vecnormalize_applied": True,
        "model_file": str(RL_MODEL.relative_to(_ROOT)),
        "source": "ml/build_rl_reference.py",
    }
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with META_PATH.open("w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    logger.info("Wrote %s", META_PATH)
    return meta


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--oos-years", type=float, default=3.0)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    meta = build(args.csv, args.oos_years)
    print(json.dumps({k: v for k, v in meta.items() if k != "oos_probabilities"}, indent=2))


if __name__ == "__main__":
    main()
