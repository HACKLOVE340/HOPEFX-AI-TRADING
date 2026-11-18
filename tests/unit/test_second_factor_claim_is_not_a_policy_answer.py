"""`two_factor_verified` means one thing now, and the gates that needed the other get it honestly.

`auth/service.py` used to grant the claim to accounts with no TOTP enrolled, on the reasoning
that there is nothing to verify. `api/superadmin/_shared.py::require_superadmin_2fa` reads that
claim as owner decision D5 — *"every Super Admin route requires a TOTP-verified token"* — so for
exactly the accounts the gate guards, a password-only login passed it: a stolen superadmin
password was a nuclear credential, and no consumer could tell an enrolled-and-skipped factor
from a never-configured one.

The claim is now strictly "a factor was proved at this login". "This account has no factor to
prove" became a second claim, `second_factor_required`, and the two places that legitimately
needed the softer question ask it by name: `api/auth.py::factor_policy_satisfied` for the
trader-level authority ladder, and an explicit, non-default, development-only hatch for
superadmin.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "second-factor-claim-secret-32ch!!")

from api.auth import TokenPayload, factor_policy_satisfied


def _payload(**over):
    base = dict(sub="u-1", role="superadmin", two_factor_verified=False, second_factor_required=True)
    return TokenPayload(**{**base, **over})


def test_a_proved_factor_satisfies_the_policy_and_an_absent_requirement_does_too():
    assert factor_policy_satisfied(_payload(two_factor_verified=True)) is True
    assert factor_policy_satisfied(_payload(second_factor_required=False)) is True


def test_an_enrolled_factor_that_was_not_proved_never_satisfies_it():
    """The case the old conflation could not express, and the reason the split matters.

    Before: `second_factor_required` did not exist and `two_factor_verified` was True for both
    rows of this table, so a gate could not refuse the second without refusing the first.
    """
    assert factor_policy_satisfied(_payload()) is False


def test_a_token_without_the_new_claim_is_read_as_factor_required():
    """Strict-by-default, so a token minted before this field existed cannot look exempt."""
    legacy = TokenPayload(sub="u-1", role="superadmin")
    assert legacy.second_factor_required is True
    assert factor_policy_satisfied(legacy) is False


@pytest.mark.parametrize(
    ("app_env", "flag", "required", "expected"),
    [
        ("production", "true", False, False),  # the flag alone is not enough
        ("development", "false", False, False),  # the env alone is not enough
        ("development", "true", False, True),  # both, and only for a factor-less account
        ("development", "true", True, False),  # enrolled-and-skipped is refused regardless
    ],
    ids=["prod-refuses", "flag-off-refuses", "dev-both-allows", "enrolled-refuses"],
)
def test_the_superadmin_hatch_needs_both_conditions_and_a_factor_less_account(
    monkeypatch, app_env, flag, required, expected
):
    from api.superadmin._shared import _superadmin_without_2fa_allowed

    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA", flag)

    assert _superadmin_without_2fa_allowed(_payload(second_factor_required=required)) is expected


def test_a_no_factor_login_issues_a_token_saying_so_without_claiming_more():
    """The two claims, as they actually come out of `_create_access_token`.

    This replaced a source-text scan of `AuthService.login` that failed twice for the right
    reason: `rsplit("else:", 1)` and `split("else:", 1)` both found a *different* branch of a
    long function, so the assertion was about the extractor, not the code. Reading what the
    service mints is the property; `tests/unit/
    test_a_refreshed_token_keeps_its_second_factor_claim.py` and
    `test_refresh_keeps_two_factor_claim.py` already prove the login path end to end, in
    green, after having been red on exactly this conflation for the whole session.
    """
    import auth.service as svc

    class _User:
        # Strings for both, because the token's subject is built from the user record and
        # `jwt.decode` refuses a non-string `sub` — a failure of my fixture, not of the claim.
        id = "u-1"
        sub = "u-1"
        email = "plain@example.test"
        username = "plain"
        role = "superadmin"
        totp_enabled = False
        is_active = True

    token = svc.AuthService._create_access_token(
        svc.AuthService.__new__(svc.AuthService), _User(), two_factor_verified=False
    )

    import jwt

    claims = jwt.decode(
        token,
        os.environ["SECURITY_JWT_SECRET"],
        algorithms=["HS256"],
        options={"verify_aud": False, "verify_exp": False},
    )
    # Nothing proved, and nothing required: two separate answers, where one boolean used to
    # be made to carry both.
    assert claims["two_factor_verified"] is False
    assert claims["second_factor_required"] is False
