"""The dev and CI locks must not pin below a security floor production already enforces.

requirements.txt carries security floors (a requirement line whose comment names
a CVE, GHSA or PYSEC id). requirements.lock honours them, but uv.lock (resolved
from pyproject.toml) and requirements-ci.lock.txt (resolved from
requirements-ci.txt) are separate resolutions. Measured on 2026-11-30 they had
drifted: uv.lock pinned brotli 1.2.0, dnspython 2.8.0, filelock 3.32.5,
msgpack 1.2.2, oauthlib 4.0.0 and opentelemetry-api 1.44.0, and the CI lock
pinned oauthlib 4.0.0 — every one below a floor requirements.txt states with its
advisory id. GitHub's Dependabot reads uv.lock, so the drift showed up as open
alerts against versions production no longer ships, and CI tested against them.

A pin passes if it satisfies at least one requirements.txt line for that package
(soupsieve has one floor per Python range).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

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
    out = []
    for line in (ROOT / "requirements-ci.lock.txt").read_text().splitlines():
        m = _PIN.match(line)
        if m:
            out.append((canonicalize_name(m.group(1)), m.group(2)))
    return out


def _uv_lock_pins() -> list[tuple[str, str]]:
    data = tomllib.loads((ROOT / "uv.lock").read_text())
    return [(canonicalize_name(p["name"]), p["version"]) for p in data["package"]]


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


def test_uv_lock_honours_every_security_floor():
    pins = _uv_lock_pins()
    assert pins, "uv.lock parsed to no packages"
    assert _violations(pins) == []


def test_ci_lock_honours_every_security_floor():
    pins = _ci_lock_pins()
    assert pins, "requirements-ci.lock.txt parsed to no pins"
    assert _violations(pins) == []
