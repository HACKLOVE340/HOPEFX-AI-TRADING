# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A Redis **protocol** stand-in, for environments where no server binary exists.

`tests/conftest.py` sweeps Redis between tests and refuses to run against a
stand-in: a test that reads through `cache/redis_client.py` must exercise the
real protocol, or it is measuring the fallback rather than the cache. This
repository has already been burned by the other direction — F-50 is a fallback
that makes "not connected" and "connected and empty" indistinguishable — so the
sweeper is deliberately strict and it is right to be.

The strictness only works if a protocol-speaking server is *available*. On the
audit host there is no `redis-server` binary and no image to pull, which left
eleven integration tests unrunnable. `fakeredis>=2.39` ships `TcpFakeServer`,
which speaks the protocol over a socket. That is not the same claim as "Redis is
installed": it is an emulated server, and every result that depends on it must
name it. This script exists so that the capability is reproducible from the
tree rather than reconstructed from a chat log.

**What it is not.** It is not a deployment dependency, nothing in the
application or the test suite imports it, and it is never started by the
platform. It binds `127.0.0.1` only — deliberately, matching the repository's
rule that an unauthenticated datastore port is never exposed beyond loopback.
Start it by hand, run the tests that need it, stop it:

    .venv/bin/python audit-2026-10/redis_protocol_standin.py &
    .venv/bin/python -m pytest tests/integration/test_record_routes_resolve.py -q

The command it replaces, on a host that has the real thing:

    redis-server --port 6379

**Standing caveat, so it cannot be forgotten:** results measured against this
stand-in are labelled `fakeredis TcpFakeServer`, never "Redis". Where a finding's
weight depends on real Redis semantics — eviction, persistence across restarts,
pub/sub ordering under load — this stand-in cannot support the claim, and the
finding stays unverified rather than becoming verified by emulation.

**`--requirepass` exists because a passwordless stand-in is not a stand-in for a
configured deployment.** A generated development `.env` carries a random
`REDIS_PASSWORD` — correct for the deployment, and it made every Redis-backed
control in the running platform fail closed with "invalid username-password pair
or user is disabled" while nothing was wrong with any of them: the emulated
server refused `AUTH`, so the deployment's own credentials looked invalid. An
emulation that cannot accept the credentials the deployment holds makes the
fail-closed behaviour it triggers indistinguishable from a real fault, which is
the same category of error as a fallback that hides an outage. Pass the
deployment's password and the stand-in enforces exactly it:

    .venv/bin/python audit-2026-10/redis_protocol_standin.py \
        --requirepass "$(grep -m1 "^REDIS_PASSWORD" .env | cut -d= -f2-)"

With no `--requirepass` and no `REDIS_PASSWORD` in the environment it serves
unauthenticated, as it always did; with one it refuses a wrong password with
`WRONGPASS`, exactly as a real server would. It still binds loopback only.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys

DEFAULT_PORT = 6379
DEFAULT_HOST = "127.0.0.1"


def _require_fakeredis() -> object:
    try:
        # Imported here, not at module scope: the ImportError is the message.
        import fakeredis
    except ImportError as exc:  # pragma: no cover - depends on the environment
        print(
            "fakeredis is not installed, so there is no protocol stand-in to serve.\n"
            "It is in requirements-dev.txt; the bootstrap script checks for it.\n"
            f"({type(exc).__name__}: {exc})",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc
    if not hasattr(fakeredis, "TcpFakeServer"):  # pragma: no cover - version guard
        print(
            "This fakeredis has no TcpFakeServer — it cannot serve the protocol over a "
            "socket, so the integration tests stay unrunnable here.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return fakeredis


def _port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def build_server(host: str, port: int, requirepass: str = "") -> object:
    """Construct the stand-in server, enforcing ``requirepass`` when one is given.

    Split out of ``main`` so a control can exercise the credential behaviour on a
    private port without touching the one the deployment talks to: the password
    handling is the part that was wrong, and a test that cannot start the server
    cannot fail for that reason.
    """
    fakeredis = _require_fakeredis()
    server = fakeredis.TcpFakeServer((host, port))
    # fakeredis checks AUTH against `requirepass` in the server's config dict,
    # which covers the RESP2 `AUTH` command — but redis-py >= 8 handshakes
    # with `HELLO 3 AUTH default <pw>`, and fakeredis's HELLO handler calls the
    # password check and ignores its verdict, so a wrong or absent password
    # passed the handshake silently. A credential check that accepts
    # everything is not a credential check: wrap HELLO and enforce the
    # window ourselves. Installed for BOTH configurations: with a requirepass
    # the credential must match; without one, a client presenting a password
    # is refused — a credential configured on one side and not the other is
    # the incident this stand-in exists to reproduce, not a state to wave
    # through.
    from fakeredis._commands import SimpleError  # noqa: PLC0415 — audit tool, lazy import deliberate
    from fakeredis._msgs import AUTH_FAILURE  # noqa: PLC0415
    from fakeredis.commands_mixins import connection_mixin as _conn_mixin  # noqa: PLC0415

    _real_hello = _conn_mixin.ConnectionCommandsMixin.hello
    _required = requirepass.encode() if requirepass else None

    def _enforcing_hello(self, *args: bytes, **kwargs):
        for i in range(1, len(args) - 2):
            if args[i] == b"AUTH":
                user, password = args[i + 1], args[i + 2]
                if user in (None, b"default"):
                    ok = _required is not None and password == _required
                else:
                    ok = _required is not None and bool(self._server.acl.get_user_acl(user).check_password(password))
                if not ok:
                    raise SimpleError(AUTH_FAILURE)
                break
        return _real_hello(self, *args, **kwargs)

    _conn_mixin.ConnectionCommandsMixin.hello = _enforcing_hello
    if requirepass:
        server.fake_server.config[b"requirepass"] = requirepass.encode()
    return server


def build_parser() -> argparse.ArgumentParser:
    """The command line, split out so its defaults can be asserted, not assumed."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=DEFAULT_HOST, help="always loopback; not configurable upward")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--requirepass",
        default=os.environ.get("REDIS_PASSWORD", ""),
        help="password clients must AUTH with; defaults to $REDIS_PASSWORD, empty means unauthenticated",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report whether the port is free and fakeredis can serve, then exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        print(
            "Refused: this stand-in is unauthenticated and serves whoever can reach the port. "
            f"Loopback only, not {args.host!r}.",
            file=sys.stderr,
        )
        return 2

    fakeredis = _require_fakeredis()
    free = _port_is_free(args.host, args.port)
    if args.check:
        state = "free" if free else "already in use — something is listening"
        print(f"fakeredis {getattr(fakeredis, '__version__', 'unknown')} can serve; port {args.port} is {state}")
        return 0 if free else 1
    if not free:
        print(
            f"Port {args.port} is already in use. If a real redis-server is listening, use it — a "
            "protocol-accurate server beats an emulation. Otherwise stop the process that holds it.",
            file=sys.stderr,
        )
        return 1

    server = build_server(args.host, args.port, requirepass=args.requirepass)
    auth = "password required (AUTH as the deployment does)" if args.requirepass else "unauthenticated"
    print(
        f"fakeredis TcpFakeServer {getattr(fakeredis, '__version__', 'unknown')} serving the Redis "
        f"protocol on {args.host}:{args.port} — an EMULATED server, not redis-server, {auth}. "
        "Results that depend on it must say so. Ctrl-C to stop.",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
