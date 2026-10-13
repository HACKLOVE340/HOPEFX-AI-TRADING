"""Deliberate-defect control for the media-depth work. Run from a checkout:

  python3 audit-2026-10/browser/media-injection-control.py


Five defects, each one the *plausible* way the behaviour could have been written
wrong rather than an absurd mutation:

  1. `mediaKindFromSource` guesses a kind for an extension it cannot know
     (the coin toss the refusal exists to prevent);
  2. the duration readout prints `0:00` for a stream's `Infinity` (the fabricated
     zero the fact strip exists to prevent);
  3. the failure message drops the MediaError code and keeps the old generic
     sentence (a summary instead of a diagnosis);
  4. load timing is recorded as `0` instead of measured (a number nobody took);
  5. the source tooltip carries the raw URL, leaking a signed query string;
  6. an in-memory `blob:` recording is labelled an app asset, misstating where the
     media came from.

The real files are backed up to /tmp with their hashes first, restored after, and
the restore is verified against those hashes — same discipline as the WP-12
injection, because the point of the control is that it leaves nothing behind.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # the repository root
FRONTEND = ROOT / "frontend"
BACKUP = Path("/tmp/media-injection-backup")
FILES = [
    FRONTEND / "src/hub/mediaSource.ts",
    FRONTEND / "src/hub/VizMarks.tsx",
]

DEFECTS: list[tuple[str, str, str]] = [
    (
        "mediaSource.ts guesses unknown extensions",
        """  const video = /\\.(mp4|m4v|webm|ogv|ogg|mov|m3u8|mpd|mkv)$/.exec(path);
  if (video) return { kind: 'video', reason: `inferred from ${video[0]}` };
  return null;""",
        """  const video = /\\.(mp4|m4v|webm|ogv|ogg|mov|m3u8|mpd|mkv)$/.exec(path);
  if (video) return { kind: 'video', reason: `inferred from ${video[0]}` };
  return { kind: 'video', reason: 'inferred from the source' };""",
    ),
    (
        "VizMarks.tsx fabricates a duration of zero for a stream",
        """    const duration = Number.isFinite(el.duration) ? el.duration : null;""",
        """    const duration = Number.isFinite(el.duration) ? el.duration : 0;""",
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
    ),
    (
        "VizMarks.tsx records load timing as zero instead of measuring it",
        """    const ms = performance.now() - startedAt.current;
    return Number.isFinite(ms) && ms >= 0 ? ms : null;""",
        """    return 0;""",
    ),
    (
        "VizMarks.tsx leaks the raw source through the tooltip",
        """        {factRow('Source', source.origin, source.origin)}""",
        """        {factRow('Source', source.origin, media.src)}""",
    ),
    (
        "VizMarks.tsx leaks the raw source through the file tooltip",
        """        {factRow('File', source.file, source.file)}""",
        """        {factRow('File', source.file, media.src)}""",
    ),
    (
        "VizMarks.tsx calls an in-memory blob an app asset",
        """  if (/^blob:/i.test(src)) return { origin: 'in-memory object URL (this session)', file: file || 'unnamed blob', hasQuery };""",
        """  if (/^blob:/i.test(src)) return { origin: 'app asset', file: file || 'unnamed blob', hasQuery };""",
    ),
]


def hash_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    BACKUP.mkdir(parents=True, exist_ok=True)
    originals = {}
    for f in FILES:
        shutil.copy2(f, BACKUP / f.name)
        originals[f] = hash_of(f)
    print("backed up:", ", ".join(f"{f.name} {originals[f][:12]}" for f in FILES))

    applied = []
    try:
        by_file: dict[Path, list[tuple[str, str]]] = {}
        for label, old, new in DEFECTS:
            # each defect belongs to exactly one file; find it
            for f in FILES:
                text = f.read_text(encoding="utf-8")
                if text.count(old) == 1:
                    f.write_text(text.replace(old, new, 1), encoding="utf-8")
                    by_file.setdefault(f, []).append((label, "ok"))
                    applied.append(label)
                    break
            else:
                print(f"!! anchor not found for: {label}")
                return 2

        print("injected:")
        for label in applied:
            print("  -", label)

        proc = subprocess.run(
            ["npx", "vitest", "run", "src/test/hub_media_depth.test.tsx", "src/test/hub_media_workflow.test.tsx"],
            cwd=FRONTEND, capture_output=True, text=True, timeout=900,
        )
        out = proc.stdout + proc.stderr
        failed = [line.strip() for line in out.splitlines() if "×" in line and ("infers" in line or "refuses" in line or "not measured" in line or "0:00" in line or "media error code" in line or "metadata took" in line or "withholds" in line or "in-memory" in line or "unrecognised" in line or "natural pixels" in line or "stream" in line or "diagnosed" in line or "network failure" in line)]
        tail = [line for line in out.splitlines() if "Test Files" in line or line.strip().startswith("Tests ")]
        print(f"\ninjected run exit={proc.returncode}")
        for line in tail:
            print(" ", line)
        print("failing tests observed:")
        for line in failed[:14]:
            print("  ", line)
        return proc.returncode
    finally:
        # Always restore, and prove the restore rather than asserting it.
        if applied:
            for f in FILES:
                shutil.copy2(BACKUP / f.name, f)
            ok = all(hash_of(f) == originals[f] for f in FILES)
            print("\nrestored from backup; hashes match:", ok)
            if not ok:
                print("!! RESTORE FAILED", file=sys.stderr)
                sys.exit(3)


if __name__ == "__main__":
    raise SystemExit(main())
