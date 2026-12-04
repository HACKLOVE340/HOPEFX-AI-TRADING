"""RedTeamAdapter._execute is abstract: the base cannot be built, every shipped adapter implements it.

Run with: pytest --noconftest tests/unit/test_redteam_adapter_is_abstract.py
"""

from __future__ import annotations

import inspect

from ai.redteam import capabilities as cap


def test_the_base_adapter_cannot_be_instantiated():
    assert inspect.isabstract(cap.RedTeamAdapter)
    assert "_execute" in cap.RedTeamAdapter.__abstractmethods__


def test_every_concrete_adapter_implements_execute_and_instantiates():
    subs = [
        c
        for _, c in inspect.getmembers(cap, inspect.isclass)
        if issubclass(c, cap.RedTeamAdapter) and c is not cap.RedTeamAdapter
    ]
    assert len(subs) >= 40
    for c in subs:
        assert "_execute" in c.__dict__, c.__name__
        assert not inspect.isabstract(c), c.__name__
