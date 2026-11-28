# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The inference engine must abstain, not invent.

`docs/ML_SERVING_VERDICT.md` claim 1 is that NO MODEL CAN SERVE: the active
version needs macro features the frozen dataset cannot build, and `_probabilities`
returns `None`. That makes the abstention path the only path a real caller ever
reaches, so it is the one that has to be right.

A predictor that returns a plausible number when it has no model is the single
most damaging failure this platform could have: every gate downstream treats a
probability as evidence. These tests pin that it returns `None` and says why,
and that a caller mistake is reported as a caller mistake rather than as
whatever pandas raises first.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _ohlcv(bars: int = 300, seed: int = 7) -> pd.DataFrame:
    index = pd.date_range("2026-01-01", periods=bars, freq="D", tz="UTC")
    base = 2000.0 + np.cumsum(np.random.RandomState(seed).normal(0, 5, bars))
    return pd.DataFrame(
        {"open": base, "high": base + 3, "low": base - 3, "close": base + 1, "volume": 1000.0},
        index=index,
    )


@pytest.fixture(scope="module")
def engine():
    from ml.inference_engine import InferenceEngine

    return InferenceEngine()


def test_with_no_servable_model_it_returns_no_probability(engine):
    """`None`, not 0.5 and not a fallback number."""
    result = engine.predict(_ohlcv(), "XAUUSD")

    assert result["probability"] is None, (
        f"the engine produced probability {result['probability']!r} with no servable model — "
        "a number here is treated as evidence by every gate downstream"
    )
    assert result["direction"] == "neutral"
    assert result["fallback"] is True
    assert result["model_version"] == "ineligible"


def test_an_abstention_carries_a_reason(engine):
    """A refusal nobody can act on is only marginally better than a wrong answer."""
    result = engine.predict(_ohlcv(), "XAUUSD")
    # The contract or the result must carry something an operator can read.
    contracts = [v for k, v in result.items() if "reason" in k.lower()]
    assert contracts or engine.last_contract is not None


def test_a_swapped_argument_order_is_reported_as_such(engine):
    """`predict(ohlcv, symbol)` called as `predict(symbol, df)` used to raise a
    pandas ValueError about DataFrame truthiness, which names the wrong problem."""
    with pytest.raises(TypeError) as caught:
        engine.predict("XAUUSD", _ohlcv())  # type: ignore[arg-type]
    message = str(caught.value)
    assert "argument order" in message or "signature" in message, (
        f"the error does not explain the mistake: {message}"
    )
    assert "ambiguous" not in message


def test_it_does_not_claim_serving_eligibility_it_does_not_have(engine):
    """The verdict's claim 1, restated as an assertion about the engine."""
    result = engine.predict(_ohlcv(), "XAUUSD")
    assert result["model_version"] != "active", (
        "the engine reported an ACTIVE model while the verdict records that none can serve"
    )
