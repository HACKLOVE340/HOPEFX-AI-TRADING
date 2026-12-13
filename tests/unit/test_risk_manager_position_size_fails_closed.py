# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`RiskManager.check_position_size` fails closed when it cannot read the trade.

Its `except` branch is the only thing between a malformed trade and a pass. With
that branch turned into `passed=True`, the whole risk-manager test set still
passed except for files that check their own text (the correction-register and
change-record gates), which fail on any edit and so prove nothing about this
branch. These tests raise inside the check and assert the refusal.
"""

from __future__ import annotations

import pytest

from risk.manager import RiskManager

pytestmark = pytest.mark.unit


class _UnreadableTrade:
    @property
    def size(self):
        raise ValueError("size is not readable")

    entry_price = 2000.0


class _Trade:
    def __init__(self, size: float, entry_price: float = 2000.0) -> None:
        self.size = size
        self.entry_price = entry_price


def test_an_unreadable_trade_fails_closed(risk_manager: RiskManager):
    result = risk_manager.check_position_size(_UnreadableTrade())
    assert result.passed is False
    assert result.message.startswith("check_error")


def test_an_oversize_trade_is_refused(risk_manager: RiskManager):
    # 10% of the $100k default equity, against the 5% limit.
    result = risk_manager.check_position_size(_Trade(size=10_000.0))
    assert result.passed is False


def test_a_trade_within_the_limit_passes(risk_manager: RiskManager):
    result = risk_manager.check_position_size(_Trade(size=4_000.0))
    assert result.passed is True
