"""The CI lock and both manifests carry every published fix the production lock carries.

Measured 2026-12-04 with pip-audit 2.10.1 (``--no-deps --disable-pip``, PyPI
service) — docs/audit/DEPENDENCY_SECURITY_2026-12-04.md:

* ``requirements.lock`` (the production pins) audits clean of every advisory that
  has a published fix: only chromadb and ecdsa remain, and neither has one.
* ``requirements-ci.lock.txt`` (the hashed set every CI job installs) still pinned
  ``dnspython==2.9.0``, ``opentelemetry-api==1.45.1`` and ``soupsieve==2.10``,
  each with a published fix the production lock already had. So the suite was
  testing a dependency set production does not ship, and the CI lock — the one
  file with ``--require-hashes`` — was the less secure of the two.
* ``requirements.txt`` floored ``dnspython>=2.9.0`` and ``opentelemetry-api>=1.45.1``:
  a fresh resolve on the documented flexible path could still pick the version the
  lock had moved off (the DEPENDENCY-FLOOR-PERMITS-VULNERABLE shape, see
  ``test_soupsieve_floor_is_installable.py``).

This file reads pins and markers only; it needs no network and no install. It
evaluates markers for the production interpreter (CPython 3.12, the Dockerfile)
and for 3.11.5+, where every fixed release listed here installs.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from scripts.ci.gate_dependency_audit_report import InvalidReport, assess

ROOT = Path(__file__).resolve().parents[2]

# (package, first fixed version, advisory). Only advisories with a published fix.
FIXED = [
    ("dnspython", "2.9.2", "CVE-2026-128089 / GHSA-vvf4-9x63-8xvv"),
    ("opentelemetry-api", "1.45.2", "CVE-2026-126360 / GHSA-mf5v-w3w3-f6cg"),
    ("soupsieve", "4.0.0", "CVE-2026-126190 / GHSA-mmhr-3c5m-f64f (and 126191/126193, fixed 3.0.2)"),
]

VULNERABLE_RELEASE = {"dnspython": "2.9.0", "opentelemetry-api": "1.45.1", "soupsieve": "2.10"}


def test_a_missing_pypi_measurement_cannot_be_reported_clean() -> None:
    with pytest.raises(InvalidReport, match="no Python dependencies were measured"):
        assess({}, "pypi", 0)


ENVIRONMENTS = [
    {"python_version": "3.12", "python_full_version": "3.12.3", "sys_platform": "linux"},
    {"python_version": "3.11", "python_full_version": "3.11.5", "sys_platform": "linux"},
]

_PIN_LINE = re.compile(r"^[A-Za-z0-9][^\s\\]*==[^\s\\;]+(\s*;[^\\#]+)?")


def _requirements(path: Path) -> list[Requirement]:
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        m = _PIN_LINE.match(raw) if "==" in raw.split("#", 1)[0] else None
        line = m.group(0) if m else raw.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "#")):
            continue
        try:
            out.append(Requirement(line))
        except ValueError:
            continue
    return out


def _applicable(path: Path, name: str, env: dict) -> list[Requirement]:
    want = canonicalize_name(name)
    return [
        r
        for r in _requirements(path)
        if canonicalize_name(r.name) == want and (r.marker is None or r.marker.evaluate(env))
    ]


@pytest.mark.parametrize("env", ENVIRONMENTS, ids=lambda e: e["python_full_version"])
@pytest.mark.parametrize("lock", ["requirements.lock", "requirements-ci.lock.txt"])
@pytest.mark.parametrize("name,fixed,advisory", FIXED, ids=[f[0] for f in FIXED])
def test_every_applicable_lock_pin_is_at_or_above_the_fix(lock, name, fixed, advisory, env):
    reqs = _applicable(ROOT / lock, name, env)
    assert reqs, f"{lock} pins no {name} for Python {env['python_full_version']}"
    for req in reqs:
        (spec,) = req.specifier
        assert spec.operator == "=="
        assert Version(spec.version) >= Version(fixed), f"{lock}: {req} predates the fix for {advisory}"


@pytest.mark.parametrize("env", ENVIRONMENTS, ids=lambda e: e["python_full_version"])
@pytest.mark.parametrize("manifest", ["requirements.txt", "requirements-ci.txt"])
@pytest.mark.parametrize("name,fixed,advisory", FIXED, ids=[f[0] for f in FIXED])
def test_manifest_floor_refuses_the_vulnerable_versions(manifest, name, fixed, advisory, env):
    reqs = _applicable(ROOT / manifest, name, env)
    assert reqs, f"{manifest} states no floor for {name}; a fresh resolve may pick a version before {fixed}"
    # A published release inside the vulnerable range; a floor that admits it
    # permits the advisory.
    probe = VULNERABLE_RELEASE[name]
    assert Version(probe) < Version(fixed)
    for req in reqs:
        assert not req.specifier.contains(probe, prereleases=True), (
            f"{manifest}: `{req}` still admits {name} {probe} ({advisory})"
        )


# filelock: measured 2026-12-06 with the same pip-audit command the hosted
# ``safety`` job runs. ``requirements.lock`` pinned ``filelock==4.2.9``, which
# carries 30 advisories (CVE-2026-144333 through CVE-2026-144405; one is also
# fixed in 4.2.12, the other 29 only in 4.3.0), so the gate reported
# "30 blocking". 4.3.0 is the first release PyPI lists with none of them.
# Not in FIXED: ``requirements-ci.lock.txt`` and ``requirements-ci.txt`` pin no
# filelock, and FIXED asserts all four files. These cover the production lock
# and its manifest only.
FILELOCK_FIXED = "4.3.0"
# 4.2.12, the newest 4.2.x, still carries 29 of the 30 plus one advisory of its own.
FILELOCK_VULNERABLE = ("4.2.9", "4.2.12")


@pytest.mark.parametrize("env", ENVIRONMENTS, ids=lambda e: e["python_full_version"])
def test_production_lock_pins_filelock_at_or_above_the_fix(env):
    reqs = _applicable(ROOT / "requirements.lock", "filelock", env)
    assert reqs, f"requirements.lock pins no filelock for Python {env['python_full_version']}"
    for req in reqs:
        (spec,) = req.specifier
        assert spec.operator == "=="
        assert Version(spec.version) >= Version(FILELOCK_FIXED), (
            f"requirements.lock: {req} predates the fix for CVE-2026-144333..144405"
        )


@pytest.mark.parametrize("env", ENVIRONMENTS, ids=lambda e: e["python_full_version"])
def test_manifest_filelock_floor_refuses_the_vulnerable_releases(env):
    reqs = _applicable(ROOT / "requirements.txt", "filelock", env)
    assert reqs, "requirements.txt states no filelock floor; a fresh resolve may pick a vulnerable release"
    for req in reqs:
        for probe in FILELOCK_VULNERABLE:
            assert not req.specifier.contains(probe, prereleases=True), (
                f"requirements.txt: `{req}` still admits filelock {probe}"
            )
        assert req.specifier.contains(FILELOCK_FIXED), f"requirements.txt: `{req}` refuses the fixed release"
