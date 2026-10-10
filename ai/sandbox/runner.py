# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Where agent-authored code runs without a route to a real venue.

What this contains
------------------
* A **separate process**, so a crash or a runaway cannot take the API down.
* A **scrubbed environment**. The child inherits an explicit allowlist of
  variables and nothing else. No broker credentials, no model API keys, no JWT
  secret, no database password. This is the boundary that makes "no route to a
  real venue" true: an order cannot be placed without credentials, whatever the
  code does.
* A **disposable working directory**, removed afterwards, so the repository is
  not writable through a relative path.
* **Resource limits** (CPU seconds, address space, file descriptors, no core
  dump) applied in the child before the code is reached.
* A **wall-clock timeout** with a kill, because CPU limits do not stop a
  process that is blocked on I/O.
* A **socket block** installed before the code runs, when ``net=False``.
* The existing static screen from ``security/ai_repair_sandbox`` as a
  pre-filter, so banned imports and syntax errors are refused before a process
  is spawned at all.

What this does NOT contain
--------------------------
Stated plainly, because a sandbox that overstates its isolation is worse than
none -- work gets trusted to it.

* **It is not a kernel-level jail.** There is no namespace, no seccomp filter
  and no container. Code running here is confined by Python-level and rlimit
  measures that determined native code could subvert.
* **The socket block is defence in depth, not a boundary.** It replaces
  ``socket.socket`` in the child interpreter; code that reaches the syscall by
  another route is not stopped by it. The credential scrub is what makes venue
  access impossible, and that is the control to rely on.
* **The filesystem is not read-confined.** The child cannot easily write to the
  repository because its working directory is elsewhere, but it can still read
  what the user running it can read.

Use it for agent-authored strategies and candidate repairs. Do not use it as
the only barrier against hostile native code.
"""

from __future__ import annotations

import functools
import logging
import math
import os
import resource
import subprocess  # nosec B404 - fixed argv, no shell, scrubbed env; see module docstring
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 10.0
DEFAULT_CPU_SECONDS = 5
DEFAULT_ADDRESS_SPACE_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_FDS = 64


@dataclass(frozen=True)
class ResourceProfile:
    """Reviewed execution budget, selected by trusted caller code."""

    timeout_s: float
    cpu_seconds: int
    address_space_bytes: int


RESOURCE_PROFILES = MappingProxyType(
    {
        "standard": ResourceProfile(10.0, 5, 512 * 1024 * 1024),
        "heavy": ResourceProfile(180.0, 120, 2 * 1024 * 1024 * 1024),
    }
)
_NUMERICAL_THREADS = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)

#: The only variables the child inherits. Everything else -- every credential,
#: key, token and password in the parent's environment -- is dropped.
_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TZ")

#: Installed in the child before the candidate code runs.
_PREAMBLE_NO_NET = """
import socket as _socket


class _SandboxBlockedSocket(_socket.socket):
    def __init__(self, *a, **kw):
        raise OSError("sandbox: network access is disabled for this run")


def _sandbox_blocked(*a, **kw):
    raise OSError("sandbox: network access is disabled for this run")


_socket.socket = _SandboxBlockedSocket
_socket.create_connection = _sandbox_blocked
_socket.socketpair = _sandbox_blocked
del _SandboxBlockedSocket, _sandbox_blocked
"""


@dataclass(frozen=True)
class SandboxResult:
    ok: bool
    stdout: str = ""
    stderr: str = ""
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    duration_ms: float = 0.0


#: Upper bound on `run(cpu_seconds=...)`. A caller may ask for more CPU than the
#: default (a strategy dry run imports the backtesting engine, ~3 CPU-seconds by
#: itself) but never an unbounded amount; the wall-clock timeout still applies.
MAX_CPU_SECONDS = 300

#: Upper bound on `run(address_space_bytes=...)`. Measured 2026-10-02: the
#: backtesting engine's native libraries do not load under the 512 MiB
#: default — single-threaded a shared object fails to map, and with a
#: multi-threaded BLAS the child HANGS until the wall-clock kill, which reads as
#: "the strategy timed out". 1 GiB loads in ~2.5 s. The default is unchanged.
MAX_ADDRESS_SPACE_BYTES = 2 * 1024 * 1024 * 1024


def _limits(
    cpu_seconds: int = DEFAULT_CPU_SECONDS,
    address_space: int = DEFAULT_ADDRESS_SPACE_BYTES,
) -> None:
    """Applied in the child, before exec. Never call this in the parent."""
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
    resource.setrlimit(resource.RLIMIT_NOFILE, (DEFAULT_MAX_FDS, DEFAULT_MAX_FDS))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.setsid()


def run(
    code: str,
    *,
    timeout_s: float | None = None,
    profile: str = "standard",
    net: bool = False,
    extra_env: dict[str, str] | None = None,
    prefilter: bool = True,
    cpu_seconds: int | None = None,
    address_space_bytes: int | None = None,
) -> SandboxResult:
    """Execute `code` in a contained child process.

    The default `standard` profile retains the existing 10-second wall budget,
    5 CPU seconds, and 512 MiB address-space limit. Trusted callers may select
    `heavy` for 180 wall seconds, 120 CPU seconds, and 2 GiB address space.
    Explicit individual limits override profile defaults; the existing CPU
    and address-space ceilings still apply. Numerical libraries receive one
    thread per heavy job to avoid uncontrolled BLAS/OpenMP oversubscription.

    Profiles do not create a persistent worker or add host hardware. Large
    training, GPU work, and jobs exceeding these budgets need a separately
    provisioned worker. Profile selection must follow caller authorization.

    `cpu_seconds` raises the child's CPU rlimit above `DEFAULT_CPU_SECONDS`
    for work that genuinely needs it, clamped to `MAX_CPU_SECONDS`. Omitted,
    the limit is unchanged. `address_space_bytes` does the same for the
    address-space rlimit, clamped to `MAX_ADDRESS_SPACE_BYTES`. Every other
    containment measure is the same.

    `prefilter=False` skips the static screen and exercises the containment
    layer alone. The containment guarantees must hold WITHOUT the screen -- that
    is what makes them defence in depth rather than a single denylist -- so the
    tests prove them with the screen off. Production callers leave it on.
    """
    started = time.perf_counter()

    budget = RESOURCE_PROFILES.get(profile)
    if budget is None:
        return SandboxResult(
            ok=False,
            stderr="sandbox: unknown resource profile",
            reason_codes=("unknown_resource_profile",),
        )
    wall_limit = budget.timeout_s if timeout_s is None else timeout_s
    try:
        if isinstance(wall_limit, bool) or not math.isfinite(wall_limit) or wall_limit <= 0:
            raise ValueError("invalid timeout")
        cpu_limit = max(
            1,
            min(
                budget.cpu_seconds if cpu_seconds is None else int(cpu_seconds),
                MAX_CPU_SECONDS,
            ),
        )
        as_limit = max(
            64 * 1024 * 1024,
            min(
                budget.address_space_bytes if address_space_bytes is None else int(address_space_bytes),
                MAX_ADDRESS_SPACE_BYTES,
            ),
        )
    except (TypeError, ValueError, OverflowError):
        return SandboxResult(
            ok=False,
            stderr="sandbox: invalid resource limits",
            reason_codes=("invalid_resource_limits",),
        )

    # Pre-filter first: refuse before spawning anything at all.
    if prefilter:
        try:
            from security.ai_repair_sandbox import validate_repair_source

            screened = validate_repair_source(code)
            if not screened.accepted:
                return SandboxResult(
                    ok=False,
                    stderr="static screen refused the candidate",
                    reason_codes=tuple(screened.reason_codes),
                    duration_ms=(time.perf_counter() - started) * 1000,
                )
        except ImportError:  # the pre-filter is optional, the containment is not
            logger.warning("ai.sandbox: static pre-filter unavailable; continuing with containment only")

    env = {name: os.environ[name] for name in _ENV_ALLOWLIST if name in os.environ}
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # This marker only authorizes code paths explicitly designed for the
    # disposable, network-disabled sandbox; it must never be present in the
    # trading process environment.
    env["HOPEFX_SANDBOX"] = "1"
    env.update(extra_env or {})
    if profile == "heavy":
        # A bounded process should not create one BLAS worker per host CPU.
        # Apply after extra_env so callers cannot silently oversubscribe it.
        env.update(dict.fromkeys(_NUMERICAL_THREADS, "1"))

    body = code if net else _PREAMBLE_NO_NET + "\n" + code

    with tempfile.TemporaryDirectory(prefix="hopefx-sandbox-") as workdir:
        script = Path(workdir) / "candidate.py"
        script.write_text(body, encoding="utf-8")
        try:
            completed = subprocess.run(  # nosec B603 - fixed argv, no shell
                [sys.executable, "-I", "-B", str(script)],
                cwd=workdir,
                env=env,
                capture_output=True,
                text=True,
                timeout=wall_limit,
                check=False,
                preexec_fn=functools.partial(_limits, cpu_limit, as_limit),
            )
        except subprocess.TimeoutExpired as exc:
            return SandboxResult(
                ok=False,
                stdout=_text(exc.stdout),
                stderr="sandbox: wall-clock timeout",
                reason_codes=("timeout",),
                duration_ms=(time.perf_counter() - started) * 1000,
            )

    duration_ms = (time.perf_counter() - started) * 1000
    if completed.returncode != 0:
        return SandboxResult(
            ok=False,
            stdout=completed.stdout,
            stderr=completed.stderr,
            reason_codes=("nonzero_exit",),
            duration_ms=duration_ms,
        )
    return SandboxResult(
        ok=True,
        stdout=completed.stdout,
        stderr=completed.stderr,
        duration_ms=duration_ms,
    )


def _text(value: bytes | str | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


__all__ = [
    "DEFAULT_TIMEOUT_S",
    "MAX_ADDRESS_SPACE_BYTES",
    "MAX_CPU_SECONDS",
    "SandboxResult",
    "run",
]
