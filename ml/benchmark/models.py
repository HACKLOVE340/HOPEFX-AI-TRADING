"""The only place the benchmark fits an estimator.

Every model is pre-declared with fixed settings (no search, so there is no
selection to correct for beyond the declared trial family). The set is the one
the owner cleared for training on 2026-11-24 (second gate of the measurement
ledger): HAR (OLS), ridge / regularised logistic, and histogram gradient
boosting. Callers pass training-fold rows and out-of-fold rows; nothing here
sees a frozen-test row, because ``ml.benchmark.data`` never loads one.
"""

from __future__ import annotations

import numpy as np

SEED = 42
REGRESSORS = ("har", "ridge", "hgb")
CLASSIFIERS = ("logistic", "hgb")
SETTINGS = {
    "hgb": {
        "max_iter": 150,
        "learning_rate": 0.05,
        "max_depth": 3,
        "min_samples_leaf": 40,
        "l2_regularization": 1.0,
        "early_stopping": False,
    },
    "ridge": {"alpha": 1.0},
    "logistic": {"C": 0.1, "max_iter": 2000},
    "har": {"estimator": "OLS"},
}


def _regressor(kind: str, seed: int):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import LinearRegression, Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if kind == "hgb":
        return HistGradientBoostingRegressor(random_state=seed, **SETTINGS["hgb"])
    if kind == "ridge":
        return make_pipeline(StandardScaler(), Ridge(**SETTINGS["ridge"]))
    if kind == "har":
        return LinearRegression()
    raise ValueError(f"regressor {kind!r} is not in the approved set {REGRESSORS}")


def _classifier(kind: str, seed: int):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if kind == "hgb":
        return HistGradientBoostingClassifier(random_state=seed, **SETTINGS["hgb"])
    if kind == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(**SETTINGS["logistic"]))
    raise ValueError(f"classifier {kind!r} is not in the approved set {CLASSIFIERS}")


def train_and_predict_regression(
    kind: str, x_train: np.ndarray, y_train: np.ndarray, x_oof: np.ndarray, *, seed: int = SEED
) -> tuple[np.ndarray, float]:
    """Out-of-fold predictions and the TRAINING residual variance (for QLIKE's bias term)."""
    model = _regressor(kind, seed)
    model.fit(x_train, y_train)
    resid_var = float(np.var(y_train - model.predict(x_train)))
    return np.asarray(model.predict(x_oof), dtype=float), resid_var


def train_and_predict_proba(
    kind: str, x_train: np.ndarray, y_train: np.ndarray, x_oof: np.ndarray, *, n_classes: int, seed: int = SEED
) -> np.ndarray:
    """Out-of-fold class probabilities, one column per class 0..n_classes-1.

    A class absent from the training fold gets probability 0 rather than
    shifting the other columns.
    """
    model = _classifier(kind, seed)
    model.fit(x_train, y_train)
    classes = model.classes_ if kind == "hgb" else model[-1].classes_
    full = np.zeros((len(x_oof), n_classes))
    full[:, np.asarray(classes, dtype=int)] = model.predict_proba(x_oof)
    return full


__all__ = ["CLASSIFIERS", "REGRESSORS", "SETTINGS", "train_and_predict_proba", "train_and_predict_regression"]
