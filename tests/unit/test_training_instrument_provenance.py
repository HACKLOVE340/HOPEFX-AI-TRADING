from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_advanced_oos_metadata_has_an_instrument_slot():
    import inspect

    from ml.train_advanced import oos_eval_advanced

    signature = inspect.signature(oos_eval_advanced)
    assert "instrument" in signature.parameters


def test_canonical_retrain_defaults_bundled_history_to_gc_f():
    import scripts.retrain_horizon5 as retrain

    source = Path(retrain.__file__).read_text(encoding="utf-8")
    assert 'default="GC=F"' in source
    assert "Instrument provenance recorded in model metadata" in source


def test_train_advanced_threads_cli_symbol_into_oos_metadata():
    import ml.train_advanced as trainer

    source = Path(trainer.__file__).read_text(encoding="utf-8")
    assert "instrument=args.symbol" in source
    assert '"symbol": instrument' in source
