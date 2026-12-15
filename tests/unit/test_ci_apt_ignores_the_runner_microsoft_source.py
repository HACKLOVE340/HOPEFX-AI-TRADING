"""CI's ``apt-get update`` must not depend on the runner image's Microsoft apt source.

On 2026-12-13 the hosted Ubuntu 26.04 runner carried a packages.microsoft.com
source that answered 403 and was "no longer signed". ``apt-get update`` then
exited 100, and the test shards that install ripgrep stopped before any test
ran (PR 451, shards (3.12, 3) and (3.12, 5)). Nothing the workflows install
comes from that source, so every workflow step that runs ``apt-get update``
first disables any source file that names packages.microsoft.com. The update
itself stays strict: a failing Ubuntu source still fails the step.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ci import workflow_apt_sources as apt
from scripts.ci.workflow_apt_sources import DISABLE, WORKFLOWS


def _apt_update_steps() -> list[tuple[str, str]]:
    return apt.apt_update_steps()


def test_there_are_apt_update_steps_to_check() -> None:
    assert len(_apt_update_steps()) >= 3, "expected the ripgrep installs in ci.yml, tests.yml and slow-tests.yml"


@pytest.mark.parametrize("workflow,preceding", _apt_update_steps(), ids=lambda v: v if v.endswith(".yml") else "")
def test_apt_update_disables_the_microsoft_source_first(workflow: str, preceding: str) -> None:
    assert DISABLE in preceding, f"{workflow}: apt-get update runs without disabling the runner's Microsoft source"


def test_the_update_itself_is_not_made_lenient() -> None:
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "sudo apt-get update" in line:
                assert "|| true" not in line, f"{path.name}: a failing Ubuntu source must still fail the step"


def test_the_check_passes_on_the_committed_workflows() -> None:
    assert apt.problems() == []
    assert apt.main([]) == 0


def test_the_check_refuses_an_unguarded_or_lenient_update(tmp_path: Path) -> None:
    (tmp_path / "bad.yml").write_text("steps:\n  - run: sudo apt-get update || true\n", encoding="utf-8")
    found = apt.problems(tmp_path)
    assert any("without disabling" in p for p in found), found
    assert any("must still fail" in p for p in found), found
    assert apt.main([str(tmp_path)]) == 1
