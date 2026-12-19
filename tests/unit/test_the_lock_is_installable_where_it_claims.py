"""The lock file must not advertise an install it cannot perform.

`requirements.lock` opens with

    #   pip install -r requirements.lock   # exact reproducible install

and `pyproject.toml` declares `requires-python = ">=3.11,<3.13"`. Those two
statements are incompatible, and nothing in the repository compared them.

Measured 2026-11-14, on Python 3.11.2:

    $ python -m pip install --dry-run -r requirements.lock
    ERROR: Ignored the following versions that require a different python
           version: 1.4.0 Requires-Python >=3.12
    ERROR: Could not find a version that satisfies the requirement
           contourpy==1.4.0 (from versions: ... 1.3.3)
    ERROR: No matching distribution found for contourpy==1.4.0

So the file's own documented usage line fails on an interpreter the project
declares it supports. The same failure surfaced a second way: `pip-audit -r
requirements.lock` failed with `Failed to install packages`, which is why the
first attempt to audit the pins produced no JSON at all. An audit that cannot
build the environment is not a clean audit.

The cause is not a typo. `.github/workflows/lockfile.yml` regenerates this file
on Python 3.12, and `pip-compile` resolves to whatever that interpreter can
install. `numpy 2.5.5`, `scipy 1.18.1`, `xgboost 3.4.1`, `shap 0.54.1`,
`contourpy 1.4.0`, `networkx 3.7`, `scikit-learn 1.10.0` and
`deprecated 3.0.1` declare `Requires-Python >=3.12` upstream. Eight of 301 pins.

Nothing is broken in production: `Dockerfile` is `FROM python:3.12-slim`, and
CI at 3.11 installs `requirements-ci.lock.txt` (contourpy 1.3.3, numpy 2.4.6,
scipy 1.17.1, xgboost 3.2.0), whose pins resolve. The defect is narrower and
exactly the kind this register exists for: the file stated a guarantee it did
not meet, and the only check on it read the pins, never the claim.

`--id LOCK-INSTALL-CLAIM-UNMET`
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LOCK = REPO / "requirements.lock"
PYPROJECT = REPO / "pyproject.toml"
DOCKERFILE = REPO / "Dockerfile"
CI_LOCK = REPO / "requirements-ci.lock.txt"

#: Pins in `requirements.lock` whose upstream metadata declares Requires-Python
#: >=3.12 (queried from the PyPI JSON API on 2026-12-17, one call per pin).
#: Recorded here because the test must run offline; `test_the_recorded_312_pins
#: _are_real_312_pins` is the network-marked test that re-checks them.
THREE_TWELVE_ONLY = {
    "contourpy": "1.4.0",
    "deprecated": "3.0.1",
    "networkx": "3.7",
    "numpy": "2.5.5",
    "scikit-learn": "1.10.0",
    "scipy": "1.18.1",
    "shap": "0.54.1",
    "xgboost": "3.4.1",
}

PIN_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;#]+)")


def _pins(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        match = PIN_RE.match(line)
        if match:
            out[match.group(1).lower()] = match.group(2)
    return out


def _python_floor() -> tuple[int, int]:
    """The lowest interpreter pyproject.toml says this project supports."""
    text = PYPROJECT.read_text()
    match = re.search(r'requires-python\s*=\s*"([^"]+)"', text)
    assert match, "pyproject.toml no longer declares requires-python"
    spec = match.group(1)
    floor = re.search(r">=\s*(\d+)\.(\d+)", spec)
    assert floor, f"requires-python {spec!r} has no lower bound to read"
    return int(floor.group(1)), int(floor.group(2))


def test_the_declared_python_floor_is_below_312() -> None:
    """Guard for the premise. If the floor moves to 3.12, the defect is gone.

    In that case this test should be DELETED along with the lock header's
    caveat, not adjusted — the caveat would be describing a constraint that no
    longer exists, which is the same failure in reverse.
    """
    assert _python_floor() < (3, 12), (
        "pyproject.toml now requires >=3.12; the requirements.lock header's "
        "3.12-only caveat describes a restriction that no longer exists and "
        "should be removed rather than kept as stale reassurance"
    )


def test_the_lock_does_not_claim_unqualified_installability() -> None:
    """The usage line must not assert a bare install on a 3.11-capable project."""
    header = LOCK.read_text().splitlines()[:30]
    # Only the indented "usage" lines: the prose paragraph below them also
    # contains the command, and matching that would let a bare usage line back
    # in as long as some other sentence mentioned 3.12 somewhere.
    usage = [line for line in header if line.lstrip("# ").startswith("pip install -r requirements.lock")]
    assert usage, "requirements.lock no longer documents how to install itself"
    for line in usage:
        assert "3.12" in line, (
            "requirements.lock advertises `pip install -r requirements.lock` as an exact "
            "reproducible install with no interpreter caveat, but pyproject.toml supports "
            "3.11 and this file cannot install there (contourpy==1.4.0 requires >=3.12). "
            "Either name the interpreter or move the floor."
        )


def test_the_recorded_312_only_pins_are_still_pinned_at_those_versions() -> None:
    """The caveat names versions. If a regeneration moves one, the caveat is wrong.

    This is the reason the caveat is spelled out with versions rather than as a
    vague "requires a modern Python": a stale caveat is a second false claim
    layered on the first.
    """
    pins = _pins(LOCK.read_text())
    drift = {
        name: (version, pins.get(name)) for name, version in THREE_TWELVE_ONLY.items() if pins.get(name) != version
    }
    assert not drift, (
        "requirements.lock's 3.12-only caveat names versions that have since changed: "
        f"{drift}. Re-run the Requires-Python query and update both the caveat in "
        "requirements.lock and THREE_TWELVE_ONLY."
    )


def test_the_caveat_names_every_recorded_pin() -> None:
    """The header must list the same packages the test records.

    A caveat naming four of seven pins reads as complete while being wrong in a
    way nobody would notice: the three it omits are exactly the ones a reader
    would then expect to install on 3.11.
    """
    header = "\n".join(LOCK.read_text().splitlines()[:30])
    missing = [name for name in THREE_TWELVE_ONLY if name not in header]
    assert not missing, f"the lock header does not name {missing} as 3.12-only"


def test_the_container_image_is_a_312_interpreter() -> None:
    """Deployments work because the image is 3.12. Pin that, or the caveat is moot."""
    text = DOCKERFILE.read_text()
    images = re.findall(r"^FROM\s+python:(\d+)\.(\d+)", text, re.MULTILINE)
    assert images, "Dockerfile no longer builds FROM a python:X.Y image"
    major, minor = (int(part) for part in images[0])
    assert (major, minor) >= (3, 12), (
        f"Dockerfile is python {major}.{minor} but requirements.lock contains pins that "
        "require >=3.12; the image would fail to build"
    )


def test_the_ci_lock_resolves_where_the_main_lock_does_not() -> None:
    """CI at 3.11 must be installing a file whose pins are NOT 3.12-only.

    This is the control. It proves the 3.11 path is served by something else, so
    the 3.12-only pins in requirements.lock are a documented limitation of one
    file rather than evidence that no 3.11 install works anywhere.
    """
    # The CI lock is universal: a pin may carry an environment marker. Read only the
    # pins that apply on 3.11 - a `; python_full_version >= '3.12'` line is never
    # installed there, and reading it (the last pin of a name wins in `_pins`) made
    # this control report networkx 3.7 for an interpreter that gets 3.6.1
    # (hosted run 47319785208).
    applies_on_311 = "\n".join(
        line for line in CI_LOCK.read_text().splitlines() if "python_full_version >= '3.12'" not in line
    )
    pins = _pins(applies_on_311)
    assert pins, "requirements-ci.lock.txt has no readable pins"
    assert pins.get("networkx") == "3.6.1", "the 3.11 view of the CI lock must carry the 3.11 networkx pin"
    for name, version in THREE_TWELVE_ONLY.items():
        if name not in pins:
            continue
        assert pins[name] != version, (
            f"requirements-ci.lock.txt pins {name}=={version}, which requires Python >=3.12, "
            "but the CI matrix runs 3.11. The 3.11 install path is broken."
        )


@pytest.mark.e2e
def test_the_recorded_312_pins_are_real_312_pins() -> None:
    """Re-query PyPI so the recorded set cannot drift into folklore.

    Skipped unless network is available: an offline run cannot measure this, and
    a test that silently passes without measuring is what this register keeps
    finding. Run with `-m network` where PyPI is reachable.
    """
    import json
    import urllib.request

    wrong = {}
    for name, version in THREE_TWELVE_ONLY.items():
        url = f"https://pypi.org/pypi/{name}/{version}/json"
        with urllib.request.urlopen(url, timeout=20) as response:  # fixed pypi.org URL, not user input
            requires = json.load(response)["info"].get("requires_python") or ""
        if not re.search(r">=\s*3\.1[2-9]", requires):
            wrong[name] = requires
    assert not wrong, f"these pins no longer declare >=3.12 upstream: {wrong}"
