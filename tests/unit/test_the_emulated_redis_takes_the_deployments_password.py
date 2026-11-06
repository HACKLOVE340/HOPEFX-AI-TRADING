# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_the_emulated_redis_takes_the_deployments_password.py
====================================================================
The stand-in must accept the credentials the deployment actually holds.

The 2026-10-13 recycle exposed this the hard way. `scripts/bootstrap_dev.py`
generates a development `.env` with a random `REDIS_PASSWORD` — correct for the
deployment — and `audit-2026-10/redis_protocol_standin.py`, started the way the
bootstrap script documented it, had no password configured. So every
Redis-backed control in the running platform failed closed with

    invalid username-password pair or user is disabled

while nothing was wrong with any of them: the emulated server was answering
`AUTH <the deployment's own password>` with WRONGPASS. An emulation that cannot
accept the deployment's credentials makes the fail-closed behaviour it triggers
indistinguishable from a real fault — the same category of error as a fallback
that hides an outage — and it cost a session to diagnose.

What this file pins, in the order it was measured:

* **the right password is accepted** — the deployment's own AUTH succeeds;
* **a wrong password is refused** — so the stand-in is a credential check and not
  a rubber stamp;
* **without the password, the deployment's own client is refused** — the root
  cause of the incident, kept reproducible rather than described;
* **and the divergence is stated rather than assumed away**: fakeredis checks a
  password *when one is presented* but still serves clients that never
  authenticate, unlike a real `redis-server` with `requirepass` set. That is a
  limitation of the emulation, so it is asserted here with its consequence —
  this stand-in can never be cited for a claim that an unauthenticated client is
  refused — rather than left for someone to discover;
* **`--requirepass` defaults to `$REDIS_PASSWORD`**, so the recipe need not copy a
  secret onto a command line where `ps` would show it;
* **the loopback guard is intact** — the password work must not have loosened the
  property that keeps an unauthenticated emulated store off the network.

The server runs on a private loopback port inside the test; the deployment's own
port is never touched.
"""

from __future__ import annotations

import importlib.util
import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
STANDIN = ROOT / "audit-2026-10" / "redis_protocol_standin.py"

PASSWORD = "a-development-redis-password"


def _load_standin() -> Any:
    spec = importlib.util.spec_from_file_location("_redis_protocol_standin_under_test", STANDIN)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _serve(requirepass: str) -> Iterator[int]:
    module = _load_standin()
    port = _free_port()
    server = module.build_server("127.0.0.1", port, requirepass=requirepass)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _client(port: int, password: str | None = None) -> Any:
    import redis

    kwargs: dict[str, Any] = {"socket_connect_timeout": 3, "socket_timeout": 3}
    if password is not None:
        kwargs["password"] = password
    return redis.Redis(host="127.0.0.1", port=port, **kwargs)


@pytest.fixture()
def secured_standin() -> Iterator[int]:
    yield from _serve(PASSWORD)


@pytest.fixture()
def open_standin() -> Iterator[int]:
    yield from _serve("")


def test_the_deployments_own_password_is_accepted(secured_standin: int) -> None:
    """The regression that started this: AUTH with the generated `.env` value must work."""
    assert _client(secured_standin, PASSWORD).ping() is True


def test_a_wrong_password_is_refused(secured_standin: int) -> None:
    """A credential check that accepts everything is not a credential check."""
    import redis

    with pytest.raises(redis.AuthenticationError):
        _client(secured_standin, "not-the-deployment-password").ping()


def test_without_the_password_the_deployments_own_client_is_refused(open_standin: int) -> None:
    """The incident, reproduced: a password configured on one side and not the other.

    This is why `bootstrap.sh` starts the stand-in with the deployment's own
    `REDIS_PASSWORD`, and why the fix was to teach the stand-in the password
    rather than to strip the password out of the generated `.env`.
    """
    import redis

    with pytest.raises(redis.AuthenticationError):
        _client(open_standin, PASSWORD).ping()


def test_an_unauthenticated_client_is_still_served_and_that_is_a_stated_limit(secured_standin: int) -> None:
    """The divergence, asserted with its consequence instead of being assumed away.

    fakeredis validates a password when one is presented and does not require
    authentication before other commands — measured here, against this build. A
    real `redis-server` with `requirepass` set refuses the client below. So a
    claim of the form "an unauthenticated client cannot reach this store" has to
    be made against a real server; the emulation cannot support it, and this test
    is where that stays true.
    """
    assert _client(secured_standin).ping() is True


def test_the_requirepass_default_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A default on a command line is a secret on a command line; this one need not be."""
    monkeypatch.setenv("REDIS_PASSWORD", PASSWORD)
    parsed = _load_standin().build_parser().parse_args([])
    assert parsed.requirepass == PASSWORD

    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    assert _load_standin().build_parser().parse_args([]).requirepass == ""

    # An explicit flag wins, so a run can point at a differently-configured server.
    assert _load_standin().build_parser().parse_args(["--requirepass", "other"]).requirepass == "other"


def test_the_standin_still_refuses_to_bind_anything_but_loopback() -> None:
    """The property that keeps an unauthenticated emulated store off the network."""
    module = _load_standin()
    assert module.main(["--host", "0.0.0.0", "--port", str(_free_port())]) == 2
    with pytest.raises(SystemExit) as refusal:
        module.main(["--help"])
    assert refusal.value.code == 0
