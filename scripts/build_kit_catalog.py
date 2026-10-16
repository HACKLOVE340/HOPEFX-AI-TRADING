#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build the approved-kit catalogue from the kit contracts on disk.

Why the digest is computed and not typed
----------------------------------------

The blueprint (§11.3) makes the kit identity an immutable tuple, and the whole
point of `execution_kit_sha256` is that the bytes that were reviewed are the
bytes that run. A digest typed into a catalogue by hand is a claim about a file
made by someone who may have been reading a different file, and nothing can tell
that claim apart from a correct one until a job has already executed.

So the catalogue is generated: for every `execution-kits/kits/<kit>/contract.json`
this script records the real sha256 of those bytes. Change a contract and the
catalogue goes stale until it is regenerated, which is the behaviour we want —
the pin the console shows is the contract the operator can read.

What it refuses to invent
-------------------------

`handler_digest` and `security_review` describe the RUNNER-side release (a
handler in the separate execution-kits repository). That repository does not
exist yet, so there are no handler bytes to hash and nothing to review. Both
fields are written as `null` / `"pending"`, and the verifier reports them as
UNVERIFIED rather than as passing. Inventing a reviewed digest to make a screen
look complete would be exactly the defect this repository keeps writing tests
against.

Usage::

    python scripts/build_kit_catalog.py            # write the catalogue
    python scripts/build_kit_catalog.py --check    # fail if stale
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
KITS_DIR = REPO / "execution-kits" / "kits"
OUT = REPO / "execution-kits" / "catalog" / "approved-kits.json"

#: The bounded runner's own fixed catalog. A kit whose `job_type` is not here
#: cannot be run by the deployed runner, so the control plane must not pretend
#: to offer it — `RunnerJobRequest.job_type` is the same six values.
RUNNER_JOB_TYPES = ("report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check")

#: The one kit version the control plane proposes when a caller does not pin one.
DEFAULT_VERSION = "v0.1.0"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    if not KITS_DIR.is_dir():
        raise SystemExit(f"build_kit_catalog: {KITS_DIR} does not exist")

    kits: list[dict[str, Any]] = []
    problems: list[str] = []

    for contract_path in sorted(KITS_DIR.glob("*/contract.json")):
        try:
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{contract_path.parent.name}: unreadable contract ({exc})")
            continue

        kit = contract_path.parent.name
        job_type = contract.get("job_type")
        if job_type not in RUNNER_JOB_TYPES:
            problems.append(
                f"{kit}: job_type {job_type!r} is not in the bounded runner's fixed catalog {list(RUNNER_JOB_TYPES)}"
            )
            continue
        if contract.get("kit") != kit:
            problems.append(f"{kit}: contract names kit {contract.get('kit')!r} but lives in {kit}/")
            continue

        kits.append(
            {
                "kit": kit,
                "job_type": job_type,
                "title": contract.get("title"),
                "purpose": contract.get("purpose"),
                "effect_class": contract.get("effect_class"),
                "contract": f"execution-kits/kits/{kit}/contract.json",
                # MEASURED: the digest of the contract file that is in this tree.
                "contract_sha256": _sha256_file(contract_path),
                "requirements": contract.get("requirements"),
                "versions": [
                    {
                        "version": DEFAULT_VERSION,
                        "control_plane_state": "approved",
                        "control_plane_note": (
                            "The control plane may propose this kit and pin it into a manifest. "
                            "This is a statement about what may be ASKED FOR, not about what can run."
                        ),
                        # Not invented. The runner-side release lives in a separate
                        # repository that does not exist yet, so there is nothing to hash
                        # and nothing that has been reviewed.
                        "handler_digest": None,
                        "handler_digest_note": (
                            "No reviewed handler release exists: the execution-kits repository and its "
                            "release pipeline are staged, not built. The runner will refuse an unpinned "
                            "or unreviewed handler, which is the correct outcome today."
                        ),
                        "security_review": "pending",
                        "source_revision": None,
                        "dependency_lock": None,
                        "input_schema_version": "job-input.schema.json@1",
                        "output_schema_version": "result.schema.json@1",
                        "test_evidence": None,
                        "released_at": None,
                        "revoked": False,
                        "revocation_reason": None,
                    }
                ],
            }
        )

    if problems:
        for problem in problems:
            print(f"build_kit_catalog: {problem}", file=sys.stderr)
        raise SystemExit("build_kit_catalog: refusing to write a catalogue with an invalid kit")

    missing = [jt for jt in RUNNER_JOB_TYPES if jt not in {k["job_type"] for k in kits}]
    return {
        "_comment": (
            "GENERATED by scripts/build_kit_catalog.py from execution-kits/kits/*/contract.json — "
            "do not hand-edit. contract_sha256 is the sha256 of the contract bytes in this tree. "
            "handler_digest and security_review belong to the separate execution-kits repository and "
            "are null/'pending' until that repository and its review process exist."
        ),
        "generated_at": datetime.now(UTC).isoformat(),
        "generator": "scripts/build_kit_catalog.py",
        "boundary": (
            "This is the CONTROL PLANE's catalogue: what may be proposed, pinned and refused. "
            "The bounded runner owns whether an approved job may run, and its own catalog is the "
            "authority for what it implements."
        ),
        "runner_job_types": list(RUNNER_JOB_TYPES),
        "default_version": DEFAULT_VERSION,
        "uncovered_job_types": missing,
        "count": len(kits),
        "kits": kits,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit non-zero if the catalogue is stale")
    args = parser.parse_args(argv)

    built = build()
    if args.check:
        if not OUT.is_file():
            print(f"build_kit_catalog: {OUT.relative_to(REPO)} is missing — run without --check", file=sys.stderr)
            return 1
        current = json.loads(OUT.read_text(encoding="utf-8"))
        before = {k: v for k, v in current.items() if k != "generated_at"}
        after = {k: v for k, v in built.items() if k != "generated_at"}
        if before != after:
            print(
                "build_kit_catalog: a kit contract changed since the catalogue was generated. "
                "Re-run without --check and review the digest diff.",
                file=sys.stderr,
            )
            return 1
        print(f"build_kit_catalog: {built['count']} kit(s) verified against their contracts")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
    print(f"build_kit_catalog: wrote {OUT.relative_to(REPO)} ({built['count']} kits)")
    if built["uncovered_job_types"]:
        print(f"  runner job types with no kit: {', '.join(built['uncovered_job_types'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
