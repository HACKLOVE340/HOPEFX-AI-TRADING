"""The CI lock must not pin below a security floor production already enforces.

requirements.txt carries security floors: a requirement line whose comment names
a CVE, GHSA, PYSEC or SNYK id. requirements.lock honours them, but
requirements-ci.lock.txt (resolved from requirements-ci.txt) is a separate
resolution, and on 2026-11-30 it pinned oauthlib 4.0.0 below the floor
requirements.txt states with its advisory id; on 2026-12-04 dnspython,
opentelemetry-api and soupsieve were found the same way
(test_ci_lock_carries_published_security_fixes.py, which checks a hand-listed set).
This test checks EVERY advisory floor, so a floor added to requirements.txt later
is enforced on the CI lock without editing a list.

A pin is held to every requirements.txt line for that package whose environment
marker can apply where the pin's own marker applies. soupsieve has one floor per
Python range, so its >= 3.11.5 pin must meet >= 4.0.1 and its < 3.11.5 pin
must meet >= 2.8.4. Recovered from claude/dep-security
(8c2413a11); that commit's uv.lock half is not carried because main deleted
uv.lock (67860f4d0).
"""

from __future__ import annotations

import re
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
_ADVISORY = re.compile(r"\b(CVE-\d{4}-\d+|GHSA-[0-9a-z]{4}-|PYSEC-\d{4}-\d+|SNYK-[A-Z0-9-]+-\d+)", re.IGNORECASE)
_PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s;\\]+)\s*(?:;([^\\]*))?")

#: Interpreters the floors are judged on: one on each side of every
#: python_full_version / python_version boundary requirements.txt uses, and
#: every version CI and production run. A marker that does not mention Python
#: holds in all of them.
_PYTHONS = ("3.10.0", "3.11.0", "3.11.4", "3.11.5", "3.12.0", "3.13.0")


def _environment(py: str) -> dict[str, str]:
    major_minor = ".".join(py.split(".")[:2])
    return {
        "python_full_version": py,
        "python_version": major_minor,
        "sys_platform": "linux",
        "platform_system": "Linux",
        "os_name": "posix",
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
        "platform_machine": "x86_64",
        "extra": "",
    }


def _holds(marker: Marker | None, py: str) -> bool:
    return marker is None or marker.evaluate(_environment(py))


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


def _ci_lock_pins() -> list[tuple[str, str, str]]:
    out = []
    for line in (ROOT / "requirements-ci.lock.txt").read_text().splitlines():
        m = _PIN.match(line)
        if m:
            out.append((canonicalize_name(m.group(1)), m.group(2), (m.group(3) or "").strip()))
    return out


def _violations(pins: list[tuple[str, str, str]]) -> list[str]:
    """Each pin against every floor line that applies on an interpreter the pin applies on."""
    floors = _security_floors()
    bad = []
    for name, version, pin_marker in pins:
        reqs = floors.get(name)
        if not reqs:
            continue
        pin_env = Marker(pin_marker) if pin_marker else None
        for py in _PYTHONS:
            if not _holds(pin_env, py):
                continue
            broken = [str(r) for r in reqs if _holds(r.marker, py) and Version(version) not in r.specifier]
            if broken:
                bad.append(f"{name}=={version} on Python {py} (requirements.txt: {' | '.join(broken)})")
                break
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


# Review of PR #429 (Codex, 2026-12-07): two ways the check above could miss a downgrade.


def test_a_floor_named_by_a_snyk_id_is_enforced():
    # anyio and h11 name only SNYK-... ids in requirements.txt.
    floors = _security_floors()
    assert "anyio" in floors and "h11" in floors
    assert _violations([("anyio", "4.3.0", "")]) != []
    assert _violations([("h11", "0.14.0", "")]) != []


def test_a_pin_is_held_to_the_floor_for_its_own_python():
    # soupsieve 2.10 meets the < 3.11.5 floor (>=2.8.4) but not the >= 3.11.5 one
    # (>=4.0.1). An unmarked pin, or one for >= 3.11.5, must be refused; the pin
    # the lock actually carries for < 3.11.5 must pass.
    assert _violations([("soupsieve", "2.10", "")]) != []
    assert _violations([("soupsieve", "2.10", "python_full_version >= '3.11.5'")]) != []
    assert _violations([("soupsieve", "2.10", "python_full_version < '3.11.5'")]) == []
    assert _violations([("soupsieve", "4.0.1", "python_full_version >= '3.11.5'")]) == []
