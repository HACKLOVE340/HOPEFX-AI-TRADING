# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which paper-trading engine does the platform actually run?

Historically `brokers/__init__.py` defined a 623-line `PaperTradingBroker` and
then rebound the name, with this fallback:

    try:
        from brokers.paper_trading import PaperTradingBroker as _PTB
        PaperTradingBroker = _PTB
    except Exception as _exc:
        logger.warning("PaperTradingBroker import failed: %s", _exc)

Decided 2026-10-24 (MASTER_OUTSTANDING §A6, owner): the local class is deleted
and the import is unconditional. A failed standalone import is a startup error.

**These tests are a tripwire.** They fail if the package again exposes a second
engine or silently substitutes one. Changing that is a decision recorded in
MASTER_OUTSTANDING §A6.
"""

from __future__ import annotations

import builtins
import importlib
import sys

import pytest

pytestmark = pytest.mark.unit


def _reimport_brokers_without(module_name: str):
    """Load `brokers` with one import forced to fail, then restore."""
    real_import = builtins.__import__

    def _blocked(name: str, *args, **kwargs):
        if name == module_name or name.endswith("." + module_name.rsplit(".", 1)[-1]):
            raise ImportError(f"simulated: {module_name} is broken")
        return real_import(name, *args, **kwargs)

    saved = {k: v for k, v in sys.modules.items() if k == "brokers" or k.startswith("brokers.")}
    for key in saved:
        del sys.modules[key]
    builtins.__import__ = _blocked
    try:
        return importlib.import_module("brokers")
    finally:
        builtins.__import__ = real_import
        for key in [k for k in sys.modules if k == "brokers" or k.startswith("brokers.")]:
            del sys.modules[key]
        sys.modules.update(saved)


class TestNormally:
    def test_the_name_resolves_to_the_standalone_module(self) -> None:
        import brokers

        assert brokers.PaperTradingBroker.__module__ == "brokers.paper_trading"

    def test_the_factory_builds_that_one(self) -> None:
        import brokers

        broker = brokers.create_broker("paper", {"initial_balance": 50_000})
        assert type(broker).__module__ == "brokers.paper_trading"

    def test_nothing_in_the_package_still_points_at_the_local_class(self) -> None:
        """If this ever fails, the two engines are both reachable by name and
        callers can no longer be reasoned about from the factory alone."""
        import inspect

        import brokers

        local = [
            name
            for name, value in vars(brokers).items()
            if inspect.isclass(value) and value.__module__ == "brokers" and value.__qualname__ == "PaperTradingBroker"
        ]
        assert local == []


class TestWhenTheStandaloneModuleCannotBeImported:
    def test_the_package_refuses_to_start_and_no_second_engine_runs(self) -> None:
        """Decided 2026-10-24 (MASTER_OUTSTANDING §A6): delete the fallback and fail loudly.

        The previous behaviour substituted a 623-line second engine at WARNING.
        A broken standalone engine must now stop the import, so the operator
        sees the failure instead of a different trading engine.
        """
        with pytest.raises(ImportError, match="simulated: brokers.paper_trading is broken"):
            _reimport_brokers_without("brokers.paper_trading")
