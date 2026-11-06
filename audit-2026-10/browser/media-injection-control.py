"""Deliberate-defect control for the media-depth work. Run from a checkout:

  python3 audit-2026-10/browser/media-injection-control.py [--keep]


Seven defects, each one the *plausible* way the behaviour could have been written
wrong rather than an absurd mutation:

  1. `mediaKindFromSource` guesses a kind for an extension it cannot know (the coin
     toss the refusal exists to prevent);
  2. the duration readout prints `0:00` for a stream's `Infinity` (the fabricated
     zero the fact strip exists to prevent);
  3. the failure message drops the MediaError code and keeps the old generic
     sentence (a summary instead of a diagnosis);
  4. load timing is recorded as `0` instead of measured (a number nobody took);
  5. the source tooltip carries the raw URL, leaking a signed query string;
  6. the file tooltip carries it too;
  7. an in-memory `blob:` recording is labelled an app asset, misstating where the
     media came from.

Each defect is injected **on its own**, against a backup that was just proven
identical to the file in the tree, and the round names the test that must turn red
for it. This is the difference between a control and a demonstration: the earlier
version injected all seven at once and grepped the output for fourteen keywords, so
a defect that no longer matched the source aborted the round, and the round it did
run could not say which defect produced which failure. Both of those are recorded
here as the reason for the shape, the same way the WP-07/10/12 rounds carry theirs.

The real files are backed up first, restored after **every** defect and finally, and
the restore is verified against the recorded hashes — the point of the control is
that it leaves nothing behind.

Evidence is written to audit-2026-10/design/media-injected-defects.json in the shape
`_runs` in core/review_surfaces.py classifies as an injected control (what was
injected, what survived, and the verdict those two fields imply).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # the repository root
FRONTEND = ROOT / "frontend"
BACKUP = Path(tempfile.gettempdir()) / "media-injection-backup"
EVIDENCE = ROOT / "audit-2026-10" / "design" / "media-injected-defects.json"
FILES = [
    FRONTEND / "src/hub/mediaSource.ts",
    FRONTEND / "src/hub/VizMarks.tsx",
]
# Vitest runs from frontend/, so the invocation is frontend-relative; the evidence
# records them repo-relative, because every path in this repository's evidence is
# meant to resolve from the root (the review surface's own control checks it, and it
# caught these two when they were written frontend-relative).
SUITE = ["src/test/hub_media_depth.test.tsx", "src/test/hub_media_workflow.test.tsx"]
SUITE_IN_REPO = [f"frontend/{path}" for path in SUITE]

# (label, old, new, the test that must go red)
DEFECTS: list[tuple[str, str, str, str]] = [
    (
        # Re-anchored 2026-10-14: the original anchor was the inline extension regex
        # this workspace used to keep, which the parser/refusal drift repair replaced
        # with the single `EXTENSION_KINDS` list. The defect it must express is the
        # same one: a source this workspace cannot state a kind for is *guessed at*
        # instead of refused, so a panel opens as the wrong kind and renders as a
        # failure the operator cannot explain.
        "mediaSource.ts guesses a kind for an extension it cannot state one for",
        """  const kind = EXTENSION_KINDS[ext];
  if (!kind) return null;""",
        """  const kind = EXTENSION_KINDS[ext];
  if (!kind) return { kind: 'video', reason: 'inferred from the source' };""",
        "refuses an extension it cannot state a kind for",
    ),
    (
        "VizMarks.tsx fabricates a duration of zero for a stream",
        """    const duration = Number.isFinite(el.duration) ? el.duration : null;""",
        """    const duration = Number.isFinite(el.duration) ? el.duration : 0;""",
        "treats a stream's infinite duration as an absence",
    ),
    (
        "VizMarks.tsx drops the media error code",
        """          {failureName ? (
            <>. The browser reported <span style={{ fontFamily: 'ui-monospace, monospace' }}>{failureName.code}</span>{' '}
              — {failureName.means}.</>
          ) : (
            '. The browser did not report a media error code, so the cause is not measured.'
          )}""",
        """          {'. Check the source, access and browser format support.'}""",
        "names the media error code and what it means",
    ),
    (
        "VizMarks.tsx records load timing as zero instead of measuring it",
        """    const ms = performance.now() - startedAt.current;
    return Number.isFinite(ms) && ms >= 0 ? ms : null;""",
        """    return 0;""",
        "reports an image's natural pixels and the time its metadata took",
    ),
    (
        "VizMarks.tsx leaks the raw source through the tooltip",
        """        {factRow('Source', source.origin, source.origin)}""",
        """        {factRow('Source', source.origin, media.src)}""",
        "shows origin and file, and withholds a signed query string",
    ),
    (
        "VizMarks.tsx leaks the raw source through the file tooltip",
        """        {factRow('File', source.file, source.file)}""",
        """        {factRow('File', source.file, media.src)}""",
        "shows origin and file, and withholds a signed query string",
    ),
    (
        "VizMarks.tsx calls an in-memory blob an app asset",
        """  if (/^blob:/i.test(src)) return { origin: 'in-memory object URL (this session)', file: file || 'unnamed blob', hasQuery };""",
        """  if (/^blob:/i.test(src)) return { origin: 'app asset', file: file || 'unnamed blob', hasQuery };""",
        "does not call an in-memory recording an app asset",
    ),
]

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def hash_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_suite() -> tuple[int, list[str]]:
    """Run the two suites and return (exit code, names of the tests that failed)."""
    proc = subprocess.run(
        ["npx", "vitest", "run", *SUITE],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    out = ANSI.sub("", proc.stdout + proc.stderr)
    failed = []
    for line in out.splitlines():
        if "×" not in line:
            continue
        name = line.split("×", 1)[1].strip()
        name = re.sub(r"\s+\d+ms$", "", name).strip()
        if name:
            failed.append(name)
    return proc.returncode, failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="leave the backup directory in place")
    args = parser.parse_args()

    BACKUP.mkdir(parents=True, exist_ok=True)
    originals = {}
    for f in FILES:
        shutil.copy2(f, BACKUP / f.name)
        originals[f] = hash_of(f)
    print("backed up:", ", ".join(f"{f.name} {originals[f][:12]}" for f in FILES))

    survived: list[str] = []
    results: list[dict[str, object]] = []
    try:
        # A defect that is injected into a copy that is already failing proves
        # nothing, so the untouched files are measured first.
        code, failed = run_suite()
        if code != 0 or failed:
            print("BASELINE IS NOT GREEN — the injections would prove nothing")
            for name in failed[:10]:
                print("   ×", name)
            return 2
        print("baseline on the untouched files: green")

        for index, (label, old, new, expects) in enumerate(DEFECTS, 1):
            anchor = None
            for f in FILES:
                if f.read_text(encoding="utf-8").count(old) == 1:
                    anchor = f
                    break
            if anchor is None:
                # An anchor that no longer matches the code it describes is a
                # control that can no longer fail; say so by name and record it as
                # a survivor rather than passing the round on the strength of the
                # defects that still apply.
                print(f"[{index:2}] ANCHOR MISS  {label}")
                survived.append(label)
                results.append({"label": label, "expects": expects, "result": "ANCHOR MISS"})
                continue

            text = anchor.read_text(encoding="utf-8")
            anchor.write_text(text.replace(old, new, 1), encoding="utf-8")
            try:
                code, failed = run_suite()
                red = [name for name in failed if expects in name]
                caught = code != 0 and bool(red)
                results.append(
                    {
                        "label": label,
                        "expects": expects,
                        "result": "CAUGHT" if caught else "SURVIVED",
                        "failed_tests": failed,
                    }
                )
                print(
                    f"[{index:2}] {'CAUGHT' if caught else 'SURVIVED':8} ({len(failed)} red)  {label}"
                )
                if not caught:
                    print(f"      expected red: {expects}")
                    print(f"      actually red: {failed[:6]}")
                    survived.append(label)
            finally:
                # Restore and prove it, per defect: one forgotten restore would
                # leave a doctored source behind for every later measurement.
                shutil.copy2(BACKUP / anchor.name, anchor)
                if hash_of(anchor) != originals[anchor]:
                    # A doctored source left behind would corrupt every later
                    # measurement, so this stops the round rather than continuing.
                    print(f"!! RESTORE FAILED for {anchor.name}", file=sys.stderr)
                    raise SystemExit(3)

        verdict = "PASS" if not survived else "FAIL"
        print(f"\ninjected {len(DEFECTS)} defects, survived {len(survived)}, bad: {len(survived)}")
        EVIDENCE.write_text(
            json.dumps(
                {
                    "harness": "audit-2026-10/browser/media-injection-control.py",
                    "control_script": "audit-2026-10/browser/media-injection-control.py",
                    "suite": SUITE_IN_REPO,
                    "at": datetime.now(UTC).isoformat(),
                    "baseline": {"verdict": "PASS", "runs": 1},
                    "injected": len(DEFECTS),
                    "survived": survived,
                    "bad": len(survived),
                    "verdict": verdict,
                    "injections": results,
                },
                indent=1,
            ),
            encoding="utf-8",
        )
        print("evidence:", EVIDENCE.relative_to(ROOT))
        return 0 if verdict == "PASS" else 1
    finally:
        for f in FILES:
            shutil.copy2(BACKUP / f.name, f)
        ok = all(hash_of(f) == originals[f] for f in FILES)
        print("\nrestored from backup; hashes match:", ok)
        if not ok:
            print("!! RESTORE FAILED", file=sys.stderr)
            sys.exit(3)
        if not args.keep:
            shutil.rmtree(BACKUP, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
