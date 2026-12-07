"""Purged k-fold cross-validation with an embargo.

Pattern from Lopez de Prado, *Advances in Financial Machine Learning* (2018),
ch. 7; re-implemented, no code copied. ``t1[i]`` is the index of the last
observation sample ``i``'s label depends on. A training sample is purged when
its label window [i, t1[i]] overlaps the test fold's span, and samples in the
``embargo`` immediately after the test fold are dropped too.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence


class LeakageError(AssertionError):
    pass


def _embargo(n: int, fraction: float) -> int:
    return int(math.ceil(n * fraction))


def purged_kfold_splits(
    t1: Sequence[int], *, n_splits: int = 5, embargo_fraction: float = 0.0
) -> Iterator[tuple[list[int], list[int]]]:
    n = len(t1)
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2")
    if n < n_splits:
        raise ValueError("fewer samples than folds")
    if not 0 <= embargo_fraction < 0.5:
        raise ValueError("embargo_fraction must be in [0, 0.5)")
    for i, end in enumerate(t1):
        if end < i or end >= n:
            raise ValueError(f"t1[{i}]={end} must lie in [{i}, {n - 1}]")
    h = _embargo(n, embargo_fraction)
    bounds = [round(k * n / n_splits) for k in range(n_splits + 1)]
    for k in range(n_splits):
        a, b = bounds[k], bounds[k + 1] - 1
        test = list(range(a, b + 1))
        train = [i for i in range(n) if (i < a and t1[i] < a) or i > b + h]
        yield train, test


def assert_no_leakage(
    train: Sequence[int], test: Sequence[int], t1: Sequence[int], *, embargo_fraction: float = 0.0
) -> None:
    if not test:
        raise LeakageError("empty test fold")
    a, b = min(test), max(test)
    h = _embargo(len(t1), embargo_fraction)
    for i in train:
        if a <= i <= b:
            raise LeakageError(f"sample {i} is in both train and test")
        if i < a and t1[i] >= a:
            raise LeakageError(f"sample {i}'s label (ends {t1[i]}) overlaps the test fold starting {a}")
        if b < i <= b + h:
            raise LeakageError(f"sample {i} sits inside the {h}-sample embargo after {b}")


__all__ = ["LeakageError", "assert_no_leakage", "purged_kfold_splits"]
