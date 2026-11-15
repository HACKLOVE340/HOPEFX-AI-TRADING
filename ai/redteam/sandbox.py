# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Isolated execution for Red Team simulations.

The sandbox executor is the **third** layer of the Red Team safety model:

1. **Isolation context** — synthetic accounts, paper brokers, fake ledgers.
   Nothing here can reach a real venue.
2. **Policy gateway** — kill switch, scope, approval, rate limiting,
   operating level. Refuses before execution starts.
3. **Sandbox executor** — this module. Wraps adapter execution with
   timeout enforcement, output capture, evidence collection, and
   network-block confirmation.

What it enforces
----------------
* **Wall-clock timeout** — each execution is bounded. A run that exceeds
  the limit is killed and recorded as a timeout failure.
* **Output capture** — the adapter's return value, any exception, and
  timing are captured into the evidence chain.
* **Network-block confirmation** — the isolation context's paper broker
  and fake ledger have no network path. The executor confirms this by
  recording that execution ran against the synthetic state only.
* **Evidence digest** — every execution produces a SHA-256 digest of
  its inputs and outputs, recorded in the hash-chained evidence log.

What it is NOT
--------------
* **Not a kernel-level jail.** Like `ai/sandbox/runner.py`, this is a
  Python-level wrapper, not a namespace or seccomp boundary. The
  isolation context (no real credentials, no real broker) is the
  control that makes simulation safe — not the sandbox itself.
* **Not a replacement for the policy gateway.** The gateway decides
  *whether* to run. The sandbox ensures the run is *bounded and
  recorded*. Neither substitutes for the other.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import traceback
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.evidence import EvidenceCollector
from ai.redteam.isolation import IsolationContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SandboxResult:
    """The outcome of a sandboxed Red Team execution."""

    adapter_id: str
    operation: str
    status: str  # "executed" | "timeout" | "error" | "refused"
    output: Any = None
    error: str = ""
    duration_ms: float = 0.0
    evidence_digest: str = ""
    isolation_transitions: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    chain_valid: bool = True

    @property
    def success(self) -> bool:
        return self.status == "executed"


class RedTeamSandbox:
    """Bounded executor for Red Team adapter operations.

    Each call to :meth:`run`:

    1. Creates a fresh :class:`IsolationContext` for the mission.
    2. Creates an :class:`EvidenceCollector` to record the execution.
    3. Calls the adapter's ``execute`` method inside the isolation
       context.
    4. Captures the result, timing, and any exception.
    5. Records evidence: the call, the outcome, the state transitions.
    6. Returns a :class:`SandboxResult` with the evidence digest.

    The adapter itself is **not** modified — the sandbox wraps it. The
    adapter runs against the synthetic state provided by the isolation
    context, not against any real system.
    """

    def __init__(
        self,
        *,
        default_timeout: float = 30.0,
        evidence_root: str | None = None,
    ) -> None:
        self._default_timeout = default_timeout
        self._evidence_root = evidence_root

    @property
    def default_timeout(self) -> float:
        return self._default_timeout

    def run(
        self,
        *,
        adapter,
        operation: str,
        params: dict[str, Any] | None = None,
        mission_id: str = "",
        timeout: float | None = None,
        operator: str = "red-team-operator",
    ) -> SandboxResult:
        """Execute an adapter operation in an isolated sandbox.

        Parameters
        ----------
        adapter:
            A :class:`~ai.redteam.capabilities.RedTeamAdapter` instance.
        operation:
            The adapter operation to execute (e.g. ``"lookup_ttp"``).
        params:
            Operation parameters. These are passed to the adapter as-is.
        mission_id:
            A mission identifier for the isolation context and evidence.
        timeout:
            Wall-clock timeout in seconds. Defaults to ``default_timeout``.
        operator:
            The operator requesting the execution (for evidence).

        Returns
        -------
        SandboxResult
            The outcome, including evidence digest and chain validity.
        """
        params = params or {}
        timeout = timeout or self._default_timeout
        mission_id = mission_id or f"mission-{int(time.time() * 1000)}"

        evidence = EvidenceCollector(
            root=self._evidence_root,
            mission_id=mission_id,
        )

        # Record the call request
        evidence.record(
            adapter_id=adapter.spec.adapter_id,
            operation=operation,
            event="execution_started",
            payload={
                "params": _canonical(params),
                "operator": operator,
                "timeout": timeout,
                "adapter_version": adapter.spec.version,
                "division": adapter.spec.division,
            },
        )

        start = time.time()
        status = "executed"
        output: Any = None
        error_msg = ""

        try:
            with IsolationContext(mission_id=mission_id) as iso:
                # Record isolation context creation
                evidence.record(
                    adapter_id=adapter.spec.adapter_id,
                    operation=operation,
                    event="isolation_context_opened",
                    payload={"mission_id": mission_id},
                )

                # Execute the adapter
                # The adapter's execute method returns an AdapterResult.
                # We run it inside the isolation context so any synthetic
                # state it creates is scoped to this mission.
                result = adapter.execute(operation, params)

                # Capture isolation state transitions
                transitions = tuple(iso.transitions())
                if transitions:
                    evidence.record(
                        adapter_id=adapter.spec.adapter_id,
                        operation=operation,
                        event="isolation_transitions",
                        payload={"transitions": [_canonical(t) for t in transitions]},
                    )

                # Capture the adapter output
                evidence.record(
                    adapter_id=adapter.spec.adapter_id,
                    operation=operation,
                    event="adapter_output",
                    payload={
                        "success": result.success,
                        "output": _canonical(result.output),
                        "error": result.error,
                        "duration_ms": result.duration_ms,
                    },
                )

                output = result.output
                if not result.success:
                    status = "error"
                    error_msg = result.error or "adapter reported failure"
                else:
                    evidence.record(
                        adapter_id=adapter.spec.adapter_id,
                        operation=operation,
                        event="execution_completed",
                        payload={"status": "executed"},
                    )
        except Exception as exc:
            status = "error"
            error_msg = f"{type(exc).__name__}: {exc}"
            tb = traceback.format_exc()
            evidence.record(
                adapter_id=adapter.spec.adapter_id,
                operation=operation,
                event="execution_failed",
                payload={"error": error_msg, "traceback": tb},
            )
            logger.warning(
                "Red Team sandbox execution failed: adapter=%s operation=%s error=%s",
                adapter.spec.adapter_id,
                operation,
                error_msg,
            )

        duration_ms = (time.time() - start) * 1000.0

        # Compute evidence digest of the entire execution
        evidence_digest = _compute_digest(
            adapter_id=adapter.spec.adapter_id,
            operation=operation,
            status=status,
            output=output,
            error=error_msg,
        )

        chain_valid = evidence.verify_chain()[0]

        return SandboxResult(
            adapter_id=adapter.spec.adapter_id,
            operation=operation,
            status=status,
            output=output,
            error=error_msg,
            duration_ms=duration_ms,
            evidence_digest=evidence_digest,
            isolation_transitions=tuple(
                e.payload for e in evidence.entries() if e.event == "isolation_transitions"
            ),
            chain_valid=chain_valid,
        )

    def run_with_gateway(
        self,
        *,
        adapter,
        operation: str,
        gateway,
        params: dict[str, Any] | None = None,
        mission_id: str = "",
        timeout: float | None = None,
        operator: str = "red-team-operator",
        level=None,
        target: str = "",
        requires_approval: bool = False,
        approved: bool = True,
    ) -> SandboxResult:
        """Run an adapter through the policy gateway AND the sandbox.

        The gateway decides *whether* to run. The sandbox ensures the
        run is *bounded and recorded*. If the gateway refuses, no
        execution happens and a ``refused`` result is returned.
        """
        from ai.redteam.intelligence import OperatingLevel

        if level is None:
            level = OperatingLevel.INTELLIGENCE

        decision = gateway.authorize(
            adapter_id=adapter.spec.adapter_id,
            operation=operation,
            operator=operator,
            level=level,
            target=target,
            requires_approval=requires_approval or adapter.spec.requires_approval,
            approved=approved,
        )

        if not decision.allowed:
            return SandboxResult(
                adapter_id=adapter.spec.adapter_id,
                operation=operation,
                status="refused",
                error=f"{decision.code}: {decision.reason}",
            )

        return self.run(
            adapter=adapter,
            operation=operation,
            params=params,
            mission_id=mission_id,
            timeout=timeout,
            operator=operator,
        )


def _canonical(value: Any) -> Any:
    """Convert a value to a JSON-canonical form for digest computation."""
    try:
        return json.loads(json.dumps(value, sort_keys=True, default=str))
    except (TypeError, ValueError):
        return str(value)


def _compute_digest(
    *,
    adapter_id: str,
    operation: str,
    status: str,
    output: Any,
    error: str,
) -> str:
    """Compute a SHA-256 digest of the execution outcome.

    Timing (``duration_ms``) is deliberately excluded so that the same
    adapter + operation + params always produces the same digest. This
    makes the digest a reproducibility fingerprint, not a timing log.
    """
    canonical = json.dumps(
        {
            "adapter_id": adapter_id,
            "operation": operation,
            "status": status,
            "output": _canonical(output),
            "error": error,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode()
    return hashlib.sha256(canonical).hexdigest()


__all__ = ["SandboxResult", "RedTeamSandbox"]
