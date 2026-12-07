# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A toy student distilled from a fixed toy teacher, on SYNTHETIC data only.

The teacher is a fixed random 32-unit tanh MLP on 8 features; the student is a
6-unit tanh MLP. "Hard" student: 60 labelled rows, cross-entropy to the
teacher's argmax. "Distilled" student: the teacher's logits on those 60 rows
PLUS a 600-row unlabelled transfer set (what a real teacher gives you for free:
unlimited prompts labelled with soft targets), temperature-scaled KL. Both are
scored on 3,000 held-out rows by agreement with the teacher's argmax.

CONFOUND, stated: the distilled student sees 660 rows, the 60-row hard student
sees 60, so most of that gap is "the teacher labelled more rows". The matched
arm (`hard_matched`) trains hard labels on the SAME 660 rows; the distilled
student's edge over it is what soft targets add by themselves.
Nothing here is a market model; nothing is registered or activated.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from ml.distill import losses
from ml.experiment_tracker import DatasetRef, ExperimentStore, TrainingRun

DATA = "synthetic"
N_FEATURES, N_CLASSES = 8, 3
TEACHER_HIDDEN, STUDENT_HIDDEN = 32, 6
N_LABELED, N_TRANSFER, N_HELDOUT = 60, 600, 3000
TEMPERATURE = 3.0

Params = dict[str, np.ndarray]


def init_params(d: int, hidden: int, k: int, seed: int) -> Params:
    r = np.random.default_rng(seed)
    return {
        "W1": r.normal(size=(d, hidden)) * 0.5,
        "b1": np.zeros(hidden),
        "W2": r.normal(size=(hidden, k)) * 0.5,
        "b2": np.zeros(k),
    }


def forward(params: Params, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.tanh(X @ params["W1"] + params["b1"])
    return a, a @ params["W2"] + params["b2"]


def loss_and_grads(
    params: Params,
    X: np.ndarray,
    teacher_logits: np.ndarray,
    labels: np.ndarray | None,
    *,
    temperature: float,
    alpha: float,
) -> tuple[float, Params]:
    a, z = forward(params, X)
    loss = losses.distillation_loss(z, teacher_logits, labels, temperature=temperature, alpha=alpha)
    g = losses.distillation_grad(z, teacher_logits, labels, temperature=temperature, alpha=alpha)
    da = (g @ params["W2"].T) * (1.0 - a**2)
    grads = {"W1": X.T @ da, "b1": da.sum(axis=0), "W2": a.T @ g, "b2": g.sum(axis=0)}
    return loss, grads


def train_student(
    X: np.ndarray,
    teacher_logits: np.ndarray,
    labels: np.ndarray | None,
    *,
    temperature: float,
    alpha: float,
    seed: int,
    epochs: int = 600,
    lr: float = 0.3,
) -> Params:
    params = init_params(X.shape[1], STUDENT_HIDDEN, teacher_logits.shape[1], seed)
    for _ in range(epochs):
        _, grads = loss_and_grads(params, X, teacher_logits, labels, temperature=temperature, alpha=alpha)
        for name in params:
            params[name] -= lr * grads[name]
    return params


def _teacher(seed: int = 123):
    r = np.random.default_rng(seed)
    d, h, k = N_FEATURES, TEACHER_HIDDEN, N_CLASSES
    w1 = r.normal(size=(d, h)) / np.sqrt(d) * 2  # healer: ignore: d is a positive layer dimension
    b1 = r.normal(size=h) * 0.3
    w2 = r.normal(size=(h, k)) * 1.5
    return lambda X: np.tanh(X @ w1 + b1) @ w2


@dataclass(frozen=True)
class ToyComparison:
    seed: int
    hard_accuracy: float  # 60 rows, hard labels
    hard_matched_accuracy: float  # the SAME rows as the distilled student, hard labels (teacher argmax)
    distilled_accuracy: float
    n_labeled: int
    n_transfer: int
    n_heldout: int
    dataset_sha256: str
    data: str = DATA


def compare(seed: int) -> ToyComparison:
    r = np.random.default_rng(seed)
    teacher = _teacher()
    X = r.normal(size=(N_LABELED, N_FEATURES))
    X_transfer = np.vstack([X, r.normal(size=(N_TRANSFER, N_FEATURES))])
    X_held = r.normal(size=(N_HELDOUT, N_FEATURES))
    y = teacher(X).argmax(axis=1)
    y_held = teacher(X_held).argmax(axis=1)
    hard = train_student(X, teacher(X), y, temperature=1.0, alpha=0.0, seed=seed)
    hard_matched = train_student(
        X_transfer, teacher(X_transfer), teacher(X_transfer).argmax(axis=1), temperature=1.0, alpha=0.0, seed=seed
    )
    soft = train_student(X_transfer, teacher(X_transfer), None, temperature=TEMPERATURE, alpha=1.0, seed=seed)
    acc = lambda p: float(np.mean(forward(p, X_held)[1].argmax(axis=1) == y_held))  # noqa: E731
    digest = hashlib.sha256(np.ascontiguousarray(X_transfer).tobytes() + np.ascontiguousarray(X_held).tobytes())
    return ToyComparison(
        seed,
        acc(hard),
        acc(hard_matched),
        acc(soft),
        N_LABELED,
        len(X_transfer) - N_LABELED,
        N_HELDOUT,
        digest.hexdigest(),
    )


def run_recorded(
    store: ExperimentStore, *, author: str, git_commit: str, seeds: tuple[int, ...] = (0, 1, 2, 3, 4, 5)
) -> TrainingRun:
    """Run the toy comparison and record it. Records only: never approves, registers or promotes."""
    if not seeds:
        raise ValueError("at least one seed is required")
    results = [compare(s) for s in seeds]
    data_hash = hashlib.sha256("".join(r.dataset_sha256 for r in results).encode()).hexdigest()
    run_id = store.start_run(
        author=author,
        git_commit=git_commit,
        entrypoint="ml.distill.toy_train:run_recorded",
        datasets=[DatasetRef("synthetic-toy-distillation", data_hash)],
        feature_set_id="toy:mlp8-6-3",
        hyperparameters={
            "data": DATA,
            "temperature": TEMPERATURE,
            "seeds": list(seeds),
            "n_labeled": N_LABELED,
            "n_transfer": N_TRANSFER,
        },
        seed=seeds[0],
        hardware="cpu-numpy",
    )
    gains = [r.distilled_accuracy - r.hard_accuracy for r in results]
    metrics = {
        "mean_hard_matched_accuracy": float(np.mean([r.hard_matched_accuracy for r in results])),
        "mean_soft_over_matched_gain": float(
            np.mean([r.distilled_accuracy - r.hard_matched_accuracy for r in results])
        ),
        "mean_hard_accuracy": float(np.mean([r.hard_accuracy for r in results])),
        "mean_distilled_accuracy": float(np.mean([r.distilled_accuracy for r in results])),
        "mean_gain": float(np.mean(gains)),
        "min_gain": float(np.min(gains)),
    }
    return store.finish_run(run_id, metrics=metrics)
