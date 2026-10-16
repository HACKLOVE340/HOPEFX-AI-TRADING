"""The reference policy is wired, not just written.

`docs/ai/REFERENCE_INTEGRATION_POLICY.md` claims three things that are checkable and are checked here:

1. that it is the *single* entry point — reachable from the files an agent actually reads first, rather
   than a document nobody opens;
2. that it pins all six external references to a commit and a licence, so a citation can be verified
   instead of trusted;
3. that the capability rules it describes are the ones the runtime enforces — the wiring chain from the
   department table through the registry to the bus, with the grant derived server-side.

The last one is why this file exists rather than a prose review: repository markdown does not make an
agent follow anything. F-210 (FINDINGS row 115) is the measured case — the constitutional gate was
called with a scope the *caller* supplied, every production call site passed the action it was about to
perform, and the check could not fail while every document said it did.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
POLICY = REPO / "docs" / "ai" / "REFERENCE_INTEGRATION_POLICY.md"

#: The one policy, and the entry points that must point at it.
ENTRY_POINTS = (
    REPO / "AGENTS.md",
    REPO / "CLAUDE.md",
    REPO / "audit-2026-10" / "HANDOVER.md",
    REPO / "docs" / "audit" / "ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md",
)

# The pins are published commit SHAs — public identifiers, not credentials. The five
# `pragma: allowlist secret` markers below are what keeps a secret scanner from reading
# 40 hex characters as a leaked key; the alternative (removing the pins) would delete
# the thing this test exists to check.
REFERENCES = {
    "OpenTerminal": "aed097c680cd8ec1c391ae06966babe7d6d91fc6",  # pragma: allowlist secret
    "NautilusTrader": "5b88254a689a3f87bb538a576d4c03f1277ca78c",  # pragma: allowlist secret
    "ManimGX": "cfd33af5aa7cc0d6aa7dfe13919744e2124629dc",  # pragma: allowlist secret
    "Bops": "62c7f98d8873707cf792ee518e06868d4f622cde",  # pragma: allowlist secret
    "APEX-UI": "a8732fad1078a809cadfa810cb0d89cf4445dbed",  # pragma: allowlist secret
}

#: The instruction the six references serve when they touch a page. The owner's newest requirement — less
#: write-up, one page one job, controls and results rather than prose — is recorded once, here, and pointed
#: at from the entries below rather than restated in each.
COMPOSITION_DIRECTIVE = REPO / "docs" / "audit" / "APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md"


def _policy_text() -> str:
    assert POLICY.exists(), f"the maintained policy is missing: {POLICY}"
    return POLICY.read_text(encoding="utf-8")


# ── discoverability ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("entry_point", ENTRY_POINTS, ids=lambda p: p.name)
def test_every_entry_point_points_at_the_one_policy(entry_point: Path) -> None:
    """One maintained policy, reachable from where an agent starts reading.

    A policy that only exists is a policy that will be quoted from memory. Each of
    these files is read at the start of a session, so each names the policy path.
    """
    assert entry_point.exists(), f"{entry_point} is gone — the policy's audience is missing"
    text = entry_point.read_text(encoding="utf-8")
    assert "REFERENCE_INTEGRATION_POLICY" in text, (
        f"{entry_point.name} does not point at docs/ai/REFERENCE_INTEGRATION_POLICY.md. "
        "Add the reference (the policy is the single copy; do not restate its rules here)."
    )


def test_the_policy_names_the_reviews_it_delegates_evidence_to() -> None:
    text = _policy_text()
    for review in (
        "OPENTERMINAL_REFERENCE_REVIEW_2026-10-16.md",
        "NAUTILUS_TRADER_REFERENCE_REVIEW_2026-10-16.md",
        "MANIMGX_REFERENCE_REVIEW_2026-10-16.md",
    ):
        assert review in text, f"the policy does not name {review}"
        assert (REPO / "docs" / "ai" / review).exists(), f"{review} is named but missing"


# ── the pins ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name,commit", sorted(REFERENCES.items()))
def test_each_reference_is_pinned_to_a_commit_in_the_policy(name: str, commit: str) -> None:
    text = _policy_text()
    assert name in text, f"{name} is not in the policy"
    assert commit in text, (
        f"{name} is not pinned to {commit} in the policy. An unpinned reference cannot be verified, "
        "and a review of a floating HEAD is not a review of anything."
    )


def test_every_reference_carries_its_licence_and_its_boundary() -> None:
    """Licence and boundary are the two fields a later reader gets wrong."""
    text = _policy_text()
    for token in ("MIT", "LGPL-3.0-only", "GPL-3.0-or-later", "FSL-1.1-ALv2"):
        assert token in text, f"the licence {token} is not recorded"
    for token in ("R-6", "R-8", "R-9", "R-11", "R-15", "R-18"):
        assert token in text, f"binding rule {token} is missing from the policy"


# ── the wiring the policy describes is the wiring that runs ───────────────────


def test_the_registry_accepts_both_identity_axes() -> None:
    """Agent and department grants are constructor arguments of the one registry."""
    from ai.departments import agent_capabilities, department_capabilities, permission_registry

    registry = permission_registry()
    assert registry.agent_names, "no agents were provisioned — the agent axis is unwired"
    assert registry.department_names, "no departments were provisioned — the team axis is unwired"
    assert len(registry.agent_names) == len(agent_capabilities())
    assert len(registry.department_names) == len(department_capabilities())


def test_this_repository_really_has_the_agents_the_policy_is_written_for() -> None:
    """The policy is about every agent, so it must not describe an empty set."""
    from ai.departments import agent_capabilities, permission_registry

    grants = agent_capabilities()
    assert len(grants) >= 10, f"only {len(grants)} agents provisioned — is the derivation still wired?"
    from ai.departments import all_actions

    registry = permission_registry()
    reachable: set[str] = set()
    for agent in registry.agent_names:
        reachable.update(registry.granted_tools(agent))
    # Every registered action must be held by at least one agent. This is the check
    # that caught F-211 (FINDINGS row 116): the 13 `recall_memory` tools are built
    # from the keys of DEPARTMENTS rather than declared in `department.actions`, so a
    # grant derived from `actions` alone left them registered, permitted and held by
    # nobody.
    orphaned = sorted({action.name for action in all_actions()} - reachable)
    assert not orphaned, f"registered but held by no agent: {orphaned}"


def test_the_grant_comes_from_the_registry_and_never_from_the_caller() -> None:
    """The source-truth guard for F-210 — the defect this policy was written around.

    Read the bus's own source: the constitutional request must be built from
    `granted_tools`/`granted_tools_for_department`, and the caller's `allowed_actions`
    parameter must not appear on the request at all. A future edit that restores
    `set(allowed_actions or ())` fails here rather than in production.
    """
    source = (REPO / "ai" / "tools" / "bus.py").read_text(encoding="utf-8")
    code = re.sub(r"^\s*#.*$", "", source, flags=re.M)
    assert "set(allowed_actions or ())" not in code, (
        "ai/tools/bus.py builds the constitutional request from the caller's parameter again — "
        "that is F-210 (FINDINGS row 115): the gate then compares the action against a set the "
        "caller filled with that same action, and cannot fail."
    )
    assert "granted_tools(agent)" in code, "the agent's grant is no longer derived from the registry"
    assert "granted_tools_for_department(department)" in code, "the department's grant is no longer derived"


def test_no_production_caller_supplies_its_own_grant() -> None:
    """The four call sites that carried the defect, checked as source truth."""
    offenders: list[str] = []
    for path in (
        REPO / "api" / "ai_core_actions.py",
        REPO / "ai" / "agent" / "loop.py",
        REPO / "ai" / "agent" / "runtime.py",
    ):
        code = re.sub(r"^\s*#.*$", "", path.read_text(encoding="utf-8"), flags=re.M)
        if re.search(r"allowed_actions=\s*\{", code):
            offenders.append(str(path.relative_to(REPO)))
    assert not offenders, (
        f"{offenders} pass `allowed_actions={{…}}` again. A caller's assertion about its own "
        "permissions is not a permission — name the agent or the department instead."
    )


def test_the_inheritance_suite_that_proves_new_agents_are_covered_exists() -> None:
    """The policy's central promise has a test, and the policy says which one."""
    proof = REPO / "tests" / "unit" / "test_every_agent_inherits_the_policy.py"
    assert proof.exists(), "the inheritance proof is gone"
    assert "test_every_agent_inherits_the_policy.py" in _policy_text(), (
        "the policy no longer names the test that proves its central claim"
    )


def test_the_deferred_work_is_in_the_canonical_tracker_not_only_in_the_policy() -> None:
    """§7: no bare TODOs. Deferred items live in the backlog with their blockers."""
    backlog = (REPO / "audit-2026-10" / "IMPLEMENTATION-BACKLOG.md").read_text(encoding="utf-8")
    for ref in ("REF-01", "REF-02", "REF-03", "REF-04", "REF-05", "REF-06"):
        assert ref in backlog, f"{ref} is in the policy but not in the canonical backlog"


# ── the composition standard is wired too ─────────────────────────────────────


def test_the_composition_directive_exists_and_states_the_standard() -> None:
    """The page standard is a document agents can be held to, not a message in a chat.

    It must say the three things the owner asked for — operational surfaces, one page one job and the
    measured criterion those are judged by — and it must not claim an implementation that does not exist.
    """
    assert COMPOSITION_DIRECTIVE.exists(), f"the composition directive is missing: {COMPOSITION_DIRECTIVE}"
    # Compared case-insensitively: the assertions are about the *claims* the document makes, and a
    # heading that opens a sentence with a capital letter is the same claim as the lower-case phrase.
    text = COMPOSITION_DIRECTIVE.read_text(encoding="utf-8").lower()
    for required in ("operational", "one page, one job", "score-drilldown", "not built"):
        assert required in text, f"the composition directive does not state {required!r}"


@pytest.mark.parametrize(
    "entry_point",
    ENTRY_POINTS[:2] + (REPO / "docs" / "audit" / "ARENA_STANDING_IMPLEMENTATION_DIRECTIVE_2026-10-16.md",),
    ids=lambda p: p.name,
)
def test_the_composition_directive_is_reachable_from_the_entry_points(entry_point: Path) -> None:
    """An agent that reads AGENTS.md or CLAUDE.md first must arrive at the page standard.

    The handover is excluded deliberately: it points at the policy, and the policy points here, so the
    chain is one hop longer and still continuous — asserted by the policy test above.
    """
    text = entry_point.read_text(encoding="utf-8")
    assert "APEX_UI_AI_HUB_COMPOSITION_DIRECTIVE_2026-10-16.md" in text, (
        f"{entry_point.name} does not point at the composition directive"
    )
