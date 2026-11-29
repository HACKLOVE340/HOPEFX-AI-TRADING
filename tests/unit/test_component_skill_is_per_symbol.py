"""A component's measured skill on one symbol is never lent to another.

Owner rule (2026-11-29): each symbol gets its own skill ledger entry. The
committed ``ml/component_skill_ledger.json`` was measured on XAUUSD only, so a
weight read for EURUSD must come from an EURUSD ledger or be 0.
"""

from __future__ import annotations

import json

import pytest


def test_xauusd_keeps_the_committed_ledger_path():
    from ml.component_skill import LEDGER_PATH, ledger_path_for

    assert ledger_path_for("XAUUSD") == LEDGER_PATH
    assert ledger_path_for("XAU_USD") == LEDGER_PATH


def test_another_symbol_has_its_own_ledger_file():
    from ml.component_skill import LEDGER_PATH, ledger_path_for

    p = ledger_path_for("eur_usd")
    assert p != LEDGER_PATH
    assert p.name == "component_skill_ledger.EURUSD.json"


def test_a_symbol_with_no_ledger_weighs_zero_even_where_xauusd_passed(tmp_path, monkeypatch):
    import ml.component_skill as cs

    passing = {
        "kind": "signal",
        "identity": None,
        "metrics": {"oos_auc_ci_low": 0.9},
        "weight": 1.0,
        "passed": True,
    }
    gold = tmp_path / "component_skill_ledger.json"
    gold.write_text(json.dumps({"schema": cs.LEDGER_SCHEMA, "components": {"X": passing}}))
    monkeypatch.setattr(cs, "LEDGER_PATH", gold)
    monkeypatch.setattr(cs, "_LEDGERS", {}, raising=False)
    w = cs.component_weight("X", symbol="EURUSD")
    assert w.weight == 0.0
    assert not w.passed
    assert "EURUSD" in w.reason


def test_without_a_symbol_the_weight_is_read_as_before():
    from ml.component_skill import component_weight, default_ledger

    name = default_ledger(reload=True).names()[0]
    assert component_weight(name).to_dict() == default_ledger().weight(name).to_dict()


@pytest.mark.parametrize("symbol", ["XAUUSD", "XAU_USD"])
def test_xauusd_symbol_reads_the_committed_ledger(symbol):
    from ml.component_skill import component_weight, default_ledger

    name = default_ledger(reload=True).names()[0]
    assert component_weight(name, symbol=symbol).to_dict() == default_ledger().weight(name).to_dict()
