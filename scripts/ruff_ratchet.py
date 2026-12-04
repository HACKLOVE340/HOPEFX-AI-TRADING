#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""`ruff check .` findings may only decrease, per file.

## Why this exists

CLAUDE.md says "`ruff check .` is clean". On 2026-12-04 it was not: ruff 0.16.0
(the version `.pre-commit-config.yaml` pins) reported 364 findings across 102
files. The pre-commit `ruff --fix` hook only sees staged files, so the debt sat
in files nobody touched, and a contributor who did touch one inherited a red
hook for findings that were not theirs.

The owner chose (2026-12-04) to record the debt and hold it, not to land a
78-file cleanup: this script records today's count per file and per rule and
refuses to let any file's count grow. The cleanup can then happen file by file,
and stays done.

The rules are the colour ratchet's (`scripts/frontend_colour_ratchet.py`), on
purpose — one ratchet semantics in this repository, not two:

    recorded + fewer findings than recorded  -> passes (progress)
    recorded + same count                    -> passes
    recorded + MORE findings                 -> blocks
    NOT recorded + any finding               -> blocks (new debt arrives in new files)
    recorded + zero findings now             -> BLOCKS until its line is deleted;
                                                an entry describing nothing is how
                                                a ratchet stops being one.

It reads code, not prose: the counts come from running ruff itself
(`--output-format=json`) over the whole tree with the repository's own
configuration. It is only meaningful for ONE ruff version — a newer ruff adds
and changes rules, so its counts are not comparable — so a run under any other
version than the recorded one refuses as UNMEASURED instead of comparing.

## Usage

    python scripts/ruff_ratchet.py --report   # per-file and per-rule counts, as JSON
    python scripts/ruff_ratchet.py --update   # write today's counts as the record
    python scripts/ruff_ratchet.py --check    # the gate (pre-commit)

`--update` only ever records what ruff reports; use it to bank progress, never
to absorb a rise (`--check` blocks the commit that would need it).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

DEBT_REL = Path("docs") / "RUFF_DEBT.json"

#: The version `.pre-commit-config.yaml` pins for the ruff hook. Counts are only
#: comparable under one version; `--check` refuses under any other.
PINNED_RUFF_VERSION = "0.16.0"


class Unmeasured(RuntimeError):
    """Ruff could not be run, or is not the recorded version: no count exists."""


def _ruff_command() -> list[str]:
    """The ruff to run: the one installed beside this interpreter, else PATH."""
    try:
        import ruff  # noqa: F401  (presence check only)

        return [sys.executable, "-m", "ruff"]
    except ImportError:
        found = shutil.which("ruff")
        if found:
            return [found]
    raise Unmeasured("ruff is not installed; no finding count can be produced")


def ruff_version(cmd: list[str] | None = None) -> str:
    cmd = cmd or _ruff_command()
    out = subprocess.run([*cmd, "--version"], capture_output=True, text=True, check=False, timeout=60)
    if out.returncode != 0:
        raise Unmeasured(f"`ruff --version` failed: {out.stderr.strip()}")
    return out.stdout.strip().split()[-1]


def findings(root: Path) -> list[dict]:
    """Every finding `ruff check .` reports from ``root``, with repo-relative paths."""
    cmd = _ruff_command()
    out = subprocess.run(
        [*cmd, "check", ".", "--output-format=json", "--exit-zero", "--no-fix"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    if out.returncode != 0:
        raise Unmeasured(f"ruff check did not run (exit {out.returncode}): {out.stderr.strip()[-500:]}")
    try:
        raw = json.loads(out.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise Unmeasured(f"ruff output was not JSON: {exc}") from None
    resolved = root.resolve()
    result = []
    for item in raw:
        path = Path(item["filename"])
        try:
            rel = path.resolve().relative_to(resolved).as_posix()
        except ValueError:
            rel = path.as_posix()
        result.append({"file": rel, "code": item.get("code") or "syntax-error"})
    return result


def measure(root: Path) -> dict:
    items = findings(root)
    return {
        "files": dict(sorted(Counter(i["file"] for i in items).items())),
        "rules": dict(sorted(Counter(i["code"] for i in items).items())),
    }


def load_debt(root: Path) -> dict:
    path = root / DEBT_REL
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def update(root: Path) -> int:
    version = ruff_version()
    counts = measure(root)
    path = root / DEBT_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "_comment": (
            "`ruff check .` findings per file and per rule, measured by "
            "scripts/ruff_ratchet.py under the ruff version below. A file's count may "
            "only fall; a file reaching zero must be DELETED from `files`. Per-rule "
            "counts are recorded for reading, the gate is per file."
        ),
        "ruff_version": version,
        "_total": sum(counts["files"].values()),
        "_files": len(counts["files"]),
        "rules": counts["rules"],
        "files": counts["files"],
    }
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"ruff_ratchet: recorded {doc['_total']} findings across {doc['_files']} files (ruff {version})")
    return 0


def compare(current: dict[str, int], recorded: dict[str, int], root: Path) -> tuple[list[str], int]:
    """Return ``(failures, findings_removed)`` for per-file counts."""
    failures: list[str] = []
    improved = 0
    for rel, now in sorted(current.items()):
        was = recorded.get(rel)
        if was is None:
            failures.append(
                f"{rel}: {now} ruff finding(s) in a file with no record. Fix them "
                f"(`ruff check {rel}`): new debt arrives in new files."
            )
        elif now > was:
            failures.append(f"{rel}: {now} ruff findings, up from {was}. This count may only fall.")
        elif now < was:
            improved += was - now
    for rel, was in sorted(recorded.items()):
        if rel in current:
            continue
        improved += was
        if (root / rel).exists():
            failures.append(
                f"{rel}: now has zero ruff findings (was {was}) and must leave the record. "
                f"Delete its line from {DEBT_REL.as_posix()} (or run --update)."
            )
    return failures, improved


def check(root: Path) -> int:
    debt = load_debt(root)
    if not debt:
        print(f"ruff_ratchet: no record at {DEBT_REL.as_posix()} — run --update", file=sys.stderr)
        return 1
    recorded_version = str(debt.get("ruff_version", ""))
    try:
        version = ruff_version()
        if version != recorded_version:
            raise Unmeasured(
                f"ruff {version} is running but the record was measured with ruff {recorded_version}; "
                f"counts from different versions are not comparable. Run the pinned version "
                f"(pre-commit installs it), or re-record deliberately with --update."
            )
        current = measure(root)["files"]
    except Unmeasured as exc:
        print(f"ruff_ratchet: UNMEASURED — {exc}", file=sys.stderr)
        return 2

    failures, improved = compare(current, dict(debt.get("files", {})), root)
    total_now = sum(current.values())
    print(
        f"ruff_ratchet: {total_now} ruff findings across {len(current)} files "
        f"(recorded {debt.get('_total')}, ruff {version})"
    )
    if improved:
        print(f"ruff_ratchet: {improved} finding(s) removed since the record — run --update to bank the progress")
    if failures:
        print(f"\nruff_ratchet: {len(failures)} file(s) moved the wrong way:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None, help="repository root (default: this script's repo)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report", action="store_true", help="print per-file and per-rule counts as JSON")
    mode.add_argument("--update", action="store_true", help="record today's counts")
    mode.add_argument("--check", action="store_true", help="fail if any file's count rose")
    ap.add_argument("files", nargs="*", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    try:
        if args.report:
            print(json.dumps(measure(root), indent=1, sort_keys=True))
            return 0
        if args.update:
            return update(root)
    except Unmeasured as exc:
        print(f"ruff_ratchet: UNMEASURED — {exc}", file=sys.stderr)
        return 2
    return check(root)


if __name__ == "__main__":
    raise SystemExit(main())
