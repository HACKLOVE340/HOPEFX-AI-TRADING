"""Chaos checks must fail visibly when their telemetry inputs are unavailable."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from chaos.controller import ChaosController


class _NoopInjector:
    def inject(self, *_args, **_kwargs) -> None:
        return None

    def clear(self, *_args, **_kwargs) -> None:
        return None


def test_absent_orchestrator_metrics_remain_unknown() -> None:
    controller = ChaosController()

    assert controller._get_dqe_rejected_count() is None
    assert controller._get_dqe_stale_count() is None
    assert controller._get_current_spread_bps() is None
    assert controller._get_orchestrator_health() == {"started": False}


@pytest.mark.asyncio
async def test_spread_scenario_does_not_pass_on_missing_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    import chaos.controller as controller_module

    monkeypatch.setattr(controller_module.asyncio, "sleep", AsyncMock())
    controller = ChaosController(injector=cast(Any, _NoopInjector()))

    result = await controller._scenario_spread_gate()

    assert result.passed is False
    assert "spread unavailable" in result.detail
