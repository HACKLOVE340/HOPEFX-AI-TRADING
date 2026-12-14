# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The gate that refuses a route-named chunk group must be able to fail.

## Why these cases

`scripts/ci/gate_frontend_initial_payload.py` exists because a `manualChunks` group
named after a route directory makes the whole route bundle eager on every page —
measured here at 3,187 kB raw / 808 kB gzipped fetched before first paint, on a tree
whose routing was already lazy. A build does not fail, total bytes barely move, and no
other control notices. So this file's job is to prove the gate notices, four ways:

1. the clean config passes (a gate that fails everything is not a control);
2. re-adding one route group fails it, with the chunk named in the message;
3. a shared-module group is NOT failed — the fix is "group shared modules", so a gate
   that refused that would push people to delete the useful half;
4. a commented-out group is NOT failed, because the first version of this gate read
   prose as code in the opposite direction and passed on a genuinely broken tree.

Case 4 is the one that found a real bug before the gate shipped: stripping comments
with `/* … */` over the whole file matched the `/*` inside a line comment
("Only /api/status/* goes to the backend") and deleted the parser's input. The config
still says that sentence today, so the old approach would still be silently blind.

The last two cases pin the measurement helper, which must report "unmeasured" for a
tree with no build rather than a 0 kB payload — an absent number, not a clean one.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit._frontend_build import skip_unless_real_frontend_build

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
GATE = REPO / "scripts" / "ci" / "gate_frontend_initial_payload.py"
MEASURE = REPO / "scripts" / "frontend_initial_payload.py"
CONFIG = REPO / "frontend" / "vite.config.ts"

ROUTE_GROUP = (
    "          if (id.includes('pages/SuperAdminDashboard') ||\n"
    "              id.includes('pages/superadmin/')) {\n"
    "            return 'app-superadmin';\n"
    "          }\n"
)
SHARED_GROUP = (
    "          if (id.includes('components/panels/')) {\n            return 'app-panels-extra';\n          }\n"
)
ANCHOR = "        manualChunks(id: string) {\n"


def _fixture(tmp_path: Path, config_text: str) -> Path:
    """A tree holding only what the gate reads, with the config replaced.

    `static/` is deliberately absent: the payload half must report UNMEASURED here
    without failing the shape half, and copying the build would make the fixture slow.
    """
    root = tmp_path / "repo"
    (root / "frontend").mkdir(parents=True)
    (root / "frontend" / "vite.config.ts").write_text(config_text, encoding="utf-8")
    return root


def _gate(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE), "--root", str(root)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_the_clean_config_passes():
    """Positive control: the shipped config is accepted, not merely unrefused."""
    proc = _gate(REPO)
    assert proc.returncode == 0, proc.stderr
    assert "PASS" in proc.stdout


def test_a_route_named_group_fails_it(tmp_path):
    """The defect, injected: one group named after a route directory.

    The injection is asserted before the gate runs, because "the gate failed" is worth
    nothing unless the tree was actually changed — the first attempt at this test
    inserted the block outside `manualChunks`, where it belongs to no check, and the
    gate correctly passed a tree the test believed was broken.
    """
    src = CONFIG.read_text(encoding="utf-8")
    assert src.count(ANCHOR) == 1, "the anchor moved — update this fixture"
    injected = src.replace(ANCHOR, ANCHOR + ROUTE_GROUP)
    assert "return 'app-superadmin';" in injected
    root = _fixture(tmp_path, injected)

    proc = _gate(root)
    assert proc.returncode == 1, f"expected a refusal, got exit {proc.returncode}: {proc.stdout}"
    assert "app-superadmin" in proc.stderr
    assert "eager" in proc.stderr.lower(), "the message must say WHY this is a problem"


def test_a_shared_module_group_is_not_refused(tmp_path):
    """The recommended fix must be allowed, or the gate pushes people to delete both.

    `app-panels` and `app-ui` group modules many pages import; they cannot acquire the
    entry's static edges on their own, because nothing route-specific lives in them.
    """
    src = CONFIG.read_text(encoding="utf-8")
    injected = src.replace(ANCHOR, ANCHOR + SHARED_GROUP)
    assert "app-panels-extra" in injected
    proc = _gate(_fixture(tmp_path, injected))
    assert proc.returncode == 0, proc.stderr


def test_a_commented_out_group_is_not_refused(tmp_path):
    """Prose about the defect must not read as the defect.

    Every removed group is named in the comment above `chunkSizeWarningLimit`, so a
    parser that scans prose would fail the very config that fixed the problem — the
    inversion this repository records as F255.
    """
    commented = "\n".join(
        f"          // {line.strip()}"
        if line.strip().startswith(("if (id.includes('pages/", "id.includes('pages/", "return 'app-"))
        else line
        for line in ROUTE_GROUP.splitlines()
    )
    src = CONFIG.read_text(encoding="utf-8")
    injected = src.replace(ANCHOR, ANCHOR + commented + "\n")
    assert "// return 'app-superadmin';" in injected
    root = _fixture(tmp_path, injected)

    proc = _gate(root)
    assert proc.returncode == 0, f"a comment must not fail the gate: {proc.stderr}"


def test_a_missing_build_is_unmeasured_not_zero(tmp_path):
    """`--require-build` refuses; without it the gate passes and says UNMEASURED."""
    root = _fixture(tmp_path, CONFIG.read_text(encoding="utf-8"))
    assert not (root / "static").exists()

    lenient = _gate(root)
    assert lenient.returncode == 0, lenient.stderr
    assert "UNMEASURED" in lenient.stdout
    assert "0 kB" not in lenient.stdout, "an absent payload must never print as zero"

    strict = subprocess.run(
        [sys.executable, str(GATE), "--root", str(root), "--require-build"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert strict.returncode == 1, strict.stdout


def test_the_eager_rel_set_and_the_pattern_agree():
    """The helper's comment says the two lists are kept in step; this is that promise.

    Asserted from the source text so the test does not depend on importing a script by
    path: `index.html` may gain a preload kind, and the regex is where the count comes
    from, so the pair drifting apart would silently under-report the payload.
    """
    # The helper is committed (scripts/frontend_initial_payload.py). This was a skipif on its
    # absence, which hid a deleted helper as a skip; a missing file now fails here.
    assert MEASURE.is_file(), f"{MEASURE} is missing"
    text = MEASURE.read_text(encoding="utf-8")
    rels = re.search(r"EAGER_RELS = \(([^)]*)\)", text)
    pattern = re.search(r"_LINK_HREF = re\.compile\(r\'([^\']+)\'", text)
    assert rels and pattern, "the helper's shape changed — re-measure"
    listed = re.findall(r'"([a-z]+)"', rels.group(1))
    found = re.findall(r"\(\?:([a-z|]+)\)", pattern.group(1))[0].split("|")
    assert listed == found, f"EAGER_RELS {listed} != pattern {found}"


def test_the_measured_payload_is_reported_from_the_real_build():
    """Against a real build the helper must produce numbers, and the gate must use them.

    The budget is not re-asserted here — the gate does that — this asserts the number
    exists, because a payload helper that returns an empty file list on a tree that has
    a build would make every budget check vacuously green.
    """
    skip_unless_real_frontend_build(REPO)
    proc = subprocess.run(
        [sys.executable, str(MEASURE), "--dist", str(REPO / "static"), "--json"],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    import json

    data = json.loads(proc.stdout)
    assert data["files"] > 0, "an eager set of zero files on a real build is a broken reader"
    assert data["raw_kb"] > 0
    assert not data["missing_from_disk"], f"index.html names files that are absent: {data['missing_from_disk']}"
    shutil.which("node")  # keeps the import honest: this test only means something with a build present
