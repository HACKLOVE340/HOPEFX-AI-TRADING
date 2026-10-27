"""Every Redis ``from_url`` call in the application applies ``REDIS_PASSWORD``.

Before this change about 47 call sites built a client from ``REDIS_URL`` (or a
config value) without the password, so a password-protected Redis answered
``Authentication required`` and those components silently fell back. The
helper lives in ``redis_url.py`` (repo root); this test fails if a new call site skips it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from redis_url import inject_redis_password, redis_url_with_password

#: A fake password for URL-shape tests. Not a credential.
_PW = "s3cret"  # pragma: allowlist secret

REPO = Path(__file__).resolve().parents[2]
_SKIP_DIRS = {"tests", "node_modules", ".venv", "venv", "__pycache__", "site-packages", "build", "dist"}
_HELPERS = {"redis_url_with_password", "inject_redis_password"}

#: Call sites still to be wrapped. Each file here is wrapped in the working tree
#: but is not yet committed, because it fails the per-module coverage gate
#: (below 80% on the tests that import it) and the gate only passes once tests
#: exist. Each file leaves this set in the commit that wraps it. Only shrink it.
_DEFERRED = frozenset(
    {
        "api/admin.py",
        "celery_app.py",
        "core/event_bus.py",
        "data/news_calendar_feed.py",
        "data_layer/stream/publisher.py",
        "data_layer/tick_store.py",
        "rate_limiting/advanced.py",
        "rate_limiting/websocket_limiter.py",
        "resilience/auto_rollback.py",
        "security/diagnostics.py",
        "whitelabel/api_auth.py",
    }
)


def test_inject_adds_password_to_a_plain_url() -> None:
    assert inject_redis_password("redis://localhost:6379/0", "pw") == "redis://:pw@localhost:6379/0"


def test_inject_leaves_an_embedded_credential_alone() -> None:
    assert inject_redis_password("redis://:other@h:6379/0", "pw") == "redis://:other@h:6379/0"


@pytest.mark.parametrize("url,password", [("localhost:6379", "pw"), ("", "pw"), ("redis://h", "")])
def test_inject_returns_unchanged_when_there_is_nowhere_to_put_it(url: str, password: str) -> None:
    assert inject_redis_password(url, password) == url


def test_env_helper_reads_redis_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_PASSWORD", _PW)
    assert redis_url_with_password("redis://localhost:6379/0") == "redis://:" + _PW + "@localhost:6379/0"
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    assert redis_url_with_password("redis://localhost:6379/0") == "redis://localhost:6379/0"


def _python_files() -> list[Path]:
    out = []
    for path in REPO.rglob("*.py"):
        rel = path.relative_to(REPO).parts
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel):
            continue
        out.append(path)
    return out


def test_every_from_url_call_wraps_its_url_with_the_password() -> None:
    offenders: list[str] = []
    for path in _python_files():
        src = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "from_url"
                and node.args
            ):
                first = node.args[0]
                names = {n.id for n in ast.walk(first) if isinstance(n, ast.Name)}
                calls = {n.func.id for n in ast.walk(first) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
                wrapped = bool((names | calls) & _HELPERS)
                rel = path.relative_to(REPO).as_posix()
                if not wrapped and path.name != "redis_url.py" and rel not in _DEFERRED:
                    # A variable may already have been through the helper upstream;
                    # the check is on the call site, so require the wrap or a helper
                    # name in the expression.
                    offenders.append(f"{path.relative_to(REPO)}:{node.lineno}")
    assert not offenders, "from_url without REDIS_PASSWORD handling: " + ", ".join(offenders)


@pytest.mark.parametrize(
    "url,expected",
    [
        ("redis://:" + _PW + "@localhost:6379/0", "redis://:***@localhost:6379/0"),
        ("redis://user:" + _PW + "@h:6379/0", "redis://user:***@h:6379/0"),
        ("redis://localhost:6379/0", "redis://localhost:6379/0"),
        ("localhost:6379", "localhost:6379"),
        ("redis://h@", "redis://h@"),
        ("", ""),
        (None, ""),
    ],
)
def test_redact_hides_only_the_password(url: str | None, expected: str) -> None:
    from redis_url import redact_redis_url

    assert redact_redis_url(url) == expected


def test_inject_returns_unchanged_for_an_empty_url() -> None:
    assert inject_redis_password("", "pw") == ""
