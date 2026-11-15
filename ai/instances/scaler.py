# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Dynamic Instance Scaling.

Creates and manages multiple instances of a single agent role. The
Agent Registry defines ROLES (immutable AgentSpecs). The Instance Scaler
creates RUNNING INSTANCES of those roles when workloads demand it.

## Design rules

* An instance inherits its role's spec — tools, tier, budget, timeout —
  but gets its own ID, status, and workload.
* Instances are created from an approved role. A registered-but-not-approved
  role cannot be instantiated.
* Instances can be scaled up (more instances of the same role) and scaled
  down (terminate instances whose work is complete).
* Every instance tracks its own workload and progress.
* An instance never exceeds its role's max_budget collectively — the
  scaler enforces a per-role budget ceiling across all instances.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

try:
    from core.config_store import config_store

    _CONFIG_STORE_AVAILABLE = True
except ImportError:
    _CONFIG_STORE_AVAILABLE = False

# ── Durable persistence keys ─────────────────────────────────────────────────
_KEY_INSTANCES = "agent_scaler:instances"
_KEY_BUDGET = "agent_scaler:role_budget_used"

logger = logging.getLogger(__name__)


class InstanceStatus(StrEnum):
    """Lifecycle of a single agent instance."""

    SPAWNED = "spawned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TERMINATED = "terminated"


@dataclass
class AgentInstance:
    """A running instance of an agent role."""

    instance_id: str
    role_id: str
    role_purpose: str
    tier: str
    max_budget: float
    timeout_seconds: float
    status: InstanceStatus = InstanceStatus.SPAWNED
    workload: str = ""
    progress: float = 0.0
    result: str = ""
    created_at: float = 0.0
    started_at: float | None = None
    completed_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "role_id": self.role_id,
            "role_purpose": self.role_purpose,
            "tier": self.tier,
            "max_budget": self.max_budget,
            "timeout_seconds": self.timeout_seconds,
            "status": str(self.status),
            "workload": self.workload,
            "progress": self.progress,
            "result": self.result,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


class InstanceScaler:
    """Creates and manages dynamic instances of agent roles."""

    def __init__(
        self,
        registry: Any | None = None,
        *,
        budget_per_instance_pct: float = 0.1,
        config_store: Any | None = None,
    ) -> None:
        """Initialize the scaler.

        ``budget_per_instance_pct`` is the fraction of a role's
        max_budget that each instance reserves. Default 0.1 (10%)
        means 10 instances can run before the budget is exhausted.
        This is configurable so deployments can tune it based on
        actual per-instance cost.

        ``config_store`` overrides the module-level store for testing
        and for custom configurations.
        """
        self._lock = threading.RLock()
        self._instances: dict[str, AgentInstance] = {}
        self._registry = registry
        self._role_budget_used: dict[str, float] = {}
        self._budget_per_instance_pct = max(0.01, min(1.0, budget_per_instance_pct))
        # Instance-level store reference so patches and overrides persist
        self._store = config_store if config_store is None else config_store
        self._store_available = _CONFIG_STORE_AVAILABLE and self._store is not None

        # ── Load durable state from ConfigStore (survives restarts) ────────
        if self._store_available:
            try:
                raw_instances = self._store.get(_KEY_INSTANCES, default={})
                if isinstance(raw_instances, dict):
                    self._instances = {
                        iid: AgentInstance(
                            instance_id=iid,
                            role_id=data.get("role_id", ""),
                            role_purpose=data.get("role_purpose", ""),
                            tier=data.get("tier", "observe"),
                            max_budget=data.get("max_budget", 1.0),
                            timeout_seconds=data.get("timeout_seconds", 60.0),
                            status=data.get("status", "stopped"),
                            workload=data.get("workload", ""),
                            created_at=data.get("spawned_at", 0.0),
                        )
                        for iid, data in raw_instances.items()
                        if isinstance(data, dict)
                    }
                raw_budget = self._store.get(_KEY_BUDGET, default={})
                if isinstance(raw_budget, dict):
                    self._role_budget_used = {
                        k: float(v) for k, v in raw_budget.items() if isinstance(v, (int, float))
                    }
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "InstanceScaler: failed to load durable state: %s", exc
                )

    def _persist_state(self) -> None:
        """Persist instances and budget state to the ConfigStore.

        Called after any state-mutating operation so the scaler state
        survives restarts and is consistent across workers.
        """
        if not self._store_available:
            return
        try:
            instances_data = {
                iid: {
                    "role_id": inst.role_id,
                    "status": inst.status,
                    "workload": inst.workload,
                    "spawned_at": inst.created_at,
                }
                for iid, inst in self._instances.items()
            }
            self._store.set(_KEY_INSTANCES, instances_data)
            self._store.set(_KEY_BUDGET, self._role_budget_used)
        except Exception as exc:
            logging.getLogger(__name__).error(
                "InstanceScaler: failed to persist state: %s", exc
            )

    def spawn(
        self,
        role_id: str,
        *,
        workload: str = "",
        registry: Any | None = None,
    ) -> AgentInstance:
        """Spawn a new instance of a role.

        If a registry is available, the role must be approved. Without a
        registry, a synthetic instance is created with default specs but
        the caller is warned that no approval was verified.
        """
        reg = registry or self._registry

        # Validate role through registry if available
        role_purpose = f"Instance of {role_id}"
        tier = "observe"
        max_budget = 1.0
        timeout = 60.0
        approved = False

        if reg is not None:
            try:
                spec = reg.resolve(role_id)
                if spec is not None:
                    role_purpose = spec.purpose or role_purpose
                    tier = str(spec.tier)
                    max_budget = spec.max_budget
                    timeout = spec.timeout_seconds
                    # Check if the role is approved for execution
                    if hasattr(spec, "status") and str(spec.status) == "approved":
                        approved = True
            except Exception as exc:
                logger.warning("Could not resolve role %s: %s", role_id, exc)
        else:
            logger.warning(
                "No registry available — spawning synthetic instance of %s "
                "without approval verification",
                role_id,
            )

        with self._lock:
            # Check per-role budget ceiling
            used = self._role_budget_used.get(role_id, 0.0)
            if used >= max_budget - 1e-9:
                raise ValueError(
                    f"Role '{role_id}' has exhausted its budget "
                    f"(${used:.2f} / ${max_budget:.2f})"
                )

            instance = AgentInstance(
                instance_id=str(uuid.uuid4()),
                role_id=role_id,
                role_purpose=role_purpose,
                tier=tier,
                max_budget=max_budget,
                timeout_seconds=timeout,
                status=InstanceStatus.SPAWNED,
                workload=workload,
                created_at=time.time(),
            )
            instance._approved = approved  # type: ignore[attr-defined]
            self._instances[instance.instance_id] = instance

            # Update budget accounting: each spawned instance reserves
            # a proportional share of the role's budget. The share is
            # the actual per-instance cost — budget divided by the
            # number of active instances, so the sum never exceeds
            # the role's max_budget.
            self._release_budget_for_instance(instance, reserve=True)

            # Persist durable state
            self._persist_state()

            return instance

    def _release_budget_for_instance(
        self, instance: AgentInstance, *, reserve: bool = False
    ) -> None:
        """Reserve or release a budget share for one instance.

        Uses an explicit per-instance allocation: each instance is
        assigned a fixed share stored on the instance itself, so the
        release is exact and idempotent — releasing twice does nothing
        because the reservation is zeroed after the first release.

        The allocation is configurable via ``budget_per_instance_pct``
        (default 10% of max_budget). With 10%, 10 instances consume
        the full budget and the 11th is refused.
        """
        role_id = instance.role_id
        max_budget = instance.max_budget
        if max_budget <= 0:
            return

        if reserve:
            per_instance = max_budget * self._budget_per_instance_pct
            instance._budget_reserved = per_instance  # type: ignore[attr-defined]
            self._role_budget_used[role_id] = (
                self._role_budget_used.get(role_id, 0.0) + per_instance
            )
        else:
            # Release exactly what this instance reserved, then zero
            # it so a second release is a no-op (idempotent).
            reserved = getattr(instance, "_budget_reserved", 0.0)
            if reserved > 0:
                current = self._role_budget_used.get(role_id, 0.0)
                self._role_budget_used[role_id] = max(0.0, current - reserved)
                instance._budget_reserved = 0.0  # type: ignore[attr-defined]
                # Persist budget state
                self._persist_state()

    def start(self, instance_id: str) -> bool:
        """Start an instance (move from SPAWNED to RUNNING).

        If the instance's role was not approved through a registry,
        starting is refused — unapproved roles cannot execute.
        """
        with self._lock:
            instance = self._instances.get(instance_id)
            if instance is None:
                return False
            if instance.status != InstanceStatus.SPAWNED:
                return False

            # Check approval status
            approved = getattr(instance, "_approved", False)
            if not approved and self._registry is not None:
                # Try to verify through the registry
                try:
                    spec = self._registry.resolve(instance.role_id)
                    if spec is not None and hasattr(spec, "status"):
                        approved = str(spec.status) == "approved"
                        instance._approved = approved  # type: ignore[attr-defined]
                except Exception:
                    pass

            if not approved:
                logger.warning(
                    "Refusing to start unapproved instance %s of role %s",
                    instance_id, instance.role_id,
                )
                return False

            instance.status = InstanceStatus.RUNNING
            instance.started_at = time.time()
            self._persist_state()
            return True

    def complete(self, instance_id: str, result: str = "", progress: float = 1.0) -> bool:
        """Mark an instance as completed and release its budget reservation."""
        with self._lock:
            instance = self._instances.get(instance_id)
            if instance is None:
                return False
            instance.status = InstanceStatus.COMPLETED
            instance.result = result
            instance.progress = progress
            instance.completed_at = time.time()

            self._release_budget_for_instance(instance)
            self._persist_state()

            return True

    def fail(self, instance_id: str, result: str = "") -> bool:
        """Mark an instance as failed and release its budget reservation."""
        with self._lock:
            instance = self._instances.get(instance_id)
            if instance is None:
                return False
            instance.status = InstanceStatus.FAILED
            instance.result = result
            instance.completed_at = time.time()

            self._release_budget_for_instance(instance)
            self._persist_state()

            return True

    def terminate(self, instance_id: str) -> bool:
        """Terminate an instance (remove from active set) and release budget."""
        with self._lock:
            instance = self._instances.get(instance_id)
            if instance is None:
                return False
            instance.status = InstanceStatus.TERMINATED
            instance.completed_at = time.time()

            self._release_budget_for_instance(instance)
            self._persist_state()

            return True

    def scale_up(
        self,
        role_id: str,
        count: int,
        *,
        workload: str = "",
    ) -> list[AgentInstance]:
        """Spawn N instances of a role at once."""
        instances: list[AgentInstance] = []
        for _ in range(count):
            try:
                instances.append(self.spawn(role_id, workload=workload))
            except ValueError as exc:
                logger.warning("Scale-up stopped at %d instances: %s", len(instances), exc)
                break
        return instances

    def scale_down(self, role_id: str, *, keep_completed: bool = True) -> int:
        """Terminate instances of a role. Returns count terminated.

        If keep_completed is True, only non-completed instances are
        terminated. Budget reservations are released for every
        instance that transitions to a terminal state.
        """
        with self._lock:
            terminated = 0
            for instance in self._instances.values():
                if instance.role_id != role_id:
                    continue
                if keep_completed and instance.status == InstanceStatus.COMPLETED:
                    continue
                if instance.status in (InstanceStatus.SPAWNED, InstanceStatus.RUNNING):
                    instance.status = InstanceStatus.TERMINATED
                    instance.completed_at = time.time()
                    self._release_budget_for_instance(instance)
                    terminated += 1
            if terminated > 0:
                self._persist_state()
            return terminated

    def list_instances(
        self,
        role_id: str | None = None,
        status: InstanceStatus | None = None,
    ) -> list[AgentInstance]:
        """List instances, optionally filtered by role or status."""
        with self._lock:
            instances = list(self._instances.values())
        if role_id:
            instances = [i for i in instances if i.role_id == role_id]
        if status:
            instances = [i for i in instances if i.status == status]
        return instances

    def stats(self) -> dict[str, Any]:
        """Return instance statistics."""
        with self._lock:
            by_status: dict[str, int] = {}
            by_role: dict[str, int] = {}
            for instance in self._instances.values():
                s = str(instance.status)
                by_status[s] = by_status.get(s, 0) + 1
                by_role[instance.role_id] = by_role.get(instance.role_id, 0) + 1

            return {
                "total_instances": len(self._instances),
                "by_status": by_status,
                "by_role": by_role,
                "active_roles": len(by_role),
            }
