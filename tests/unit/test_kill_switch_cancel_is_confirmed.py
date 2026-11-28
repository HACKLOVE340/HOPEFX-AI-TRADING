# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RISK-AUD-03 / H-09: the kill switch's broker cancel is confirmed, not assumed.

``KillSwitch._broker_cancel_all`` and ``_broker_cancel_all_async`` treated every
answer except the literal ``False`` as success: ``None``, ``{}``,
``{"status": "rejected"}`` and MT5's ``{"success": False}`` were logged as
"cancel_all_orders completed" and ``activate_async`` returned True. The answer
is now read with ``brokers.cancel_outcome.interpret_cancel_result``: only an
explicit confirmation counts, and the outcome is kept on the switch
(``last_broker_cancel_outcome``) for status reporting.
"""

from __future__ import annotations

import asyncio

import pytest

from kill_switch import KillSwitch

pytestmark = pytest.mark.unit


def _broker(answer, is_async):
    class _B:
        name = "Spy"
        calls = 0

        if is_async:

            async def cancel_all_orders(self):
                type(self).calls += 1
                return answer

        else:

            def cancel_all_orders(self):
                type(self).calls += 1
                return answer

    return _B()


@pytest.fixture
def ks():
    """A switch whose broker resolution returns exactly the broker under test.

    Resolution is pinned on the instance: other tests can leave an active broker
    registered elsewhere in the chain (execution.engine, the router), and this
    file is about how the ANSWER is read, not how the broker is found.
    """
    switch = KillSwitch.__new__(KillSwitch)

    def install(broker):
        switch._resolve_active_broker = lambda: broker

    switch._install = install
    return switch


UNCONFIRMED = [None, {}, {"status": "rejected"}, {"success": False}, {"status": "weird"}, 1, "ok", False]
CONFIRMED = [True, {"success": True}, {"status": "cancelled"}]


@pytest.mark.parametrize("answer", UNCONFIRMED)
@pytest.mark.parametrize("is_async", [False, True])
def test_an_unconfirmed_answer_is_not_a_completed_cancel(ks, answer, is_async):
    ks._install(_broker(answer, is_async))
    ok = asyncio.run(ks._broker_cancel_all_async("drawdown"))
    assert ok is False, f"{answer!r} was reported as a confirmed broker cancel"
    assert ks.last_broker_cancel_outcome in ("not_cancelled", "unknown")


@pytest.mark.parametrize("answer", CONFIRMED)
@pytest.mark.parametrize("is_async", [False, True])
def test_a_confirmed_answer_is_a_completed_cancel(ks, answer, is_async):
    ks._install(_broker(answer, is_async))
    assert asyncio.run(ks._broker_cancel_all_async("drawdown")) is True
    assert ks.last_broker_cancel_outcome == "cancelled"


@pytest.mark.parametrize("answer", UNCONFIRMED)
def test_the_sync_path_records_an_unconfirmed_cancel(ks, answer):
    ks._install(_broker(answer, False))
    ks._broker_cancel_all("drawdown")
    assert ks.last_broker_cancel_outcome in ("not_cancelled", "unknown")


def test_the_sync_path_records_a_confirmed_cancel(ks):
    ks._install(_broker(True, False))
    ks._broker_cancel_all("drawdown")
    assert ks.last_broker_cancel_outcome == "cancelled"


def test_a_raising_cancel_is_unknown(ks):
    class _Raises:
        name = "R"

        async def cancel_all_orders(self):
            raise TimeoutError("venue did not answer")

    ks._install(_Raises())
    assert asyncio.run(ks._broker_cancel_all_async("x")) is False
    assert ks.last_broker_cancel_outcome == "unknown"
