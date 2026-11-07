"""Deliberate-defect control for the token-completeness rule (F-94).

  python3 audit-2026-10/inject_type_token_defects.py [--keep] [--only N]

`frontend/src/test/design_tokens.test.ts` had a rule that read "every
`var(--x)` used in the stylesheet is declared somewhere in it" — true of
index.css, and false of the 500-odd files that *read* it. So 33 call sites in
`pages/` and `components/` named roles the stylesheet declares nowhere, and
nothing could notice: no fallback means the declaration is invalid at
computed-value time and the element inherits, so the CSS looks deliberate and
the browser does something else. Twenty-nine of those sizes never set a size;
three accent-filled buttons had no text colour at all.

The rule now scans the callers. This proves it can fail, and — just as
importantly — that it does not fail on the two things that are not defects, since
a checker that reports prose or a runtime-built name is a checker people turn
off.

Six injections, each applied on its own and restored from a hash-verified backup:

  1. a page names a stale type role                 (`--fs-body` → `--fs-sm`)      must be caught;
  2. a page names a colour that was never declared  (`--accent-ink` → `--on-accent`) must be caught;
  3. a page mis-spells a role it does use           (`--fs-body` → `--fs-boody`)    must be caught;
  4. index.css drops a declaration other files use  (rename `--r-pill`)            must be caught;
  5. a comment merely MENTIONS a token              (+ `// var(--fs-nowhere)`)      must stay green;
  6. a token built at runtime                       (+ `var(--dur-${name})`)        must stay green.

Evidence goes to `audit-2026-10/design/type-token-injected-defects.json` in the
shape `_runs` in core/review_surfaces.py classifies as an injected control
(int `injected` > 0, list `survived`).
"""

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
SUITE = "src/test/design_tokens.test.ts"
#: The same file, named from the repository root. An evidence artifact is read by
#: people and by `tests/unit/test_review_surfaces_are_served_in_the_app.py`, which
#: requires every path an artifact names to resolve from the root — `src/test/…`
#: resolves from `frontend/`, which is where vitest finds it and where nothing
#: else does. The first version of this artifact was written with the vitest path,
#: and the review-surface suite failed for it from the day this control landed.
SUITE_REPO_PATH = f"frontend/{SUITE}"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "type-token-injected-defects.json"
BACKUP = Path(tempfile.gettempdir()) / "type-token-injection-backup"

GEO = ROOT / "frontend" / "src" / "pages" / "Geospatial.tsx"
OBS = ROOT / "frontend" / "src" / "pages" / "Observability.tsx"
CSS = ROOT / "frontend" / "src" / "index.css"

#: (label, path, anchor, replacement, must_be_caught)
DEFECTS: list[tuple[str, Path, str, str, bool]] = [
    (
        "a page names a stale type role (--fs-sm, declared nowhere)",
        GEO,
        "              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Monthly budget</span>",
        "              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-sm)' }}>Monthly budget</span>",
        True,
    ),
    (
        "a page names a colour token that was never declared (--on-accent)",
        OBS,
        "                color: sevFilter === f ? 'var(--accent-ink)' : 'var(--text-dim)',",
        "                color: sevFilter === f ? 'var(--on-accent)' : 'var(--text-dim)',",
        True,
    ),
    (
        "a page mis-spells a role it does use (--fs-boody)",
        GEO,
        "<h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontSize: 'var(--fs-title)' }}>",
        "<h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontSize: 'var(--fs-boody)' }}>",
        True,
    ),
    (
        "index.css stops declaring a token other files reference (--r-pill)",
        CSS,
        "    --r-pill:",
        "    --r-pill-was-a-token-here:",
        True,
    ),
    (
        "a comment mentions a token that does not exist (must NOT be reported)",
        GEO,
        " *   * **an unknown cost is not a number.**",
        " *   the grid uses var(--fs-nowhere) (prose, not a call site)\n *   * **an unknown cost is not a number.**",
        False,
    ),
    (
        "a token name is built at runtime (must NOT be reported)",
        GEO,
        "const variantFor = (state: string): BadgeVariant => STATE_VARIANT[state] ?? 'neutral';",
        "const variantFor = (state: string): BadgeVariant => STATE_VARIANT[state] ?? 'neutral';\n"
        "const _durationFor = (name: string) => `var(--dur-${name})`; // built, not a token until it resolves",
        False,
    ),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def run_suite() -> tuple[int, str]:
    proc = subprocess.run(
        ["npx", "vitest", "run", SUITE, "--reporter=dot"],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return proc.returncode, (proc.stdout + proc.stderr)[-3000:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="keep the backup directory")
    ap.add_argument("--only", type=int, default=None, help="run a single defect by index")
    args = ap.parse_args()

    targets = sorted({d[1] for d in DEFECTS})
    known = {}
    for path in targets:
        text = path.read_text()
        for label, where, anchor, _replacement, _must in DEFECTS:
            if where != path:
                continue
            count = text.count(anchor)
            if count != 1:
                print(f"ANCHOR MISS ({count} matches) in {path.name} for: {label}")
                return 3
        known[path] = text

    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP.exists():
        shutil.rmtree(BACKUP)
    BACKUP.mkdir()
    for path in targets:
        shutil.copy2(path, BACKUP / path.name)
    before = {path.name: digest(path) for path in targets}

    # The rule must be green before anything is injected, or a "caught" result
    # could be a suite that was already red.
    code, tail = run_suite()
    if code != 0:
        print("THE SUITE IS RED BEFORE ANY INJECTION — nothing below would mean anything")
        print(tail)
        return 3
    print(f"[base] suite is green ({len(DEFECTS)} injections to come)\n")

    results = []
    survived: list[str] = []
    for index, (label, path, anchor, replacement, must_be_caught) in enumerate(DEFECTS, 1):
        if args.only is not None and index != args.only:
            continue
        original = path.read_text()
        assert original.count(anchor) == 1
        path.write_text(original.replace(anchor, replacement))
        code, tail = run_suite()
        caught = code != 0
        expected = "CAUGHT" if must_be_caught else "GREEN"
        got = "CAUGHT" if caught else "GREEN"
        ok = caught == must_be_caught
        results.append(
            {
                "label": label,
                "expected": expected,
                "result": got,
                "verdict": "ok" if ok else "BAD",
                "named_the_token": caught and "var(--" in tail,
                "tail": tail.strip().splitlines()[-3:] if not ok else [],
            }
        )
        print(f"[{index}] {got:7} (expected {expected:7}) {'ok' if ok else 'WRONG'}  {label}")
        if not ok:
            survived.append(label)
            print(f"      detector said: {tail[-1200:]}")
        path.write_text(original)
        if digest(path) != before[path.name]:
            print(f"[{index}] RESTORE FAILED — {path} is not what it was; stopping")
            return 3

    # And the tree must be green again, from the restored sources.
    code, tail = run_suite()
    restored = code == 0
    print(
        f"\nafter restore: suite {'green' if restored else 'RED'}  hashes match: "
        f"{before == {p.name: digest(p) for p in targets}}"
    )
    if not restored:
        survived.append("post-restore verification")

    payload = {
        "harness": "audit-2026-10/inject_type_token_defects.py",
        "suite": SUITE_REPO_PATH,
        "suite_as_vitest_names_it": SUITE,
        "rule": "every var(--token) a page or component references, with no fallback, is declared in index.css",
        "target": [str(p.relative_to(ROOT)) for p in targets],
        "at": datetime.now(UTC).isoformat(),
        "injected": len(results),
        "caught": sum(1 for r in results if r["result"] == "CAUGHT"),
        "expected_green": sum(1 for r in results if r["expected"] == "GREEN"),
        "survived": survived,
        "bad": sum(1 for r in results if r["verdict"] == "BAD"),
        "verdict": "PASS" if not survived else "FAIL",
        "defects": results,
        "note": (
            "Each injection was applied alone against a hash-verified backup and restored before the next; the tree "
            "was compared by hash after every restore, and the suite was re-run green from the restored sources. "
            "Two of the six injections must NOT be caught — a comment mentioning a token and a name built at "
            "runtime — because a checker that reports prose or template literals is a checker somebody turns off."
        ),
    }
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if not args.keep:
        shutil.rmtree(BACKUP, ignore_errors=True)
    print(
        f"injected {payload['injected']} · caught {payload['caught']} · "
        f"stayed green {payload['expected_green']} · survived {len(survived)}"
    )
    print(f"evidence: {EVIDENCE.relative_to(ROOT)}")
    return 0 if not survived else 1


if __name__ == "__main__":
    sys.exit(main())
