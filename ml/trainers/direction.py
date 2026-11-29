"""CPU direction model: P(close[t+h] > close[t]) for daily XAUUSD (WP-5 / WP-1).

* Data: ``ml.cached_series`` from ``CLEAN_SINCE`` only (the window needing no repair).
* Features use bars up to and including ``t`` only (tested by perturbing the future).
* Validation: purged, embargoed, expanding walk-forward. Every training row whose
  label window ``(t, t+h]`` reaches into a test fold is removed, plus an embargo.
* Metrics: ``ml.oos_skill.oos_skill_metrics`` on the pooled OOS predictions, so the
  same rule the registry and ``ml.component_skill`` apply decides whether there is skill.

Models are pre-declared (``hgb`` is the candidate, ``logistic`` the baseline); the
choice is never made by looking at OOS results.
"""

from __future__ import annotations

import hashlib
import io
import itertools
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ml.trainers.hardware import detect

FEATURE_NAMES: tuple[str, ...] = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "vol_5",
    "vol_20",
    "vol_ratio",
    "close_sma20",
    "close_sma50",
    "range_hl",
    "body",
    "rsi_14",
    "dow",
)


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Causal features. Row ``t`` depends only on rows ``<= t``."""
    c = frame["close"].astype(float)
    h = frame["high"].astype(float)
    lo = frame["low"].astype(float)
    o = frame["open"].astype(float)
    # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
    r = np.log(c).diff()  # healer: ignore
    out = pd.DataFrame(index=frame.index)
    for k in (1, 2, 3, 5, 10, 20):
        # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
        out[f"ret_{k}"] = np.log(c / c.shift(k))  # healer: ignore
    # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
    out["vol_5"] = r.rolling(5).std()  # healer: ignore
    # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
    out["vol_20"] = r.rolling(20).std()  # healer: ignore
    out["vol_ratio"] = out["vol_5"] / out["vol_20"]
    # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
    out["close_sma20"] = c / c.rolling(20).mean() - 1.0  # healer: ignore
    # leading NaN rows are dropped by DirectionDataset.from_frame (notna/isfinite mask)
    out["close_sma50"] = c / c.rolling(50).mean() - 1.0  # healer: ignore
    out["range_hl"] = (h - lo) / c
    out["body"] = (c - o) / c
    delta = c.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    out["rsi_14"] = 1.0 - 1.0 / (1.0 + gain / loss.replace(0.0, np.nan))
    out["dow"] = pd.DatetimeIndex(frame.index).dayofweek / 4.0
    return out[list(FEATURE_NAMES)]


def build_labels(frame: pd.DataFrame, horizon: int) -> pd.Series:
    """1 when close[t+h] > close[t]; NaN where t+h is not yet known."""
    c = frame["close"].astype(float)
    fwd = c.shift(-horizon)
    lab = (fwd > c).astype(float)
    lab[fwd.isna()] = np.nan
    return lab


@dataclass(frozen=True)
class DirectionDataset:
    X: np.ndarray
    y: np.ndarray
    index: pd.DatetimeIndex
    horizon: int
    data_end: str  # last bar used (ISO date)
    content_sha256: str

    @classmethod
    def from_frame(cls, frame: pd.DataFrame, *, horizon: int = 1) -> DirectionDataset:
        if horizon < 1:
            raise ValueError("horizon must be >= 1")
        feats = build_features(frame)
        lab = build_labels(frame, horizon)
        ok = feats.notna().all(axis=1) & np.isfinite(feats).all(axis=1) & lab.notna()
        X = feats[ok].to_numpy(dtype=float)
        y = lab[ok].to_numpy(dtype=int)
        buf = io.BytesIO()
        np.save(buf, X)
        np.save(buf, y)
        return cls(
            X=X,
            y=y,
            index=pd.DatetimeIndex(feats.index[ok]),
            horizon=horizon,
            data_end=pd.Timestamp(frame.index.max()).date().isoformat(),
            content_sha256=hashlib.sha256(buf.getvalue()).hexdigest(),
        )

    @classmethod
    def from_cached(cls, symbol: str = "XAUUSD", *, horizon: int = 1) -> DirectionDataset:
        from ml.cached_series import canonical_symbol, clean_since, load_cached_daily

        key = canonical_symbol(symbol)
        series = load_cached_daily(key, since=clean_since(key))
        if key != "XAUUSD":
            # Gate C is not approved: the frozen test split (ml.benchmark.data)
            # never reaches a trainer for the multi-symbol universe. XAUUSD's
            # window is left as it was recorded (WP-1); whether it should take
            # the same cutoff is an open owner question.
            from ml.benchmark.data import FROZEN_TEST_START_TS

            series = type(series)(
                symbol=series.symbol,
                frame=series.frame[series.frame.index < FROZEN_TEST_START_TS],
                source=series.source,
                off_session_dropped=series.off_session_dropped,
            )
        if not series.integrity.clean:
            raise ValueError(f"refusing to train on a series with OHLC violations: {series.integrity.summary()}")
        return cls.from_frame(series.frame, horizon=horizon)


def purged_walk_forward(
    n: int, *, horizon: int, n_folds: int = 5, min_train: int = 500, embargo: int = 5
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window folds. Train rows ``i`` satisfy ``i + horizon + embargo <= test_start``."""
    if n <= min_train + n_folds:
        raise ValueError(f"need more than {min_train + n_folds} rows, have {n}")
    edges = np.linspace(min_train, n, n_folds + 1).astype(int)
    folds = []
    for a, b in itertools.pairwise(edges):
        train_end = a - horizon - embargo
        if train_end <= 0:
            raise ValueError("purge and embargo leave no training rows")
        folds.append((np.arange(0, train_end), np.arange(a, b)))
    return folds


def _make_model(kind: str, seed: int):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if kind == "hgb":
        return HistGradientBoostingClassifier(
            max_iter=150,
            learning_rate=0.05,
            max_depth=3,
            min_samples_leaf=40,
            l2_regularization=1.0,
            # early_stopping="auto" turns on above 10k rows and carves a SHUFFLED
            # validation split out of time-ordered data. Keep it off explicitly.
            early_stopping=False,
            random_state=seed,
        )
    if kind == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=1000))
    raise ValueError(f"unknown model kind {kind!r}")


@dataclass
class DirectionArtifact:
    model: Any
    kind: str
    horizon: int
    feature_names: tuple[str, ...]
    data_end: str
    dataset_sha256: str
    hardware: dict[str, Any] = field(default_factory=dict)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]


class DirectionTrainer:
    """``fit(dataset) -> artifact`` and ``evaluate(artifact, holdout) -> metrics``."""

    def __init__(self, kind: str = "hgb", *, seed: int = 42, n_folds: int = 5, min_train: int = 500, embargo: int = 5):
        self.kind, self.seed, self.n_folds, self.min_train, self.embargo = kind, seed, n_folds, min_train, embargo

    def fit(self, dataset: DirectionDataset, rows: np.ndarray | None = None) -> DirectionArtifact:
        idx = np.arange(len(dataset.y)) if rows is None else rows
        model = _make_model(self.kind, self.seed)
        model.fit(dataset.X[idx], dataset.y[idx])
        return DirectionArtifact(
            model=model,
            kind=self.kind,
            horizon=dataset.horizon,
            feature_names=FEATURE_NAMES,
            data_end=dataset.data_end,
            dataset_sha256=dataset.content_sha256,
            hardware=detect().as_dict(),
        )

    @staticmethod
    def evaluate(artifact: DirectionArtifact, holdout: tuple[np.ndarray, np.ndarray]) -> dict[str, Any]:
        from ml.oos_skill import oos_skill_metrics

        X, y = holdout
        return oos_skill_metrics(y, artifact.predict_proba(X))

    def walk_forward(self, dataset: DirectionDataset) -> dict[str, Any]:
        """Pooled purged walk-forward OOS metrics. Every prediction is out of sample."""
        from ml.oos_skill import oos_skill_metrics

        folds = purged_walk_forward(
            len(dataset.y),
            horizon=dataset.horizon,
            n_folds=self.n_folds,
            min_train=self.min_train,
            embargo=self.embargo,
        )
        ys, ps = [], []
        for train, test in folds:
            art = self.fit(dataset, train)
            ys.append(dataset.y[test])
            ps.append(art.predict_proba(dataset.X[test]))
        metrics = oos_skill_metrics(np.concatenate(ys), np.concatenate(ps))
        metrics.update(
            model_kind=self.kind,
            horizon=dataset.horizon,
            n_folds=len(folds),
            embargo=self.embargo,
            oos_start=str(dataset.index[folds[0][1][0]].date()),
            oos_end=str(dataset.index[folds[-1][1][-1]].date()),
            dataset_sha256=dataset.content_sha256,
            data_end=dataset.data_end,
        )
        return metrics
