# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-03: explicit capability state and operator-readable reasons."""

from __future__ import annotations

import dataclasses

import pytest

pytestmark = pytest.mark.unit


def _catalogued():
    from ai.capabilities.state import CapabilityState, CapabilityStatus

    return CapabilityStatus(
        adapter_id="reference.ahmia",
        state=CapabilityState.CATALOGUED,
        reason_code="catalogue_entry_loaded",
        reason="Reference metadata is catalogued but has not been reviewed.",
    )


def test_the_state_vocabulary_is_exact_and_ordered() -> None:
    from ai.capabilities.state import CAPABILITY_STATES

    assert CAPABILITY_STATES == (
        "catalogued",
        "review_required",
        "installable",
        "installed",
        "healthy",
        "authorized_for_context",
        "blocked_or_unavailable",
    )


def test_the_reviewed_happy_path_uses_every_progress_state() -> None:
    from ai.capabilities.state import CapabilityState

    status = _catalogued()
    status = status.transition(
        CapabilityState.REVIEW_REQUIRED,
        reason_code="review_pending",
        reason="License and execution scope require operator review.",
    )
    status = status.transition(
        CapabilityState.INSTALLABLE,
        reason_code="review_approved",
        reason="Review passed; the pinned adapter may be installed.",
    )
    status = status.transition(
        CapabilityState.INSTALLED,
        reason_code="install_complete",
        reason="Adapter version 1.0.0 is installed.",
        installed_version="1.0.0",
    )
    status = status.transition(
        CapabilityState.HEALTHY,
        reason_code="health_passed",
        reason="The passive readiness probe passed.",
    )
    status = status.transition(
        CapabilityState.AUTHORIZED_FOR_CONTEXT,
        reason_code="context_authorized",
        reason="Read-only reference metadata is allowed for this chat.",
        context_id="chat:user-1",
    )

    assert status.state is CapabilityState.AUTHORIZED_FOR_CONTEXT
    assert status.installed_version == "1.0.0"
    assert status.context_id == "chat:user-1"


def test_a_state_cannot_skip_review_installation_or_health() -> None:
    from ai.capabilities.state import CapabilityState

    with pytest.raises(ValueError, match="invalid capability state transition"):
        _catalogued().transition(
            CapabilityState.HEALTHY,
            reason_code="claimed_healthy",
            reason="This must be refused because review and install were skipped.",
        )


def test_every_state_requires_an_operator_readable_reason() -> None:
    from ai.capabilities.state import CapabilityState, CapabilityStatus

    with pytest.raises(ValueError, match="operator-readable reason"):
        CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.REVIEW_REQUIRED,
            reason_code="review_pending",
            reason="  ",
        )


def test_blocked_state_preserves_the_last_known_installed_version() -> None:
    from ai.capabilities.state import CapabilityState

    installed = (
        _catalogued()
        .transition(
            CapabilityState.REVIEW_REQUIRED,
            reason_code="review_pending",
            reason="Review is required.",
        )
        .transition(
            CapabilityState.INSTALLABLE,
            reason_code="review_approved",
            reason="Review passed.",
        )
        .transition(
            CapabilityState.INSTALLED,
            reason_code="install_complete",
            reason="Adapter is installed.",
            installed_version="1.0.0",
        )
    )
    blocked = installed.transition(
        CapabilityState.BLOCKED_OR_UNAVAILABLE,
        reason_code="health_timeout",
        reason="The readiness probe timed out; invocation is unavailable.",
    )

    assert blocked.installed_version == "1.0.0"
    assert "timed out" in blocked.reason


def test_authorization_is_bound_to_a_named_context() -> None:
    from ai.capabilities.state import CapabilityState, CapabilityStatus

    with pytest.raises(ValueError, match="context_id"):
        CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.AUTHORIZED_FOR_CONTEXT,
            reason_code="context_authorized",
            reason="Authorized.",
            installed_version="1.0.0",
        )


def test_installed_and_later_states_require_an_installed_version() -> None:
    from ai.capabilities.state import CapabilityState, CapabilityStatus

    with pytest.raises(ValueError, match="installed_version"):
        CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.HEALTHY,
            reason_code="health_passed",
            reason="Healthy.",
        )


def test_status_is_frozen_and_leaving_context_clears_context_id() -> None:
    from ai.capabilities.state import CapabilityState, CapabilityStatus

    authorized = CapabilityStatus(
        adapter_id="reference.ahmia",
        state=CapabilityState.AUTHORIZED_FOR_CONTEXT,
        reason_code="context_authorized",
        reason="Authorized for this chat.",
        installed_version="1.0.0",
        context_id="chat:user-1",
    )
    healthy = authorized.transition(
        CapabilityState.HEALTHY,
        reason_code="context_ended",
        reason="The adapter remains healthy; contextual authorization ended.",
    )

    assert healthy.context_id == ""
    with pytest.raises(dataclasses.FrozenInstanceError):
        healthy.reason = "changed"  # type: ignore[misc]
