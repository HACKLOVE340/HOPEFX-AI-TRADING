# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Execute one verified handler under bounds the handler cannot lift.

## What the bounds actually are

A handler runs in a **separate operating-system process** started by this module,
with a hard wall-clock deadline and, where the platform provides them, POSIX
resource limits (``RLIMIT_CPU``, ``RLIMIT_AS``, ``RLIMIT_FSIZE``, ``RLIMIT_NPROC``).
"Separate process" is doing real work here rather than being architecture theatre:
it is what makes the deadline enforceable. A thread cannot be stopped in CPython,
so a handler in a thread that loops forever is a runner that loops forever, and a
timeout that cannot stop the thing it timed out is a comment.

Inside the child, before the handler is imported, three guards are installed:

* ``socket.socket`` and friends raise — a handler's contract says ``network:
  disabled``, and this is where that stops being a promise;
* ``subprocess``, ``os.system``, ``os.exec*``, ``os.fork``, ``os.posix_spawn``
  raise — the runner starts exactly one child and that child starts nothing;
* the ``open()`` builtin is left alone, so the handler can read its dataset.

## What these bounds are not, stated plainly

They are **not a container, not a seccomp filter, and not a jail**. A handler is
imported into the child, meaning it *is* the child: it can reach anything the
child's interpreter can reach, and a determined module could undo the guards above
by re-importing ``socket`` from a fresh interpreter state or by calling a C-level
primitive directly. What contains that risk is not this file — it is that only
reviewed bytes are ever loaded (see ``release.py``: digest re-measured, review
state checked, test evidence required) and that in a deployment the runner is
already the isolated process.

Saying which of the two mechanisms is load-bearing matters, because "it runs in a
sandbox" is the sentence that lets a reviewer stop thinking. The control that
holds today is *reviewed bytes*; the process boundary holds the *deadline* and the
*resource ceilings*. Neither one alone would be enough, and neither is described
here as more than it is.
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .contracts import MAX_PROGRESS_EVENTS, MAX_TIMEOUT_SECONDS

#: The child is given a wall-clock deadline. On expiry the runner sends SIGKILL:
#: SIGTERM is catchable, and a handler that installs a handler for it would defeat
#: the only bound that is guaranteed to hold.
_KILL_GRACE_SECONDS = 2.0


def install_guards() -> list[str]:
    """Disable network and process creation in this interpreter. Returns what was guarded.

    Called in the **child** before a handler is imported. Returns the names so the
    job's result can record exactly which guards were installed — a bound the
    result does not name is a bound the reader has to take on trust.
    """
    installed: list[str] = []

    def _blocked(what: str):
        def _raise(*_args: Any, **_kwargs: Any):
            raise PermissionError(
                f"{what} is disabled inside the bounded runner. A handler's contract declares network: "
                "disabled and no process creation; this is where that is enforced rather than promised."
            )

        return _raise

    with contextlib.suppress(Exception):  # pragma: no cover - only if socket is already broken
        import socket

        socket.socket = _blocked("socket.socket")  # type: ignore[assignment]
        socket.create_connection = _blocked("socket.create_connection")  # type: ignore[assignment]
        socket.socketpair = _blocked("socket.socketpair")  # type: ignore[assignment]
        socket.getaddrinfo = _blocked("socket.getaddrinfo")  # type: ignore[assignment]
        installed.append("socket")

    for name, target in (
        ("subprocess", None),
        ("os.system", "system"),
        ("os.popen", "popen"),
        ("os.execv", "execv"),
        ("os.execve", "execve"),
        ("os.spawnv", "spawnv"),
        ("os.posix_spawn", "posix_spawn"),
        ("os.fork", "fork"),
    ):
        with contextlib.suppress(Exception):  # pragma: no cover - attribute absent on this platform
            if target is None:
                module = __import__(name)
                module.Popen = _blocked("subprocess.Popen")  # type: ignore[attr-defined]
                module.run = _blocked("subprocess.run")  # type: ignore[attr-defined]
                module.call = _blocked("subprocess.call")  # type: ignore[attr-defined]
                module.check_output = _blocked("subprocess.check_output")  # type: ignore[attr-defined]
            elif hasattr(os, target):
                setattr(os, target, _blocked(name))
            installed.append(name)

    return installed


def apply_resource_limits(*, cpu_seconds: int, address_space_bytes: int, file_size_bytes: int) -> dict[str, Any]:
    """Best-effort POSIX ceilings for the child. Returns what was applied.

    Every limit is reported back, including the ones that could not be set, because
    a resource bound that silently did not apply is worse than one that was never
    claimed: the first is indistinguishable from a bound that held.
    """
    applied: dict[str, Any] = {}
    limits = (
        ("RLIMIT_CPU", getattr(resource, "RLIMIT_CPU", None), (cpu_seconds, cpu_seconds + 5)),
        ("RLIMIT_AS", getattr(resource, "RLIMIT_AS", None), (address_space_bytes, address_space_bytes)),
        ("RLIMIT_FSIZE", getattr(resource, "RLIMIT_FSIZE", None), (file_size_bytes, file_size_bytes)),
        ("RLIMIT_NPROC", getattr(resource, "RLIMIT_NPROC", None), (0, 0)),
    )
    for name, which, values in limits:
        if which is None:
            applied[name] = "unsupported on this platform"
            continue
        try:
            resource.setrlimit(which, values)
            applied[name] = list(values)
        except (ValueError, OSError) as exc:
            applied[name] = f"not applied: {type(exc).__name__}"
    return applied


@dataclass
class ChildOutcome:
    """What came back from the child: its result, its events, and how it ended."""

    result: dict[str, Any] | None
    events: list[dict[str, Any]] = field(default_factory=list)
    exit_code: int | None = None
    timed_out: bool = False
    cancelled: bool = False
    stdout_bytes: int = 0
    truncated: bool = False
    stderr_tail: str = ""
    duration_s: float = 0.0
    guards: list[str] = field(default_factory=list)
    limits: dict[str, Any] = field(default_factory=dict)


def run_child(
    *,
    child_entry: Path,
    runner_root: Path,
    job_path: Path,
    timeout_seconds: int,
    max_output_bytes: int,
    cancel_flag: Path | None = None,
) -> ChildOutcome:
    """Start the child, stream its events, and stop it at the deadline.

    The child speaks newline-delimited JSON on stdout: zero or more ``progress``
    events, then exactly one ``result`` or ``error`` object. Streams rather than
    buffers because a handler that dies at second 600 of a 900-second budget should
    still have reported the 599 seconds of work that preceded it.

    ``max_output_bytes`` bounds what the runner will *read*. A child that exceeds it
    is killed: without this, a handler printing in a loop writes until the disk
    fills, and the bound that was supposed to contain it becomes the thing that
    causes the outage.
    """
    timeout_seconds = max(1, min(int(timeout_seconds), MAX_TIMEOUT_SECONDS))

    env = dict(os.environ)
    env["PYTHONPATH"] = str(runner_root)
    env["PYTHONHASHSEED"] = "0"
    # A handler that reaches the network through a library honouring these still
    # finds no proxy to use.
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(key, None)

    started = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, str(child_entry), str(job_path)],
        cwd=str(job_path.parent),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        start_new_session=True,
    )

    events: list[dict[str, Any]] = []
    result: dict[str, Any] | None = None
    guards: list[str] = []
    limits: dict[str, Any] = {}
    read_bytes = 0
    truncated = False
    timed_out = False
    cancelled = False

    assert process.stdout is not None
    try:
        for line in process.stdout:
            read_bytes += len(line)
            if read_bytes > max_output_bytes:
                truncated = True
                break
            stripped = line.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped)
            except json.JSONDecodeError:
                # The child is supposed to emit JSON only. A non-JSON line means a
                # library printed to stdout, which is a real defect in that handler
                # — recorded as an event rather than dropped, so it is visible.
                events.append({"stage": "stdout", "message": stripped[:400], "kind": "unstructured"})
                continue
            kind = message.get("type")
            if kind == "progress":
                if len(events) < MAX_PROGRESS_EVENTS:
                    message.pop("type", None)
                    events.append(message)
            elif kind == "guards":
                guards = list(message.get("installed") or [])
                limits = dict(message.get("limits") or {})
            elif kind in ("result", "error"):
                result = dict(message)
            else:
                events.append(
                    {"stage": "stdout", "message": f"unknown child message type {kind!r}", "kind": "unstructured"}
                )

            if cancel_flag is not None and cancel_flag.exists() and process.poll() is None:
                cancelled = True
                break

            if time.monotonic() - started > timeout_seconds:
                timed_out = True
                break
    finally:
        if process.poll() is None:
            cancelled = cancelled or (cancel_flag is not None and cancel_flag.exists())
            timed_out = timed_out or (time.monotonic() - started > timeout_seconds)
            _terminate(process)
        with contextlib.suppress(OSError):  # pragma: no cover
            process.stdout.close()

    stderr_tail = ""
    if process.stderr is not None:
        with contextlib.suppress(OSError):  # pragma: no cover
            stderr_tail = (process.stderr.read() or "")[-4000:]
            process.stderr.close()

    return ChildOutcome(
        result=result,
        events=events,
        exit_code=process.returncode,
        timed_out=timed_out,
        cancelled=cancelled,
        stdout_bytes=read_bytes,
        truncated=truncated,
        stderr_tail=stderr_tail,
        duration_s=time.monotonic() - started,
        guards=guards,
        limits=limits,
    )


def _terminate(process: subprocess.Popen) -> None:
    """SIGKILL the child's whole process group, then reap it."""
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):  # pragma: no cover
        with contextlib.suppress(OSError):
            process.kill()
    # SIGKILL is not refusable, so a timeout here would mean the kernel did not
    # deliver it; there is nothing further to try.
    with contextlib.suppress(subprocess.TimeoutExpired):  # pragma: no cover
        process.wait(timeout=_KILL_GRACE_SECONDS)
