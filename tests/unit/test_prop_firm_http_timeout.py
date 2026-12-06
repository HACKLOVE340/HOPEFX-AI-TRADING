# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Prop-firm HTTP calls must not be able to hang.

Measured before the fix, by parsing both files: 24 HTTP call sites on a session, 7 of
them passing their own `timeout=` and 17 passing none — and neither
`aiohttp.ClientSession()` was built with one. aiohttp's default in that shape is
`ClientTimeout(total=None)`, i.e. no ceiling at all. These tests hold the line, and the
hang test proves the ceiling is real by talking to a socket that never answers.
"""

from __future__ import annotations

import ast
import asyncio
import socket
import threading
from pathlib import Path

import pytest
from aiohttp import ClientTimeout, ServerTimeoutError

from brokers.prop_firms import all_brokers as ab
from brokers.prop_firms import ftmo as ft

pytestmark = pytest.mark.unit

FILES = ["brokers/prop_firms/all_brokers.py", "brokers/prop_firms/ftmo.py"]


def _repo_file(rel: str) -> Path:
    return Path(__file__).resolve().parents[2] / rel


def _session_constructions(rel: str) -> list:
    """Every `aiohttp.ClientSession(...)` call node in the file, found by parsing.

    Deliberately AST, not a substring search: the first version of this test grepped for
    `aiohttp.ClientSession()` and failed on the explanatory comment above the fix,
    because prose quoting the bug is not the bug. A gate that can be tripped by a
    sentence is a gate that gets weakened the first time it annoys someone.
    """
    import ast

    tree = ast.parse(_repo_file(rel).read_text())
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "ClientSession":
            found.append(node)
    return found


@pytest.mark.parametrize("rel", FILES)
def test_no_session_is_built_without_a_timeout(rel: str) -> None:
    calls = _session_constructions(rel)
    assert calls, f"{rel} is expected to build a ClientSession — did the file move?"
    naked = [c for c in calls if not any(k.arg == "timeout" for k in c.keywords)]
    assert not naked, (
        f"{rel}: {len(naked)} ClientSession construction(s) with no timeout= at "
        f"line(s) {[c.lineno for c in naked]} — build them through _client_session()"
    )


@pytest.mark.parametrize("mod", [ab, ft])
def test_default_timeout_is_finite_and_sane(mod) -> None:
    assert mod._REQUEST_TIMEOUT_S > 0
    assert mod._REQUEST_TIMEOUT_S <= 120, "longer than a request timeout and it is not a timeout"
    assert 0 < mod._CONNECT_TIMEOUT_S <= mod._REQUEST_TIMEOUT_S


@pytest.mark.parametrize("mod", [ab, ft])
async def test_session_carries_the_timeout(mod) -> None:
    session = mod._client_session()
    try:
        assert isinstance(session.timeout, ClientTimeout)
        assert session.timeout.total == mod._REQUEST_TIMEOUT_S
        assert session.timeout.connect == mod._CONNECT_TIMEOUT_S
    finally:
        await session.close()


@pytest.mark.parametrize("mod", [ab, ft])
async def test_a_caller_that_names_a_timeout_wins(mod) -> None:
    """A bulk endpoint that needs longer must not be capped by the default."""
    session = mod._client_session(timeout=ClientTimeout(total=90))
    try:
        assert session.timeout.total == 90
    finally:
        await session.close()


class _BlackHoleServer:
    """Accepts the connection and then says nothing — the hung-venue case."""

    def __init__(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(5)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            t = threading.Thread(target=self._hold, args=(conn,), daemon=True)
            t.start()
            self._threads.append(t)

    @staticmethod
    def _hold(conn: socket.socket) -> None:
        # Read the request so the client's write completes, then never write back.
        conn.settimeout(30)
        try:
            conn.recv(65535)
        except OSError:
            pass
        threading.Event().wait(30)
        conn.close()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass


@pytest.mark.parametrize("mod", [ab, ft])
async def test_a_hung_venue_times_out_instead_of_blocking_forever(mod, monkeypatch) -> None:
    """The behaviour that matters: the request *ends*, so the caller's error path runs.

    Without the session timeout this test does not fail fast — it hangs, which is
    precisely the production failure: an order POST that never returns never reaches
    the `logger.error(...); raise` that wraps it, and the trader is left with no answer
    about whether the venue took the trade.
    """
    monkeypatch.setattr(mod, "_REQUEST_TIMEOUT_S", 1.0, raising=True)
    monkeypatch.setattr(mod, "_CONNECT_TIMEOUT_S", 1.0, raising=True)

    server = _BlackHoleServer()
    thread = threading.Thread(target=server.serve, daemon=True)
    thread.start()
    try:
        async with mod._client_session() as session:
            with pytest.raises((ServerTimeoutError, asyncio.TimeoutError, TimeoutError)):
                await session.get(f"http://127.0.0.1:{server.port}/v1/anything")
    finally:
        server.stop()


def _literal_timeouts(src: str) -> list[int]:
    """Lines with `aiohttp.ClientTimeout(total=<number>)` written at a call site."""
    bad: list[int] = []
    for node in ast.walk(ast.parse(src)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "ClientTimeout":
            continue
        for kw in node.keywords:
            if kw.arg == "total" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, (int, float)):
                bad.append(node.lineno)
    return bad


@pytest.mark.parametrize("rel", FILES)
def test_no_call_site_reintroduces_a_hard_ceiling(rel: str) -> None:
    """The session default is only a ceiling if nothing overrides it with a literal.

    Seven request sites read `timeout=aiohttp.ClientTimeout(total=30)`. Behaviourally
    that looks safe — 30 s is a bound — and it is exactly how a knob becomes a lie:
    `PROP_FIRM_HTTP_TIMEOUT_S` governs the session and silently not those calls, so
    "raise the ceiling for this bulk endpoint" half-applies. They name the module
    constant now, which is the same value by default and tunable in one place.
    """
    src = _repo_file(rel).read_text()
    offenders = _literal_timeouts(src)
    assert not offenders, f"{rel}: hard-coded ClientTimeout totals at lines {offenders}"


# The original defect, embedded so the proof does not depend on git history:
# `git show HEAD:<file>` stopped containing it the moment the fix was committed.
_ORIGINAL_DEFECT_SRC = """\
import aiohttp

_REQUEST_TIMEOUT_S = 30.0


async def place_order(session, url, payload):
    async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        return await resp.json()


async def get_account(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=12.5)) as resp:
        return await resp.json()


async def get_positions(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=_REQUEST_TIMEOUT_S)) as resp:
        return await resp.json()
"""


def test_the_ceiling_rule_would_have_caught_the_original_defect() -> None:
    """The rule that bans literal ceilings flags the original shape, and only that shape."""
    # Lines 7 and 12 write a literal total; line 17 names the module constant (the fix).
    assert _literal_timeouts(_ORIGINAL_DEFECT_SRC) == [7, 12], "the rule cannot see a defect it was written for"


@pytest.mark.parametrize("rel", FILES)
def test_broker_context_managers_use_the_helper(rel: str) -> None:
    """`__aenter__` is the only place these clients build a session — cover it by name."""
    src = _repo_file(rel).read_text()
    enter_body = src[src.index("async def __aenter__") :]
    assert "_client_session()" in enter_body[:200], f"{rel}.__aenter__ must use _client_session()"
