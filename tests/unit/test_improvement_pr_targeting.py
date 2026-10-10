from __future__ import annotations

import hashlib

import pytest

pytestmark = pytest.mark.unit


def test_improvement_proposal_binds_the_source_reviewed_by_humans(monkeypatch, tmp_path):
    from ai.improve import proposal
    from ai.improve.finding import Finding

    target = tmp_path / "sample.py"
    target.write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(proposal, "_ROOT", tmp_path)
    monkeypatch.setattr(proposal, "_validate", lambda *_args, **_kwargs: None)

    finding = Finding(
        path="sample.py",
        line=1,
        check="unit",
        claim="change x",
        snippet="x = 1",
        severity="low",
    )
    prepared = proposal.prepare(finding, new_source="x = 2\n", proposer="test")
    entry = prepared.as_queue_entry()

    assert entry["file"] == "sample.py"
    assert entry["base_sha256"] == hashlib.sha256(b"x = 1\n").hexdigest()


def test_full_file_pr_refuses_a_stale_reviewed_base():
    from security.github_pr_publisher import _prepare_target_content

    with pytest.raises(RuntimeError, match="changed after proposal"):
        _prepare_target_content(
            "x = 3\n",
            original_code="",
            fix_code="x = 2\n",
            replace_entire_file=True,
            expected_base_sha256=hashlib.sha256(b"x = 1\n").hexdigest(),
        )


def test_full_file_pr_replaces_exact_target_not_a_patch_stub():
    from security.github_pr_publisher import _prepare_target_content, _safe_target_file

    assert _safe_target_file("ai/improve/walker.py") == "ai/improve/walker.py"
    assert (
        _prepare_target_content(
            "x = 1\n",
            original_code="",
            fix_code="x = 2\n",
            replace_entire_file=True,
            expected_base_sha256=hashlib.sha256(b"x = 1\n").hexdigest(),
        )
        == "x = 2\n"
    )


@pytest.mark.parametrize("path", ["../outside.py", "/etc/passwd", ".git/config"])
def test_explicit_pr_target_rejects_path_escape(path):
    from security.github_pr_publisher import _safe_target_file

    with pytest.raises(ValueError):
        _safe_target_file(path)
