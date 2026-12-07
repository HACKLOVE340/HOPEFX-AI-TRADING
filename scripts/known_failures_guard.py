#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""commit-msg guard: `tests/KNOWN_FAILURES.txt` may only get shorter.

The per-module coverage gate (`scripts/pre_commit_coverage.py`) lets a commit through
when every failing test it sees is on `tests/KNOWN_FAILURES.txt`. That makes the list a
way to silence a gate, so it is a ratchet: this hook compares the STAGED list with the
list at HEAD, by node id, and refuses any id that was not there before.

The one exception is a commit whose message carries, on a line of its own, the trailer

    Known-Failures-Growth-Approved-By-Owner: <who, when>

That trailer is for the OWNER only, recorded at the point of decision. Agents and lanes
must not write it (owner decision 2026-11-23). A reworded reason or a removed line is not
growth.

Runs at the commit-msg stage because the marker lives in the message, which does not
exist at the pre-commit stage. Usage (from pre-commit): known_failures_guard.py <msgfile>
"""

from __future__ import annotations

import re
import subprocess  # nosec B404 — fixed git arguments, no shell
import sys
from pathlib import Path

LIST_PATH = "tests/KNOWN_FAILURES.txt"
MARKER = "Known-Failures-Growth-Approved-By-Owner"
_MARKER_LINE = re.compile(rf"^{MARKER}:\s*\S", re.MULTILINE)


def _ids(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out.append(line.split(" #", 1)[0].strip())
    return out


def added_entries(old: str, new: str) -> list[str]:
    """Node ids present in *new* that were not in *old*, in file order."""
    before = set(_ids(old))
    return [i for i in _ids(new) if i not in before]


def growth_approved(message: str) -> bool:
    """True only when the owner's trailer stands on a line of its own."""
    return bool(_MARKER_LINE.search(message))


def _git_show(spec: str) -> str:
    done = subprocess.run(  # nosec B603 B607 — fixed args
        ["git", "show", spec], capture_output=True, text=True, check=False
    )
    return done.stdout if done.returncode == 0 else ""


def main(argv: list[str]) -> int:
    message = Path(argv[0]).read_text(encoding="utf-8") if argv else ""
    grown = added_entries(_git_show(f"HEAD:{LIST_PATH}"), _git_show(f":{LIST_PATH}"))
    if not grown:
        return 0
    if growth_approved(message):
        print(f"known_failures_guard: {len(grown)} entr(ies) added under the owner's {MARKER} trailer")
        return 0
    print(f"known_failures_guard: {LIST_PATH} may only shrink. This commit adds:", file=sys.stderr)
    for node in grown:
        print(f"  {node}", file=sys.stderr)
    print(
        "Fix the test instead. Only the owner may grow the list, with the trailer "
        f"'{MARKER}: <who, when>' in the commit message.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
