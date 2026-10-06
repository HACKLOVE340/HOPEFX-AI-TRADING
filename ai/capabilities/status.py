# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read-only capability status contracts.

Status explains availability; it never grants authority and never invokes a
capability operation. Requirements are symbolic/review metadata only. Secret
values and provider exception text have no field in this schema.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final, Literal

ReviewState = Literal["unknown", "required", "reviewed", "not_applicable"]
HealthState = Literal["healthy", "unhealthy", "not_probed"]


class ExecutionClass(str, Enum):
    """Authority class for one reviewed capability adapter."""

    READ_ONLY = "read_only"
    ACTIVE_CHECK = "active_check"
    HIGH_IMPACT = "high_impact"


_REVIEW_STATES: Final[frozenset[str]] = frozenset(
    {"unknown", "required", "reviewed", "not_applicable"}
)
_SYMBOL = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")
_MAX_QUOTA_REQUIREMENT_LENGTH: Final[int] = 200


def _symbols(values: tuple[str, ...], *, label: str) -> tuple[str, ...]:
    items = tuple(values)
    for value in items:
        if not isinstance(value, str) or not _SYMBOL.fullmatch(value):
            raise ValueError(f"invalid {label}")
    if len(items) != len(set(items)):
        raise ValueError(f"duplicate {label}")
    return items


@dataclass(frozen=True)
class CapabilityMetadata:
    """Reviewed, non-secret operator metadata for one adapter."""

    prerequisites: tuple[str, ...] = ()
    license_review: ReviewState = "unknown"
    terms_review: ReviewState = "unknown"
    quota_requirement: str = "unknown"
    configuration_requirements: tuple[str, ...] = ()
    execution_class: ExecutionClass = ExecutionClass.READ_ONLY
    allowed_active_scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "prerequisites",
            _symbols(tuple(self.prerequisites), label="prerequisite"),
        )
        object.__setattr__(
            self,
            "configuration_requirements",
            _symbols(tuple(self.configuration_requirements), label="configuration requirement"),
        )
        object.__setattr__(
            self,
            "allowed_active_scopes",
            _symbols(tuple(self.allowed_active_scopes), label="active scope"),
        )
        try:
            execution_class = ExecutionClass(self.execution_class)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid execution class") from exc
        object.__setattr__(self, "execution_class", execution_class)
        if execution_class is not ExecutionClass.ACTIVE_CHECK and self.allowed_active_scopes:
            raise ValueError("only active_check capabilities may declare active scopes")
        if execution_class is ExecutionClass.ACTIVE_CHECK and not self.allowed_active_scopes:
            raise ValueError("active_check capabilities require at least one allowlisted scope")
        if self.license_review not in _REVIEW_STATES:
            raise ValueError("invalid license review state")
        if self.terms_review not in _REVIEW_STATES:
            raise ValueError("invalid terms review state")
        if not isinstance(self.quota_requirement, str) or not self.quota_requirement.strip():
            raise ValueError("quota requirement must be non-empty")
        if len(self.quota_requirement) > _MAX_QUOTA_REQUIREMENT_LENGTH:
            raise ValueError("quota requirement is too long")


@dataclass(frozen=True)
class CapabilityStatusView:
    """Safe operator-facing explanation of one capability's current readiness."""

    adapter_id: str
    title: str
    state: str
    installed_version: str
    reason_code: str
    reason: str
    health: HealthState
    health_reason_code: str
    prerequisites: tuple[str, ...] = ()
    license_review: ReviewState = "unknown"
    terms_review: ReviewState = "unknown"
    quota_requirement: str = "unknown"
    configuration_requirements: tuple[str, ...] = ()
    execution_class: str = "unknown"
    allowed_active_scopes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "title": self.title,
            "state": self.state,
            "installed_version": self.installed_version,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "health": self.health,
            "health_reason_code": self.health_reason_code,
            "prerequisites": list(self.prerequisites),
            "license_review": self.license_review,
            "terms_review": self.terms_review,
            "quota_requirement": self.quota_requirement,
            "configuration_requirements": list(self.configuration_requirements),
            "execution_class": self.execution_class,
            "allowed_active_scopes": list(self.allowed_active_scopes),
        }


__all__ = ["CapabilityMetadata", "CapabilityStatusView", "ExecutionClass", "HealthState", "ReviewState"]
