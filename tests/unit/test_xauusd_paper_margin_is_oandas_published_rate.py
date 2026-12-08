# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""XAUUSD paper margin is OANDA's published retail gold margin (owner decision §A33.4).

Fetched 2026-12-07 from https://www.oanda.com/uk-en/trading/spreads-margin/. The page is
OANDA (Europe) Limited's, its retail table is governed by the FCA, and it reads:
"Non-major forex & gold 20:1 5.00%".

Commission is unchanged. None of the OANDA pages fetched that day states a commission for
gold CFDs: the metals page gives spreads "from just 19 cents per troy ounce" and says
"zero commission" only for spread betting. So no commission figure is taken from OANDA.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

pytestmark = pytest.mark.unit


def test_xauusd_margin_is_the_published_five_percent_and_not_a_placeholder():
    from core.contract_spec import contract_spec

    spec = contract_spec("XAUUSD")
    assert spec.paper_margin_rate == Decimal("0.05")
    assert spec.margin_rate_is_placeholder is False


def test_the_figure_carries_its_source_retrieval_date_and_the_words_it_came_from():
    from core.contract_spec import contract_spec

    src = contract_spec("XAUUSD").margin_rate_source
    assert src is not None
    assert src.url == "https://www.oanda.com/uk-en/trading/spreads-margin/"
    assert src.retrieved == "2026-12-07"
    assert src.quote == "Non-major forex & gold 20:1 5.00%"
    assert "OANDA (Europe) Limited" in src.publisher and "FCA" in src.publisher
    # The quoted percentage is the stored rate, so the two cannot drift apart.
    assert Decimal(src.quote.rsplit(" ", 1)[1].rstrip("%")) / 100 == contract_spec("XAUUSD").paper_margin_rate


def test_rows_without_a_published_figure_stay_labelled_placeholders():
    from core.contract_spec import contract_spec

    for s in ("XAGUSD", "BTCUSD", "ETHUSD", "EURUSD"):
        spec = contract_spec(s)
        assert spec.margin_rate_is_placeholder is True
        assert spec.margin_rate_source is None


def test_margin_required_for_gold_uses_the_published_rate():
    from core.contract_spec import margin_required

    assert margin_required("XAUUSD", 10, 2000.0) == pytest.approx(1000.0)


def test_the_architecture_row_states_the_xauusd_rate_and_its_source():
    """Codex P1 on PR #436: ARCHITECTURE.md still called every row's rate the 0.02 placeholder."""
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "ARCHITECTURE.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| `core/contract_spec.py` |"))
    assert "XAUUSD `paper_margin_rate` is 0.05" in row, row[:400]
    assert "spreads-margin" in row and "2026-12-07" in row
    assert "that is the 0.02 paper PLACEHOLDER" not in row
