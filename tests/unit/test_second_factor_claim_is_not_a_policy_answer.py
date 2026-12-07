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
trader-level authority ladder. Superadmin has no softer question at all: the development-only
hatch 4d4a8c651 added was removed by owner decision on 2026-11-23, so no environment lets a
token without a proved factor through `require_superadmin_2fa`.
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
    ("app_env", "flag", "required"),
    [
        ("production", "true", False),
        ("development", "false", False),
        # The case 4d4a8c651 let through, and the one this test exists for: development,
        # the old flag set, and an account with no factor enrolled. Refused since the
        # owner's decision of 2026-11-23 removed the hatch.
        ("development", "true", False),
        ("development", "true", True),
    ],
    ids=["prod-refuses", "flag-off-refuses", "dev-and-old-flag-refuses", "enrolled-refuses"],
)
def test_no_environment_lets_a_superadmin_without_a_proved_factor_through(monkeypatch, app_env, flag, required):
    """Asked of `require_superadmin_2fa` itself, not of a helper, so a new bypass anywhere in it fails."""
    from fastapi import HTTPException

    from api.superadmin._shared import require_superadmin_2fa

    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA", flag)

    with pytest.raises(HTTPException) as refused:
        require_superadmin_2fa(_payload(second_factor_required=required))
    assert refused.value.status_code == 403


def test_a_proved_factor_still_passes_the_superadmin_gate(monkeypatch):
    """The other direction, so the refusals above cannot be explained by a gate that refuses everyone."""
    from api.superadmin._shared import require_superadmin_2fa

    monkeypatch.setenv("APP_ENV", "development")
    user = _payload(two_factor_verified=True, second_factor_required=True)
    assert require_superadmin_2fa(user) is user


def test_no_source_reads_the_removed_superadmin_hatch_variable():
    """A reader that comes back, anywhere outside tests, is the hatch coming back."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2]
    reader = re.compile(
        r"""(getenv|environ(\.get)?|_env_\w*|env_flag\w*)\s*[\(\[]\s*["']AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA"""
    )
    readers = []
    for path in root.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(("tests/", ".git/", ".claude/", "node_modules/", "frontend/", ".local_ci/")):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if reader.search(text):
            readers.append(rel)
    assert readers == [], f"AUTH_ALLOW_SUPERADMIN_WITHOUT_2FA is read again by: {readers}"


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
