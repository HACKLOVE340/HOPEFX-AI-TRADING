# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Explicit capability state with fail-closed transition rules.

The state is an observation, not authority. The authorized-for-context state
names one bounded context; it does not turn a healthy adapter into a generally
callable tool. The future broker must produce that state for each request after
the existing ToolBus gates pass.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Final

_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*$")
_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+){0,2}(?:[-+][A-Za-z0-9.-]+)?$")


class CapabilityState(str, Enum):
    """Every state the adapter programme may report."""

    CATALOGUED = "catalogued"
    REVIEW_REQUIRED = "review_required"
    INSTALLABLE = "installable"
    INSTALLED = "installed"
    HEALTHY = "healthy"
    AUTHORIZED_FOR_CONTEXT = "authorized_for_context"
    BLOCKED_OR_UNAVAILABLE = "blocked_or_unavailable"


CAPABILITY_STATES: Final[tuple[str, ...]] = tuple(
    state.value for state in CapabilityState
)

_INSTALLED_STATES: Final[frozenset[CapabilityState]] = frozenset(
    {
        CapabilityState.INSTALLED,
        CapabilityState.HEALTHY,
        CapabilityState.AUTHORIZED_FOR_CONTEXT,
    }
)

_ALLOWED_TRANSITIONS: Final[dict[CapabilityState, frozenset[CapabilityState]]] = {
    CapabilityState.CATALOGUED: frozenset(
        {
            CapabilityState.REVIEW_REQUIRED,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.REVIEW_REQUIRED: frozenset(
        {
            CapabilityState.INSTALLABLE,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.INSTALLABLE: frozenset(
        {
            CapabilityState.INSTALLED,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.INSTALLED: frozenset(
        {
            CapabilityState.HEALTHY,
            CapabilityState.INSTALLABLE,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.HEALTHY: frozenset(
        {
            CapabilityState.AUTHORIZED_FOR_CONTEXT,
            CapabilityState.INSTALLABLE,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.AUTHORIZED_FOR_CONTEXT: frozenset(
        {
            CapabilityState.HEALTHY,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }
    ),
    CapabilityState.BLOCKED_OR_UNAVAILABLE: frozenset(
        {
            CapabilityState.CATALOGUED,
            CapabilityState.REVIEW_REQUIRED,
            CapabilityState.INSTALLABLE,
            CapabilityState.INSTALLED,
            CapabilityState.HEALTHY,
        }
    ),
}


def _identifier(value: str, *, label: str) -> None:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(
            f"{label} must be a lowercase dotted identifier, got {value!r}"
        )


@dataclass(frozen=True)
class CapabilityStatus:
    """One adapter's state and the reason an operator should see."""

    adapter_id: str
    state: CapabilityState
    reason_code: str
    reason: str
    installed_version: str = ""
    context_id: str = ""
    observed_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        _identifier(self.adapter_id, label="adapter_id")
        _identifier(self.reason_code, label="reason_code")
        try:
            state = CapabilityState(self.state)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"unknown capability state {self.state!r}") from exc
        object.__setattr__(self, "state", state)

        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("every capability state needs an operator-readable reason")
        if state in _INSTALLED_STATES:
            if not self.installed_version:
                raise ValueError(f"{state.value} requires installed_version")
            if not _VERSION.fullmatch(self.installed_version):
                raise ValueError(
                    f"invalid installed_version {self.installed_version!r}"
                )
        elif (
            self.installed_version
            and state is not CapabilityState.BLOCKED_OR_UNAVAILABLE
        ):
            raise ValueError(f"{state.value} cannot claim an installed_version")

        if (
            state is CapabilityState.AUTHORIZED_FOR_CONTEXT
            and not self.context_id.strip()
        ):
            raise ValueError("authorized_for_context requires a non-empty context_id")
        if self.context_id and state not in {
            CapabilityState.AUTHORIZED_FOR_CONTEXT,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        }:
            raise ValueError(f"{state.value} cannot retain a context_id")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")

    def transition(
        self,
        state: CapabilityState | str,
        *,
        reason_code: str,
        reason: str,
        installed_version: str | None = None,
        context_id: str = "",
    ) -> CapabilityStatus:
        """Return the next immutable status or refuse an impossible jump."""
        try:
            target = CapabilityState(state)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"unknown capability state {state!r}") from exc
        if target is not self.state and target not in _ALLOWED_TRANSITIONS[self.state]:
            raise ValueError(
                "invalid capability state transition "
                f"{self.state.value!r} -> {target.value!r}"
            )

        if installed_version is None:
            if (
                target in _INSTALLED_STATES
                or target is CapabilityState.BLOCKED_OR_UNAVAILABLE
            ):
                next_version = self.installed_version
            else:
                next_version = ""
        else:
            next_version = installed_version

        return CapabilityStatus(
            adapter_id=self.adapter_id,
            state=target,
            reason_code=reason_code,
            reason=reason,
            installed_version=next_version,
            context_id=context_id,
        )


__all__ = ["CAPABILITY_STATES", "CapabilityState", "CapabilityStatus"]
