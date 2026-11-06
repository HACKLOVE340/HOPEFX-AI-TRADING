"""The owner rule, as decided 2026-10-25: T0-T2 need an owner; T3 and T4 are exempt.

The registry check and doc_metrics both call `_needs_owner`, so one definition
governs both numbers. These tests pin it.
"""

from __future__ import annotations

import pytest

from scripts.docs_registry import OWNED_TIERS, Entry, _needs_owner


def _entry(tier: str, owner: str) -> Entry:
    return Entry(path=f"docs/x-{tier}.md", tier=tier, subject=f"s-{tier}", owner=owner, state="draft")


@pytest.mark.parametrize("tier", ["T0", "T1", "T2"])
def test_an_unowned_owned_tier_document_needs_an_owner(tier: str) -> None:
    assert tier in OWNED_TIERS
    assert _needs_owner(_entry(tier, ""))


@pytest.mark.parametrize("tier", ["T3", "T4"])
def test_t3_and_t4_are_exempt(tier: str) -> None:
    assert tier not in OWNED_TIERS
    assert not _needs_owner(_entry(tier, ""))


def test_a_named_owner_satisfies_the_rule() -> None:
    assert not _needs_owner(_entry("T2", "hacklove340"))


def test_whitespace_only_owner_is_still_unowned() -> None:
    assert _needs_owner(_entry("T1", "   "))
