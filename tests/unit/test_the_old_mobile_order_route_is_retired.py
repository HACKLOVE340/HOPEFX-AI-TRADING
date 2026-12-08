# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The old direct-broker mobile order route is retired (owner decision 2026-12-07).

`mobile/api.py::MobileAPIServer` had a `POST /api/v2/orders` that called
`broker.place_order` itself, with only an optional `broker.check_risk` in front:
no kill switch, no pre-trade gate, no per-user account, no Idempotency-Key.
`core/startup_factories.py::init_mobile` mounted that server at `/api/mobile`
during startup. It was built with no broker, so it answered 503, but a route
that sends orders around every gate should not exist to be wired up later.

The owner retired it. The one mobile order entry is now
`POST /mobile/api/v2/orders` (`mobile/api_v2.py`), which goes through the REST
order path (D1, `tests/unit/test_mobile_order_route_uses_the_rest_order_path.py`).
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("SECURITY_JWT_SECRET", "test-secret-for-mobile-route-retirement-32c")


def _order_routes(app) -> list[tuple[str, frozenset[str]]]:
    return [
        (r.path, frozenset(getattr(r, "methods", None) or ()))
        for r in app.routes
        if "order" in getattr(r, "path", "") and "POST" in (getattr(r, "methods", None) or ())
    ]


def test_the_old_server_has_no_order_route() -> None:
    from mobile.api import MobileAPIServer

    srv = MobileAPIServer(jwt_secret=os.environ["SECURITY_JWT_SECRET"], broker=MagicMock())
    assert _order_routes(srv.app) == []


def test_the_old_server_calls_no_broker_place_order() -> None:
    tree = ast.parse((ROOT / "mobile" / "api.py").read_text())
    calls = [
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "place_order"
    ]
    assert calls == [], f"mobile/api.py still calls place_order at lines {calls}"


@pytest.mark.asyncio
async def test_startup_no_longer_mounts_the_old_server_at_api_mobile() -> None:
    from core import startup_factories as sf

    app = MagicMock()
    await sf.init_mobile(MagicMock(), app)
    mounted = [c.args[0] for c in app.mount.call_args_list if c.args]
    included = [c.kwargs.get("prefix") for c in app.include_router.call_args_list]
    assert "/api/mobile" not in mounted
    assert "/api/mobile" not in included


def test_the_v2_route_is_the_only_mobile_order_entry() -> None:
    """Every POST route under mobile/ whose path names orders is api_v2's one route."""
    found: list[tuple[str, str]] = []
    for path in sorted((ROOT / "mobile").glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr == "post"
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and "order" in str(dec.args[0].value)
                ):
                    found.append((path.name, dec.args[0].value))
    assert found == [("api_v2.py", "/api/v2/orders")]
