# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Breakout is off by default (MASTER_OUTSTANDING §A17, decided 2026-10-24).

Its range test was unreachable until F275, so the strategy has never produced a
signal in paper or live. It is registered (the regime mapping names it) but
disabled unless FEATURE_STRATEGY_BREAKOUT is set.

Injected defect: leaving it enabled at startup (dropping the disable call) makes
`test_default_startup_does_not_register_breakout` fail.
"""

from __future__ import annotations

import pytest

from config.feature_flags import FeatureFlags, FeatureStatus
from strategies.manager import StrategyManager

pytestmark = pytest.mark.unit


def test_the_flag_defaults_to_off_and_is_marked_experimental(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FEATURE_STRATEGY_BREAKOUT", raising=False)
    assert FeatureFlags().STRATEGY_BREAKOUT is False
    desc = FeatureFlags.__dict__["STRATEGY_BREAKOUT"]
    assert desc._status is FeatureStatus.EXPERIMENTAL


def test_default_startup_does_not_register_breakout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Breakout is registered (the regime mapping names it) but disabled, so it emits nothing."""
    monkeypatch.delenv("FEATURE_STRATEGY_BREAKOUT", raising=False)
    manager = StrategyManager(preload_defaults=True)
    assert "Breakout" in manager.strategies
    assert manager.strategies["Breakout"].enabled is False
    assert manager.strategies["TrendFollowing"].enabled is True


def test_the_flag_turns_it_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEATURE_STRATEGY_BREAKOUT", "true")
    manager = StrategyManager(preload_defaults=True)
    assert manager.strategies["Breakout"].enabled is True


@pytest.mark.parametrize("value", [None, "", "1", "true", "yes", "on", "TRUE", " 0 ", "false", "no", "off"])
def test_strategies_reader_agrees_with_the_feature_flag(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    """The package boundary forbids strategies/ importing config/, so the rule is
    repeated there. This pins the two to the same answer for every spelling."""
    from strategies.manager import breakout_enabled

    if value is None:
        monkeypatch.delenv("FEATURE_STRATEGY_BREAKOUT", raising=False)
    else:
        monkeypatch.setenv("FEATURE_STRATEGY_BREAKOUT", value)
    assert breakout_enabled() == FeatureFlags().STRATEGY_BREAKOUT
