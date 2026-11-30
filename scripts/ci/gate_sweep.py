#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run every local gate and record the result, so the register can read it.

## Why this exists rather than a probe that shells out to each gate

`correction_register.py` is invoked by tests. Its probes must be cheap enough
to run inside a 120 s pytest timeout, and the first version of the
GATES-UNOBSERVED probe ran all twenty gate scripts inline: 75 s of subprocesses,
multiplied by every test that calls `measure()`, which turned three tests in
`test_correction_register_gate.py` into timeouts. A probe that makes the
register too slow to run will be removed by whoever is waiting on it, and the
finding would go back to being unwatched.

So the split is:

  * `gate_sweep.py` (this file) does the expensive thing once and writes
    `artifacts/gate_sweep_latest.json`, which is committed.
  * the register probe reads that file, and its status is only FIXED when the
    sweep it read ran against the tree that is checked in.

A stale artifact is therefore not a pass. The probe compares a digest of the
gate scripts against the working tree, so an artifact recorded before a gate was
edited reports STALE instead of FIXED — the same rule
`correction_register.py --check` applies to its own headline.

`git_head` is still recorded for a human reading the artifact, but it is
deliberately NOT part of the staleness test. The artifact is committed, so the
commit it names is out of date the moment it lands: including it made the probe
unsatisfiable rather than strict, which is a check nobody reads.

## Exit codes

  0  every runnable gate passed
  1  at least one gate failed
  2  bad usage

Two gates (`gate_candidate_model`, `gate_dependency_audit_report`) require
arguments and refuse an empty command line with exit 2. They are recorded as
`needs_args`, not as passes and not as failures: counting either way would be a
number that means nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from typing import Any
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI_DIR = ROOT / "scripts" / "ci"
OUTPUT = ROOT / "artifacts" / "gate_sweep_latest.json"

#: Long enough for the slowest gate on a cold cache (gate_m_ml_edge ~27 s here),
#: short enough that a hung gate is reported rather than blocking the sweep.
GATE_TIMEOUT_S = 600


def _git_head() -> str:
    try:
        done = subprocess.run(  # a non-zero `git rev-parse` is a state to record, not an exception
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _git_state() -> dict[str, Any]:
    """HEAD plus whether the tree it was measured on matches that commit.

    Without this, a sweep run against a MODIFIED tree writes an artifact that is
    indistinguishable from one measured on the commit it names. The digest covers
    the gate SOURCES, but nothing covered the application code a gate measures — so
    "17/18 passed at eb8b13b" could have been produced by code that was never
    committed, and a clean-clone re-run would disagree with it for reasons nobody
    could reconstruct afterwards.
    """
    state: dict[str, Any] = {"git_head": _git_head(), "dirty": None, "dirty_paths": []}
    try:
        done = subprocess.run(  # returncode is read below; a failure is not an exception here
            ["git", "status", "--porcelain"],
            check=False,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if done.returncode == 0:
            changed = [line[3:].strip() for line in done.stdout.splitlines() if line.strip()]
            state["dirty"] = bool(changed)
            state["dirty_paths"] = changed[:50]
    except (OSError, subprocess.TimeoutExpired):  # nosec B110 -- no git: dirty state stays unmeasured
        pass
    return state


def _gates_digest(scripts: list[Path]) -> str:
    """Digest of the gate sources, so an edited gate invalidates the artifact.

    Without this, adding a check to an existing gate would leave the recorded
    sweep looking current while it was produced by an older version of the same
    file names.
    """
    digest = hashlib.sha256()
    for script in scripts:
        digest.update(script.name.encode())
        digest.update(script.read_bytes())
    return digest.hexdigest()


def run_sweep(*, write: bool = True) -> dict:
    scripts = sorted(CI_DIR.glob("gate_*.py"))
    # This file matches `gate_*.py` and is not itself a gate.
    scripts = [s for s in scripts if s.name != Path(__file__).name]

    results: list[dict] = []
    for script in scripts:
        try:
            done = subprocess.run(
                # Every exit code is the finding here: 0 passes, 1 fails, 2 needs arguments.
                [sys.executable, str(script)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=GATE_TIMEOUT_S,
                check=False,
            )
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            code, out, err = 124, "", f"timed out after {GATE_TIMEOUT_S}s"
        except OSError as exc:
            code, out, err = 125, "", f"could not run: {exc}"

        if code == 2:
            status = "needs_args"
        elif code == 0:
            status = "passed"
        else:
            status = "failed"
        results.append(
            {
                "gate": script.stem,
                "status": status,
                "exit_code": code,
                # Keep the tail: gates put their reason at the end.
                "output_tail": (out + err).strip()[-1500:],
            }
        )

    record = {
        "generated_at": datetime.now(UTC).isoformat(),
        **_git_state(),
        "gates_digest": _gates_digest(scripts),
        "total": len(results),
        "passed": sum(1 for r in results if r["status"] == "passed"),
        "failed": [r["gate"] for r in results if r["status"] == "failed"],
        "needs_args": [r["gate"] for r in results if r["status"] == "needs_args"],
        "results": results,
    }
    if write:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(record, indent=2) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run every local CI gate once and record the result.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not rewrite artifacts/gate_sweep_latest.json; just report what it says",
    )
    args = parser.parse_args(argv)

    if args.check:
        if not OUTPUT.exists():
            print(f"gate sweep: no artifact at {OUTPUT} — run without --check", file=sys.stderr)
            return 1
        record = json.loads(OUTPUT.read_text())
        print(
            f"gate sweep ({record['generated_at']}): "
            f"{record['passed']}/{record['total'] - len(record['needs_args'])} runnable gates passed, "
            f"failed={record['failed'] or 'none'}, needs_args={record['needs_args'] or 'none'}"
        )
        return 1 if record["failed"] else 0

    record = run_sweep(write=True)
    runnable = record["total"] - len(record["needs_args"])
    print(
        f"gate sweep: {record['passed']}/{runnable} runnable gates passed ({len(record['needs_args'])} need arguments)"
    )
    for name in record["failed"]:
        print(f"  FAILED {name}")
    print(f"recorded {OUTPUT.relative_to(ROOT)}")
    return 1 if record["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
