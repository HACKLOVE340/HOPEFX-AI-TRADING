"""The hashed CI lock (requirements-ci.lock.txt) stays in step with requirements-ci.txt.

Owner decision 2026-10-25 (backlog Group 2 item 16): CI installs from a hashed
lock with `--require-hashes`, not from ranged requirements. These tests keep that
true: a new direct requirement must be pinned, every pin must carry a hash, and no
workflow may quietly go back to installing the unhashed file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REQ = REPO / "requirements-ci.txt"
LOCK = REPO / "requirements-ci.lock.txt"
WORKFLOWS = sorted((REPO / ".github" / "workflows").glob("*.yml"))

_NAME = re.compile(r"^([A-Za-z0-9_.\-]+)")
_PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _direct_names() -> list[str]:
    out: list[str] = []
    for raw in REQ.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = _NAME.match(line)
        if m:
            out.append(m.group(1))
    return out


def _lock_blocks() -> list[tuple[str, str]]:
    """(name, block text) for each pinned entry; a block runs to the next pin."""
    blocks: list[tuple[str, list[str]]] = []
    for raw in LOCK.read_text(encoding="utf-8").splitlines():
        m = _PIN.match(raw)
        if m:
            blocks.append((_norm(m.group(1)), [raw]))
        elif blocks and raw.startswith(("    ", "\t")) and not raw.strip().startswith("#"):
            blocks[-1][1].append(raw)
    return [(name, "\n".join(lines)) for name, lines in blocks]


def test_every_direct_requirement_is_pinned_in_the_lock() -> None:
    pinned = {name for name, _ in _lock_blocks()}
    missing = sorted({n for n in _direct_names() if _norm(n) not in pinned})
    assert not missing, f"direct requirements with no pin in {LOCK.name}: {missing}"


def test_every_pin_carries_a_sha256_hash() -> None:
    unhashed = [name for name, block in _lock_blocks() if "--hash=sha256:" not in block]
    assert not unhashed, f"pins with no hash (--require-hashes would refuse them): {unhashed}"


def test_the_lock_is_not_empty() -> None:
    assert len(_lock_blocks()) > 200


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_no_workflow_installs_the_unhashed_file(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    for line in text.splitlines():
        if "pip install" in line and "requirements-ci.txt" in line:
            pytest.fail(f"{workflow.name} installs unhashed requirements-ci.txt: {line.strip()}")
