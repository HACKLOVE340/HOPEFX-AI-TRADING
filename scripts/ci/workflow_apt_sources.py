#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Does every workflow step that runs ``apt-get update`` first disable the runner's Microsoft source?

On 2026-12-13 a hosted Ubuntu runner carried a packages.microsoft.com source that
answered 403, so ``apt-get update`` exited 100 and test shards stopped before any
test ran. Nothing the workflows install comes from that source. This lists every
``sudo apt-get update`` in ``.github/workflows`` and refuses one that is not
preceded by the step that disables that source, or that is made lenient with
``|| true`` (a failing Ubuntu source must still fail the step).

Exit status: 0 when every step is guarded, 1 otherwise.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
DISABLE = "grep -qs packages.microsoft.com"
LOOKBACK = 400  # characters before the update that the disabling command must sit in


def apt_update_steps(workflows: Path = WORKFLOWS) -> list[tuple[str, str]]:
    """Every ``sudo apt-get update`` as (workflow file, the text just before it)."""
    found: list[tuple[str, str]] = []
    for path in sorted(workflows.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"sudo apt-get update[^\n]*", text):
            found.append((path.name, text[max(0, match.start() - LOOKBACK) : match.start()]))
    return found


def problems(workflows: Path = WORKFLOWS) -> list[str]:
    out = [
        f"{name}: apt-get update runs without disabling the runner's Microsoft source"
        for name, preceding in apt_update_steps(workflows)
        if DISABLE not in preceding
    ]
    for path in sorted(workflows.glob("*.yml")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "sudo apt-get update" in line and "|| true" in line:
                out.append(f"{path.name}: a failing Ubuntu source must still fail the step")
    return out


def main(argv: list[str] | None = None) -> int:
    found = problems(Path(argv[0]) if argv else WORKFLOWS)
    for line in found:
        print(line)
    if not found:
        print(f"workflow apt sources: {len(apt_update_steps())} apt-get update steps, all guarded")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
