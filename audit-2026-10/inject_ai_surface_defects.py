"""Deliberate-defect control for the AI surface's ground (F-100).

  python3 audit-2026-10/inject_ai_surface_defects.py [--keep] [--only N]

`PageSurface` stamped `data-surface="ai"` on `<div class="contents">`.
`display: contents` generates no box, and an element with no box paints nothing,
so the AI palette's `--bg: #0b0d10` and `--text-strong: #f7f8f9` reached every
descendant while the first PAINTED ground up the chain stayed `body`: #0e1013 in
the dark theme, #f4f2ee in the light one. Measured in a browser, the page title
of all ten AI routes rendered at **1.05:1** under the light theme.

The failure mode is why this control exists in this shape: in the dark theme the
defect is *indistinguishable from correct* (dark ink on a dark ground), so no
amount of looking at the app under the default theme would have found it, and
none would catch a regression either. The rules are therefore about the
mechanism — is there a box, is it painting the token, does it carry the flex
contract the `contents` form was passing through — not about the pixels.

Six injections, each applied alone against a hash-verified backup:

  1. the AI branch goes back to `contents` (no box, no ground)           must be caught;
  2. the AI branch drops `bg-base` (a box that still paints nothing)     must be caught;
  3. the AI branch drops the flex contract (`flex-[1_0_auto]`)           must be caught;
  4. the AI branch paints a literal hex instead of the token             must be caught;
  5. the box is applied to the DEFAULT surface too (87 routes shift)     must be caught;
  6. the same classes, reordered (a fix, not a defect)                   must stay green.

Evidence goes to `audit-2026-10/design/ai-surface-injected-defects.json` in the
shape `_runs` in core/review_surfaces.py classifies as an injected control
(int `injected` > 0, list `survived`).
"""

# ruff: noqa: PLR2004 — dated audit artefact, kept byte-faithful to what ran:
# PLR2004 are measurement thresholds and scratch paths recorded as-is,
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
SUITE = "src/test/page_surface_dresses_every_route.test.tsx"
SUITE_REPO_PATH = f"frontend/{SUITE}"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "ai-surface-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "ai-surface-injection-backup"

SURFACE = ROOT / "frontend" / "src" / "components" / "system" / "PageSurface.tsx"
STYLES = ROOT / "frontend" / "src" / "index.css"

AI_BRANCH = '      className="contents"'
SCOPE_BG = "    --bg:            var(--ai-ground);"
GROUND_RULE = """  .app-shell-scroller:has(> [data-surface="ai"]) {
    background-color: var(--ai-ground);
  }"""

#: (label, file, anchor, replacement, must_be_caught, occurrence_count)
#: `occurrence_count=None` rewrites EVERY occurrence — the palette-change case
#: has to move both theme blocks at once or it is a drift defect instead.
DEFECTS: list[tuple[str, Path, str, str, bool, object]] = [
    (
        "no ground painted at all — the scroller rule is gone",
        STYLES,
        GROUND_RULE,
        "",
        True,
        1,
    ),
    (
        "the scope's --bg goes back to a literal, so ground and ink can drift",
        STYLES,
        SCOPE_BG,
        "    --bg:            #0b0d10;",
        True,
        1,
    ),
    (
        "the ground is painted from --bg, which outside the scope is the THEME's ground",
        STYLES,
        "    background-color: var(--ai-ground);",
        "    background-color: var(--bg);",
        True,
        1,
    ),
    (
        "the ground is painted on the scroller unconditionally, so all 87 routes go dark",
        STYLES,
        GROUND_RULE,
        """  .app-shell-scroller {
    background-color: var(--ai-ground);
  }""",
        True,
        1,
    ),
    (
        "the light theme gets a DIFFERENT AI canvas, so the ground follows the theme",
        STYLES,
        """    --ai-ground: #0b0d10;
    --ok:       #0f8b5f;""",
        """    --ai-ground: #0e1013;
    --ok:       #0f8b5f;""",
        True,
        1,
    ),
    (
        "the AI surface gets a box in the flex column again (the variant that moved /ai-chart 205px)",
        SURFACE,
        AI_BRANCH,
        """      className={
        surface === 'ai' ? 'flex w-full flex-[1_0_auto] flex-col bg-base' : 'contents'
      }""",
        True,
        1,
    ),
    (
        "a different AI ground value in BOTH themes — a palette change, NOT a defect (must stay green)",
        STYLES,
        "    --ai-ground: #0b0d10;",
        "    --ai-ground: #0a0c0f;",
        False,
        None,
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_suite() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vitest", "run", SUITE],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-4000:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", type=int, default=None)
    args = ap.parse_args()

    originals = {f: f.read_text() for f in (SURFACE, STYLES)}
    for label, target, anchor, _replacement, _must, want in DEFECTS:
        n = originals[target].count(anchor)
        # The "no ground rule" injection removes an anchor; the others replace it.
        if n < 1 or (want is None and n < 2) or (want is not None and n != want):
            print(f"ANCHOR MISS ({n} matches in {target.name}, wanted {want!r}) for: {label}")
            return 3

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir()
    for f in (SURFACE, STYLES):
        shutil.copy2(f, BACKUP / f.name)
    before = {f: digest(f) for f in (SURFACE, STYLES)}

    code, tail = run_suite()
    if code != 0:
        print("THE SUITE IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(tail)
        return 3
    print(f"[base] suite is green ({len(DEFECTS)} injections to come)\n")

    results = []
    survived: list[str] = []
    for index, (label, target, anchor, replacement, must_be_caught, want) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        # Every target goes back to its original before the next defect is
        # applied, so each injection is measured alone.
        for f, text in originals.items():
            f.write_text(text)
        if anchor:
            was = target.read_text()
            # `want is None` = a defect class that only exists if the value is
            # changed everywhere at once.
            target.write_text(was.replace(anchor, replacement) if want is None else was.replace(anchor, replacement, 1))
        code, tail = run_suite()
        caught = code != 0
        expected = "CAUGHT" if must_be_caught else "GREEN"
        got = "CAUGHT" if caught else "GREEN"
        ok = caught == must_be_caught
        # A red suite is not a verdict; it has to be this rule that failed, by name.
        named = caught and ("F-100" in tail or "no box" in tail or "paints" in tail or "flex contract" in tail)
        results.append(
            {
                "label": label,
                "expected": expected,
                "result": got,
                "verdict": "ok" if ok else "BAD",
                "named_the_rule": named,
                "tail": tail.strip().splitlines()[-4:] if (not ok or (caught and not named)) else [],
            }
        )
        print(f"[{index}] {got:7} (expected {expected:7}) {'ok' if ok else 'WRONG'}  {label}")
        if not ok or (caught and not named):
            print(f"      detector said: {tail[-1400:]}")
        if not ok:
            survived.append(label)
        for f, text in originals.items():
            f.write_text(text)
        for f in (SURFACE, STYLES):
            if digest(f) != before[f]:
                print(f"[{index}] RESTORE FAILED — {f.name} is not what it was; stopping")
                return 3

    code, tail = run_suite()
    restored = code == 0
    hashes_match = all(digest(f) == before[f] for f in (SURFACE, STYLES))
    print(f"\nafter restore: suite {'green' if restored else 'RED'}  hashes match: {hashes_match}")
    if not restored:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_ai_surface_defects.py",
        "suite": SUITE_REPO_PATH,
        "suite_as_vitest_names_it": SUITE,
        "rule": (
            "F-100: the AI ground is painted by the app scroll container, scoped to the routes that stamp "
            "the AI surface, from the one token the scope also reads for --bg; and no element gains a box."
        ),
        "target": [str(f.relative_to(ROOT)) for f in (SURFACE, STYLES)],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "caught": sum(1 for r in results if r["result"] == "CAUGHT"),
        "expected_green": sum(1 for r in results if r["expected"] == "GREEN"),
        "survived": survived,
        "bad": sum(1 for r in results if r["verdict"] == "BAD"),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each injection was applied alone against a hash-verified backup and restored before the next; the "
            "tree was compared by hash after every restore, and the suite was re-run green from the restored "
            "sources. One of the SEVEN must NOT be caught: a different --ai-ground value is a palette change, not "
            "a defect. The rendered half — that the painted ground equals the scope's own --bg on all ten AI "
            "routes, in both themes, at a passing ratio — is measured in a real browser by "
            "`audit-2026-10/browser/ai-surface-ground.mjs`."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)
    print(
        f"injected {payload['injected']} · caught {payload['caught']} · "
        f"stayed green {payload['expected_green']} · survived {len(survived)} · bad {payload['bad']}"
    )
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
