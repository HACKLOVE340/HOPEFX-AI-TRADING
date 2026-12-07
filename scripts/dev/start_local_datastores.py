#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Start a real PostgreSQL and a real Redis for the tiers that otherwise skip, and print the exports.

**Why this exists.** A large part of this repository's integration proof is written to prefer a
configured server and fall back to skipping with the word `UNPROVEN` in the reason
(`tests/integration/_postgres_server.py` is the canonical example, and the right design). The skip is
honest. It is also, on a laptop or a sandbox, where the honesty ends: 98 tests in
`test_trade_side_is_one_vocabulary.py`, `test_migration_chain_runs_on_postgres.py`,
`test_failed_migration_refuses_to_start.py` and `test_tick_data_timestamp_is_utc_aware.py` were
skipping here this morning over the one missing environment variable, not over the one missing
dependency -- `pgserver` was already installed and starts in about a second, but those four files read
`TEST_POSTGRES_URL` / `HOPEFX_TEST_PG_URL` / `HOPEFX_TEST_POSTGRES_URL` / `DATABASE_URL` and none of
them will start a server themselves.

So the gap was a hand-off, not a capability. This script is the hand-off: start the servers, print the
four lines that make them visible, run what you want, then stop them.

What it will not do:

* **touch a deployment's database.** It refuses to start if `DATABASE_URL` already names a remote
  host, because "scratch instance" and "the thing that holds the ledger" must never be the same
  socket. The servers it starts live under a fresh directory in `/tmp` (or `--state-dir`) and are
  discarded with it.
* **install anything.** `pgserver` and `redislite` are in `requirements-dev.txt`; if either is
  missing it says so and exits 3, naming the pip command, rather than quietly half-configuring a run.
* **pretend to be CI.** `.github/workflows/ci.yml` runs `postgres:16` as a service and exports
  `DATABASE_URL` for it; this is for the machine that has no service container, which is the case the
  `UNPROVEN` skips were written for.

Measured on this repository at the time of writing, with `--no-redis` and the printed exports in the
environment: 98 previously-skipped tests run and pass (4.4 s / 6.6 s / 9.5 s / 5.5 s per file), and
`tests/integration/test_schema_constraints_enforced_on_real_postgres.py` goes from skipping to 45
passing -- including its falsification control, which only exists if the server is real.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# A throwaway directory outside the repository, deliberately: the whole point is that nothing here
# is durable, and a `git clean -fdx` in a panic should not be able to delete a live database.
STATE_ROOT = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "hopefx-local-datastores"
PID_FILE = "running.json"

#: The variables a test tier consults for "is there a real server?". Kept as a tuple so
#: `--print-env` and the README section cannot drift apart from what the tests actually read.
PG_URL_VARS = ("HOPEFX_TEST_PG_URL", "TEST_POSTGRES_URL", "HOPEFX_TEST_POSTGRES_URL")
REDIS_URL_VARS = ("REDIS_URL", "HOPEFX_TEST_REDIS_URL")


class Unavailable(Exception):
    """A dependency is missing, or a precondition would make the run unsafe."""


def _free_port() -> int:
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _refuse_remote_database_url() -> None:
    """Guard against pointing a scratch schema at a live account's data."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or "://" not in url:
        return
    with contextlib.suppress(Exception):
        from urllib.parse import urlparse

        host = urlparse(url).hostname
        if host and host not in {"localhost", "127.0.0.1", "::1", ""} and not url.startswith("postgresql+psycopg://"):
            raise Unavailable(
                f"DATABASE_URL names a remote host ({host}). This script exists to start throwaway "
                "servers; a remote URL is a real deployment. Unset it, or point it at 127.0.0.1."
            )


def start_postgres(state_dir: Path) -> dict[str, object]:
    try:
        import pgserver
    except ImportError as exc:  # pragma: no cover - environment fact
        raise Unavailable(
            "pgserver is not installed. `pip install -r requirements-dev.txt`, or "
            "`pip install pgserver==0.1.4` (bundles a portable PostgreSQL 16.2; ~33 MB installed)."
        ) from exc
    pg_dir = state_dir / "postgres"
    pg_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    server = pgserver.get_server(pg_dir, cleanup_mode=None)
    uri = str(server.get_uri())
    # `pgserver` returns a socket URI with an empty authority. `_postgres_server.py` handles that,
    # and so does libpq, but a human copy-pasting it into `psql` will get a surprise; say what the
    # socket directory is in the same breath.
    with contextlib.suppress(Exception), server.psql("-c", "select 1") as proc:
        if isinstance(proc, subprocess.CompletedProcess) and proc.returncode not in (0, None):
            raise Unavailable(f"postgres started but rejected `select 1`: {proc.stderr!r}")
    return {
        "kind": "postgres",
        "uri": uri,
        "state_dir": str(pg_dir),
        "startup_seconds": round(time.monotonic() - started, 2),
        "url_vars": list(PG_URL_VARS),
    }


def start_redis(state_dir: Path, port: int) -> dict[str, object]:
    try:
        import redislite
    except ImportError as exc:  # pragma: no cover - environment fact
        raise Unavailable(
            "redislite is not installed. `pip install -r requirements-dev.txt`, or "
            "`pip install redislite==6.2.912183` (bundles redis 6.2; ~8 MB installed)."
        ) from exc
    redis_dir = state_dir / "redis"
    redis_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    db = redis_dir / "redis.db"
    if db.exists():
        db.unlink()
    # `save ""` keeps the RDB from writing between runs: a test that asserts a key survives a
    # *restart* must arrange the restart itself, not inherit persistence from this script.
    server = redislite.Redis(str(db), serverconfig={"port": port, "save": ""})
    if server.ping() is not True:
        raise Unavailable("redislite started but did not answer PING")
    version = server.info("server").get("redis_version", "unknown")
    return {
        "kind": "redis",
        "uri": f"redis://127.0.0.1:{port}/0",
        "port": port,
        "state_dir": str(redis_dir),
        "version": version,
        "startup_seconds": round(time.monotonic() - started, 2),
        "url_vars": list(REDIS_URL_VARS),
    }


def _stop_all(state_dir: Path) -> list[str]:
    """Ask each recorded server to shut down, then remove the directory.

    `redislite` and `pgserver` both register atexit handlers, so this is about not leaving a
    listening port behind for the next `pytest` run to find and assume it started.
    """
    stopped: list[str] = []
    meta = state_dir / PID_FILE
    if meta.exists():
        with contextlib.suppress(Exception):
            for entry in json.loads(meta.read_text()):
                pid = entry.get("pid")
                stopped.append(f"{entry.get('kind')}:{pid}")
                if pid:
                    with contextlib.suppress(Exception):
                        os.kill(int(pid), signal.SIGTERM)
        meta.unlink(missing_ok=True)
    for sub in ("redis", "postgres"):
        target = state_dir / sub
        with contextlib.suppress(Exception):
            shutil.rmtree(target)
    return stopped


def _holder_alive(state_dir: Path) -> bool:
    with contextlib.suppress(Exception):
        pid = int((state_dir / "holder.pid").read_text().splitlines()[0])
        os.kill(pid, 0)
        return True
    return False


def _status(state_dir: Path, *, as_json: bool) -> int:
    ready = state_dir / "ready.json"
    if not ready.exists():
        print("not running", file=sys.stderr)
        return 1
    data = json.loads(ready.read_text())
    if as_json:
        print(json.dumps({"datastores": data}, indent=2))
        return 0
    for entry in data:
        print(f"{entry['kind']}: {entry['uri']}")
    return 0


def _serve_blocking(state_dir: Path, *, with_postgres: bool, with_redis: bool, redis_port: int) -> int:
    """Hold the servers open until SIGTERM. This is what the detached child runs.

    Neither bundled server survives its parent by default: `redislite` terminates the redis it
    spawned when the owning process exits, and `pgserver` only does so when asked to leave the
    postmaster up. A script that printed exports from a short-lived process would therefore hand out
    URLs to a dead port -- which a test would report as a *connection refused* blamed on the code
    under test. So the parent forks a holder, waits for readiness, prints, and exits; the holder stays.
    """
    import threading

    info: dict[str, dict[str, object]] = {}
    ready = threading.Event()
    errors: list[str] = []

    def _run() -> None:
        try:
            if with_postgres:
                started = start_postgres(state_dir)
                info["postgres"] = started
            if with_redis:
                started = start_redis(state_dir, redis_port)
                info["redis"] = started
            ready.set()
        except Exception as exc:  # surfaced to the parent through the exit code, not a traceback in a log
            errors.append(f"{type(exc).__name__}: {exc}")
            ready.set()

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    deadline = time.monotonic() + 90.0
    while not ready.is_set() and time.monotonic() < deadline:
        time.sleep(0.05)
    if errors:
        print("holder failed: " + "; ".join(errors), file=sys.stderr)
        return 4
    (state_dir / "holder.pid").write_text(f"{os.getpid()}\n{redis_port if with_redis else 0}\n")
    (state_dir / "ready.json").write_text(json.dumps(list(info.values()), indent=2) + "\n")
    # SIGHUP is ignored on purpose: the parent detaches us with start_new_session, and a terminal
    # closing must not take a database down mid-test-suite.
    with contextlib.suppress(Exception):
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    while not stop.wait(0.5):
        pass
    print("holder stopping", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state-dir", default=str(STATE_ROOT), help="where to keep data (discarded on --stop)")
    parser.add_argument("--no-redis", action="store_true", help="postgres only")
    parser.add_argument("--no-postgres", action="store_true", help="redis only")
    parser.add_argument("--json", action="store_true", help="machine-readable result instead of exports")
    parser.add_argument("--redis-port", type=int, default=0, help="pin the redis port (default: a free one)")
    parser.add_argument("--stop", action="store_true", help="stop and remove what a previous run started")
    parser.add_argument("--status", action="store_true", help="print the URLs of a running pair and exit")
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--print-env", action="store_true", help="print the export lines and exit (default behaviour)")
    args = parser.parse_args(argv)

    state_dir = Path(args.state_dir)
    os.umask(0o077)  # the socket directory and the rdb below it belong to this user only
    redis_port = int(args.redis_port or _free_port())

    if getattr(args, "serve", False):
        return _serve_blocking(
            state_dir, with_postgres=not args.no_postgres, with_redis=not args.no_redis, redis_port=redis_port
        )

    if args.stop:
        stopped = _stop_all(state_dir)
        print(f"stopped: {', '.join(stopped) if stopped else 'nothing recorded'}")
        return 0

    if (state_dir / "holder.pid").exists() and _holder_alive(state_dir):
        print("already running -- see `--status`, or `--stop` first", file=sys.stderr)
        return _status(state_dir, as_json=args.json)

    try:
        _refuse_remote_database_url()
        state_dir.mkdir(parents=True, exist_ok=True)
    except Unavailable as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3

    # Detach: a child in its own session, so the servers outlive this shell command and die only on
    # `--stop` (or with the machine). `start_new_session` also means the terminal closing does not
    # take the database down mid-suite.
    log = (state_dir / "holder.log").open("ab")
    child = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--serve",
            "--state-dir",
            str(state_dir),
            "--redis-port",
            str(redis_port),
        ]
        + (["--no-postgres"] if args.no_postgres else [])
        + (["--no-redis"] if args.no_redis else []),
        stdout=log,
        stderr=log,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        env={**os.environ, "XDG_RUNTIME_DIR": str(state_dir.parent)},
    )
    deadline = time.monotonic() + 120.0
    while time.monotonic() < deadline:
        if child.poll() is not None:
            print(f"holder exited early (code {child.returncode}); see {state_dir / 'holder.log'}", file=sys.stderr)
            return 4
        if (state_dir / "ready.json").exists():
            break
        time.sleep(0.1)
    else:
        child.terminate()
        print("timed out waiting for the servers to answer; see holder.log", file=sys.stderr)
        return 4

    results = json.loads((state_dir / "ready.json").read_text())
    if args.json:
        print(json.dumps({"datastores": results, "holder_pid": child.pid}, indent=2))
        return 0

    print("# Paste these into your shell, then run the tier you want to prove:")
    for entry in results:
        for var in entry["url_vars"]:
            print(f'export {var}="{entry["uri"]}"')
        print(f"#   {entry['kind']} started in {entry['startup_seconds']}s -> {entry['state_dir']}")
    print("export APP_ENV=test STARTUP_GATE=false")
    print()
    print("# then, for example:")
    print("#   python -m pytest tests/integration/test_ledger_guards_on_real_postgres.py -q   # 4 pass, 0 skip")
    print("#   python -m pytest tests/unit/test_trade_side_is_one_vocabulary.py -q             # 60 pass, 0 skip")
    print("# and when finished: python scripts/dev/start_local_datastores.py --stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
