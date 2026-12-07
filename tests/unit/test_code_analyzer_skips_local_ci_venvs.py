"""The analyzer must not scan the interpreters local CI builds.

`scripts/local_ci.py --setup` puts full virtualenvs under `.local_ci/venvs`.
`.venv` and `venv` were already skipped; `.local_ci` was not, so with the venvs
present the 2000-file cap filled with site-packages and the "repo scans to zero
analyzer findings" gate in `scripts/verify_skill_claims.py` read ~500 findings
that were not the repo's.
"""

from pathlib import Path

from security.code_analyzer import scan_codebase


import pytest


@pytest.fixture
def tree(tmp_path_factory):
    # Neutral name: the analyzer skips paths that look like test files, and
    # tmp_path is named after the test function.
    return tmp_path_factory.mktemp("scan")


_DEFECT = "import numpy as np\n\n\ndef f(y, t):\n    return float(y[t == 1].mean() - y[t == 0].mean())\n"


def _issues(root: Path) -> set[str]:
    return {i.file for i in scan_codebase(root=root)}


def test_a_defect_in_repo_code_is_still_found(tree):
    (tree / "pkg").mkdir()
    (tree / "pkg" / "m.py").write_text(_DEFECT)
    # Guard against the test passing because the rule stopped firing at all.
    assert any(f.endswith("m.py") for f in _issues(tree))


def test_local_ci_venvs_are_not_scanned(tree):
    site = tree / ".local_ci" / "venvs" / "py3.12" / "lib" / "site-packages" / "pkg"
    site.mkdir(parents=True)
    (site / "m.py").write_text(_DEFECT)
    assert _issues(tree) == set()
