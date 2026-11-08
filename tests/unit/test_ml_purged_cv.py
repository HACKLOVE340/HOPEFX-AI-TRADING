"""Purged k-fold with embargo (Lopez de Prado, AFML ch. 7; pattern only)."""

from __future__ import annotations

import pytest

from ml.validation.purged_cv import LeakageError, assert_no_leakage, purged_kfold_splits


def test_every_index_is_tested_exactly_once() -> None:
    n = 100
    t1 = [min(i + 5, n - 1) for i in range(n)]
    tested = [i for _, test in purged_kfold_splits(t1, n_splits=5) for i in test]
    assert sorted(tested) == list(range(n))


def test_training_never_overlaps_a_test_label_window() -> None:
    n = 200
    t1 = [min(i + 10, n - 1) for i in range(n)]
    for train, test in purged_kfold_splits(t1, n_splits=4, embargo_fraction=0.02):
        assert_no_leakage(train, test, t1, embargo_fraction=0.02)
        a, b = min(test), max(test)
        for i in train:
            assert t1[i] < a or i > b


def test_embargo_drops_samples_right_after_the_test_fold() -> None:
    n = 100
    t1 = list(range(n))  # labels end where they start: purge removes nothing
    splits = list(purged_kfold_splits(t1, n_splits=5, embargo_fraction=0.05))
    train, test = splits[0]
    assert max(test) == 19
    assert not set(range(20, 25)) & set(train)
    assert 25 in train


def test_injected_leak_is_caught() -> None:
    n = 100
    t1 = [min(i + 10, n - 1) for i in range(n)]
    train, test = next(iter(purged_kfold_splits(t1, n_splits=5)))
    leaky = sorted(set(train) | {min(test) - 3})  # its label runs into the test fold
    with pytest.raises(LeakageError):
        assert_no_leakage(leaky, test, t1)


def test_injected_embargo_breach_is_caught() -> None:
    n = 100
    t1 = list(range(n))
    train, test = list(purged_kfold_splits(t1, n_splits=5, embargo_fraction=0.05))[1]
    breach = sorted(set(train) | {max(test) + 1})
    with pytest.raises(LeakageError):
        assert_no_leakage(breach, test, t1, embargo_fraction=0.05)


@pytest.mark.parametrize(
    "t1,kwargs",
    [
        ([0, 1, 2], {"n_splits": 5}),
        ([0, 1, 2, 3], {"n_splits": 1}),
        ([1, 0, 2, 3], {"n_splits": 2}),
        ([0, 1, 2, 3], {"n_splits": 2, "embargo_fraction": 0.6}),
    ],
)
def test_bad_arguments_raise(t1: list[int], kwargs: dict) -> None:
    with pytest.raises(ValueError):
        list(purged_kfold_splits(t1, **kwargs))
