# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The money-precision skill's "risk engine is float" claim survives the ADR 0072 vol-target cap.

#444 added ``_apply_portfolio_vol_target`` to risk/manager.py, which converts to ``Decimal`` for
risk/vol_target.py. ``scripts/verify_skill_claims.py`` checked ``"Decimal(" not in`` the whole file,
so every CI shard 0 went red on main. The claim is now "float outside that one method", and the
skill's table says the same. A Decimal anywhere else in the file must still fail the claim.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "verify_skill_claims.py"


def _load():
    spec = importlib.util.spec_from_file_location("hopefx_verify_skill_claims", _SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


claims = _load()


def test_decimal_only_inside_the_vol_target_boundary_is_float_based():
    src = (
        "class RiskManager:\n"
        "    def size(self, q: float) -> float:\n"
        "        return q * 0.5\n"
        "    def _apply_portfolio_vol_target(self, q):\n"
        "        return Decimal(repr(q))\n"
    )
    assert claims.risk_manager_is_float_based(src) is True


def test_decimal_anywhere_else_fails_the_claim():
    src = (
        "class RiskManager:\n"
        "    def size(self, q):\n"
        "        return Decimal(q)\n"
        "    def _apply_portfolio_vol_target(self, q):\n"
        "        return Decimal(repr(q))\n"
    )
    assert claims.risk_manager_is_float_based(src) is False


def test_unparseable_source_is_not_confirmed():
    assert claims.risk_manager_is_float_based("def broken(:\n") is False


def test_the_real_risk_manager_meets_the_claim():
    src = (_SCRIPT.parents[1] / "risk" / "manager.py").read_text(encoding="utf-8")
    assert claims.risk_manager_is_float_based(src) is True
