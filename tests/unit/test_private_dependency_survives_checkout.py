"""Attested private dependencies must exist in Git, not only in a warm workspace."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def test_every_attested_private_runtime_and_fixture_file_is_tracked():
    prefix = "frontend/vendor/braces/"
    provenance = json.loads((ROOT / prefix / "UPSTREAM.json").read_text())
    required = {prefix + name for name in provenance["original_sha256"]}
    required.update(prefix + name for name in provenance["patched_sha256"])
    required.update(prefix + "upstream-test/" + name for name in provenance["test_sha256"])
    required.update(prefix + name for name in ("UPSTREAM.json", "PATCH.md", "LICENSE-AGPL"))
    tracked = set(subprocess.check_output(["git", "ls-files", "-z", "--", prefix], cwd=ROOT).decode().split("\0"))
    assert required <= tracked, f"attested files missing from the checkout: {sorted(required - tracked)}"
