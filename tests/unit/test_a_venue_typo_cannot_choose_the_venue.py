"""A misspelled venue variable must refuse, not resolve to a venue.

`core/run_mode.py` had 0% statement coverage. It decides which venue a run
trades on, and its own docstring sets the rule: *"`conflicts` being non-empty
means refuse to start. A contradiction is not a preference to resolve silently in
one direction — whichever side a resolver picks, somebody's stated intent is being
ignored."*

Measured 2026-11-14, it did exactly what the docstring forbids.

`OANDA_PRACTICE` was read through `_is_true`, which returns False for anything it
does not recognise — and False means **live**. So:

    OANDA_PRACTICE='maybe'  -> venue=live
    OANDA_PRACTICE='treu'   -> venue=live
    OANDA_PRACTICE='flase'  -> venue=live
    OANDA_PRACTICE='yess'   -> venue=live
    OANDA_PRACTICE=''       -> venue=live

Every one with `ok=True` and no conflict. An operator typoing their way toward
practice was routed to the real-money venue, and the resolver published
`OANDA_ENVIRONMENT=live` to every downstream module, so the whole run agreed on
the wrong answer. `''` did the same, so "unset" and "explicitly empty" were
indistinguishable as well.

`OANDA_ENVIRONMENT` had the mirror defect: `'prod'`, `'PRODUCTION'` and `'real'`
are plausible attempts to name the live venue, and all three fell through to the
default and were reported as *"no OANDA venue configured"* — describing a
configured setting as absent, on a run that then traded practice. `'Live'` worked
only because the value is lowercased first.

The fix refuses both. An unrecognised value is a conflict, which the module's own
contract says means refuse to start.

`--id RUN-MODE-TYPO-PICKS-VENUE`
"""

from __future__ import annotations

import pytest

from core.run_mode import resolve_run_mode


@pytest.mark.parametrize("value", ["maybe", "treu", "flase", "yess", "yu", "", "  "])
def test_a_misspelled_practice_flag_cannot_resolve_to_live(value):
    """The finding: every one of these used to yield the live venue, silently."""
    result = resolve_run_mode(mode="live", broker="oanda", env={"OANDA_PRACTICE": value})
    assert not result.ok, (
        f"OANDA_PRACTICE={value!r} resolved to venue={result.venue!r} with no conflict — "
        "an unreadable venue variable was read as 'live'"
    )
    assert any("OANDA_PRACTICE" in c for c in result.conflicts)
    # And it must not smuggle the decision through the published overrides either.
    assert result.venue == "practice", "a refused run should not resolve toward live"


@pytest.mark.parametrize("value", ["prod", "PRODUCTION", "real", "production", "trading"])
def test_an_unreadable_environment_name_is_refused_not_called_absent(value):
    """`'prod'` was reported as 'no OANDA venue configured' and traded practice."""
    result = resolve_run_mode(mode="live", broker="oanda", env={"OANDA_ENVIRONMENT": value})
    assert not result.ok, f"OANDA_ENVIRONMENT={value!r} was silently ignored"
    assert any("OANDA_ENVIRONMENT" in c for c in result.conflicts)
    assert not any("no OANDA venue configured" in r for r in result.reasons), (
        "a configured variable must not be described as unconfigured"
    )


# ---------------------------------------------------------------------------
# Controls: the fix must not refuse settings that are perfectly valid
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", "practice"), ("1", "practice"), ("yes", "practice"), ("on", "practice"), ("TRUE", "practice")],
)
def test_a_valid_practice_flag_still_resolves_to_practice(value, expected):
    result = resolve_run_mode(mode="live", broker="oanda", env={"OANDA_PRACTICE": value})
    assert result.ok, result.conflicts
    assert result.venue == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("false", "live"), ("0", "live"), ("no", "live"), ("off", "live")],
)
def test_a_valid_live_flag_still_resolves_to_live(value, expected):
    result = resolve_run_mode(mode="live", broker="oanda", env={"OANDA_PRACTICE": value})
    assert result.ok, result.conflicts
    assert result.venue == expected


@pytest.mark.parametrize(("value", "expected"), [("live", "live"), ("Live", "live"), ("practice", "practice")])
def test_a_valid_environment_name_still_resolves(value, expected):
    result = resolve_run_mode(mode="live", broker="oanda", env={"OANDA_ENVIRONMENT": value})
    assert result.ok, result.conflicts
    assert result.venue == expected


def test_nothing_set_still_defaults_to_practice():
    """The safe default must survive; refusing every unset variable is not the fix."""
    result = resolve_run_mode(mode="live", broker="oanda", env={})
    assert result.ok
    assert result.venue == "practice"
    assert any("no OANDA venue configured" in r for r in result.reasons)


def test_paper_mode_still_pins_practice_even_with_a_typo():
    """Paper mode pins the venue regardless, but the typo is still a conflict.

    Trading paper while an operator believes a variable meant something is a
    misconfiguration worth hearing about, not a harmless one.
    """
    result = resolve_run_mode(mode="paper", broker="oanda", env={"OANDA_PRACTICE": "treu"})
    assert result.venue == "practice"
    assert not result.ok


def test_two_valid_names_for_different_venues_still_conflict():
    """The original contradiction check must keep working."""
    result = resolve_run_mode(
        mode="live", broker="oanda", env={"OANDA_PRACTICE": "true", "OANDA_ENVIRONMENT": "live"}
    )
    assert not result.ok
    assert any("two different venues" in c for c in result.conflicts)


def test_agreement_between_both_names_is_not_a_conflict():
    result = resolve_run_mode(
        mode="live", broker="oanda", env={"OANDA_PRACTICE": "true", "OANDA_ENVIRONMENT": "practice"}
    )
    assert result.ok, result.conflicts
    assert result.venue == "practice"


def test_a_non_oanda_broker_ignores_venue_variables_entirely():
    """The OANDA variables must not be validated on a run that cannot use them."""
    result = resolve_run_mode(mode="live", broker="paper", env={"OANDA_PRACTICE": "treu"})
    assert result.ok, result.conflicts
    assert result.venue is None
