# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The F234 probe must follow the hedge route into the shared order function.

`hedge_position` no longer calls `_run_order_lifecycle` itself: it calls
`place_order_for_user`, which runs the gates and then the lifecycle. A probe that
only looked for the old name reported the fixed route as OPEN. The probe must
also not be satisfied by a mention in a comment or docstring, and must still
refuse a hedge that goes to the broker directly.
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest

pytestmark = pytest.mark.unit

ROOT = pathlib.Path(__file__).resolve().parents[2]

LIFECYCLE = """
async def _admit_order_safety(order, user_id, key):
    return None


async def _run_order_lifecycle(order, user):
    await _admit_order_safety(order, user, None)


async def place_order_for_user(order, user):
    return await _run_order_lifecycle(order, user)
"""


def _probe(monkeypatch, hedge_body: str):
    import sys

    name = "_cr_f234_under_test"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "correction_register.py")
    cr = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, cr)
    spec.loader.exec_module(cr)
    source = LIFECYCLE + "\nasync def hedge_position(order, user):\n" + hedge_body
    monkeypatch.setattr(cr, "_read_source", lambda rel: source if rel == "api/trading.py" else None)
    return cr._p_f234()


def test_a_hedge_that_delegates_to_the_shared_function_is_fixed(monkeypatch):
    status, _ = _probe(monkeypatch, "    return await place_order_for_user(order, user)\n")
    assert status == "FIXED"


def test_a_hedge_that_calls_the_broker_directly_is_open(monkeypatch):
    status, _ = _probe(
        monkeypatch,
        "    await place_order_for_user(order, user)\n    return await _route_to_broker(order, user)\n",
    )
    assert status == "OPEN"


def test_a_hedge_that_only_mentions_the_shared_function_is_open(monkeypatch):
    body = (
        '    """Used to call place_order_for_user(order, user) and _run_order_lifecycle(order)."""\n'
        "    # place_order_for_user(order, user)\n"
        "    return None\n"
    )
    status, _ = _probe(monkeypatch, body)
    assert status == "OPEN"
