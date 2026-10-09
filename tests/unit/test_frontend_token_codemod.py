# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The colour codemod's mapping is exact, and the Option A retunes are recorded.

Owner decision 2026-10-09: Option A. Literals in the 19 retuned entries migrate to
the CURRENT design tokens. Each migrated entry records the token value it was
approved against, so a further retune fails --selftest instead of moving call
sites silently.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _codemod():
    path = REPO / "scripts" / "frontend_token_codemod.py"
    spec = importlib.util.spec_from_file_location("frontend_token_codemod", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_the_exact_table_is_still_exact():
    assert _codemod().selftest() == 0


def test_option_a_retunes_are_recorded_against_the_token_values_they_were_approved_for():
    module = _codemod()
    declared = module.base_tokens()

    assert module.APPROVED_OPTION_A, "Option A retunes must be recorded, not left stale in EXACT"
    for literal, (token, approved_value) in module.APPROVED_OPTION_A.items():
        assert declared[token] == approved_value, f"{token} moved since Option A was approved; re-decide {literal}"
        assert literal not in module.EXACT, f"{literal} is both exact and approved-retuned"


def test_option_a_literals_map_to_the_current_tokens_in_rewritten_code():
    module = _codemod()
    literal, (token, _value) = next(iter(module.APPROVED_OPTION_A.items()))

    rewritten, counts = module.rewrite(f"<b style={{{{ color: '{literal}' }}}} />", allow_declarations=True)

    assert f"var({token})" in rewritten
    assert counts == {token: 1}
