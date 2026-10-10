"""Regression tests for the JWT environment contract.

The issuer and audience are non-secret, but they are security-critical: every
API process must issue and verify tokens with the same values. These tests keep
both operator templates aligned with the canonical runtime defaults and prove
that a missing or divergent claim is rejected by the contract check.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATE_PATHS = (_REPO_ROOT / ".env.example", _REPO_ROOT / ".env.production.example")
_KEY_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*([^#\s]+)")
_JWT_CLAIMS = ("JWT_ISSUER", "JWT_AUDIENCE")
_ADJACENT_AUTH_KEYS = (
    "SECURITY_JWT_SECRET",
    "JWT_SECRET_KEY",
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "REFRESH_TOKEN_EXPIRE_DAYS",
    "WS_AUTH_REQUIRED",
    "WS_AUTH_TIMEOUT",
    "WS_ALLOW_QUERY_TOKEN",
)


def _active_assignments(path: Path) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = _KEY_RE.match(line)
        if not match:
            continue
        key, value = match.groups()
        assert key not in assignments, f"{path.name}:{line_number} declares {key} more than once"
        assignments[key] = value.strip("\"'")
    return assignments


def _runtime_jwt_defaults() -> dict[str, str]:
    """Read the literal defaults from auth/jwt.py without importing the app."""
    tree = ast.parse((_REPO_ROOT / "auth/jwt.py").read_text(encoding="utf-8"))
    defaults: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in _JWT_CLAIMS:
            continue
        value = node.value
        if not (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Attribute)
            and value.func.attr == "get"
            and len(value.args) == 2
            and isinstance(value.args[0], ast.Constant)
            and isinstance(value.args[1], ast.Constant)
        ):
            continue
        if value.args[0].value == target.id:
            defaults[target.id] = str(value.args[1].value)
    return defaults


def _assert_jwt_contract(assignments: dict[str, str], defaults: dict[str, str]) -> None:
    missing = [name for name in _JWT_CLAIMS if name not in assignments]
    assert not missing, "JWT claim settings missing from template: " + ", ".join(missing)
    for name in _JWT_CLAIMS:
        assert assignments[name] == defaults[name], (
            f"{name}={assignments[name]!r} disagrees with auth/jwt.py default "
            f"{defaults[name]!r}"
        )
    assert assignments["JWT_ISSUER"] == assignments["JWT_AUDIENCE"], (
        "JWT_ISSUER and JWT_AUDIENCE must be consistent across token issuers and verifiers"
    )


def test_runtime_claim_defaults_are_discoverable() -> None:
    defaults = _runtime_jwt_defaults()
    assert defaults == {"JWT_ISSUER": "hopefx-api", "JWT_AUDIENCE": "hopefx-api"}


def test_both_safe_templates_declare_canonical_jwt_claims() -> None:
    defaults = _runtime_jwt_defaults()
    for path in _TEMPLATE_PATHS:
        assignments = _active_assignments(path)
        _assert_jwt_contract(assignments, defaults)


def test_adjacent_auth_environment_references_remain_documented() -> None:
    for path in _TEMPLATE_PATHS:
        assignments = _active_assignments(path)
        missing = [name for name in _ADJACENT_AUTH_KEYS if name not in assignments]
        assert not missing, f"{path.name} omits adjacent auth settings: {', '.join(missing)}"


@pytest.mark.parametrize("broken", ["missing", "wrong_issuer", "wrong_audience"])
def test_jwt_contract_fails_closed_on_missing_or_divergent_claims(broken: str) -> None:
    """A broken copy of the template must fail, never silently fall back."""
    assignments = _active_assignments(_TEMPLATE_PATHS[0])
    defaults = _runtime_jwt_defaults()
    if broken == "missing":
        assignments.pop("JWT_AUDIENCE")
    elif broken == "wrong_issuer":
        assignments["JWT_ISSUER"] = "untrusted-service"
    else:
        assignments["JWT_AUDIENCE"] = "another-service"

    with pytest.raises(AssertionError):
        _assert_jwt_contract(assignments, defaults)
