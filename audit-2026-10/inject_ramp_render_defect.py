"""Deliberate-defect control for the F-43 *rendered* harness.

  python3 audit-2026-10/inject_ramp_render_defect.py [--keep]

`theme_ramp_is_legible_in_both_themes.test.ts` (in `design_tokens.test.ts`) reads
`index.css` and `tailwind.config.ts` as SOURCE. A source check proves the files
say the right thing; it does not prove the built bundle does, because the only
step that turns `slate: ramp` into the `--slate-*-rgb` a page paints is a Vite
build. So the fix ships with a rendered harness too
(`audit-2026-10/browser/theme-ramp-render.mjs`), which boots the app, pins each
theme, and reads the COMPUTED colour of a real element.

This proves that harness can fail. It puts the eleven fixed hex values back into
`tailwind.config.ts` — the exact defect F-43 records — rebuilds, and runs the
harness expecting it to refuse the result. Then it restores, rebuilds and
confirms green, so the evidence ends with a working tree rather than a claim.

One injection:

  1. `slate: ramp` → eleven literals in tailwind.config.ts, then a real build.  must be caught.

Evidence goes to `audit-2026-10/design/colour-ramp-rendered-injected-defects.json`
in the shape `_runs` in core/review_surfaces.py classifies as an injected control
(int `injected` > 0, list `survived`).
"""

# ruff: noqa: S108 — dated audit artefact, kept byte-faithful to what ran:
# S108 are measurement thresholds and scratch paths recorded as-is,
# not patterns to copy; structural findings are fixed in place.
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BROWSER = ROOT / "audit-2026-10" / "browser"
HARNESS = "audit-2026-10/browser/theme-ramp-render.mjs"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "colour-ramp-rendered-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "ramp-render-injection-backup"

CONFIG = ROOT / "frontend" / "tailwind.config.ts"

#: The defect, literally: the ramp as it was before F-43 was fixed.
ANCHOR = "        slate: ramp,"
DEFECT = """        slate: {
          50: '#f4f2ee', 100: '#e8e6e1', 200: '#d5d3cd', 300: '#b3b1ab',
          400: '#8a8d93', 500: '#7a8087', 600: '#565b62', 700: '#343a43',
          800: '#1a1e24', 900: '#14171b', 950: '#0e1013',
        },"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def build() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vite", "build"], cwd=FRONTEND, capture_output=True, text=True, timeout=900, check=False
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-2000:]


def run_harness() -> tuple[int, str]:
    proc = subprocess.run(
        ["node", "theme-ramp-render.mjs", "/tmp/ramp-injection.json"],
        cwd=BROWSER,
        capture_output=True,
        text=True,
        timeout=600,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", "LD_LIBRARY_PATH": "/tmp/al2023/lib", "HOME": "/root"},
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-3000:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    original = CONFIG.read_text()
    if original.count(ANCHOR) != 1:
        print(f"ANCHOR MISS ({original.count(ANCHOR)} matches) in tailwind.config.ts")
        return 3

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir()
    shutil.copy2(CONFIG, BACKUP / CONFIG.name)
    before = digest(CONFIG)

    results = []
    survived: list[str] = []

    # ── the base: a clean build must render a theme-following ramp ────────────
    code, tail = build()
    if code != 0:
        print("the BASE BUILD failed — nothing below would mean anything")
        print(tail)
        return 3
    code, out = run_harness()
    base_green = code == 0
    print(f"[base] harness {'green' if base_green else 'RED'} on the fixed tree")
    if not base_green:
        print(out)
        return 3

    # ── the injection ────────────────────────────────────────────────────────
    CONFIG.write_text(original.replace(ANCHOR, DEFECT))
    code, tail = build()
    if code != 0:
        print("the INJECTED BUILD failed to compile; a build error is not the verdict this control claims")
        print(tail)
        CONFIG.write_text(original)
        return 3
    code, out = run_harness()
    caught = code != 0
    named = caught and ("theme-blind" in out or "not following the role token" in out or "below 4.5" in out)
    results.append(
        {
            "label": "slate: ramp → eleven fixed hex values, rebuilt, rendered",
            "expected": "CAUGHT",
            "result": "CAUGHT" if caught else "GREEN",
            "verdict": "ok" if (caught and named) else "BAD",
            "named_the_rule": named,
            "tail": out.strip().splitlines()[-6:],
        }
    )
    print(
        f"[1] {'CAUGHT' if caught else 'GREEN':7} (expected CAUGHT  ) "
        f"{'ok' if (caught and named) else 'WRONG'}  {results[0]['label']}"
    )
    if not (caught and named):
        survived.append(results[0]["label"])
        print(out)

    # ── restore, rebuild, and confirm green rather than assert it ────────────
    CONFIG.write_text(original)
    restored_hash = digest(CONFIG) == before
    code, tail = build()
    rebuild_ok = code == 0
    code, out = run_harness()
    green_again = code == 0
    print(f"\nafter restore: hash matches={restored_hash} rebuild={rebuild_ok} harness_green={green_again}")
    if not (restored_hash and rebuild_ok and green_again):
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_ramp_render_defect.py",
        "suite": HARNESS,
        "rule": "the built bundle resolves text-slate-* from the per-theme --slate-*-rgb variables, in both themes",
        "target": [str(CONFIG.relative_to(ROOT))],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "caught": sum(1 for r in results if r["result"] == "CAUGHT"),
        "expected_green": 0,
        "survived": survived,
        "bad": sum(1 for r in results if r["verdict"] == "BAD"),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Unlike the source-level controls, this one has to build: the defect is only observable after Vite "
            "has compiled the config into the served CSS. The run asserts the injected build COMPILED (a build "
            "error is not the verdict this control claims), then that the harness refused it by name, then that "
            "the restored tree builds and renders green again — so the evidence ends with a working tree."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)
    print(
        f"injected {payload['injected']} · caught {payload['caught']} · survived {len(survived)} · bad {payload['bad']}"
    )
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
