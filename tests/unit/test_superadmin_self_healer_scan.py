"""The superadmin integrity-scan route reports only an executed scan."""

from typing import Any

import pytest

from api.auth import TokenPayload
from api.superadmin import security_infra


class _Healer:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self._drift_events: list[dict[str, Any]] = [{"path": "example.py"}]
        self.called = False

    async def _scan_integrity(self) -> None:
        self.called = True
        if self.error is not None:
            raise self.error


@pytest.mark.asyncio
async def test_scan_route_uses_registered_healer_and_reports_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    from security import self_healer

    healer = _Healer()
    monkeypatch.setattr(self_healer, "get_healer", lambda: healer)
    monkeypatch.setattr(security_infra, "_log_superadmin_action", lambda *_args: None)

    result = await security_infra.trigger_self_healer_scan(TokenPayload(sub="test-admin"))

    assert healer.called
    assert result["ok"] is True
    assert result["status"] == "scan_complete"
    assert result["drift_events"] == 1


@pytest.mark.asyncio
async def test_scan_route_does_not_claim_success_when_scan_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from security import self_healer

    healer = _Healer(RuntimeError("scan failed"))
    monkeypatch.setattr(self_healer, "get_healer", lambda: healer)
    monkeypatch.setattr(security_infra, "_log_superadmin_action", lambda *_args: None)

    result = await security_infra.trigger_self_healer_scan(TokenPayload(sub="test-admin"))

    assert healer.called
    assert result["ok"] is False
    assert result["status"] == "error"
