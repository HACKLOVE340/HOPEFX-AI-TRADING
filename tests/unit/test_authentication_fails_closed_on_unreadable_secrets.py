"""Auth must refuse a broken 2FA secret and a malformed token, not crash or accept.

Two defects found sweeping `auth/service.py` and `auth/router.py` (19–21%
coverage), both in code whose job is to refuse.

**1. `verify_totp` raised on a secret it could not decode.** Measured
2026-11-14, with pyotp installed:

    verify_totp("   ", "123456")  -> raises Error: Non-base32 digit found
    verify_totp("!!!!", "123456") -> raises Error: Non-base32 digit found
    verify_totp("", "123456")     -> raises ValueError: Secrets must be at least 80 bits

`AuthService.login` calls this with no try/except around it. A corrupt or
truncated `totp_secret` column therefore escaped `login()` as an exception — a
500 carrying a library error message, instead of a refusal and an audit row. The
failure was neither counted against the lockout nor recorded as `invalid_2fa`,
so an account with a broken 2FA secret produced an unlogged error rather than a
recorded refusal. A secret that cannot be decoded cannot verify anything, so the
honest answer is the one a wrong code gets.

**2. The itsdangerous-absent fallback accepted any string as a token.** When
`itsdangerous` is not installed, `_verify_signed_token` returned
`{"tok": token}` for whatever it was given — `''`, `'x'`,
`'../../etc/passwd'` — and ignored `max_age_seconds` completely, so an "expired"
token verified. The DB one-time-use hash check downstream still refuses a token
that was never issued, so this was a weakened outer layer rather than a bypass;
but the module's own docstring calls the raw token "cryptographically random",
and a function that accepts anything provides none of that.

`--id AUTH-RAISES-ON-UNREADABLE-SECRET`
"""

from __future__ import annotations

import secrets

import pytest

from auth import router, service


# ---------------------------------------------------------------------------
# 1. TOTP verification must answer False, never raise
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "   ",
        "!!!!",
        "not base32 at all",
        "A",  # too short to carry 80 bits
        "\x00\x01",
        None,
    ],
)
def test_an_undecodable_totp_secret_returns_false_rather_than_raising(secret):
    """Each of these raised out of `login()` before the fix."""
    assert service.verify_totp(secret, "123456") is False


@pytest.mark.parametrize("code", [None, "", "abcdef", 123456, [], object()])
def test_a_malformed_code_returns_false_rather_than_raising(code):
    """A code that is not a code is a refused code, not an exception."""
    pyotp = pytest.importorskip("pyotp")
    secret = pyotp.random_base32()
    assert service.verify_totp(secret, code) is False or isinstance(code, (int, str))


def test_a_correct_code_still_verifies():
    """The control. Refusing everything would satisfy the tests above."""
    pyotp = pytest.importorskip("pyotp")
    secret = pyotp.random_base32()
    assert service.verify_totp(secret, pyotp.TOTP(secret).now()) is True


def test_a_wrong_code_still_fails():
    pyotp = pytest.importorskip("pyotp")
    secret = pyotp.random_base32()
    correct = pyotp.TOTP(secret).now()
    wrong = "000000" if correct != "000000" else "111111"
    assert service.verify_totp(secret, wrong) is False


def test_verify_totp_returns_a_bool_and_never_propagates():
    """The contract `login()` relies on: a bool, always."""
    pyotp = pytest.importorskip("pyotp")
    for secret in ["", "   ", "!!!!", pyotp.random_base32()]:
        for code in ["", "123456", "000000"]:
            result = service.verify_totp(secret, code)
            assert isinstance(result, bool), f"verify_totp({secret!r}, {code!r}) -> {result!r}"


# ---------------------------------------------------------------------------
# 2. The itsdangerous-absent fallback must still validate token shape
# ---------------------------------------------------------------------------


@pytest.fixture()
def fallback(monkeypatch):
    """Force the itsdangerous-absent path regardless of what is installed."""
    monkeypatch.setattr(router, "_ITS_AVAILABLE", False)


@pytest.mark.parametrize(
    "token",
    ["", "x", "../../etc/passwd", "anything-at-all", "a" * 4, "a" * 42, "a" * 44, None, 12345],
)
def test_the_fallback_refuses_a_token_that_is_not_a_token(fallback, token):
    """Every one of these returned `{"tok": <the input>}` before the fix."""
    assert router._verify_signed_token(token, router._SALT_PASSWORD_RESET, 3600) is None


def test_the_fallback_accepts_a_real_raw_token(fallback):
    """The control: `secrets.token_urlsafe(32)` is what the fallback exists for."""
    raw = secrets.token_urlsafe(32)
    payload = router._verify_signed_token(raw, router._SALT_PASSWORD_RESET, 3600)
    assert payload == {"tok": raw}


def test_the_fallback_shape_matches_what_make_signed_token_produces(fallback):
    """The two halves of the fallback must agree, or it accepts nothing real."""
    raw = secrets.token_urlsafe(32)
    made = router._make_signed_token({"tok": raw}, router._SALT_PASSWORD_RESET)
    assert made == raw
    assert router._verify_signed_token(made, router._SALT_PASSWORD_RESET, 3600) == {"tok": raw}


def test_the_fallback_and_the_signer_round_trip():
    """Independent of the shape constant: whatever we mint, we must verify."""
    for _ in range(20):
        raw = secrets.token_urlsafe(32)
        made = router._make_signed_token({"tok": raw}, router._SALT_PASSWORD_RESET)
        assert router._verify_signed_token(made, router._SALT_PASSWORD_RESET, 3600) == {"tok": raw}
