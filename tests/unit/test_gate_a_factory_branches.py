"""Factory evidence must hold for the dependency FastAPI actually receives."""

import ast
import asyncio
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException

from scripts.ci import gate_a_auth_coverage as gate

PRELUDE = """
from fastapi import Depends
from monetization.subscription import require_plan

def anonymous():
    return None
"""

ROUTE = """
selected = build()
@router.post('/write')
def route_write(user = Depends(selected)):
    return {'written': True}
"""


def anonymous_post_status(app):
    responses = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        responses.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/write",
        "raw_path": b"/write",
        "root_path": "",
        "query_string": b"",
        "headers": [],
        "server": ("test", 80),
        "client": ("test", 1),
    }
    asyncio.run(app(scope, receive, send))
    return next(message["status"] for message in responses if message["type"] == "http.response.start")


@pytest.mark.parametrize(
    "factory",
    [
        """
    def build():
        plan_dep = require_plan('professional') if False else anonymous
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def guarded(user = Depends(plan_dep)):
            return user
        def unguarded():
            return None
        if True:
            return unguarded
        return guarded
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        plan_dep = anonymous
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep) if False else Depends(anonymous)):
            return user
        return nested
    """,
        """
    def substitute(factory):
        return lambda: anonymous
    @substitute
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        require_plan = lambda plan: anonymous
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    build = lambda: anonymous
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    if True:
        build = lambda: anonymous
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    build, unused = (lambda: anonymous), None
    """,
        """
    require_plan = lambda plan: anonymous
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    require_plan = lambda plan: anonymous
    """,
        """
    Depends = lambda dependency: None
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    Depends = lambda dependency: None
    """,
        """
    def build():
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    selected = build()
    selected = anonymous
    build = lambda: selected
    """,
    ],
)
def test_anonymous_factory_route_is_flagged(tmp_path, monkeypatch, factory):
    def require_plan(plan):
        def authenticated():
            raise HTTPException(status_code=401)

        return authenticated

    subscription = ModuleType("monetization.subscription")
    subscription.require_plan = require_plan
    monkeypatch.setitem(sys.modules, "monetization", ModuleType("monetization"))
    monkeypatch.setitem(sys.modules, "monetization.subscription", subscription)
    source = textwrap.dedent(PRELUDE) + textwrap.dedent(factory) + textwrap.dedent(ROUTE)
    namespace = {
        "router": APIRouter(),
        "Depends": Depends,
        "HTTPException": HTTPException,
    }
    # Execute only hardcoded regression fixtures.
    exec(source, namespace)
    app = FastAPI()
    app.include_router(namespace["router"])
    assert anonymous_post_status(app) == 200
    path = tmp_path / "route.py"
    path.write_text(source)
    monkeypatch.setattr(gate, "REPO_ROOT", tmp_path)
    assert gate.check_file(path), "an anonymous POST must be a Gate A violation"


@pytest.mark.parametrize("returned", ["unguarded", "None", "guarded if enabled else unguarded"])
def test_factory_must_prove_every_return(returned):
    tree = ast.parse(
        textwrap.dedent(f"""
    def build():
        plan_dep = require_plan('professional')
        def guarded(user = Depends(plan_dep)):
            return user
        def unguarded():
            return None
        return guarded
        return {returned}
    selected = build()
    """)
    )
    assert "selected" not in gate._verified_auth_aliases(tree)


def test_real_brain_unconditional_plan_quota_factory_stays_verified():
    path = Path(__file__).resolve().parents[2] / "api" / "brain.py"
    aliases = gate._verified_auth_aliases(ast.parse(path.read_text()))
    assert "_require_strategy_generation" in aliases


@pytest.mark.parametrize(
    "restore",
    [
        "from monetization.subscription import require_plan\nfrom fastapi import Depends",
        "",
    ],
)
def test_canonical_imports_restore_factory_marker_evidence(restore):
    local_restore = (
        "from monetization.subscription import require_plan\n        from fastapi import Depends" if not restore else ""
    )
    tree = ast.parse(
        textwrap.dedent("""
    require_plan = lambda plan: anonymous
    Depends = lambda dependency: None
    """)
        + restore
        + "\n"
        + textwrap.dedent(f"""
    def build():
        {local_restore}
        plan_dep = require_plan('professional')
        def nested(user = Depends(plan_dep)):
            return user
        return nested
    selected = build()
    """)
    )
    assert "selected" in gate._verified_auth_aliases(tree)
