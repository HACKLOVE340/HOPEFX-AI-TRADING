"""``scripts/measure_component_skill.py`` measures any registered symbol into its own ledger.

The committed XAUUSD ledger is untouched; another symbol is measured on its
own clean window, development rows only (before the frozen test split).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

from tests.unit._local_market_data import requires_local_dukascopy

ROOT = Path(__file__).resolve().parents[2]


def _script():
    spec = importlib.util.spec_from_file_location("mcs", ROOT / "scripts" / "measure_component_skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_default_output_for_a_symbol_is_its_own_ledger():
    from ml.component_skill import LEDGER_PATH, ledger_path_for

    mod = _script()
    assert mod.default_out("XAUUSD") == LEDGER_PATH
    assert mod.default_out("EURUSD") == ledger_path_for("EURUSD")


@pytest.mark.slow
@requires_local_dukascopy
def test_a_symbol_is_measured_on_its_own_development_window(tmp_path):
    from ml.benchmark.data import FROZEN_TEST_START

    mod = _script()
    out = tmp_path / "ledger.json"
    assert mod.main(["--symbol", "EURUSD", "--only", "RSIStrategy", "--out", str(out)]) == 0
    ledger = json.loads(out.read_text())
    w = ledger["window"]
    assert w["symbol"] == "EURUSD"
    assert dt.date.fromisoformat(w["oos_end"]) < FROZEN_TEST_START
    assert "EURUSD" in w["data"]
    entry = ledger["components"]["RSIStrategy"]
    assert entry["metrics"] is not None
    from ml.component_skill import skill_weight

    assert entry["weight"] == skill_weight(entry["metrics"])[0]


def test_measuring_a_symbol_without_ohlc_is_refused():
    mod = _script()
    with pytest.raises(FileNotFoundError):
        mod.load_symbol("XAGUSD")
