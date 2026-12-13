"""The CI lock must not pin below a security floor production already enforces.

requirements.txt carries security floors: a requirement line whose comment names
a CVE, GHSA or PYSEC id. requirements.lock honours them, but
requirements-ci.lock.txt (resolved from requirements-ci.txt) is a separate
resolution, and on 2026-11-30 it pinned oauthlib 4.0.0 below the floor
requirements.txt states with its advisory id; on 2026-12-04 dnspython,
opentelemetry-api and soupsieve were found the same way
(test_ci_lock_carries_published_security_fixes.py, which checks a hand-listed set).
This test checks EVERY advisory floor, so a floor added to requirements.txt later
is enforced on the CI lock without editing a list.

A pin passes if it satisfies at least one requirements.txt line for that package
(soupsieve has one floor per Python range). Recovered from claude/dep-security
(8c2413a11); that commit's uv.lock half is not carried because main deleted
uv.lock (67860f4d0).
"""

from __future__ import annotations

import re
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from ai.supply_chain.sbom import parse_requirements

ROOT = Path(__file__).resolve().parents[2]
_ADVISORY = re.compile(r"\b(CVE-\d{4}-\d+|GHSA-[0-9a-z]{4}-|PYSEC-\d{4}-\d+)", re.IGNORECASE)
_PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)")


def _security_floors() -> dict[str, list[Requirement]]:
    # Every requirement line of a package counts once any of its lines names an
    # advisory: soupsieve's Python < 3.11.5 line carries no id of its own.
    lines: dict[str, list[Requirement]] = {}
    secured: set[str] = set()
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        spec, _, comment = line.partition("#")
        if not spec.strip():
            continue
        try:
            req = Requirement(spec.strip())
        except InvalidRequirement:
            continue
        name = canonicalize_name(req.name)
        lines.setdefault(name, []).append(req)
        if _ADVISORY.search(comment):
            secured.add(name)
    return {n: lines[n] for n in secured}


def _ci_lock_pins() -> list[tuple[str, str]]:
    """The CI lock's exact pins as the platform's own SBOM reads them (hash lines, markers)."""
    components = parse_requirements(ROOT / "requirements-ci.lock.txt")
    return [(canonicalize_name(c["name"]), c["version"]) for c in components if "version" in c]


def _ci_lock_pins_by_line() -> list[tuple[str, str]]:
    """The same pins read line by line, independently of the SBOM parser."""
    out = []
    for line in (ROOT / "requirements-ci.lock.txt").read_text().splitlines():
        m = _PIN.match(line)
        if m:
            out.append((canonicalize_name(m.group(1)), m.group(2)))
    return out


def _violations(pins: list[tuple[str, str]]) -> list[str]:
    floors = _security_floors()
    bad = []
    for name, version in pins:
        reqs = floors.get(name)
        if reqs and not any(Version(version) in r.specifier for r in reqs):
            bad.append(f"{name}=={version} (requirements.txt: {' | '.join(str(r) for r in reqs)})")
    return bad


def test_requirements_txt_states_security_floors():
    # Guard against the check passing because it found nothing to check.
    floors = _security_floors()
    assert len(floors) >= 10, sorted(floors)
    assert "oauthlib" in floors and "filelock" in floors


def test_ci_lock_honours_every_security_floor():
    pins = _ci_lock_pins()
    assert pins, "requirements-ci.lock.txt parsed to no pins"
    assert _violations(pins) == []


def test_the_sbom_reads_every_pin_of_the_ci_lock():
    # The floor check reads the lock through ai.supply_chain.sbom; a pin that parser
    # dropped (a hash continuation, a marker) would escape the check, so both readings
    # must agree pin for pin.
    assert _ci_lock_pins() == _ci_lock_pins_by_line()
