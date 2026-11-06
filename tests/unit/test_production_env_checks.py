"""core/startup_factories.py: the production configuration checks, ported from
security/production_config.py (owner decision 7, 2026-10-26).

Those checks had no caller, so nothing enforced them. They now run in ``init_env``
when APP_ENV=production, and a problem there refuses startup. The tests pin each check
on both sides (a good value passes, a bad one is reported), and that init_env really
exits, so a future edit cannot leave the checks as dead code again.
"""

from __future__ import annotations

import pytest

from core import startup_factories as sf

GOOD_JWT = "a" * 40
GOOD = {
    "APP_ENV": "production",
    "SECURITY_JWT_SECRET": GOOD_JWT,
    "CONFIG_ENCRYPTION_KEY": "k" * 40,
    "DATABASE_URL": "postgresql://hopefx:pw@postgres:5432/hopefx",  # pragma: allowlist secret
    "API_BASE_URL": "https://api.example.com",
    "DEBUG": "false",
}


def test_a_clean_production_environment_has_no_problems():
    assert sf.production_env_problems(GOOD) == []


@pytest.mark.parametrize("value", ["true", "1", "yes", "TRUE"])
def test_debug_on_is_a_problem(value):
    problems = sf.production_env_problems({**GOOD, "DEBUG": value})
    assert any("DEBUG" in p for p in problems)


def test_debug_unset_or_off_is_not_a_problem():
    env = {k: v for k, v in GOOD.items() if k != "DEBUG"}
    assert sf.production_env_problems(env) == []
    assert sf.production_env_problems({**GOOD, "DEBUG": "0"}) == []


@pytest.mark.parametrize("url", ["postgresql://u:p@localhost:5432/db", "postgresql://u:p@127.0.0.1/db"])
def test_a_localhost_database_is_a_problem(url):
    assert any("localhost" in p for p in sf.production_env_problems({**GOOD, "DATABASE_URL": url}))


def test_an_unset_database_url_is_not_checked_here():
    env = {k: v for k, v in GOOD.items() if k != "DATABASE_URL"}
    assert sf.production_env_problems(env) == []


def test_a_plain_http_api_base_url_is_a_problem():
    problems = sf.production_env_problems({**GOOD, "API_BASE_URL": "http://api.example.com"})
    assert any("https" in p for p in problems)


def test_a_short_jwt_secret_is_a_problem():
    problems = sf.production_env_problems({**GOOD, "SECURITY_JWT_SECRET": "a" * 31})
    assert any("too short" in p for p in problems)


def test_the_jwt_length_boundary_is_32():
    assert sf.production_env_problems({**GOOD, "SECURITY_JWT_SECRET": "a" * 32}) == []


def test_a_placeholder_jwt_secret_is_a_problem_even_when_long_enough():
    secret = "CHANGE_ME_" + "x" * 40  # pragma: allowlist secret
    problems = sf.production_env_problems({**GOOD, "SECURITY_JWT_SECRET": secret})
    assert any("CHANGE_ME" in p for p in problems)


def test_the_legacy_jwt_alias_is_not_read_here():
    """init_env reads only SECURITY_JWT_SECRET, so this check must not accept the alias in its place."""
    env = {k: v for k, v in GOOD.items() if k != "SECURITY_JWT_SECRET"}
    env["JWT_SECRET_KEY"] = "a" * 40
    assert sf.production_env_problems(env) == []  # nothing to check: the presence rule belongs to init_env


def test_every_problem_is_reported_together():
    bad = {
        "DEBUG": "true",
        "DATABASE_URL": "postgresql://u:p@localhost/db",
        "API_BASE_URL": "http://x",
        "SECURITY_JWT_SECRET": "short",  # pragma: allowlist secret
    }
    assert len(sf.production_env_problems(bad)) == 4


@pytest.mark.asyncio
async def test_init_env_refuses_to_start_in_production_with_a_problem(monkeypatch, caplog):
    for key, value in GOOD.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("DEBUG", "true")
    with pytest.raises(SystemExit) as info:
        await sf.init_env(object())
    assert info.value.code == 1
    # The exit must come from this check, not from some unrelated startup failure.
    assert "DEBUG must be disabled in production" in caplog.text


@pytest.mark.asyncio
async def test_init_env_does_not_run_the_checks_outside_production(monkeypatch):
    """The checks guard production only. A developer's DEBUG=true must not block startup."""
    seen = []
    monkeypatch.setattr(sf, "production_env_problems", lambda env: seen.append(1) or ["would refuse"])
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DEBUG", "true")
    try:
        await sf.init_env(object())
    except SystemExit:  # the rest of init_env may refuse for unrelated reasons; that is not what is tested
        pass
    assert seen == []
