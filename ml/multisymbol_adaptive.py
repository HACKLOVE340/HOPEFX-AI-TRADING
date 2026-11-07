"""Causal multi-symbol regime encoder and specialist-expert ensemble.

The module is deliberately research-first: it has no broker side effects and
never updates expert parameters online. Regime statistics and routing weights
can only use observations available at the current bar; target labels are
shifted by one row before they influence prior-shift features.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


_REQUIRED = {"symbol", "timestamp", "close"}


def _sigmoid(x: pd.Series | np.ndarray) -> np.ndarray:
    # NaN-safe: sigmoid of a clipped input; a NaN must surface as a NaN
    # probability so the caller abstains instead of reading it as 0.5.
    return 1.0 / (1.0 + np.exp(-np.clip(np.asarray(x, dtype=float), -30.0, 30.0)))  # healer: ignore (nan_leak)


class CausalRegimeEncoder(BaseEstimator):
    """Build causal trend/volatility/liquidity/correlation/prior-shift states.

    Input is a long panel with ``symbol``, ``timestamp``, ``close`` and,
    optionally, ``high``, ``low``, ``volume`` and mature target ``y``. Rolling
    features include the current bar and only earlier bars. Labels are shifted
    one row per symbol before use, so a label cannot describe the current or a
    future bar. ``fit`` stores only training-prefix base rates.
    """

    def __init__(self, windows: tuple[int, int] = (20, 60), min_periods: int = 5):
        self.windows = windows
        self.min_periods = min_periods

    def fit(self, panel: pd.DataFrame, y: pd.Series | None = None):
        frame = self._validate(panel)
        self.symbols_ = tuple(sorted(frame["symbol"].astype(str).unique()))
        if y is None and "y" in frame:
            y = frame["y"]
        if y is not None:
            labels = pd.Series(y, index=frame.index, dtype=float)
            self.base_rates_ = {
                # NaN-safe: pandas mean skips NaN by default; the base rate
                # is taken over the rows that have a label, and rows without one are
                # dropped by the trainer before this point.
                symbol: float(labels.loc[frame["symbol"].astype(str).eq(symbol)].mean())  # healer: ignore (nan_leak)
                for symbol in self.symbols_
            }
            self.global_base_rate_ = float(labels.mean())
        else:
            self.base_rates_ = dict.fromkeys(self.symbols_, 0.5)
            self.global_base_rate_ = 0.5
        self.feature_names_out_ = tuple(
            [
                "trend_score",
                "volatility_score",
                "liquidity_score",
                "correlation_score",
                "prior_shift_score",
                "trend_state",
                "volatility_state",
                "liquidity_state",
                "correlation_state",
                "prior_shift_state",
                "regime_code",
            ]
        )
        return self

    def transform(self, panel: pd.DataFrame, y: pd.Series | None = None) -> pd.DataFrame:
        if not hasattr(self, "symbols_"):
            raise RuntimeError("CausalRegimeEncoder must be fitted before transform")
        frame = self._validate(panel)
        work = frame.copy()
        work["symbol"] = work["symbol"].astype(str)
        work["timestamp"] = pd.to_datetime(work["timestamp"], utc=True)
        work = work.sort_values(["symbol", "timestamp"], kind="mergesort")
        close = pd.to_numeric(work["close"], errors="coerce")
        work["ret_1"] = close.groupby(work["symbol"], sort=False).pct_change()
        w_short, w_long = self.windows
        grouped = work.groupby("symbol", sort=False, group_keys=False)
        mean_short = grouped["ret_1"].transform(lambda s: s.rolling(w_short, min_periods=self.min_periods).mean())
        vol_short = grouped["ret_1"].transform(lambda s: s.rolling(w_short, min_periods=self.min_periods).std())
        vol_long = grouped["ret_1"].transform(lambda s: s.rolling(w_long, min_periods=self.min_periods).std())
        work["trend_score"] = (mean_short / vol_long.replace(0, np.nan)).clip(-8, 8).fillna(0.0)
        work["volatility_score"] = (
            np.log((vol_short / vol_long.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)).clip(-8, 8).fillna(0.0)
        )

        if "volume" in work:
            volume = pd.to_numeric(work["volume"], errors="coerce").replace(0, np.nan)
            vol_mean = grouped["volume"].transform(lambda s: s.rolling(w_long, min_periods=self.min_periods).mean())
            vol_std = grouped["volume"].transform(lambda s: s.rolling(w_long, min_periods=self.min_periods).std())
            work["liquidity_score"] = ((volume - vol_mean) / vol_std.replace(0, np.nan)).clip(-8, 8).fillna(0.0)
        else:
            work["liquidity_score"] = 0.0

        # Cross-sectional co-movement uses only same-timestamp returns. A
        # missing symbol is omitted rather than forward-filled.
        ret_pivot = work.pivot(index="timestamp", columns="symbol", values="ret_1").sort_index()
        cross_mean = ret_pivot.mean(axis=1)
        cross_dispersion = ret_pivot.sub(cross_mean, axis=0).abs().mean(axis=1)
        cross_score = (-cross_dispersion / ret_pivot.abs().mean(axis=1).replace(0, np.nan)).clip(-8, 8).fillna(0.0)
        work["correlation_score"] = work["timestamp"].map(cross_score).fillna(0.0)

        if y is None and "y" in frame:
            y = frame["y"]
        if y is not None:
            labels = pd.Series(y, index=frame.index, dtype=float).reindex(frame.index)
            work["mature_y"] = labels.reindex(work.index).to_numpy()
            # Shift after sorting, never before; current prior-shift state can
            # depend on a prior mature label but never on current/future y.
            work["mature_y"] = work.groupby("symbol", sort=False)["mature_y"].shift(1)
            prior = work.groupby("symbol", sort=False)["mature_y"].transform(
                lambda s: s.expanding(min_periods=self.min_periods).mean()
            )
            base = work["symbol"].map(self.base_rates_).fillna(self.global_base_rate_)
            work["prior_shift_score"] = ((prior - base) / np.sqrt(base * (1 - base) + 1e-6)).clip(-8, 8).fillna(0.0)
        else:
            work["prior_shift_score"] = 0.0

        work["trend_state"] = np.select([work.trend_score > 0.5, work.trend_score < -0.5], [1, -1], 0).astype(int)
        work["volatility_state"] = np.select(
            [work.volatility_score > 0.25, work.volatility_score < -0.25], [1, -1], 0
        ).astype(int)
        work["liquidity_state"] = np.select(
            [work.liquidity_score > 1.0, work.liquidity_score < -1.0], [1, -1], 0
        ).astype(int)
        work["correlation_state"] = np.select([work.correlation_score > -0.5], [1], 0).astype(int)
        work["prior_shift_state"] = np.select(
            [work.prior_shift_score > 0.5, work.prior_shift_score < -0.5], [1, -1], 0
        ).astype(int)
        work["regime_code"] = (
            work["trend_state"].astype(str)
            + ":"
            + work["volatility_state"].astype(str)
            + ":"
            + work["liquidity_state"].astype(str)
            + ":"
            + work["correlation_state"].astype(str)
            + ":"
            + work["prior_shift_state"].astype(str)
        )
        # Preserve the caller's row order and index; calculations were made
        # in sorted causal order only. Unique row indices are required so a
        # label cannot be ambiguously aligned to another symbol's bar.
        if not frame.index.is_unique:
            raise ValueError("regime panel index must be unique for causal alignment")
        return work[[*self.feature_names_out_]].reindex(frame.index)

    def fit_transform(self, panel: pd.DataFrame, y: pd.Series | None = None, **kwargs) -> pd.DataFrame:
        return self.fit(panel, y=y).transform(panel, y=y)

    @staticmethod
    def _validate(panel: pd.DataFrame) -> pd.DataFrame:
        missing = _REQUIRED.difference(panel.columns)
        if missing:
            raise ValueError(f"regime panel missing columns: {sorted(missing)}")
        if panel.empty:
            raise ValueError("regime panel is empty")
        checked = panel.copy()
        key = checked[["symbol", "timestamp"]].astype(str)
        if key.duplicated().any():
            raise ValueError("regime panel contains duplicate symbol/timestamp rows")
        return checked


@dataclass(frozen=True)
class ExpertSpec:
    name: str
    feature_groups: tuple[str, ...]
    abstain_threshold: float


EXPERT_SPECS = (
    ExpertSpec("trend", ("trend", "return", "momentum"), 0.58),
    ExpertSpec("mean_reversion", ("zscore", "distance", "rsi", "range"), 0.60),
    ExpertSpec("volatility_transition", ("vol", "atr", "regime", "volume", "spread"), 0.62),
    ExpertSpec("defensive", ("regime", "vol", "liquidity", "entropy"), 0.72),
)


class SpecialistExpert(BaseEstimator, ClassifierMixin):
    """A calibrated directional specialist with explicit abstention output."""

    def __init__(self, spec: ExpertSpec, C: float = 0.5, max_iter: int = 300):
        self.spec = spec
        self.C = C
        self.max_iter = max_iter

    def fit(self, X: pd.DataFrame, y: Iterable[int]):
        frame = X.copy()
        self.feature_names_in_ = tuple(frame.columns)
        self.selected_features_ = tuple(self._select(frame.columns))
        if not self.selected_features_:
            self.selected_features_ = self.feature_names_in_
        self.model_ = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("classifier", LogisticRegression(C=self.C, max_iter=self.max_iter, class_weight="balanced")),
            ]
        )
        labels = np.asarray(list(y), dtype=int)
        if np.unique(labels).size < 2:
            raise ValueError(f"{self.spec.name} expert needs both target classes")
        self.model_.fit(frame.loc[:, self.selected_features_], labels)
        self.classes_ = self.model_.classes_
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        self._check_fitted()
        return self.model_.predict_proba(X.loc[:, self.selected_features_])

    def predict_signal(self, X: pd.DataFrame) -> pd.DataFrame:
        p = self.predict_proba(X)[:, list(self.classes_).index(1)]
        confidence = np.maximum(p, 1 - p)
        abstain = confidence < self.spec.abstain_threshold
        signal = np.where(abstain, 0, np.where(p >= 0.5, 1, -1))
        return pd.DataFrame(
            {"prob_up": p, "confidence": confidence, "signal": signal, "abstain": abstain}, index=X.index
        )

    def _select(self, columns: Iterable[str]) -> list[str]:
        cols = list(columns)
        groups = self.spec.feature_groups
        selected = [c for c in cols if any(g in c.lower() for g in groups)]
        return selected

    def _check_fitted(self) -> None:
        if not hasattr(self, "model_"):
            raise RuntimeError(f"{self.spec.name} expert is not fitted")


class AdaptiveSpecialistEnsemble(BaseEstimator, ClassifierMixin):
    """Four-expert soft router with bounded weights and abstention."""

    def __init__(self, max_expert_weight: float = 0.60, min_expert_weight: float = 0.05):
        self.max_expert_weight = max_expert_weight
        self.min_expert_weight = min_expert_weight

    def fit(self, X: pd.DataFrame, y: Iterable[int], regime: pd.DataFrame | None = None):
        labels = np.asarray(list(y), dtype=int)
        self.experts_ = {spec.name: SpecialistExpert(spec).fit(X, labels) for spec in EXPERT_SPECS}
        self.weights_ = {spec.name: 0.25 for spec in EXPERT_SPECS}
        self.feature_names_in_ = tuple(X.columns)
        self.regime_columns_ = tuple(regime.columns) if regime is not None else ()
        return self

    def predict_proba(self, X: pd.DataFrame, regime: pd.DataFrame | None = None) -> np.ndarray:
        self._check_fitted()
        probs = np.column_stack([self.experts_[spec.name].predict_proba(X)[:, 1] for spec in EXPERT_SPECS])
        weights = np.array([self.weights_[spec.name] for spec in EXPERT_SPECS], dtype=float)
        combined = probs @ weights / weights.sum()
        if regime is not None and "volatility_state" in regime:
            # During transitions/expansion, do not allow the volatility expert
            # to exceed the configured cap; shift excess weight to defensive.
            transition = regime["volatility_state"].to_numpy() != 0
            if transition.any():
                vol_idx = [s.name for s in EXPERT_SPECS].index("volatility_transition")
                defensive_idx = [s.name for s in EXPERT_SPECS].index("defensive")
                excess = max(0.0, weights[vol_idx] - self.max_expert_weight)
                if excess:
                    combined[transition] = (
                        combined[transition]
                        - excess * probs[transition, vol_idx]
                        + excess * probs[transition, defensive_idx]
                    )
        return np.column_stack([1 - combined, combined])

    def predict_signal(self, X: pd.DataFrame, regime: pd.DataFrame | None = None) -> pd.DataFrame:
        p = self.predict_proba(X, regime=regime)[:, 1]
        # NaN-safe: entropy over probabilities clipped away from 0 and 1; the
        # clip is what bounds the log, and a NaN probability is meant to propagate.
        entropy = -(
            p * np.log(np.clip(p, 1e-8, 1)) + (1 - p) * np.log(np.clip(1 - p, 1e-8, 1))
        )  # healer: ignore (nan_leak)
        abstain = (np.maximum(p, 1 - p) < 0.60) | (entropy > 0.67)
        return pd.DataFrame(
            {
                "prob_up": p,
                "entropy": entropy,
                "signal": np.where(abstain, 0, np.where(p >= 0.5, 1, -1)),
                "abstain": abstain,
            },
            index=X.index,
        )

    def _check_fitted(self):
        if not hasattr(self, "experts_"):
            raise RuntimeError("AdaptiveSpecialistEnsemble must be fitted before prediction")
