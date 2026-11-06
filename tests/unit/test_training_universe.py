"""The training universe is one list, and every trainer reads it.

Owner decision 2026-10-24: widen training to the multi-symbol universe, keep
trading on SIGNAL_ENGINE_SYMBOLS until the models pass the gate.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ml import symbol_universe as su

REPO = Path(__file__).resolve().parents[2]

READERS = [
    "ml/run_training.py",
    "ml/hourly_trainer.py",
    "scripts/retrain_model.py",
    "core/startup_factories.py",
]


@pytest.fixture(autouse=True)
def _no_env_override(monkeypatch):
    monkeypatch.delenv("ML_SYMBOLS", raising=False)


def test_default_is_the_universe_gold_first():
    assert su.training_symbols() == list(su.TRAINING_UNIVERSE)
    assert su.TRAINING_UNIVERSE[0] == "XAU_USD"
    assert len(su.TRAINING_UNIVERSE) >= 10


def test_universe_has_no_duplicates():
    assert len(set(su.TRAINING_UNIVERSE)) == len(su.TRAINING_UNIVERSE)


def test_universe_uses_the_data_layer_form():
    for sym in su.TRAINING_UNIVERSE:
        assert "/" not in sym and sym == sym.upper(), sym
        assert "_" in sym, sym


def test_env_override_wins(monkeypatch):
    monkeypatch.setenv("ML_SYMBOLS", " EUR_USD , GBP_USD ,")
    assert su.training_symbols() == ["EUR_USD", "GBP_USD"]


def test_blank_env_falls_back_to_the_universe(monkeypatch):
    monkeypatch.setenv("ML_SYMBOLS", " , ")
    assert su.training_symbols() == list(su.TRAINING_UNIVERSE)


def test_the_trainers_default_to_the_universe():
    from ml import hourly_trainer, run_training

    assert list(run_training.DEFAULT_SYMBOLS) == list(su.TRAINING_UNIVERSE)
    assert list(hourly_trainer._SYMBOLS) == list(su.TRAINING_UNIVERSE)


@pytest.mark.parametrize("relpath", READERS)
def test_no_reader_keeps_its_own_hard_coded_default(relpath):
    text = (REPO / relpath).read_text(encoding="utf-8")
    assert 'os.getenv("ML_SYMBOLS", "XAU_USD' not in text
    assert '"XAU_USD,EUR_USD,GBP_USD,BTC_USD,ETH_USD,CL_F,SI_F,GC_F"' not in text
    assert "ml.symbol_universe" in text, f"{relpath} must read the universe"


def test_trading_list_is_unchanged():
    text = (REPO / "core/startup_factories.py").read_text(encoding="utf-8")
    assert 'os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAU_USD,BTC_USD,ETH_USD")' in text
