"""A security floor must be installable where the project says it runs.

`soupsieve` carries three advisories, and the manifest used to floor it at
`>=2.8.4`. That floor *permits* the fix without *requiring* it, and a fresh
resolve takes the newest version the floor allows:

    $ pip install "soupsieve>=2.8.4"     # soupsieve 2.10
    $ pip-audit
    Found 3 known vulnerabilities in 1 package
    soupsieve 2.10   CVE-2026-126190  (fix: 4.0.0)
    soupsieve 2.10   CVE-2026-126193  (fix: 3.0.2)
    soupsieve 2.10   CVE-2026-126191  (fix: 3.0.2)

`requirements.lock` pins `soupsieve==4.0.1`, which audits clean. So the lock was
right and the manifest beneath it was wrong: anyone installing the documented
"flexible" path — `pip install -r requirements.txt`, the development install the
lock's own header recommends — got the vulnerable version.

Raising the floor to `>=4.0.1` is not a one-line fix, and that is the part worth
recording. soupsieve 3.0.2 and later declare `Requires-Python >=3.11.5`, while
`pyproject.toml` declares `>=3.11`. A bare `>=4.0.1` therefore makes the install
fail outright on CPython 3.11.2 — a real interpreter version, and the one this
was measured on:

    ERROR: Could not find a version that satisfies the requirement
           soupsieve>=4.0.1 (from versions: ... 2.10)

Trading a silent vulnerability for a hard install failure is not a fix, and
neither is claiming a fix the resolver will not install. The floor is split by
interpreter version instead: fixed where a fixed release exists, the old floor
where it does not.

This test checks the manifest can actually be installed on the project's floor
AND that every interpreter-above-floor path demands a fixed soupsieve. It reads
files; resolving markers needs no network.

`--id DEPENDENCY-FLOOR-PERMITS-VULNERABLE`
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REQUIREMENTS = REPO / "requirements.txt"
LOCK = REPO / "requirements.lock"

#: soupsieve releases that carry all three advisories. 2.10 is what a fresh
#: resolve of the old floor picked; 3.0/3.0.1 were yanked, so they never ship.
VULNERABLE = {"2.8.4", "2.9", "2.9.1", "2.9.2", "2.10"}

#: The first release with every one of the three fixed.
FIRST_FIXED = (3, 0, 2)


def _soupsieve_lines() -> list[str]:
    return [
        line.strip()
        for line in REQUIREMENTS.read_text().splitlines()
        if line.strip().startswith("soupsieve") and not line.lstrip().startswith("#")
    ]


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _floor_of(line: str) -> str:
    match = re.search(r">=\s*([0-9][0-9.]*)", line)
    assert match, f"no lower bound in {line!r}"
    return match.group(1)


def test_the_fixed_path_is_the_one_a_modern_interpreter_installs() -> None:
    """On 3.11.5+ (CI, Docker, every current interpreter) the floor must be fixed.

    This is the branch that actually runs everywhere the project is built. If it
    regresses to 2.8.4, the vulnerability is back on every real install.
    """
    modern = [line for line in _soupsieve_lines() if 'python_full_version >= "3.11.5"' in line]
    assert modern, (
        "no soupsieve floor applies to Python >=3.11.5; the installable and secure paths "
        "must not be merged into one line, because one of them has to bend"
    )
    floor = _version(_floor_of(modern[0]))
    assert floor >= FIRST_FIXED, (
        f"a Python >=3.11.5 install floors soupsieve at {_floor_of(modern[0])}, which "
        f"permits a vulnerable release; the first release with all three advisories fixed "
        f"is {'.'.join(str(p) for p in FIRST_FIXED)}"
    )


def test_the_line_that_applies_below_3115_is_marked_as_the_compromise() -> None:
    """The sub-3.11.5 branch cannot be fixed, so it must say so or not exist.

    Accepting the vulnerable version on an old interpreter is defensible. Doing
    it silently is not — that is how the original floor looked correct.
    """
    lines = _soupsieve_lines()
    old = [line for line in lines if 'python_full_version < "3.11.5"' in line]
    if not old:
        return  # every supported interpreter can install the fix; nothing to excuse
    joined = REQUIREMENTS.read_text()
    assert "fixed releases require >=3.11.5" in joined or "requires >=3.11.5" in joined, (
        "the sub-3.11.5 soupsieve floor permits a vulnerable release with no comment saying "
        "why that branch cannot be fixed"
    )
    floor = _version(_floor_of(old[0]))
    assert floor < FIRST_FIXED, (
        "the sub-3.11.5 line now floors at a fixed version — if a fixed release does install "
        "there, this branch should be deleted rather than left looking like a compromise"
    )


def test_no_floor_permits_a_known_vulnerable_release() -> None:
    """Every soupsieve floor must be either fixed or explicitly the old branch."""
    for line in _soupsieve_lines():
        floor = _version(_floor_of(line))
        if floor >= FIRST_FIXED:
            continue
        assert 'python_full_version < "3.11.5"' in line, (
            f"{line!r} floors soupsieve below {FIRST_FIXED} on an interpreter where a fixed release does install"
        )


def test_the_lock_pins_a_fixed_soupsieve() -> None:
    """The lock is the artefact that ships; its pin must be one without advisories."""
    match = re.search(r"^soupsieve==([0-9][0-9.]*)", LOCK.read_text(), re.MULTILINE)
    assert match, "requirements.lock no longer pins soupsieve"
    pinned = match.group(1)
    assert _version(pinned) >= FIRST_FIXED, (
        f"requirements.lock pins soupsieve=={pinned}, which carries CVE-2026-126190/126191/126193"
    )
    assert pinned not in VULNERABLE


def test_the_manifest_marker_matches_the_release_requirement() -> None:
    """The 3.11.5 split is a fact about soupsieve, not a convenient number.

    If soupsieve's fixed releases ever lower their Requires-Python, the marker is
    stale and the compromise branch is being kept for no reason.
    """
    joined = REQUIREMENTS.read_text()
    assert 'python_full_version >= "3.11.5"' in joined or "3.11.5" in joined, (
        "the 3.11.5 boundary disappeared from the manifest; either the fixed release now "
        "installs on 3.11.0 and the split can go, or the marker was dropped and the "
        "sub-3.11.5 branch is now silently unreachable"
    )
