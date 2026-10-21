# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Deep RL Agent — Stable-Baselines3 PPO on a real Gymnasium environment.

Architecture
------------
* ``ForexTradingEnv``  — Gymnasium environment backed by real OHLCV candles.
  Observation: legacy 35-dim market/position state or shared-signal v2 38-dim state.
  Action space: Discrete(3) — HOLD / BUY / SELL.
  Reward: risk-adjusted return (Sharpe-like incremental reward).

* ``RLAgent``          — wraps SB3 PPO. Only candidate-only agents can train,
  and only against shared OOF states; ordinary agents are inference-only.

* ``RLAgentTrainer``   — explicit offline candidate pipeline. It requires a
  persisted, tenant-scoped shared-learning bundle and durable experience store,
  trains only on purged OOF predictions, and evaluates once on final OOS.
  Candidate artifacts never replace production artifacts or auto-promote.

Usage
-----
    from ml.rl_agent import RLAgentTrainer

    # `bundle` and `store` were built and durably persisted by the shared ML
    # pipeline; training writes only into a unique candidate directory.
    candidate = RLAgentTrainer().train_shared_candidate(
        candles=candles,
        bundle=bundle,
        experience_store=store,
        timesteps=20_000,
        seed=42,
    )
    assert candidate.promotion_state == "candidate_requires_review"
"""

from __future__ import annotations

import logging
import os
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any, Mapping

import numpy as np

logger = logging.getLogger(__name__)

_MODEL_DIR = os.path.join(Path(__file__).parent, "saved_models", "rl")
Path(_MODEL_DIR).mkdir(parents=True, exist_ok=True)

_WINDOW = 50  # observation window (must match vector_store._WINDOW)
_FEATURE_DIM = 32
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _shared_timestamp(value: Any, field: str):
    import pandas as pd

    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        raise ValueError(f"shared-learning {field} must be timezone-aware")
    return stamp.tz_convert("UTC")


def _validate_learning_signal(
    key: str,
    signal: dict[str, Any],
    *,
    decision_at: Any,
    source_at: Any,
    expected_role: str,
    expected_manifest_id: str | None,
) -> dict[str, Any]:
    decision_time = _shared_timestamp(decision_at, "decision timestamp")
    source_time = _shared_timestamp(source_at, "source timestamp")
    signal_time = _shared_timestamp(key, "signal key")
    supplied_time = _shared_timestamp(signal.get("timestamp"), "signal timestamp")
    supplied_source = _shared_timestamp(signal.get("source_timestamp"), "signal source timestamp")
    available_at = _shared_timestamp(signal.get("available_at"), "availability timestamp")
    if signal_time != decision_time or supplied_time != decision_time:
        raise ValueError("learning signal timestamp does not match the decision bar")
    if supplied_source != source_time or not available_at <= source_time < decision_time:
        raise ValueError("learning signal is not causally available from the preceding bar")

    role = signal.get("role")
    allowed_roles = {"oof"} if expected_role == "oof" else {"final_oos", "oof_context"}
    if role not in allowed_roles:
        raise ValueError(f"learning signal role {role!r} is not valid for {expected_role} environment")
    model_sha256 = signal.get("model_sha256")
    manifest_id = signal.get("manifest_id")
    if not isinstance(model_sha256, str) or not _SHA256_RE.fullmatch(model_sha256):
        raise ValueError("learning signal model hash is invalid")
    if not isinstance(manifest_id, str) or not _SHA256_RE.fullmatch(manifest_id):
        raise ValueError("learning signal manifest hash is invalid")
    if expected_manifest_id is not None and manifest_id != expected_manifest_id:
        raise ValueError("learning signal belongs to another dataset manifest")
    probability = float(signal.get("probability"))
    uncertainty = float(signal.get("uncertainty"))
    if not np.isfinite([probability, uncertainty]).all() or not 0.0 <= probability <= 1.0:
        raise ValueError("learning signal probability or uncertainty is invalid")
    from ml.shared_learning import normalized_binary_entropy

    expected_uncertainty = normalized_binary_entropy(probability)
    if not np.isclose(uncertainty, expected_uncertainty, atol=1e-6):
        raise ValueError("learning signal uncertainty does not match its probability")
    fold_id = signal.get("fold_id")
    if role in {"oof", "oof_context"} and (not isinstance(fold_id, int) or fold_id < 1):
        raise ValueError("OOF learning signal requires a positive fold_id")
    if role == "final_oos" and fold_id is not None:
        raise ValueError("final OOS learning signal must not claim a fold_id")
    sample_id = signal.get("sample_id")
    if sample_id is not None and (not isinstance(sample_id, str) or not _SHA256_RE.fullmatch(sample_id)):
        raise ValueError("learning signal sample_id is invalid")
    return {
        **signal,
        "_decision_time": decision_time,
        "_source_time": source_time,
        "_probability": probability,
        "_uncertainty": uncertainty,
        "_role": role,
    }


# ── Gymnasium environment ─────────────────────────────────────────────────────


try:
    import gymnasium as _gym

    _GymEnvBase = _gym.Env
except ImportError:
    _GymEnvBase = object  # type: ignore[assignment,misc]


class ForexTradingEnv(_GymEnvBase):
    """
    A Gymnasium-compatible trading environment for forex/gold.

    Observation
    -----------
    32-dim normalised feature vector (RSI, MACD, BB, ATR, volume-z, …)
    plus 3 position state dims: [position (-1/0/1), unrealised_pnl, steps_held]
    → total 35 dims.

    Action space
    ------------
    Discrete(3): 0=HOLD, 1=BUY (go long), 2=SELL (go short)

    Reward
    ------
    Incremental Sharpe contribution with full transaction cost accounting:

        transaction_cost = commission + slippage   (on open and close)
        holding_cost     = overnight_cost_daily * notional  (per bar held)
        delta_pnl_net    = delta_pnl_gross - holding_cost

        r_t = clip(delta_pnl_net / (rolling_std_20 + ε), -10, +10) * reward_scaling

    Reward is clipped to [-10, +10] before scaling to prevent gradient
    explosions from outlier bars (e.g. news spikes).

    Cost defaults are calibrated to XAUUSD H1 live trading:
      - commission 35 bps round-trip (spread ~20 bps + broker commission ~15 bps)
      - slippage   5 bps per trade (market-order fill slippage on H1 bars)
      - overnight  2 bps/day swap ≈ 7.3% annualised (typical leveraged XAUUSD)

    The previous implementation used 1 bp holding cost which was far below
    real swap rates and caused the agent to overhold losing positions.
    """

    metadata = {"render_modes": []}

    def __init__(
        self,
        candles: list[dict],
        initial_balance: float = 10_000.0,
        position_pct: float = 0.10,
        commission: float = 0.0035,  # 35 bps round-trip (spread + broker fee)
        slippage_bps: float = 0.0005,  # 5 bps per trade (market-order slippage)
        overnight_cost_daily: float = 0.0002,  # 2 bps/day ≈ 7.3% annualised (XAUUSD swap)
        reward_scaling: float = 100.0,
        reward_clip: float = 10.0,  # clip reward to [-clip, +clip] before scaling
        learning_signals: Mapping[str, Mapping[str, Any]] | None = None,
        signal_role: str | None = None,
        experience_store: Any | None = None,
        dataset_id: str | None = None,
        symbol: str | None = None,
        timeframe: str | None = None,
    ):
        try:
            import gymnasium as gym
            from gymnasium import spaces
        except ImportError:
            raise ImportError("gymnasium required: pip install gymnasium") from None

        import pandas as pd

        from research.vector_store import _WINDOW as W
        from research.vector_store import _compute_features

        self._gym = gym
        self._spaces = spaces

        df = pd.DataFrame(candles)
        if "timestamp" not in df:
            raise ValueError("candles must contain timestamp")
        self._learning_enabled = learning_signals is not None or signal_role is not None
        if self._learning_enabled and (learning_signals is None or signal_role not in {"oof", "final_oos"}):
            raise ValueError("shared-signal mode requires learning_signals and signal_role='oof' or 'final_oos'")
        if experience_store is not None and not self._learning_enabled:
            raise ValueError("experience_store requires shared-signal mode")
        if dataset_id is not None and not _SHA256_RE.fullmatch(dataset_id):
            raise ValueError("dataset_id must be a lowercase SHA-256 manifest ID")
        if self._learning_enabled:
            for timestamp in df["timestamp"]:
                if pd.Timestamp(timestamp).tzinfo is None:
                    raise ValueError("shared-signal candle timestamps must be timezone-aware")
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="raise")
        else:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
        df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
        self._df = df

        self.initial_balance = initial_balance
        self.position_pct = position_pct
        self.commission = commission
        self.slippage_bps = slippage_bps
        self.overnight_cost_daily = overnight_cost_daily  # per-bar holding cost
        self.reward_scaling = reward_scaling
        self.reward_clip = reward_clip
        self._window = W

        # pre-compute feature vectors for every valid window
        self._features: list[np.ndarray] = []
        self._prices: list[float] = []
        self._decision_times: list[Any] = []
        self._signal_records: list[dict[str, Any]] = []
        self._row_indices: list[int] = []
        self._signal_role = signal_role
        self._experience_store = experience_store
        self._dataset_id = dataset_id
        self._symbol = symbol
        self._timeframe = timeframe
        self._event_buffer: list[dict[str, Any]] = []
        self._transitions_recorded = 0
        self._transitions_persisted = 0
        self._run_id = uuid.uuid4().hex
        self._episode_index = -1

        if self._learning_enabled:
            normalized_signals: dict[str, dict[str, Any]] = {}
            for raw_key, raw_signal in (learning_signals or {}).items():
                if not isinstance(raw_signal, Mapping):
                    raise ValueError("learning signal must be an object")
                key_time = _shared_timestamp(raw_key, "mapping key")
                key = key_time.isoformat()
                if key in normalized_signals:
                    raise ValueError("duplicate decision-bar signal timestamp")
                normalized_signals[key] = dict(raw_signal)
            if not normalized_signals:
                raise ValueError("shared-signal mode requires at least one valid signal")
            manifest_ids = {record.get("manifest_id") for record in normalized_signals.values()}
            if len(manifest_ids) != 1:
                raise ValueError("learning signals must come from one dataset manifest")
            signal_manifest_id = next(iter(manifest_ids))
            if dataset_id is not None and signal_manifest_id != dataset_id:
                raise ValueError("learning signals belong to another dataset manifest")
            self._dataset_id = dataset_id or signal_manifest_id
            if experience_store is not None and getattr(experience_store, "tenant_id", None) is None:
                raise ValueError("experience_store must expose an explicit tenant_id")

            signal_times = sorted(_shared_timestamp(key, "decision timestamp") for key in normalized_signals)
            first_signal_time, last_signal_time = signal_times[0], signal_times[-1]
            context_keys = [
                key for key, signal in normalized_signals.items() if signal.get("role") == "oof_context"
            ]
            if signal_role == "final_oos" and len(context_keys) > 1:
                raise ValueError("final OOS evaluation accepts at most one OOF context signal")
            consumed_keys: set[str] = set()
            for i in range(W, len(df)):
                decision_time = _shared_timestamp(df.at[i, "timestamp"], "candle timestamp")
                decision_key = decision_time.isoformat()
                in_signal_window = first_signal_time <= decision_time <= last_signal_time
                signal = normalized_signals.get(decision_key)
                if in_signal_window and signal is None:
                    raise ValueError("missing learning signal inside the requested decision window")
                if signal is None:
                    continue
                if i == 0:
                    raise ValueError("shared-signal decision has no preceding source bar")
                source_time = _shared_timestamp(df.at[i - 1, "timestamp"], "source candle timestamp")
                validated = _validate_learning_signal(
                    decision_key,
                    signal,
                    decision_at=decision_time,
                    source_at=source_time,
                    expected_role=signal_role or "",
                    expected_manifest_id=self._dataset_id,
                )
                if not in_signal_window:
                    raise ValueError("signal mapping is outside the continuous decision window")
                vec = _compute_features(df.iloc[i - W : i])
                if vec is None:
                    raise ValueError("market feature window is unavailable inside the signal range")
                vector = np.asarray(vec, dtype=np.float32)
                if vector.shape != (_FEATURE_DIM,) or not np.isfinite(vector).all():
                    raise ValueError("market feature vector must be finite and exactly 32-dimensional")
                self._features.append(vector)
                self._prices.append(float(df.at[i, "close"]))
                self._decision_times.append(decision_time)
                self._signal_records.append(validated)
                self._row_indices.append(i)
                consumed_keys.add(decision_key)
            if consumed_keys != set(normalized_signals):
                raise ValueError("learning signal contains timestamps outside valid candle decision rows")
            if context_keys and signal_role == "final_oos":
                first_key = min(normalized_signals, key=lambda key: _shared_timestamp(key, "signal key"))
                if context_keys[0] != first_key:
                    raise ValueError("OOF context must be the first final-OOS decision signal")
        else:
            for i in range(W, len(df)):
                window = df.iloc[i - W : i]
                vec = _compute_features(window)
                if vec is not None:
                    self._features.append(vec)
                    self._prices.append(float(df.at[i, "close"]))

        if len(self._features) < 10:
            raise ValueError(
                f"Not enough valid windows: {len(self._features)} (need at least 10, have {len(df)} candles)",
            )

        obs_dim = _FEATURE_DIM + 3 + (3 if self._learning_enabled else 0)
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(obs_dim,),
            dtype=np.float32,
        )
        self.action_space = spaces.Discrete(3)

        self._step_idx = 0
        self._position = 0  # -1 short, 0 flat, 1 long
        self._entry_price = 0.0
        self._balance = initial_balance
        self._steps_held = 0
        self._pnl_history: list[float] = []

    # ── Gymnasium API ─────────────────────────────────────────────────────────

    def reset(self, *, seed=None, options=None):
        self._episode_index += 1
        self._step_idx = 0
        self._position = 0
        self._entry_price = 0.0
        self._balance = self.initial_balance
        self._steps_held = 0
        self._pnl_history = []
        return self._obs(), {}

    def step(self, action: int):
        if self._learning_enabled and (not isinstance(action, (int, np.integer)) or int(action) not in {0, 1, 2}):
            raise ValueError("shared-signal environment action must be 0, 1 or 2")
        action = int(action)
        current_observation = self._obs()
        current_step = self._step_idx
        price = self._prices[self._step_idx]
        prev_equity = self._equity(price)

        # ── execute action ────────────────────────────────────────────────────
        if action == 1 and self._position != 1:  # BUY
            self._close_position(price)
            self._open_position(1, price)
        elif action == 2 and self._position != -1:  # SELL
            self._close_position(price)
            self._open_position(-1, price)
        # action == 0 → HOLD

        self._step_idx += 1
        done = self._step_idx >= len(self._features) - 1

        new_price = self._prices[self._step_idx] if not done else price
        new_equity = self._equity(new_price)
        delta_pnl = new_equity - prev_equity

        # ── Overnight financing cost ──────────────────────────────────────────
        # Deduct holding cost for every bar an open position is carried.
        # overnight_cost_daily is expressed as a fraction of notional per bar.
        # At 2 bps/day this is ~7.3% annualised — realistic for leveraged XAUUSD.
        # The previous implementation used 0 bps, causing the agent to overhold
        # positions that would be unprofitable in live trading.
        if self._position != 0:
            notional = self._balance * self.position_pct
            holding_cost = notional * self.overnight_cost_daily
            self._balance -= holding_cost
            delta_pnl -= holding_cost
            self._steps_held += 1
        else:
            self._steps_held = 0

        self._pnl_history.append(delta_pnl)

        # ── Sharpe-like incremental reward with clipping ──────────────────────
        # Normalise by rolling 20-bar PnL std so the reward is scale-invariant.
        # Clip to [-reward_clip, +reward_clip] before scaling to prevent gradient
        # explosions from outlier bars (news spikes, data errors).
        if len(self._pnl_history) > 20:
            std = float(np.std(self._pnl_history[-20:])) + 1e-9
            raw_reward = float(delta_pnl / std)
        else:
            # Insufficient history — normalise by initial balance
            raw_reward = float(delta_pnl / self.initial_balance)

        reward = float(np.clip(raw_reward, -self.reward_clip, self.reward_clip)) * self.reward_scaling

        info = {
            "equity": new_equity,
            "position": self._position,
            "price": new_price,
            "delta_pnl": delta_pnl,
            "raw_reward": raw_reward,
        }
        next_observation = self._obs()
        if self._experience_store is not None:
            self._record_transition(
                current_step=current_step,
                action=action,
                reward=reward,
                delta_pnl=delta_pnl,
                state=current_observation,
                next_state=next_observation,
                done=done,
            )
        return next_observation, reward, done, False, info

    def render(self):
        pass

    # ── internals ─────────────────────────────────────────────────────────────

    def _obs(self) -> np.ndarray:
        feat = self._features[self._step_idx].copy()
        price = self._prices[self._step_idx]
        upnl = (
            self._position * (price - self._entry_price) / (self._entry_price + 1e-9) if self._entry_price > 0 else 0.0
        )
        extra = np.array(
            [
                float(self._position),
                np.clip(upnl, -1.0, 1.0),
                min(self._steps_held / 100.0, 1.0),
            ],
            dtype=np.float32,
        )
        if not self._learning_enabled:
            return np.concatenate([feat, extra])
        signal = self._signal_records[self._step_idx]
        ml_state = np.asarray(
            [signal["_probability"], signal["_uncertainty"], 1.0],
            dtype=np.float32,
        )
        return np.concatenate([feat, extra, ml_state])

    def _record_transition(
        self,
        *,
        current_step: int,
        action: int,
        reward: float,
        delta_pnl: float,
        state: np.ndarray,
        next_state: np.ndarray,
        done: bool,
    ) -> None:
        signal = self._signal_records[current_step]
        decision_time = self._decision_times[current_step]
        reward_available_at = self._decision_times[self._step_idx]
        sample_id = signal.get("sample_id")
        if self._experience_store is not None and not sample_id:
            raise ValueError("durable RL transitions require a source sample_id")
        source_role = signal.get("source_role", signal["_role"])
        prediction_key = (
            f"prediction:{self._dataset_id}:{source_role}:{sample_id}:{signal.get('fold_id') or 0}"
        )
        parent_event_id = None
        if self._experience_store is not None:
            parent_event_id = self._experience_store.event_id_for(
                self._experience_store.tenant_id,
                prediction_key,
            )
        decision_id = f"rl:{self._run_id}:{self._episode_index}:{current_step}"
        self._event_buffer.append(
            {
                "event_type": "rl_transition",
                "idempotency_key": f"rl-transition:{self._dataset_id}:{decision_id}",
                "occurred_at": decision_time,
                "available_at": reward_available_at,
                "decision_id": decision_id,
                "parent_event_id": parent_event_id,
                "dataset_id": self._dataset_id,
                "sample_id": sample_id,
                "symbol": self._symbol,
                "timeframe": self._timeframe,
                "model_sha256": signal["model_sha256"],
                "fold_id": signal.get("fold_id"),
                "payload": {
                    "role": signal["_role"],
                    "source_timestamp": signal["_source_time"].isoformat(),
                    "ml_probability_up": signal["_probability"],
                    "ml_normalized_entropy": signal["_uncertainty"],
                    "action": action,
                    "reward": float(reward),
                    "delta_pnl": float(delta_pnl),
                    "state": state.astype(float).tolist(),
                    "next_state": next_state.astype(float).tolist(),
                    "done": bool(done),
                },
            }
        )
        self._transitions_recorded += 1
        if len(self._event_buffer) >= 128:
            self.flush_experiences()

    def flush_experiences(self) -> int:
        """Durably flush buffered transitions; leave them buffered on failure."""
        if self._experience_store is None or not self._event_buffer:
            return 0
        pending = list(self._event_buffer)
        self._experience_store.append_many(pending)
        self._event_buffer.clear()
        self._transitions_persisted += len(pending)
        return len(pending)

    def _equity(self, price: float) -> float:
        if self._position == 0 or self._entry_price == 0:
            return self._balance
        size = (self._balance * self.position_pct) / self._entry_price
        return self._balance + self._position * size * (price - self._entry_price)

    def _open_position(self, direction: int, price: float) -> None:
        # Total entry cost = commission (spread + broker fee) + slippage.
        # Slippage is modelled as an adverse fill: the effective entry price
        # is worse by slippage_bps in the direction of the trade.
        notional = self._balance * self.position_pct
        total_cost_rate = self.commission + self.slippage_bps
        cost = notional * total_cost_rate
        self._balance -= cost
        self._position = direction
        # Effective entry price includes slippage adverse fill
        slip = price * self.slippage_bps * direction  # positive for BUY, negative for SELL
        self._entry_price = price + slip
        self._steps_held = 0

    def _close_position(self, price: float) -> None:
        if self._position == 0:
            return
        size = (self._balance * self.position_pct) / (self._entry_price + 1e-9)
        pnl = self._position * size * (price - self._entry_price)
        # Exit cost = commission + slippage (adverse fill on close)
        total_cost_rate = self.commission + self.slippage_bps
        cost = size * price * total_cost_rate
        self._balance += pnl - cost
        self._position = 0
        self._entry_price = 0.0


# ── metrics ───────────────────────────────────────────────────────────────────


@dataclass
class RLMetrics:
    sharpe: float
    total_return: float
    max_drawdown: float
    win_rate: float
    episodes: int
    timesteps: int
    model_path: str

    def __str__(self) -> str:
        return (
            f"Sharpe={self.sharpe:.3f}  Return={self.total_return * 100:.2f}%  "
            f"MaxDD={self.max_drawdown * 100:.2f}%  WinRate={self.win_rate * 100:.1f}%  "
            f"Timesteps={self.timesteps:,}"
        )


@dataclass(frozen=True)
class SharedRLCandidateResult:
    """Offline PPO candidate evidence; this result is never a serving handle."""

    candidate_manifest_id: str
    source_dataset_manifest_id: str
    artifact_path: str
    artifact_sha256: str
    oof_signal_count: int
    oos_signal_count: int
    training_transitions_persisted: int
    oos_metrics: dict[str, float]
    promotion_state: str = "candidate_requires_review"


# ── agent wrapper ─────────────────────────────────────────────────────────────


class RLAgent:
    """
    Wraps a Stable-Baselines3 PPO model with train / evaluate / predict.

    Parameters
    ----------
    model_name : filename stem for saving/loading (no extension)
    """

    def __init__(
        self,
        model_name: str = "hopefx_ppo",
        *,
        artifact_dir: str | Path | None = None,
        candidate_only: bool = False,
    ):
        self.model_name = model_name
        self.artifact_dir = Path(artifact_dir) if artifact_dir is not None else Path(_MODEL_DIR)
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        self.model_path = self.artifact_dir / f"{model_name}.zip"
        self.candidate_only = bool(candidate_only)
        self._model: Any | None = None

    # ── training ──────────────────────────────────────────────────────────────

    def train(
        self,
        env: ForexTradingEnv,
        timesteps: int = 100_000,
        n_envs: int = 1,
        verbose: int = 1,
        seed: int | None = None,
    ) -> None:
        """Train PPO on the given environment."""
        if timesteps < 1:
            raise ValueError("timesteps must be positive")
        if not self.candidate_only:
            raise RuntimeError("direct PPO training is disabled; use the shared OOF candidate lifecycle")
        if not getattr(env, "_learning_enabled", False) or getattr(env, "_signal_role", None) != "oof":
            raise ValueError("candidate-only PPO training requires the shared-signal OOF environment role")
        try:
            from stable_baselines3 import PPO

        except ImportError:
            raise ImportError(
                "stable-baselines3 required: pip install stable-baselines3",
            ) from None

        # Only enable tensorboard logging when tensorboard package is available
        try:
            import tensorboard as _tb  # noqa: F401

            tb_log: str | None = str(Path(_MODEL_DIR) / "tb_logs")
        except ImportError:
            tb_log = None

        logger.info("Training PPO for %d timesteps …", timesteps)
        self._model = PPO(
            policy="MlpPolicy",
            env=env,
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            gae_lambda=0.95,
            clip_range=0.2,
            ent_coef=0.01,
            verbose=verbose,
            tensorboard_log=tb_log,
            seed=seed,
        )
        self._model.learn(total_timesteps=timesteps)
        self._model.save(self.model_path)
        import json as _json

        from ml import _record_checksums, _sha256

        artifact_dir = Path(self.model_path).parent
        _record_checksums(artifact_dir)
        try:
            manifest = _json.loads((artifact_dir / "model_checksums.json").read_text())
            recorded_checksum = manifest.get(Path(self.model_path).name)
            actual_checksum = _sha256(Path(self.model_path))
        except Exception as exc:
            raise RuntimeError("RL model integrity manifest could not be verified") from exc
        if not isinstance(recorded_checksum, str) or recorded_checksum != actual_checksum:
            raise RuntimeError("RL model integrity manifest is missing or does not match the saved artifact")
        logger.info("Model saved to %s", self.model_path)

    def load(self) -> bool:
        """Load a previously saved model. Returns True if successful."""
        if not Path(self.model_path).exists():
            logger.warning("No saved model at %s", self.model_path)
            return False

        candidate_manifest_path = self.model_path.parent / "candidate_manifest.json"
        if not self.candidate_only and candidate_manifest_path.is_file():
            import json as _json

            try:
                candidate_manifest = _json.loads(candidate_manifest_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.error("Refusing unverified RL candidate manifest at %s: %s", candidate_manifest_path, exc)
                return False
            if (
                candidate_manifest.get("promotion_state") != "approved_for_serving"
                or candidate_manifest.get("serving_state") != "production"
            ):
                logger.error("Refusing review-only RL candidate from normal serving load path")
                return False

        # Before stable-baselines3 is even imported: `PPO.load` unpickles the
        # policy out of the zip, so the gate has to run on the bytes first.
        # Existence was checked above, so False here is REFUSED, not absent.
        from ml import _verify_checksum

        if not _verify_checksum(Path(self.model_path)):
            # _verify_checksum has already logged CRITICAL with the specifics.
            logger.error(
                "REFUSING to load RL policy %s: it failed its integrity check. "
                "The file is present and its bytes do not match the sha256 recorded "
                "in that directory's model_checksums.json.",
                self.model_path,
            )
            return False

        try:
            from stable_baselines3 import PPO

            self._model = PPO.load(self.model_path)  # nosec B301 - integrity-checked immediately above
            logger.info("Loaded RL model from %s", self.model_path)
            return True
        except Exception as exc:
            logger.error("Model load failed: %s", exc)
            return False

    # ── inference ─────────────────────────────────────────────────────────────

    def predict(
        self,
        candles: list[dict],
    ) -> tuple[int, float]:
        """
        Predict the next action given recent candles.

        Returns
        -------
        (action, confidence)
            action     : 0=HOLD, 1=BUY, 2=SELL
            confidence : probability of the chosen action (0–1)
        """
        if self._model is None:
            raise RuntimeError(
                "Model not trained or loaded — call train() or load() first",
            )
        if self.candidate_only:
            raise RuntimeError("candidate-only PPO artifacts cannot be used by the production predict() interface")

        import pandas as pd

        from research.vector_store import _WINDOW as W
        from research.vector_store import _compute_features

        df = pd.DataFrame(candles).sort_values("timestamp").reset_index(drop=True)
        vec = _compute_features(df.iloc[-W:])
        if vec is None:
            return 0, 0.0

        # Append position state: [position=0 (flat), unrealised_pnl=0, steps_held=0]
        obs = np.concatenate([vec, np.zeros(3, dtype=np.float32)])
        action, _states = self._model.predict(obs, deterministic=True)

        # get action probabilities from policy
        try:
            import torch

            obs_tensor = self._model.policy.obs_to_tensor(obs[None])[0]
            with torch.no_grad():
                dist = self._model.policy.get_distribution(obs_tensor)
                probs = dist.distribution.probs.cpu().numpy()[0]
            confidence = float(probs[int(action)])
        except Exception:  # nosec B110 — default confidence on prediction error
            confidence = 1.0 / 3

        return int(action), confidence

    # ── evaluation ────────────────────────────────────────────────────────────

    def evaluate(self, env: ForexTradingEnv) -> dict[str, float]:
        """Run one full episode and return performance metrics."""
        if self._model is None:
            raise RuntimeError("Model not trained or loaded")

        obs, _ = env.reset()
        equity_curve = [env.initial_balance]
        wins = losses = 0
        prev_equity = env.initial_balance

        while True:
            action, _ = self._model.predict(obs, deterministic=True)
            obs, _, done, _, info = env.step(int(action))
            eq = info.get("equity", prev_equity)
            equity_curve.append(eq)
            if eq > prev_equity:
                wins += 1
            elif eq < prev_equity:
                losses += 1
            prev_equity = eq
            if done:
                break

        eq = np.array(equity_curve, dtype=float)
        ret = np.diff(eq) / (eq[:-1] + 1e-9)

        ret_safe = np.nan_to_num(ret, nan=0.0)
        sharpe = float(np.mean(ret_safe) / max(float(np.std(ret_safe)), 1e-9) * np.sqrt(252 * 24))
        total_return = float((eq[-1] - eq[0]) / eq[0])
        peak = np.maximum.accumulate(eq)
        max_dd = float(np.min((eq - peak) / (peak + 1e-9)))
        total_trades = wins + losses
        win_rate = wins / total_trades if total_trades > 0 else 0.0

        return {
            "sharpe": sharpe,
            "total_return": total_return,
            "max_drawdown": max_dd,
            "win_rate": win_rate,
            "trades": total_trades,
        }


# ── async trainer ─────────────────────────────────────────────────────────────


class RLAgentTrainer:
    """
    Builds review-only PPO candidates from persisted shared-learning datasets.

    Parameters
    ----------
    candle_source : Deprecated compatibility argument. The offline candidate
                    path accepts the exact persisted candle snapshot instead.
    model_name    : legacy name retained for API compatibility; candidate
                    artifacts always use a unique isolated name and directory.

    Deprecated parameter
    --------------------
    ``oanda_stream`` is accepted as a keyword alias for ``candle_source`` to
    preserve backwards compatibility with existing call sites.  It will be
    removed in a future release.
    """

    def __init__(
        self,
        candle_source: Any | None = None,
        model_name: str = "hopefx_ppo",
        # Backwards-compat alias — remove after all call sites are updated.
        oanda_stream: Any | None = None,
    ):
        if candle_source is None and oanda_stream is not None:
            logger.warning("RLAgentTrainer: 'oanda_stream' parameter is deprecated — use 'candle_source' instead.")
            candle_source = oanda_stream
        self.stream = candle_source
        self.agent = RLAgent(model_name=model_name)

    async def train(
        self,
        symbol: str = "XAU_USD",
        timeframe: str = "H1",
        candles: int = 2000,
        timesteps: int = 100_000,
        train_split: float = 0.8,
    ) -> RLMetrics:
        """
        Retired raw-candle API. Use ``train_shared_candidate`` instead.
        """
        del symbol, timeframe, candles, timesteps, train_split
        raise RuntimeError(
            "raw-candle PPO training is disabled; use train_shared_candidate() with a persisted "
            "shared-learning bundle and tenant-scoped experience store"
        )

    def train_shared_candidate(
        self,
        *,
        candles: list[dict[str, Any]],
        bundle: Any,
        experience_store: Any,
        timesteps: int = 20_000,
        seed: int = 42,
        candidate_root: str | Path | None = None,
        verbose: int = 0,
    ) -> SharedRLCandidateResult:
        """Build and evaluate a PPO candidate from a persisted shared dataset.

        This is an explicit offline operation. The source candle hash and
        tenant-owned dataset manifest/events must already be durable. PPO sees
        only the purged OOF signal map; final-OOS signals are used once for
        evaluation and are rejected by ``RLAgent.train`` if passed for fitting.
        The artifact is written to a new candidate-only directory and receives
        an immutable review manifest. No production path or registry activation
        is modified here.
        """
        import hashlib
        import json
        from datetime import datetime

        import pandas as pd

        from ml import _record_checksums, _sha256, _verify_checksum
        from ml.shared_learning import source_candles_digest

        if experience_store is None or not hasattr(experience_store, "get_manifest"):
            raise ValueError("candidate training requires a tenant-scoped durable experience store")
        if timesteps < 1:
            raise ValueError("timesteps must be positive")
        if getattr(bundle, "tenant_id", None) != getattr(experience_store, "tenant_id", None):
            raise ValueError("shared dataset tenant does not match the experience store")
        dataset_id = getattr(bundle, "manifest_id", None)
        if not isinstance(dataset_id, str) or not _SHA256_RE.fullmatch(dataset_id):
            raise ValueError("shared dataset has no valid immutable manifest ID")
        stored_manifest = experience_store.get_manifest(dataset_id)
        if (
            stored_manifest is None
            or stored_manifest.get("manifest_sha256") != dataset_id
            or stored_manifest.get("manifest") != bundle.manifest
        ):
            raise ValueError("candidate training requires the exact persisted tenant dataset manifest")

        frame = pd.DataFrame(candles).copy()
        if "timestamp" not in frame.columns:
            raise ValueError("candidate candles must contain timestamps")
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="raise")
        frame = frame.sort_values("timestamp", kind="stable").set_index("timestamp")
        if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
            raise ValueError("candidate candle timestamps must be unique and increasing")
        expected_candle_hash = stored_manifest["manifest"].get("source_candles_sha256")
        if not isinstance(expected_candle_hash, str) or source_candles_digest(frame) != expected_candle_hash:
            raise ValueError("candidate candles do not match the persisted source OHLCV snapshot")
        candle_times = set(frame.index)
        if not set(bundle.plan.timestamps).issubset(candle_times):
            raise ValueError("shared dataset feature timestamps are not contained in candidate candles")

        if not hasattr(experience_store, "list_events"):
            raise ValueError("durable experience store cannot verify source prediction events")
        stored_events = experience_store.list_events(dataset_id=dataset_id, event_type="ml_prediction", limit=20_000)
        persisted_keys = {event.idempotency_key for event in stored_events}
        expected_keys = {
            event["idempotency_key"]
            for event in bundle.to_learning_events()
            if event["event_type"] == "ml_prediction"
        }
        if not expected_keys or not expected_keys.issubset(persisted_keys):
            raise ValueError("durable source ML prediction events are incomplete")

        training_signals = bundle.to_rl_signal_map("oof")
        evaluation_signals = bundle.to_rl_signal_map("final_oos", include_oof_context=True)
        if len(training_signals) < 10 or len(evaluation_signals) < 10:
            raise ValueError("OOF training and final-OOS evaluation each require at least 10 aligned signals")
        training_env = ForexTradingEnv(
            candles,
            learning_signals=training_signals,
            signal_role="oof",
            experience_store=experience_store,
            dataset_id=dataset_id,
            symbol=bundle.symbol,
            timeframe=bundle.timeframe,
        )
        evaluation_env = ForexTradingEnv(
            candles,
            learning_signals=evaluation_signals,
            signal_role="final_oos",
            dataset_id=dataset_id,
            symbol=bundle.symbol,
            timeframe=bundle.timeframe,
        )
        if training_env.observation_space.shape != (38,) or evaluation_env.observation_space.shape != (38,):
            raise ValueError("shared candidate requires the versioned 38-dimensional RL observation contract")

        root = Path(candidate_root) if candidate_root is not None else Path(_MODEL_DIR) / "candidates"
        candidate_dir = root / dataset_id / uuid.uuid4().hex
        candidate_agent = RLAgent(
            model_name="hopefx_shared_ppo_candidate",
            artifact_dir=candidate_dir,
            candidate_only=True,
        )
        candidate_agent.train(training_env, timesteps=timesteps, verbose=verbose, seed=seed)
        training_env.flush_experiences()
        training_transitions_persisted = training_env._transitions_persisted
        _record_checksums(candidate_dir)
        artifact_sha256 = _sha256(candidate_agent.model_path)
        if not candidate_agent.model_path.is_file() or not _verify_checksum(candidate_agent.model_path):
            raise RuntimeError("candidate artifact checksum verification failed")

        # Exactly one evaluation pass over the untouched final-OOS suffix.
        oos_metrics = candidate_agent.evaluate(evaluation_env)
        if not all(np.isfinite(float(value)) for value in oos_metrics.values()):
            raise RuntimeError("candidate OOS metrics contain non-finite values")
        manifest_core = {
            "schema_version": "hopefx.shared_rl_candidate_manifest.v1",
            "tenant_id": experience_store.tenant_id,
            "created_at": datetime.now(UTC).isoformat(),
            "source_manifest_id": dataset_id,
            "source_data_sha256": bundle.source_data_sha256,
            "source_candles_sha256": expected_candle_hash,
            "symbol": bundle.symbol,
            "timeframe": bundle.timeframe,
            "code_revision": bundle.manifest.get("code_revision"),
            "rl_state": {"version": 2, "dimensions": 38},
            "training": {
                "algorithm": "stable_baselines3.PPO",
                "timesteps": int(timesteps),
                "seed": int(seed),
                "oof_signal_count": len(training_signals),
                "oof_transitions": training_env._transitions_recorded,
                "oof_transitions_persisted": training_transitions_persisted,
                "training_role": "oof",
                "learning_rate": 3e-4,
                "n_steps": 2048,
                "batch_size": 64,
                "n_epochs": 10,
                "gamma": 0.99,
                "gae_lambda": 0.95,
                "clip_range": 0.2,
                "ent_coef": 0.01,
            },
            "evaluation": {
                "role": "final_oos",
                "signal_count": len(evaluation_signals),
                "metrics": {key: float(value) for key, value in oos_metrics.items()},
                "evaluation_passes": 1,
            },
            "artifact": {
                "filename": candidate_agent.model_path.name,
                "sha256": artifact_sha256,
            },
            "promotion_state": "candidate_requires_review",
            "serving_state": "not_serving",
        }
        canonical = json.dumps(
            manifest_core,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        candidate_manifest_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        candidate_manifest = {**manifest_core, "manifest_id": candidate_manifest_id}
        experience_store.register_manifest(
            candidate_manifest,
            manifest_type="shared_rl_candidate",
            source_manifest_id=dataset_id,
        )
        (candidate_dir / "candidate_manifest.json").write_text(
            json.dumps(candidate_manifest, sort_keys=True, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        return SharedRLCandidateResult(
            candidate_manifest_id=candidate_manifest_id,
            source_dataset_manifest_id=dataset_id,
            artifact_path=str(candidate_agent.model_path),
            artifact_sha256=artifact_sha256,
            oof_signal_count=len(training_signals),
            oos_signal_count=len(evaluation_signals),
            training_transitions_persisted=training_transitions_persisted,
            oos_metrics={key: float(value) for key, value in oos_metrics.items()},
        )

    def predict(self, candles: list[dict]) -> tuple[int, float]:
        """Predict action from recent candles. 0=HOLD 1=BUY 2=SELL."""
        return self.agent.predict(candles)


# ── Walk-forward evaluation ───────────────────────────────────────────────────


@dataclass
class WalkForwardFold:
    """Results for a single walk-forward fold."""

    fold: int
    train_start: str
    train_end: str
    test_start: str
    test_end: str
    sharpe: float
    total_return: float
    max_drawdown: float
    win_rate: float
    trades: int
    model_path: str


@dataclass
class WalkForwardResult:
    """Aggregated walk-forward evaluation results."""

    symbol: str
    timeframe: str
    n_folds: int
    folds: list[WalkForwardFold]
    avg_sharpe: float
    avg_return: float
    avg_drawdown: float
    avg_win_rate: float
    stability_score: float  # 0–100: 100 = perfectly consistent across folds
    timesteps_per_fold: int
    completed_at: str

    def __str__(self) -> str:
        return (
            f"WalkForward({self.n_folds} folds)  "
            f"AvgSharpe={self.avg_sharpe:.3f}  "
            f"AvgReturn={self.avg_return * 100:.2f}%  "
            f"Stability={self.stability_score:.1f}/100"
        )


def walk_forward_eval(
    candles: list[dict],
    symbol: str = "XAU_USD",
    timeframe: str = "H1",
    n_folds: int = 5,
    timesteps_per_fold: int = 50_000,
    train_pct: float = 0.70,
    model_name_prefix: str = "hopefx_ppo_wf",
) -> WalkForwardResult:
    """
    Retired raw-bar evaluator. Use the shared OOF candidate lifecycle instead.

    Parameters
    ----------
    candles           : list of OHLCV dicts (sorted ascending by timestamp)
    symbol            : instrument name (for logging)
    timeframe         : bar timeframe (for logging)
    n_folds           : number of walk-forward folds
    timesteps_per_fold: PPO training steps per fold
    train_pct         : fraction of each fold window used for training
    model_name_prefix : prefix for saved model filenames

    The historical implementation is intentionally disabled because it trained
    PPO from raw bars without provenance-linked OOF ML signals.
    """
    del candles, symbol, timeframe, n_folds, timesteps_per_fold, train_pct, model_name_prefix
    raise RuntimeError(
        "raw-bar PPO walk-forward training is disabled; use train_shared_candidate() with purged OOF signals"
    )

    import pandas as pd

    if len(candles) < 200:
        raise ValueError(f"Need at least 200 candles, got {len(candles)}")

    df = pd.DataFrame(candles)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    total = len(df)
    fold_size = total // n_folds
    folds_results: list[WalkForwardFold] = []

    logger.info(
        "Walk-forward eval: %d candles, %d folds, %d steps/fold",
        total,
        n_folds,
        timesteps_per_fold,
    )

    for fold_idx in range(n_folds):
        # Anchored expanding window: train on [0 .. fold_end * train_pct]
        fold_end = fold_size * (fold_idx + 1)
        fold_df = df.iloc[:fold_end].reset_index(drop=True)

        split = int(len(fold_df) * train_pct)
        if split < 100 or (len(fold_df) - split) < 50:
            logger.warning(
                "Fold %d: insufficient data (%d rows), skipping",
                fold_idx + 1,
                len(fold_df),
            )
            continue

        train_rows = fold_df.iloc[:split]
        test_rows = fold_df.iloc[split:]

        train_candles_fold = train_rows.to_dict("records")
        test_candles_fold = test_rows.to_dict("records")

        model_name = f"{model_name_prefix}_fold{fold_idx + 1}"
        agent = RLAgent(model_name=model_name)

        try:
            train_env = ForexTradingEnv(train_candles_fold)
            test_env = ForexTradingEnv(test_candles_fold)
        except ValueError as exc:
            logger.warning("Fold %d env creation failed: %s", fold_idx + 1, exc)
            continue

        logger.info("Fold %d/%d: training %d steps …", fold_idx + 1, n_folds, timesteps_per_fold)
        agent.train(train_env, timesteps=timesteps_per_fold, verbose=0)

        metrics = agent.evaluate(test_env)

        fold_result = WalkForwardFold(
            fold=fold_idx + 1,
            train_start=str(train_rows["timestamp"].iloc[0]),
            train_end=str(train_rows["timestamp"].iloc[-1]),
            test_start=str(test_rows["timestamp"].iloc[0]),
            test_end=str(test_rows["timestamp"].iloc[-1]),
            sharpe=metrics["sharpe"],
            total_return=metrics["total_return"],
            max_drawdown=metrics["max_drawdown"],
            win_rate=metrics["win_rate"],
            trades=int(metrics["trades"]),
            model_path=agent.model_path,
        )
        folds_results.append(fold_result)
        logger.info(
            "Fold %d: Sharpe=%.3f  Return=%.2f%%  MaxDD=%.2f%%  WinRate=%.1f%%",
            fold_idx + 1,
            metrics["sharpe"],
            metrics["total_return"] * 100,
            metrics["max_drawdown"] * 100,
            metrics["win_rate"] * 100,
        )

    if not folds_results:
        raise RuntimeError("All walk-forward folds failed — check candle data quality")

    sharpes = [f.sharpe for f in folds_results]
    returns = [f.total_return for f in folds_results]
    drawdowns = [f.max_drawdown for f in folds_results]
    win_rates = [f.win_rate for f in folds_results]

    avg_sharpe = float(np.mean(sharpes))
    avg_return = float(np.mean(returns))
    avg_drawdown = float(np.mean(drawdowns))
    avg_win_rate = float(np.mean(win_rates))

    # Stability score: 100 - coefficient of variation of Sharpe ratios (capped 0–100)
    sharpe_std = float(np.std(sharpes)) if len(sharpes) > 1 else 0.0
    sharpe_mean = abs(avg_sharpe) + 1e-9
    cv = sharpe_std / sharpe_mean
    stability = float(max(0.0, min(100.0, 100.0 * (1.0 - cv))))

    from datetime import datetime

    completed_at = datetime.now(UTC).isoformat()

    result = WalkForwardResult(
        symbol=symbol,
        timeframe=timeframe,
        n_folds=len(folds_results),
        folds=folds_results,
        avg_sharpe=avg_sharpe,
        avg_return=avg_return,
        avg_drawdown=avg_drawdown,
        avg_win_rate=avg_win_rate,
        stability_score=stability,
        timesteps_per_fold=timesteps_per_fold,
        completed_at=completed_at,
    )
    logger.info("Walk-forward complete: %s", result)
    return result


# ── Module-level singleton ─────────────────────────────────────────────────────

_rl_agent_singleton: RLAgent | None = None
_rl_agent_lock = threading.Lock()


def get_rl_agent(model_name: str = "hopefx_ppo") -> RLAgent | None:
    """
    Return the module-level RLAgent singleton (thread-safe).

    Attempts to load the saved model on first call.  Returns None if
    stable-baselines3 is not installed or no saved model exists.
    """
    global _rl_agent_singleton
    if _rl_agent_singleton is None:
        with _rl_agent_lock:
            if _rl_agent_singleton is None:
                agent = RLAgent(model_name=model_name)
                loaded = agent.load()
                _rl_agent_singleton = agent if loaded else None
    return _rl_agent_singleton
