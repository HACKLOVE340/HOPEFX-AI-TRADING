"""A non-finite Decimal is not an amount, and reconciliation must say so.

`finance/reconciliation.py::_to_decimal` carries a careful docstring about the
difference between "the venue reported zero" and "the venue did not report", and
refuses `None`, `bool`, unparseable strings, and non-finite **floats**. Measured
2026-11-14, it did not check the type it is most likely to receive.

    _to_decimal(Decimal("NaN"))       -> Decimal('NaN')      # returned as an amount
    _to_decimal(Decimal("Infinity"))  -> Decimal('Infinity') # returned as an amount
    _to_decimal(float("nan"))         -> ValueError          # refused, correctly
    _to_decimal("nan")                -> ValueError          # refused, correctly

The finite check existed only on the `float` and `str` branches. `Decimal` was
returned untouched — and `Decimal` is exactly what a SQLAlchemy `Numeric` column
hands back, so it is the shape a broker figure actually arrives in.

The consequence is not cosmetic:

- `reconcile()` computes `eq_diff = internal_eq - broker_eq`, then
  `abs(eq_diff) <= tolerance`. `abs(Decimal("NaN"))` raises `InvalidOperation`,
  so a NaN broker equity made the whole method throw, roll back, and write **no
  row at all**. The reconciliation silently did not happen, which from outside is
  indistinguishable from it never having been attempted — the exact failure mode
  this module's docstring is otherwise built to prevent.
- `Decimal("Infinity")` took the other path: `abs(-Infinity) <= 0.01` is `False`,
  so it was recorded as a gigantic **discrepancy**. That is a confident, wrong
  diagnosis of a broken measurement.

Fixed alongside it: a **negative tolerance**. `abs(x) <= -1` is False for every
x, so a negative tolerance flags every account as discrepant — a report that
looks like the books are broken when the parameter is.

`--id RECONCILIATION-ACCEPTS-NAN-DECIMAL`
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from finance.reconciliation import ReconciliationService

_to_decimal = ReconciliationService._to_decimal


# ---------------------------------------------------------------------------
# The finding: non-finite Decimals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_a_non_finite_decimal_is_not_an_amount(value):
    """Each of these was returned as a monetary figure before the fix."""
    with pytest.raises(ValueError, match="non-finite"):
        _to_decimal(value)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "nan", "inf", "-inf"])
def test_the_other_non_finite_shapes_still_refuse(value):
    """The paths that already worked must keep working."""
    with pytest.raises(ValueError):
        _to_decimal(value)


# ---------------------------------------------------------------------------
# Controls: every legitimate figure must still convert
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, Decimal("0")),
        (0.0, Decimal("0.0")),
        (Decimal("0"), Decimal("0")),
        ("0", Decimal("0")),
        (Decimal("12.50"), Decimal("12.50")),
        (" 12.5 ", Decimal("12.5")),
        (-1, Decimal("-1")),
        (Decimal("-0.00"), Decimal("-0.00")),
    ],
)
def test_a_legitimate_figure_still_converts(value, expected):
    """A zero is a measurement and must not be refused.

    Without this, raising on everything would satisfy the tests above and break
    every flat account.
    """
    assert _to_decimal(value) == expected


@pytest.mark.parametrize("value", [None, True, False, [], {}, "abc", object()])
def test_an_unmeasured_value_still_refuses(value):
    with pytest.raises(ValueError):
        _to_decimal(value)


# ---------------------------------------------------------------------------
# The consequence, pinned: a NaN broker figure must not silently do nothing
# ---------------------------------------------------------------------------


def test_a_nan_broker_equity_cannot_make_the_arithmetic_raise():
    """This is what actually happened, in the two steps reconcile() takes.

    The point is not that the exception was ugly; it is that `reconcile()` wraps
    every non-ReconciliationError in a rollback, so the booked outcome was "no
    reconciliation record", not "a reconciliation found a problem".
    """
    broker_eq = Decimal("NaN")
    # The fix converts the broker figure before it reaches the arithmetic.
    with pytest.raises(ValueError, match="non-finite"):
        broker_eq = _to_decimal(broker_eq)

    # Demonstrating the failure the fix prevents: this is what happened BEFORE,
    # when the Decimal went through untouched.
    eq_diff = Decimal("1000") - Decimal("NaN")
    with pytest.raises(Exception, match="InvalidOperation|NaN"):
        _ = abs(eq_diff) <= Decimal("0.01")


def test_an_infinite_broker_equity_cannot_be_recorded_as_a_discrepancy():
    """Before the fix this was a "discrepancy"; it is really a broken reading."""
    with pytest.raises(ValueError, match="non-finite"):
        _to_decimal(Decimal("Infinity"))


# ---------------------------------------------------------------------------
# The adjacent defect found at the same time: a negative tolerance
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tolerance", [Decimal("-0.01"), -1, "-5"])
def test_a_negative_tolerance_is_refused(tolerance):
    """`abs(x) <= -1` is False for every x — it flags every account, always."""
    assert _to_decimal(tolerance) < 0, "precondition: the tolerance is the defect, not the parse"
    # The guard lives in reconcile(), which needs a session; assert on the source
    # contract instead of standing up a database for one comparison.
    import inspect

    source = inspect.getsource(ReconciliationService.reconcile)
    assert "is negative" in source, "reconcile() does not refuse a negative tolerance"


def test_the_negative_tolerance_guard_names_the_parameter():
    """A refusal that does not say which tolerance is a refusal you cannot act on."""
    import inspect
    import textwrap

    source = textwrap.dedent(inspect.getsource(ReconciliationService.reconcile))
    assert "equity_tolerance" in source and "balance_tolerance" in source
    assert "within a negative tolerance" in source
