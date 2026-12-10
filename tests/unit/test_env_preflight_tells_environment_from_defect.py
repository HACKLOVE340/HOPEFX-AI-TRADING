"""The environment preflight must distinguish a broken machine from a broken repo.

Three times in one session `correction_register.py --check` reported findings as
UNVERIFIED that the committed document called FIXED, and every time the cause was
a missing wheel in the sandbox, not a defect. A register summary of
`OPEN 6 · UNVERIFIED 9` against `OPEN 4 · UNVERIFIED 2` reads as nine new bugs.

This preflight exists so that never happens silently again. Its own failure mode
matters, though: a preflight that reports "all good" when nothing is importable is
worse than none, because it launders a broken environment into a clean bill of
health. So the tests below check it is honest in BOTH directions — it reports
absence, and it does not report absence when the module is there.

`--id F281`
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

SCRIPT = REPO / "scripts/ci/env_preflight.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=REPO,
        timeout=120,
        check=False,
    )


def test_the_preflight_exists():
    assert SCRIPT.is_file(), (
        "scripts/ci/env_preflight.py is gone. Without it, a fresh clone's register "
        "numbers silently under-report as UNVERIFIED and the next reader chases "
        "defects that are missing packages."
    )


def test_it_probes_real_modules_not_a_requirements_file():
    """A preflight that reads requirements.txt reports what SHOULD be installed.

    Only an import reports what IS installed, which is the question being asked.
    """
    source = SCRIPT.read_text()
    assert "importlib.import_module" in source, (
        "the preflight does not import anything, so it cannot answer whether this machine can measure the repository"
    )
    # Match the OPERATION, not the filename appearing anywhere in the file. A
    # Requirement's reason legitimately says "requirements.txt pins it", so the
    # first version of this assertion failed on correct output — and so did the
    # F281 probe, and so did the F280 probe. Four times. The question is whether
    # the preflight PARSES that file, not whether it mentions it.
    import re as _re

    assert not _re.search(r"open\(\s*.requirements\.txt|read_text\(\s*.requirements", source), (
        "the preflight reads requirements.txt instead of importing; that file can list a "
        "package that is not installed and cannot detect one installed under a different "
        "import name (pyjwt -> jwt)"
    )


def test_it_reports_a_missing_module(tmp_path):
    """Behaves correctly when something IS absent.

    Runs the script with a module name that cannot exist, so the assertion does not
    depend on how complete this particular machine happens to be. Testing "it says
    OK on my machine" would pass forever and prove nothing.
    """
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; sys.path.insert(0, 'scripts/ci'); "
                "import env_preflight as p; "
                "p.REQUIREMENTS = (p.Requirement('__no_such_module_hopefx__', 'x', 'test'),); "
                "raise SystemExit(p.main([]))"
            ),
        ],
        capture_output=True,
        text=True,
        cwd=REPO,
        timeout=120,
        check=False,
    )
    assert result.returncode == 1, (
        "the preflight returned success for an unimportable module; it would report a "
        f"broken environment as clean. stdout={result.stdout!r}"
    )
    assert "__no_such_module_hopefx__" in result.stdout


def test_it_reports_success_when_everything_is_present():
    """The opposite direction. Without this, a preflight hardcoded to fail passes
    the test above and is useless."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; sys.path.insert(0, 'scripts/ci'); "
                "import env_preflight as p; "
                "p.REQUIREMENTS = (p.Requirement('sys', 'x', 'always present'),); "
                "raise SystemExit(p.main([]))"
            ),
        ],
        capture_output=True,
        text=True,
        cwd=REPO,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, (
        f"the preflight failed for a module that is always importable. stdout={result.stdout!r}"
    )


def test_it_installs_nothing():
    """It reports; a person decides. Installing silently would make the environment
    a side effect of running a check.

    Note what is and is not forbidden. The script legitimately *prints*
    "pip install --break-system-packages ..." so a reader can copy it; what it must
    never do is execute it. My first version of this test banned the string, which
    failed on the very behaviour I wanted — a test that forbids the appearance of
    the remedy is not testing whether the remedy was applied.
    """
    source = SCRIPT.read_text()
    for forbidden in ("import subprocess", "os.system(", "subprocess.run(", "check_call("):
        assert forbidden not in source, f"the preflight contains {forbidden!r}; it must print the fix, not perform it"
    # It must still PRINT the fix, or the reader cannot act on the report.
    assert "pip install" in source, "the preflight no longer prints a fix command"


def test_it_names_why_each_module_is_needed():
    """Absence has to be traceable to a probe, or the reader cannot judge whether
    to care."""
    source = SCRIPT.read_text()
    assert "why:" in source or "why " in source
    # Every requirement in the table carries a non-empty reason.
    import re

    entries = re.findall(r'Requirement\(\s*"([^"]+)",\s*"[^"]+",\s*((?:"[^"]*"\s*)+)', source)
    assert entries, "no Requirement entries parsed; this test cannot see the table"
    for module, why in entries:
        assert len(why.strip().strip('"')) > 10, f"{module} has no usable reason"
