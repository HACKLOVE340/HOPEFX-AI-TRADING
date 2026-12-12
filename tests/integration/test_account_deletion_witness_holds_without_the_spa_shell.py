"""The account-deletion witness must answer the same with or without a frontend build.

`scripts/correction_register.py` proves TEST-FIXTURE-REPOINTS-THE-DB-SINGLETON-AND-NEVER-RESTORES-IT
by running `tests/integration/test_money_and_access_boundaries.py`. One of its tests asserted
that `DELETE /api/v1/api/auth/account` answers 405. Only the SPA catch-all answers that path, and
it is a GET-only route. `core/page_routes.py` registers the catch-all only when
`static/index.html` exists. That file is gitignored: a build leaves it, and the root
`conftest.py` writes a placeholder and removes it again when the session exits. So the finding
read FIXED in a work tree that still had a leftover shell. It read OPEN (404) on a fresh checkout
whenever no shell was mounted. It read OPEN (500) when another register probe's pytest session
removed the placeholder, and its ``static/`` directory, while this session was still serving
from it. Probes run concurrently.

This file takes every SPA-owned route out of the app, which is what a tree with no shell looks
like, and runs the deletion witness's alias and prefix tests against it. They have to pass in
both states, because both states occur on real machines.
"""

from __future__ import annotations

import inspect

import pytest
from fastapi.testclient import TestClient

import tests.integration.test_money_and_access_boundaries as witness
from app import app
from core.page_routes import _serves_the_spa

pytestmark = pytest.mark.integration


def _client_only_tests() -> list[str]:
    """The witness's alias and prefix tests that need only the client (and maybe monkeypatch)."""
    names = []
    for name, fn in inspect.getmembers(witness.TestAccountDeletion, inspect.isfunction):
        if not name.startswith("test_"):
            continue
        if list(inspect.signature(fn).parameters) not in (["self", "client"], ["self", "client", "monkeypatch"]):
            continue
        if "v1" in name or "prefix" in name:
            names.append(name)
    return sorted(names)


def test_the_witness_still_has_alias_tests_to_check() -> None:
    assert _client_only_tests(), "no alias/prefix test left in the witness: this file guards nothing"


@pytest.fixture()
def client_without_the_spa_shell(monkeypatch):
    kept = [r for r in app.router.routes if not _serves_the_spa(r)]
    with TestClient(app, raise_server_exceptions=False) as c:
        monkeypatch.setattr(app.router, "routes", kept)
        assert not any(_serves_the_spa(r) for r in app.router.routes)
        yield c


@pytest.mark.parametrize("name", _client_only_tests())
def test_the_witness_alias_tests_pass_with_no_spa_shell_mounted(
    name, client_without_the_spa_shell, monkeypatch
) -> None:
    fn = getattr(witness.TestAccountDeletion(), name)
    if "monkeypatch" in inspect.signature(fn).parameters:
        fn(client_without_the_spa_shell, monkeypatch)
    else:
        fn(client_without_the_spa_shell)
    assert not any(_serves_the_spa(r) for r in client_without_the_spa_shell.app.router.routes)
