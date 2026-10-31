from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any


PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_global_mypy_defaults_remain_non_strict() -> None:
    config: dict[str, Any] = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    options = config["tool"]["mypy"]

    assert options.get("strict", False) is False
    assert options.get("disallow_untyped_defs", False) is False
    assert options.get("check_untyped_defs", False) is False


def test_risk_mypy_strictness_is_explicitly_scoped_to_its_modules() -> None:
    config: dict[str, Any] = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    overrides = config["tool"]["mypy"]["overrides"]
    risk_override = next(
        override
        for override in overrides
        if override["module"] == ["risk.analytics", "risk.advanced_analytics"]
    )

    assert "strict" not in risk_override
    for flag in (
        "disallow_any_generics",
        "disallow_subclassing_any",
        "disallow_untyped_calls",
        "disallow_untyped_defs",
        "disallow_incomplete_defs",
        "check_untyped_defs",
        "no_implicit_optional",
        "warn_unused_ignores",
        "warn_return_any",
        "no_implicit_reexport",
        "strict_equality",
        "extra_checks",
    ):
        assert risk_override[flag] is True
    assert risk_override["allow_untyped_decorators"] is True
