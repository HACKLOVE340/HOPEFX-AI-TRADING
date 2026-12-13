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

import re
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
DISABLE = "grep -qs packages.microsoft.com"


def _apt_update_steps() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"sudo apt-get update[^\n]*", text):
            found.append((path.name, text[max(0, match.start() - 400) : match.start()]))
    return found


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
