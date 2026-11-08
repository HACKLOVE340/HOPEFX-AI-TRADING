#!/usr/bin/env python3
"""Prove the dashboard hierarchy assertions catch regressions, on a copied tree.

Usage: .venv/bin/python audit-2026-10/prove-dashboard-hierarchy.py [out.json]
No working source is mutated. node_modules is shared read-only; src/config are copied.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
FILES = (
    "src/components/dashboard/CommandStrip.tsx",
    "src/components/dashboard/commandStripModel.ts",
    "src/index.css",
)
TRIALS = (
    (
        "standing figures return to four-column packing",
        FILES[2],
        ".stat-row { grid-template-columns: repeat(6,",
        ".stat-row { grid-template-columns: repeat(4,",
    ),
    ("uniform strip figure sizes", FILES[0], "fontSize: tierStyle.fontSize,", "fontSize: 'var(--fs-value)',"),
    ("declared weights never reach the DOM", FILES[0], "data-tier={tier}", "data-tier={2}"),
    ("equity loses the only lead weight", FILES[1], "  equity: 1,", "  equity: 2,"),
    (
        "statistical tiles lose their recessed fill",
        FILES[2],
        '.stat-tile[data-tier="3"] {\n  background: transparent;',
        '.stat-tile[data-tier="3"] {\n  background: var(--surface);',
    ),
)


def hashes() -> dict[str, str]:
    return {name: hashlib.sha256((FRONTEND / name).read_bytes()).hexdigest() for name in FILES}


def main() -> int:
    before = hashes()
    results = []
    with tempfile.TemporaryDirectory(prefix="hopefx-hierarchy-") as tmp:
        copied = Path(tmp) / "frontend"
        copied.mkdir()
        shutil.copytree(FRONTEND / "src", copied / "src")
        for item in FRONTEND.iterdir():
            if item.is_file() and (item.suffix in (".ts", ".js", ".json") or item.name == "index.html"):
                shutil.copy2(item, copied / item.name)
        (copied / "node_modules").symlink_to(FRONTEND / "node_modules", target_is_directory=True)
        originals = {name: (copied / name).read_text() for name in FILES}
        for label, name, old, new in [("baseline", "", "", ""), *TRIALS]:
            for relative, text in originals.items():
                (copied / relative).write_text(text)
            if name:
                original = originals[name]
                assert old in original and old != new, f"injection did not apply: {label}"
                (copied / name).write_text(original.replace(old, new))
            result = subprocess.run(
                [
                    str(FRONTEND / "node_modules/.bin/vitest"),
                    "run",
                    "--maxWorkers=1",
                    "src/test/dashboard_stat_tiers.test.tsx",
                    "src/test/dashboard_heading_outline.test.tsx",
                    "src/test/dashboard_stat_row_fits_its_numbers.test.tsx",
                ],
                cwd=copied,
                capture_output=True,
                text=True,
                timeout=120,
                env={**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"},
                check=False,
            )
            output = result.stdout + result.stderr
            caught = (
                result.returncode == 0
                if not name
                else (result.returncode == 1 and "FAIL  src/test/dashboard_" in output and "Failed Tests" in output)
            )
            results.append({"defect": label, "exit_code": result.returncode, "caught": caught})
            if not caught:
                print(output[-6000:], file=sys.stderr)
    unchanged = hashes() == before
    out = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "audit-2026-10/evidence/dashboard-hierarchy-injections.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": before,
        "working_sources_unchanged": unchanged,
        "trials": results,
        "caught": sum(r["caught"] for r in results[1:]),
        "trials_total": len(TRIALS),
    }
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if unchanged and all(r["caught"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
