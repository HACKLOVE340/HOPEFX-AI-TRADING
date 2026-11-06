"""api/schemas.py — the response envelopes had no tests (0% covered).

These models are what clients receive. The pagination arithmetic decides
whether a client can reach the last page, and the bounds decide whether an
out-of-range confidence or page size is refused rather than served. Both are
asserted here, against the real models.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from api.schemas import (
    PaginatedResponse,
    PaginationMeta,
    RegimeResponse,
    SignalListResponse,
    SignalOut,
    TradeListResponse,
)


def test_total_pages_rounds_up_and_an_empty_list_has_one_page():
    assert PaginationMeta(total=101, page=1, page_size=50).total_pages == 3
    assert PaginationMeta(total=100, page=1, page_size=50).total_pages == 2
    empty = PaginationMeta(total=0, page=1, page_size=50)
    assert empty.total_pages == 1
    assert empty.has_next is False and empty.has_prev is False


def test_has_next_and_has_prev_follow_the_page():
    middle = PaginationMeta(total=200, page=2, page_size=50)
    assert middle.has_next is True and middle.has_prev is True
    last = PaginationMeta(total=200, page=4, page_size=50)
    assert last.has_next is False and last.has_prev is True


def test_a_cursor_alone_is_enough_to_say_there_is_a_next_page():
    meta = PaginationMeta(total=10, page=1, page_size=50, next_cursor="abc")
    assert meta.has_next is True
    back = PaginationMeta(total=10, page=1, page_size=50, prev_cursor="xyz")
    assert back.has_prev is True  # a previous-page cursor is a previous page, even on page 1
    assert back.prev_cursor == "xyz"


@pytest.mark.parametrize("page_size", [0, 1001])
def test_page_size_outside_one_to_a_thousand_is_refused(page_size):
    with pytest.raises(ValidationError):
        PaginationMeta(total=10, page=1, page_size=page_size)


def test_page_below_one_is_refused():
    with pytest.raises(ValidationError):
        PaginationMeta(total=10, page=0, page_size=50)


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_a_confidence_outside_zero_to_one_is_refused(confidence):
    with pytest.raises(ValidationError):
        RegimeResponse(regime="ranging", confidence=confidence)
    with pytest.raises(ValidationError):
        SignalOut(
            symbol="EURUSD",
            direction="buy",
            confidence=confidence,
            timestamp="2026-10-25T10:00:00Z",
        )


def test_generic_build_computes_the_envelope():
    page = PaginatedResponse.build(items=[1, 2], total=5, page=1, page_size=2)
    assert page.pagination.total_pages == 3
    assert page.pagination.has_next is True
    assert page.items == [1, 2]


def test_trade_list_build_keeps_the_trades_key_for_old_clients():
    body = TradeListResponse.build(trades=[], total=0).model_dump()
    assert "trades" in body and "pagination" in body


def test_signal_list_build_keeps_the_signals_key_and_pagination():
    body = SignalListResponse.build(signals=[], total=120, page=2, page_size=50).model_dump()
    assert body["pagination"]["total_pages"] == 3
    assert body["pagination"]["has_prev"] is True
