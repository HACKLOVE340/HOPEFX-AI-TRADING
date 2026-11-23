# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The docs checkers must not read sub-agent worktrees.

`.claude/worktrees/<agent>/` holds a full second checkout of the repository. The
`docs-registry` and `docs-freshness` hooks enumerate documents with
`scripts.docs_registry.discover`, which walked into it, so in the main checkout
every document of every live worktree was reported "on disk with no registry
entry" (and, being a copy, was also freshness-checked as living). The exclusion
is by REPO-RELATIVE prefix, so a real document that merely lives under a folder
named `worktrees` elsewhere is still governed.
"""

from __future__ import annotations

from pathlib import Path

from scripts.docs_freshness import checkable_documents
from scripts.docs_registry import Baseline, check, discover


def _tree(root: Path) -> None:
    for rel in (
        "docs/real_unregistered.md",
        "README.md",
        ".claude/worktrees/agent-x/docs/copy.md",
        ".claude/worktrees/agent-x/README.md",
        "docs/worktrees/not_an_agent_checkout.md",
    ):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# x\n", encoding="utf-8")


def test_discover_skips_agent_worktrees_only(tmp_path: Path) -> None:
    _tree(tmp_path)
    found = discover(tmp_path)
    assert "docs/real_unregistered.md" in found, "harness is live: a real document is found"
    assert "docs/worktrees/not_an_agent_checkout.md" in found, "only .claude/worktrees is skipped"
    assert not [p for p in found if p.startswith(".claude/worktrees")]


def test_unregistered_doc_in_real_tree_is_still_reported_but_worktree_copy_is_not(tmp_path: Path) -> None:
    _tree(tmp_path)
    findings = check([], discover(tmp_path), Baseline(), root=tmp_path)
    details = " ".join(f.detail for f in findings if f.rule == "unregistered")
    assert "docs/real_unregistered.md" in details
    assert ".claude/worktrees" not in details


def test_freshness_does_not_check_worktree_copies(tmp_path: Path) -> None:
    _tree(tmp_path)
    docs = checkable_documents(tmp_path)
    assert "docs/real_unregistered.md" in docs
    assert not [p for p in docs if p.startswith(".claude/worktrees")]
