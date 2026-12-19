"""Formatting hooks must not rewrite the user's byte-attested source."""

import re

import yaml

from scripts.check_research_source_integrity import ROOT, mismatches

RAW = "docs/ai/research/2026-12-17/raw/text.txt"
WORKING = "docs/ai/research/2026-12-17/working/compendium-working.md"


def test_original_research_sources_keep_their_recorded_hashes():
    assert mismatches(ROOT) == []


def test_integrity_checker_detects_changed_and_missing_files(tmp_path):
    import hashlib

    target = tmp_path / "source.txt"
    target.write_bytes(b"original")
    sources = {"source.txt": hashlib.sha256(b"original").hexdigest()}
    assert mismatches(tmp_path, sources) == []
    target.write_bytes(b"altered")
    assert mismatches(tmp_path, sources) == ["source.txt"]
    target.unlink()
    assert mismatches(tmp_path, sources) == ["source.txt"]


def test_only_attested_compendium_paths_are_exempt_from_byte_changing_hooks():
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())
    hooks = {hook["id"]: hook for repo in config["repos"] for hook in repo["hooks"]}
    for hook_id in ("trailing-whitespace", "end-of-file-fixer", "check-added-large-files"):
        pattern = re.compile(hooks[hook_id]["exclude"])
        assert pattern.search(RAW)
        assert pattern.search(WORKING)
        assert not pattern.search("docs/ai/research/2026-12-17/working/unrelated.md")
        assert not pattern.search("docs/ai/research/2026-12-17/raw/unrelated.txt")
