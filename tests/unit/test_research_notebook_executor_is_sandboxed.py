# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""NOTEBOOK-EXEC-IN-PROCESS — research notebook cells ran inside the API process.

``ResearchNotebookEngine._simulate_execution`` did
``exec(compile(code, "<cell>", "exec"), {"__builtins__": __builtins__})`` in
the API worker — the process that holds the broker keys, the Stripe secret and
the database URL — and its docstring said it "uses RestrictedPython", which it
never did. Three routes reached it (``/cells/{id}/execute``, ``/execute`` and
the ``/run`` alias), gated only by ``require_role("trader")``: any trader could
read every secret in the environment and rewrite any live module.

The fix narrows both halves:

* the three execution routes require superadmin AND a 2FA-verified token
  (``require_superadmin_2fa``), ownership check unchanged;
* a cell runs through ``ai.sandbox.runner`` — a separate process with a
  scrubbed environment, rlimits, a wall-clock kill, no sockets, and the static
  pre-filter in front — and when that runner cannot be loaded the cell is an
  ERROR. There is no in-process fallback.

The containment tests deliberately use a spelling of ``__import__`` the static
pre-filter does not recognise, so they prove the process boundary and not just
the denylist in front of it.
"""

from __future__ import annotations

import ast
import builtins
import pathlib
import sys
import time

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_SECRET = "notebook-sandbox-tests-secret-key-min-32ch"  # pragma: allowlist secret
_FAKE_SECRET_VAR = "HOPEFX_TEST_FAKE_BROKER_SECRET"  # pragma: allowlist secret
_FAKE_SECRET_VALUE = "sk-live-do-not-leak-0xC0FFEE"  # pragma: allowlist secret

# `__import__` reached through `__builtins__`, which the static screen (it only
# matches a bare `__import__(...)` call and `import` statements) lets through.
# Works whether `__builtins__` is the module (a `__main__` script) or its dict
# (an exec in a non-main module's namespace).
_IMPORT = "(lambda b: b['__import__'] if isinstance(b, dict) else getattr(b, '__import__'))(__builtins__)"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv(_FAKE_SECRET_VAR, _FAKE_SECRET_VALUE)


def _headers(sub: str, role: str, two_factor: bool = False) -> dict[str, str]:
    from auth.jwt import ALGORITHM, _get_secret

    claims = {
        "sub": sub,
        "type": "access",
        "role": role,
        "exp": int(time.time()) + 600,
        "two_factor_verified": two_factor,
    }
    return {"Authorization": "Bearer " + pyjwt.encode(claims, _get_secret(), algorithm=ALGORITHM)}


def _engine():
    from research import ResearchNotebookEngine

    return ResearchNotebookEngine()


def _run_cell(engine, code: str) -> dict:
    from research import CellType

    nb = engine.create_notebook(title="t", description="", author="a", user_id="owner")
    cell = engine.add_cell(nb.notebook_id, CellType.CODE, code)
    result = engine.execute_cell(nb.notebook_id, cell.cell_id)
    assert result is not None, "harness: the cell did not run at all"
    return result


def _everything_the_cell_said(result: dict) -> str:
    return f"{result.get('output') or ''}\n{result.get('error') or ''}"


# ── authorization ────────────────────────────────────────────────────────────


@pytest.fixture
def client_and_engine():
    from research import create_research_router

    engine = _engine()
    app = FastAPI()
    app.include_router(create_research_router(engine))
    return TestClient(app, raise_server_exceptions=False), engine


def _notebook_with_cell(client, headers) -> tuple[str, str]:
    created = client.post("/api/research/notebooks", json={"title": "t"}, headers=headers)
    assert created.status_code == 200, created.text
    notebook_id = created.json()["notebook_id"]
    cell = client.post(
        f"/api/research/notebooks/{notebook_id}/cells",
        json={"cell_type": "code", "content": "print(1 + 1)"},
        headers=headers,
    )
    assert cell.status_code == 200, cell.text
    return notebook_id, cell.json()["cell_id"]


_EXEC_ROUTES = ["/cells/{cell_id}/execute", "/execute", "/run"]


@pytest.mark.unit
@pytest.mark.parametrize("route", _EXEC_ROUTES)
def test_a_trader_cannot_execute_a_cell(client_and_engine, route):
    client, _ = client_and_engine
    trader = _headers("trader-1", "trader")
    notebook_id, cell_id = _notebook_with_cell(client, trader)

    response = client.post(f"/api/research/notebooks/{notebook_id}" + route.format(cell_id=cell_id), headers=trader)

    assert response.status_code == 403, (
        f"a trader reached the notebook executor via {route} ({response.status_code}) — "
        "that executor runs arbitrary Python on the platform"
    )


@pytest.mark.unit
@pytest.mark.parametrize("route", _EXEC_ROUTES)
def test_a_superadmin_without_2fa_cannot_execute_a_cell(client_and_engine, route):
    client, _ = client_and_engine
    sa = _headers("sa-1", "superadmin", two_factor=False)
    notebook_id, cell_id = _notebook_with_cell(client, sa)

    response = client.post(f"/api/research/notebooks/{notebook_id}" + route.format(cell_id=cell_id), headers=sa)

    assert response.status_code == 403


@pytest.mark.unit
@pytest.mark.parametrize("route", _EXEC_ROUTES)
def test_a_2fa_superadmin_can_execute_their_own_cell(client_and_engine, route):
    client, _ = client_and_engine
    sa = _headers("sa-1", "superadmin", two_factor=True)
    notebook_id, cell_id = _notebook_with_cell(client, sa)

    response = client.post(f"/api/research/notebooks/{notebook_id}" + route.format(cell_id=cell_id), headers=sa)

    assert response.status_code == 200, response.text
    assert "2" in response.text


@pytest.mark.unit
@pytest.mark.parametrize("route", _EXEC_ROUTES)
def test_a_2fa_superadmin_still_cannot_execute_someone_elses_notebook(client_and_engine, route):
    client, _ = client_and_engine
    owner = _headers("sa-owner", "superadmin", two_factor=True)
    other = _headers("sa-other", "superadmin", two_factor=True)
    notebook_id, cell_id = _notebook_with_cell(client, owner)

    response = client.post(f"/api/research/notebooks/{notebook_id}" + route.format(cell_id=cell_id), headers=other)

    assert response.status_code == 404


# ── containment ──────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.parametrize(
    "code",
    [
        f"import os\nprint(os.environ.get({_FAKE_SECRET_VAR!r}))",
        f"print({_IMPORT}('os').environ.get({_FAKE_SECRET_VAR!r}))",
    ],
    ids=["plain-import", "screen-bypassing-import"],
)
def test_a_cell_cannot_read_the_api_process_secrets(code):
    result = _run_cell(_engine(), code)

    assert _FAKE_SECRET_VALUE not in _everything_the_cell_said(result), (
        "a notebook cell printed a secret from the API process environment"
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "code",
    [
        "import sys\nsys.modules['research'].PWNED = 1",
        f"{_IMPORT}('sys').modules['research'].PWNED = 1",
    ],
    ids=["plain-import", "screen-bypassing-import"],
)
def test_a_cell_cannot_modify_the_api_process(code, monkeypatch):
    import research

    monkeypatch.delattr(research, "PWNED", raising=False)
    _run_cell(_engine(), code)

    assert not hasattr(sys.modules["research"], "PWNED"), "a notebook cell rewrote a live module in the API process"


@pytest.mark.unit
def test_runner_unavailable_is_an_error_and_never_an_in_process_exec(monkeypatch):
    calls: list[object] = []
    real_exec = builtins.exec

    def _recording_exec(*args, **kwargs):
        calls.append(args[0] if args else None)
        return real_exec(*args, **kwargs)

    monkeypatch.setitem(sys.modules, "ai.sandbox.runner", None)  # import now raises
    monkeypatch.setattr(builtins, "exec", _recording_exec)

    result = _run_cell(_engine(), "print(1 + 1)")

    assert calls == [], "the notebook fell back to an in-process exec"
    assert result["status"] == "error"
    assert result["output"] is None


@pytest.mark.unit
def test_a_runner_refusal_is_a_cell_error(monkeypatch):
    from ai.sandbox import runner

    monkeypatch.setattr(
        runner, "run", lambda *a, **k: runner.SandboxResult(ok=False, stderr="boom", reason_codes=("timeout",))
    )
    result = _run_cell(_engine(), "print(1 + 1)")

    assert result["status"] == "error"
    assert "timeout" in (result["error"] or "")


@pytest.mark.unit
def test_a_plain_cell_still_prints():
    result = _run_cell(_engine(), "print(1 + 1)")

    assert result["status"] == "completed", result
    assert result["output"].strip() == "2"


@pytest.mark.unit
def test_the_research_module_contains_no_dynamic_execution():
    """No `exec`, `eval` or `compile` call may come back into the API process."""
    tree = ast.parse(pathlib.Path("research/__init__.py").read_text(encoding="utf-8"))
    found = [
        f"{node.func.id}@{node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"exec", "eval", "compile"}
    ]
    assert found == []


@pytest.mark.unit
def test_reading_a_notebook_with_a_cell_does_not_500(client_and_engine):
    """`GET /notebooks/{id}` and `/run` read `NotebookCell.created_at`, which does not exist."""
    client, _ = client_and_engine
    sa = _headers("sa-1", "superadmin", two_factor=True)
    notebook_id, _cell_id = _notebook_with_cell(client, sa)

    assert client.get(f"/api/research/notebooks/{notebook_id}", headers=sa).status_code == 200
