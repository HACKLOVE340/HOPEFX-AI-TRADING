# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A venue that cannot load must say so, and must not be reported as the venue you asked for.

The defect this pins is not "an optional integration is missing" — that is normal, and the
factory's own comment said so. It is that fourteen handlers logged the absence at DEBUG,
`create_broker` answered with a bare `None`, and the one product caller of that `None`
substituted `paper` while logging `Broker ready: <the venue the operator configured>`. Every
piece was individually defensible; together they meant a process trading nothing could read in
the log as a process trading live.

Measured 2026-11-17 in a minimal environment: `alpaca`, `binance` and `oanda` are all
unavailable (no `requests`), and the only trace was three debug lines.
"""

from __future__ import annotations

import logging

import pytest

from brokers.factory import BrokerFactory
from hopefx_engine import HopeFXEngine

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch):
    """Both class-level maps are snapshotted and restored, not replaced.

    `BrokerFactory` is a singleton with class attributes, so a test that records a reason or
    registers a venue here would otherwise leave it for the ~21,000 tests that run after, and
    `_ensure_registered` returns early on a non-empty `_brokers` — which is how one injected
    name can make a later real-tree assertion read `['acme']` as the whole registry. Emptied
    for the duration, restored by content afterwards, so this file is order-independent.
    """
    saved = dict(BrokerFactory._brokers)
    saved_unavailable = dict(BrokerFactory._unavailable)
    monkeypatch.setattr(BrokerFactory, "_unavailable", {}, raising=False)
    monkeypatch.setattr(BrokerFactory, "_brokers", {}, raising=False)
    try:
        yield
    finally:
        BrokerFactory._brokers.clear()
        BrokerFactory._brokers.update(saved)
        BrokerFactory._unavailable.clear()
        BrokerFactory._unavailable.update(saved_unavailable)


class TestReasonIsRecorded:
    def test_an_absent_venue_records_why(self) -> None:
        BrokerFactory._registration_failed("acme", ImportError("No module named 'acme_sdk'"))
        assert BrokerFactory._unavailable["acme"] == "ImportError: No module named 'acme_sdk'"

    def test_every_alias_answers(self) -> None:
        """The reason must be findable under each name the venue answers to.

        `ibkr`, `ib` and `interactive_brokers` are one connector; an operator asking for any of
        the three deserves the same answer, and a lookup that returns "unknown broker" for two
        of them is how a single failure becomes three confusing ones.
        """
        BrokerFactory._registration_failed(
            "ibkr",
            ModuleNotFoundError("No module named 'ib_insync'"),
            aliases=("ibkr", "ib", "interactive_brokers"),
        )
        for name in ("ibkr", "ib", "interactive_brokers"):
            assert "ib_insync" in BrokerFactory._unavailable[name], name

    def test_registering_a_venue_later_clears_its_reason(self) -> None:
        """`register_broker` is how a plugin or a test adds a venue after import.

        The stale reason would then outlive the fix: `create_broker` consults the map before
        it reports an unknown name, so a venue that loads fine could still be announced as
        broken. A subclass is required, because `register_broker` checks that.
        """
        from brokers.base import BrokerConnector

        class _Acme(BrokerConnector):
            """Registered as a class only; nothing here instantiates it."""

        BrokerFactory._registration_failed("acme", ImportError("nope"))
        assert BrokerFactory._unavailable["acme"] == "ImportError: nope"
        BrokerFactory.register_broker("acme", _Acme)
        assert "acme" not in BrokerFactory._unavailable


class TestVolumeFollowsConfiguration:
    def test_an_unrequested_venue_stays_debug(self, caplog, monkeypatch) -> None:
        """The original concern was real: startup logs must not fill with expected absences."""
        monkeypatch.delenv("BROKER", raising=False)
        monkeypatch.delenv("BROKER_TYPE", raising=False)
        with caplog.at_level(logging.DEBUG, logger="brokers.factory"):
            BrokerFactory._registration_failed("acme", ImportError("No module named 'x'"))
        assert [r.levelno for r in caplog.records] == [logging.DEBUG]

    def test_the_configured_venue_is_an_error(self, caplog, monkeypatch) -> None:
        # BROKER_TYPE outranks BROKER in `_configured_broker`; if an earlier test in the same
        # process left one behind, "acme" is not the configured venue and nothing is logged at
        # ERROR (hosted run 47319785208). Clear it so the test names what it sets.
        monkeypatch.delenv("BROKER_TYPE", raising=False)
        monkeypatch.setenv("BROKER", "acme")
        with caplog.at_level(logging.DEBUG, logger="brokers.factory"):
            BrokerFactory._registration_failed("acme", ImportError("No module named 'x'"))
        errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert errors, "a venue the configuration names must not fail quietly"
        assert "No module named 'x'" in errors[0].getMessage()


class TestCreateBrokerExplainsItself:
    def test_unknown_name_is_a_warning_without_a_reason(self, caplog, monkeypatch) -> None:
        monkeypatch.setattr(BrokerFactory, "_brokers", {"paper": dict})
        with caplog.at_level(logging.WARNING, logger="brokers.factory"):
            assert BrokerFactory.create_broker("typo_venue") is None
        assert "Unknown broker: typo_venue" in caplog.text

    def test_a_configured_but_unloadable_name_is_an_error_with_the_reason(self, caplog, monkeypatch) -> None:
        """The sentence that tells an operator which file to look in.

        Before, both of these printed `Unknown broker: X (available: [...])`, and the second
        one is not an unknown broker at all — it is a known broker that failed to import.
        """
        monkeypatch.setattr(BrokerFactory, "_brokers", {"paper": dict})
        BrokerFactory._registration_failed("acme", ImportError("No module named 'acme_sdk'"))
        with caplog.at_level(logging.WARNING, logger="brokers.factory"):
            assert BrokerFactory.create_broker("acme") is None
        assert "could not be loaded" in caplog.text
        assert "No module named 'acme_sdk'" in caplog.text


class TestTheRealTree:
    def test_report_shape_and_the_one_invariant_that_matters(self) -> None:
        """No venue may be both registered and unavailable, and `paper` is always there.

        `registered ∩ unavailable == ∅` is what `register_broker`'s clear is for; on this
        tree cut it holds for all 19 names. If a future edit registers a venue while leaving
        the stale reason behind, `create_broker` would report an available venue as broken —
        which is the same class of lie, pointed the other way.
        """
        report = BrokerFactory.availability_report()
        assert "paper" in report["registered"]
        both = set(report["registered"]) & set(report["unavailable"])
        assert not both, f"registered and simultaneously unavailable: {sorted(both)}"
        for name, reason in report["unavailable"].items():
            assert reason.startswith(("ImportError:", "ModuleNotFoundError:")), (name, reason)


class TestEngineFallbackIsHonest:
    """The caller that turned `None` into paper, and reported the venue it did not get."""

    class _Shim:
        _broker = None
        broker_name = "acme"

    def test_the_fallback_is_logged_as_an_error_and_names_what_is_running(self, caplog, monkeypatch) -> None:
        sentinel = object()
        calls: list[str] = []

        def fake_create(name=None, config=None):
            calls.append(name)
            return None if name == "acme" else sentinel

        monkeypatch.setattr(BrokerFactory, "create_broker", staticmethod(fake_create))
        monkeypatch.setattr(
            BrokerFactory,
            "availability_report",
            classmethod(lambda cls: {"registered": [], "unavailable": {"acme": "ImportError: nope"}}),
        )
        shim = self._Shim()
        with caplog.at_level(logging.DEBUG, logger="hopefx"):
            HopeFXEngine._init_generic_broker(shim)
        assert shim._broker is sentinel, "the paper fallback still has to happen"
        assert calls == ["acme", "paper"]
        errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
        assert any("running on `paper`" in m and "nope" in m for m in errors), errors
        # and the line an operator actually reads must describe the object they got
        assert "Broker ready: paper" in caplog.text
        assert "Broker ready: acme" not in caplog.text
