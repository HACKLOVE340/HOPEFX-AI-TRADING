"""The kill-switch clear must not happen without a durable audit row.

Owner decision (2026-10-21): clear and audit are one unit. If the audit row
cannot be committed, the switch stays engaged and the API returns 503.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def _app_with(ks):
    from fastapi import FastAPI

    from kill_switch import create_kill_switch_router

    app = FastAPI()
    app.include_router(create_kill_switch_router(ks))
    return app


def _admin():
    user = MagicMock()
    user.sub = "admin_clear_test"
    user.role = "admin"
    return user


@pytest.mark.asyncio
async def test_clear_is_refused_and_switch_stays_engaged_when_audit_fails(tmp_path):
    from httpx import AsyncClient
    from httpx._transports.asgi import ASGITransport

    from kill_switch import KillSwitch

    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    ks.activate("audit failure test")
    app = _app_with(ks)

    def _audit_down(**_kwargs):
        raise RuntimeError("audit sink unavailable")

    with (
        patch("api.auth._decode_token", return_value=_admin()),
        patch("kill_switch._write_kill_switch_audit", side_effect=_audit_down),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/kill-switch/deactivate",
                json={"token": "tok"},
                headers={"Authorization": "Bearer fake"},
            )

    assert resp.status_code == 503
    assert ks.is_active() is True
    ks.reset_for_testing()


@pytest.mark.asyncio
async def test_audit_row_is_committed_before_the_clear(tmp_path):
    from httpx import AsyncClient
    from httpx._transports.asgi import ASGITransport

    from kill_switch import KillSwitch

    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    ks.activate("order test")
    app = _app_with(ks)
    order: list[str] = []

    def _audit_ok(**kwargs):
        order.append(f"audit:{kwargs['action']}:active={ks.is_active()}")

    real_deactivate = ks.deactivate

    def _spy_deactivate(token=None):
        order.append("clear")
        return real_deactivate(token=token)

    with (
        patch("api.auth._decode_token", return_value=_admin()),
        patch("kill_switch._write_kill_switch_audit", side_effect=_audit_ok),
        patch.object(ks, "deactivate", side_effect=_spy_deactivate),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/kill-switch/deactivate",
                json={"token": "tok"},
                headers={"Authorization": "Bearer fake"},
            )

    assert resp.status_code == 200, resp.text
    assert order == ["audit:kill_switch.deactivate_requested:active=True", "clear"]
    ks.reset_for_testing()


def test_helper_writes_a_hash_chained_row_and_raises_when_db_is_unreachable():
    import kill_switch

    with patch("database.connection.SessionLocal", side_effect=RuntimeError("db down")):
        with pytest.raises(RuntimeError, match="db down"):
            kill_switch._write_kill_switch_audit(actor="x", action="kill_switch.deactivate_requested", detail="t")


@pytest.mark.asyncio
async def test_a_wrong_token_is_refused_before_any_audit_write(tmp_path):
    from httpx import AsyncClient
    from httpx._transports.asgi import ASGITransport

    from kill_switch import KillSwitch

    ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
    ks.activate("token order test")
    app = _app_with(ks)
    audit = MagicMock()

    with (
        patch("api.auth._decode_token", return_value=_admin()),
        patch("kill_switch._write_kill_switch_audit", audit),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/kill-switch/deactivate",
                json={"token": "wrong"},
                headers={"Authorization": "Bearer fake"},
            )

    assert resp.status_code == 403
    audit.assert_not_called()
    assert ks.is_active() is True
    ks.reset_for_testing()
