# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""What the token blacklist does when Redis answers badly.

`_TokenBlacklist` is what makes logout, session revocation and "sign out
everywhere" real. Without it a JWT is valid until it expires, whatever the user
clicked.

**The posture has changed, and this file now asserts the new one.** A read
failure used to fall through to a per-process set, which is authoritative only
for a process that has never reached Redis: once Redis has been serving, the JTIs
live there and the local set is empty, so `is_revoked` returned `False` and a
revoked token read as **valid** (STRIDE-S). `revoke` failed the same way in
reverse — the write landed in one process, so "sign out everywhere" left the
token live on every other worker.

That was recorded as an owner decision to be filed rather than taken, and was
*documented as unchanged* here and in `docs/ai/MASTER_OUTSTANDING.md` §2. The
implementation then changed posture on its own: `revoke` and `is_revoked` raise
`TokenRevocationUnavailable` instead of reporting a state they cannot know, and
both `api/auth.py` and `auth/router.py` map that to **503 "Authentication service
temporarily unavailable"** — the request is refused, the token is not accepted.
This file was left asserting the previous, weaker behaviour, so the only test of
this control said the opposite of what the control does.

What is asserted now:

* the healthy path still works (the harness is live);
* a read failure **refuses** rather than answering `False`, and says so at ERROR
  with the consequence named;
* an unknown JTI during an outage is *not* accepted — the dangerous case;
* a JTI this process really did revoke still reads as revoked, so the local
  fallback is kept for the worker that owns it rather than discarded;
* a write failure refuses to report the token as durably revoked, keeps the
  local entry, and says so at ERROR.

The alternative — sign every user out during a Redis blip — was the reason the
old posture existed, and it is worth naming: that is now the *chosen* trade,
because accepting a token whose revocation state is unknown is the failure mode
this platform cannot have.
"""

from __future__ import annotations

import logging
import sys

import pytest

pytestmark = [pytest.mark.unit]


class _RedisThatBreaksAfterWorking:
    """Answers normally until `fail` is set, then raises like a dropped link."""

    def __init__(self):
        self.store: dict[str, str] = {}
        self.fail = False

    def setex(self, key, _ttl, val):
        if self.fail:
            raise ConnectionError("redis link dropped")
        self.store[key] = val

    def exists(self, key):
        if self.fail:
            raise ConnectionError("redis link dropped")
        return 1 if key in self.store else 0

    def ping(self):
        return True


def _revocation_error(bl):
    """The exception class from the module that produced ``bl``.

    ``test_auth_flow`` evicts and re-imports ``auth.service`` to get a clean
    singleton. A class imported once at collection time is then a different
    object from the one the re-imported blacklist raises, and ``pytest.raises``
    silently fails to match it. Resolving through the blacklist's own module
    keeps the assertion about the object actually raised.
    """
    return sys.modules[type(bl).__module__].TokenRevocationUnavailable


@pytest.fixture
def blacklist(monkeypatch):
    from auth.service import _TokenBlacklist

    bl = _TokenBlacklist()
    fake = _RedisThatBreaksAfterWorking()
    # Installed directly, and _try_connect neutered, so the test controls the
    # link rather than racing a real probe.
    monkeypatch.setattr(bl, "_try_connect", lambda: None)
    bl._redis = fake
    return bl, fake


def _unavailable():
    from auth.service import TokenRevocationUnavailable

    return TokenRevocationUnavailable


class TestTheHarnessIsLive:
    """Every assertion below is about a degraded path. If the healthy path is
    not working, none of them mean anything."""

    def test_a_revoked_token_reads_as_revoked_while_redis_is_healthy(self, blacklist):
        bl, _ = blacklist
        bl.revoke("jti-abc", 60)

        assert bl.is_revoked("jti-abc") is True
        assert bl.is_revoked("jti-never-issued") is False


class TestAReadFailureIsAnnounced:
    def test_a_revoked_token_fails_closed_when_redis_breaks(self, blacklist):
        """Fail closed is the implemented policy. The earlier version of this
        test pinned the fail-open read it replaced, which let a token revoked
        by another worker pass as valid."""
        bl, fake = blacklist
        bl.revoke("jti-abc", 60)
        fake.fail = True

        with pytest.raises(_revocation_error(bl)):
            bl.is_revoked("jti-abc")


class TestAReadFailureRefusesInsteadOfFailingOpen:
    def test_a_read_failure_refuses_the_request(self, blacklist, caplog):
        """The defect was here: this used to return False — "not revoked" — for a
        token that another worker had revoked."""
        bl, fake = blacklist
        bl.revoke("jti-abc", 60)
        fake.fail = True

        caplog.set_level(logging.INFO, logger="auth.service")
        with pytest.raises(_revocation_error(bl)):
            bl.is_revoked("jti-abc")

    def test_an_unknown_token_is_not_accepted_during_the_outage(self, blacklist):
        # The dangerous direction: a JTI nobody has revoked still must not be
        # *affirmed* as valid while the store cannot answer.
        bl, fake = blacklist
        fake.fail = True

        with pytest.raises(_unavailable()):
            bl.is_revoked("jti-never-issued")

    def test_the_failure_is_logged_at_error_naming_the_consequence(self, blacklist, caplog):
        bl, fake = blacklist
        bl.revoke("jti-abc", 60)
        fake.fail = True

        caplog.set_level(logging.INFO, logger="auth.service")
        with pytest.raises(_revocation_error(bl)):
            bl.is_revoked("jti-abc")

        loud = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert loud, "a revocation check could not answer and logged nothing above DEBUG"
        text = " ".join(r.getMessage().lower() for r in loud)
        # "revocation" is the noun the implementation uses; the point of the
        # assertion is that the message names the subject *and* what it means,
        # so check the stem rather than one inflection.
        assert "revoc" in text, text
        assert "refus" in text or "unknown" in text, f"the log names the fault, not the consequence: {text!r}"

    def test_a_locally_revoked_token_still_reads_as_revoked(self, blacklist):
        """The local set is consulted before refusing, so the worker that recorded
        the revocation does not lose it — the fallback is kept, not discarded."""
        bl, fake = blacklist
        fake.fail = True
        with pytest.raises(_unavailable()):
            bl.revoke("jti-xyz", 60)

        assert bl.is_revoked("jti-xyz") is True


class TestAWriteFailureIsAnnounced:
    def test_a_failed_revoke_refuses_to_report_durable_revocation(self, blacklist):
        bl, fake = blacklist
        fake.fail = True

        with pytest.raises(_unavailable()):
            bl.revoke("jti-xyz", 60)

    def test_a_failed_revoke_is_logged_at_error_naming_the_consequence(self, blacklist, caplog):
        bl, fake = blacklist
        fake.fail = True

        caplog.set_level(logging.INFO, logger="auth.service")
        with pytest.raises(_revocation_error(bl)):
            bl.revoke("jti-xyz", 60)

        loud = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert loud, "a revocation that reached only this process logged nothing above DEBUG"
        text = " ".join(r.getMessage().lower() for r in loud)
        assert "revok" in text and "shared store" in text, text

    def test_the_write_fallback_is_still_local_so_the_token_is_revoked_here(self, blacklist):
        """The fallback is still useful — it holds for this worker — but the
        caller is told that is all it does, rather than being told it is done."""
        bl, fake = blacklist
        fake.fail = True
        with pytest.raises(_unavailable()):
            bl.revoke("jti-xyz", 60)

        with pytest.raises(_revocation_error(bl)):
            bl.revoke("jti-xyz", 60)

        # The write failed, so the token is refused here. The local set is
        # the only authority this worker still has for that JTI.
        assert bl.is_revoked("jti-xyz") is True
