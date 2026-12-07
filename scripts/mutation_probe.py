#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Injection probe: does a test set notice when a guard is removed?

For each mutant in a JSON list, copy the repository to a scratch directory, replace
one exact snippet in one file, and run the given tests there. A mutant is *caught*
when at least one test fails. A mutant that passes everything is an unpinned guard.

    python scripts/mutation_probe.py --file risk/manager.py \\
        --mutants /tmp/mutants.json -- tests/unit/test_risk_manager.py

``--mutants`` is a JSON list of ``{"name", "old", "new"}``. ``old`` must occur exactly
once in the file, so a mutant that did not apply is reported rather than counted.

Limits, stated because the register depends on them: a caught mutant is evidence the
tests notice this edit, not that they cover every behaviour. Tests that read their own
source text (the register and change-record gates) fail on *any* edit to the file, so
a caught mutant can be caught only by them. Read the FAILED lines, not just the count.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

try:
    from scripts.git_env import scrubbed_env
except ImportError:  # run as `python scripts/<name>.py`: sys.path[0] is scripts/, not the repo root
    from git_env import scrubbed_env  # type: ignore[no-redef]

REPO = pathlib.Path(__file__).resolve().parents[1]


def _run(tree: pathlib.Path, tests: list[str]) -> tuple[int, list[str], str]:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-rf", "--no-header", *tests],
        cwd=tree,
        env=scrubbed_env(),
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    failed = [line[:200] for line in proc.stdout.splitlines() if line.startswith("FAILED")]
    summary = next((line for line in reversed(proc.stdout.splitlines()) if " in " in line), "")
    return proc.returncode, failed, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--file", required=True, help="repository-relative file to mutate")
    parser.add_argument("--mutants", required=True, type=pathlib.Path)
    parser.add_argument("tests", nargs="*", help="pytest arguments, after --")
    args = parser.parse_args(argv)
    mutants = json.loads(args.mutants.read_text(encoding="utf-8"))
    caught_all = True
    for mutant in mutants:
        with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
            tree = pathlib.Path(scratch) / "tree"
            shutil.copytree(
                REPO,
                tree,
                ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".pytest_cache"),
                symlinks=True,
            )
            target = tree / args.file
            text = target.read_text(encoding="utf-8")
            count = text.count(mutant["old"])
            if count != 1:
                print(f"NOT-APPLIED {mutant['name']}: snippet occurs {count} times")
                caught_all = False
                continue
            target.write_text(text.replace(mutant["old"], mutant["new"]), encoding="utf-8")
            rc, failed, summary = _run(tree, args.tests)
            caught = rc != 0
            caught_all = caught_all and caught
            print(f"{'CAUGHT' if caught else 'SURVIVED'} {mutant['name']}: {summary.strip()}")
            for line in failed:
                print(f"    {line}")
    return 0 if caught_all else 1


if __name__ == "__main__":
    sys.exit(main())
