# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_device_authority_is_not_implied.py
==================================================

DEV-002 and DEV-011: a grant that reads a house does not open its doors.

The contract:

    authority is granted per device and per level, is never inferred upward, and
    expires. Revocation outranks expiry, and a device belonging to another
    account is reported as **cross-owner** rather than as "not found" — the two
    need different answers from a reviewer.

The specific failures covered:

1. **Read implies control.** A household grant with READ only must refuse
   ``turn_on`` with ``permission_missing``, naming the level it holds.
2. **Control implies access.** A grant that switches lights must refuse
   ``unlock``; this is the one that gets a house burgled rather than annoyed.
3. **Expiry is ignored.** A grant past its expiry refuses even though it was
   issued, and the verdict is ``expired`` — not ``missing``.
4. **Revocation is ignored, or confused with expiry.** A revoked grant refuses
   with ``revoked`` and the date it was revoked.
5. **Another account's device is treated as unenrolled.** It is ``cross_owner``,
   which says the platform knows about it and is not going to discuss it.
6. **A re-paired device keeps its old grant's access.** Revocation must work per
   device, and a grant for one device must not cover a second one added later.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.authority import (
    Enrollment,
    Grant,
    ScopeVerdict,
    default_expiry,
    fingerprints_equal,
    scope_verdict,
)
from devices.manifest import Authority

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)


def _enrollment(device_id: str = "kitchen:light", owner: str = "alice") -> Enrollment:
    return Enrollment(
        device_id=device_id,
        adapter_id="matter.light.dimmable",
        owner=owner,
        fingerprint="fp-1",
        enrolled_at=NOW - timedelta(days=40),
        model="Dimmable light (generic)",
    )


def _grant(**overrides) -> Grant:
    base = dict(
        grant_id="g-1",
        owner="alice",
        device_ids=("kitchen:light",),
        permissions=frozenset({Authority.READ}),
        granted_at=NOW - timedelta(days=10),
        expires_at=default_expiry(NOW, days=20),
    )
    base.update(overrides)
    return Grant(**base)


def _verdict(
    grant: Grant, authority: Authority, *, device_id: str = "kitchen:light", enrollment: Enrollment | None = None
):
    return scope_verdict(
        enrollment or _enrollment(),
        [grant],
        device_id=device_id,
        authority=authority,
        owner="alice",
        now=NOW,
    )


# ── The level ladder ─────────────────────────────────────────────────────────


@pytest.mark.unit
def test_read_does_not_imply_control() -> None:
    verdict, grant, reason = _verdict(_grant(), Authority.CONTROL)
    assert verdict is ScopeVerdict.PERMISSION_MISSING
    assert grant is not None
    assert "holds only [read]" in reason
    assert "control is not granted" in reason


@pytest.mark.unit
def test_control_does_not_imply_sensitive() -> None:
    """The failure this prevents is a front door, not an inconvenience."""
    grant = _grant(permissions=frozenset({Authority.READ, Authority.CONTROL}))
    verdict, _, reason = _verdict(grant, Authority.SENSITIVE)
    assert verdict is ScopeVerdict.PERMISSION_MISSING
    assert "sensitive is not granted" in reason


@pytest.mark.unit
def test_sensitive_does_not_imply_motion() -> None:
    grant = _grant(permissions=frozenset({Authority.READ, Authority.CONTROL, Authority.SENSITIVE}))
    verdict, _, _ = _verdict(grant, Authority.MOTION)
    assert verdict is ScopeVerdict.PERMISSION_MISSING


@pytest.mark.unit
def test_motion_authority_does_cover_the_weaker_levels() -> None:
    """The ladder is a ceiling, not a set: motion permits control, never the reverse."""
    grant = _grant(permissions=frozenset({Authority.MOTION}))
    for weaker in (Authority.READ, Authority.CONTROL, Authority.SENSITIVE, Authority.MOTION):
        verdict, _, reason = _verdict(grant, weaker)
        assert verdict is ScopeVerdict.ALLOWED, (weaker, reason)


@pytest.mark.unit
def test_the_authority_ranks_are_ordered_and_total() -> None:
    assert Authority.READ.rank < Authority.CONTROL.rank < Authority.SENSITIVE.rank < Authority.MOTION.rank
    assert Authority.MOTION.implies(Authority.READ)
    assert not Authority.READ.implies(Authority.CONTROL)


# ── Expiry and revocation ────────────────────────────────────────────────────


@pytest.mark.unit
def test_an_expired_grant_refuses_and_says_expired() -> None:
    grant = _grant(expires_at=NOW - timedelta(minutes=1))
    verdict, _, reason = _verdict(grant, Authority.READ)
    assert verdict is ScopeVerdict.EXPIRED
    assert "expired" in reason


@pytest.mark.unit
def test_a_revoked_grant_refuses_with_the_date_it_was_revoked() -> None:
    grant = _grant(revoked_at=NOW - timedelta(days=1))
    verdict, _, reason = _verdict(grant, Authority.READ)
    assert verdict is ScopeVerdict.REVOKED
    assert "revoked" in reason
    assert grant.revoked_at.date().isoformat() in reason


@pytest.mark.unit
def test_revocation_outranks_expiry_when_both_are_true() -> None:
    grant = _grant(expires_at=NOW - timedelta(days=5), revoked_at=NOW - timedelta(days=2))
    verdict, _, _ = _verdict(grant, Authority.READ)
    assert verdict is ScopeVerdict.REVOKED


@pytest.mark.unit
def test_a_revoked_grant_does_not_resurrect_when_a_second_live_grant_exists_for_another_device() -> None:
    revoked = _grant(grant_id="g-revoked", revoked_at=NOW - timedelta(days=1))
    other = _grant(grant_id="g-other", device_ids=("hallway:lamp",))
    verdict, _, reason = scope_verdict(
        _enrollment(), [revoked, other], device_id="kitchen:light", authority=Authority.READ, owner="alice", now=NOW
    )
    assert verdict is ScopeVerdict.REVOKED
    assert "g-revoked" in reason


# ── Scope and ownership ──────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_grant_for_one_device_does_not_cover_a_second_device() -> None:
    verdict, _, reason = _verdict(_grant(), Authority.READ, device_id="bedroom:lamp")
    assert verdict is ScopeVerdict.OUT_OF_SCOPE
    assert "no grant covers" in reason


@pytest.mark.unit
def test_another_accounts_device_is_cross_owner_not_unknown() -> None:
    verdict, _, reason = scope_verdict(
        _enrollment(owner="bob"), [], device_id="kitchen:light", authority=Authority.READ, owner="alice", now=NOW
    )
    assert verdict is ScopeVerdict.CROSS_OWNER
    assert "another owner" in reason
    assert "no relationship" in reason


@pytest.mark.unit
def test_an_unenrolled_device_is_unknown_rather_than_denied() -> None:
    verdict, _, reason = scope_verdict(
        None, [_grant()], device_id="ghost:device", authority=Authority.READ, owner="alice", now=NOW
    )
    assert verdict is ScopeVerdict.UNKNOWN_DEVICE
    assert "not enrolled" in reason


@pytest.mark.unit
def test_an_enrolment_needs_an_owner_and_a_fingerprint() -> None:
    from devices.authority import EnrollmentError

    with pytest.raises(EnrollmentError):
        Enrollment(device_id="x", adapter_id="y", owner="", fingerprint="fp", enrolled_at=NOW)
    with pytest.raises(EnrollmentError):
        Enrollment(device_id="x", adapter_id="y", owner="alice", fingerprint="", enrolled_at=NOW)


@pytest.mark.unit
def test_the_serialsed_grant_shows_its_permissions_and_state() -> None:
    grant = _grant(permissions=frozenset({Authority.READ, Authority.SENSITIVE}))
    row = grant.as_dict(NOW)
    assert row["permissions"] == ["read", "sensitive"]
    assert row["expired"] is False
    assert row["revoked"] is False
    assert row["expires_at"] is not None


@pytest.mark.unit
def test_fingerprint_comparison_is_value_based_not_identity_based() -> None:
    assert fingerprints_equal("abc", "abc") is True
    assert fingerprints_equal("abc", "abd") is False
    assert fingerprints_equal("", "") is True
