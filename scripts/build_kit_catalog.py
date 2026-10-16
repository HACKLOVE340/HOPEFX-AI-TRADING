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
RELEASES_DIR = REPO / "execution-kits" / "releases"
OUT = REPO / "execution-kits" / "catalog" / "approved-kits.json"
#: The RUNNER's catalogue, written by the same generator from the same release
#: records. One generator, two artifacts, two consumers — see the module docstring
#: below for why sharing a generator does not collapse the boundary.
RUNNER_OUT = REPO / "execution-kits" / "runner" / "catalog.json"
#: Only this review state permits execution, on either side of the boundary.
REVIEWED_STATE = "reviewed"

#: The bounded runner's own fixed catalog. A kit whose `job_type` is not here
#: cannot be run by the deployed runner, so the control plane must not pretend
#: to offer it — `RunnerJobRequest.job_type` is the same six values.
RUNNER_JOB_TYPES = ("report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check")

#: The one kit version the control plane proposes when a caller does not pin one.
DEFAULT_VERSION = "v0.1.0"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _release_dirs(kit: str) -> list[Path]:
    kit_dir = RELEASES_DIR / kit
    if not kit_dir.is_dir():
        return []
    return sorted(p for p in kit_dir.iterdir() if p.is_dir() and (p / "release.json").is_file())


def _versions_for(kit: str, problems: list[str]) -> list[dict[str, Any]]:
    """The kit's versions: one per handler release, or one unreleased placeholder.

    A kit with no release record still gets an entry, because the control plane must
    be able to *name* what it is asking for -- and that entry carries
    ``handler_digest: null`` and ``security_review: "pending"`` so nothing can mistake
    "proposable" for "runnable". A kit with a release record gets the measured digest
    of the bytes in the tree, and the review fields the release declares.

    The two are the same shape on purpose. The console reads one schema and shows
    which kits have bytes behind them; a second shape would be a second thing to get
    wrong.
    """
    released: list[dict[str, Any]] = []
    for release_dir in _release_dirs(kit):
        try:
            record = json.loads((release_dir / "release.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{kit}/{release_dir.name}: unreadable release.json ({exc})")
            continue

        version = str(record.get("version") or release_dir.name)
        if record.get("kit") != kit:
            problems.append(f"{kit}/{release_dir.name}: release names kit {record.get('kit')!r}")
            continue

        handler_name = str(record.get("handler") or "handler.py")
        handler_path = release_dir / handler_name
        review_state = str(record.get("security_review") or "")
        handler_digest = _sha256_file(handler_path) if handler_path.is_file() else None

        # The gate. A release may only claim `reviewed` when the bytes it refers to
        # exist and every test it cites resolves to a file in this tree. Otherwise a
        # release record would be a place a capability could be *declared* into
        # existence, which is what the reviewed-kit rule exists to prevent.
        if review_state == REVIEWED_STATE:
            if handler_digest is None:
                problems.append(
                    f"{kit}/{version}: security_review is {REVIEWED_STATE!r} but {handler_name} is not in the tree "
                    "- there are no bytes to review"
                )
            evidence = [str(item) for item in (record.get("test_evidence") or [])]
            if not evidence:
                problems.append(f"{kit}/{version}: security_review is {REVIEWED_STATE!r} with no test_evidence")
            for item in evidence:
                test_file = item.split("::", 1)[0]
                if not (REPO / test_file).is_file():
                    problems.append(f"{kit}/{version}: cites test evidence {test_file!r}, which is not in the tree")

        released.append(
            {
                "version": version,
                "control_plane_state": "approved",
                "control_plane_note": (
                    "The control plane may propose this kit and pin it into a manifest. This is a statement "
                    "about what may be ASKED FOR; the runner's own catalogue remains the authority for what runs."
                ),
                "handler_digest": handler_digest,
                "handler_digest_note": (
                    "MEASURED here: the sha256 of the handler bytes at "
                    f"execution-kits/releases/{kit}/{version}/{handler_name}, recomputed by this script."
                    if handler_digest
                    else (
                        "No reviewed handler release exists for this kit version. The bounded runner will refuse "
                        "an unpinned or unreviewed handler, which is the correct outcome: a capability that has "
                        "not been built cannot be promised."
                    )
                ),
                "security_review": review_state or "pending",
                "review_ref": (
                    f"execution-kits/releases/{kit}/{version}/{record.get('review_ref')}"
                    if record.get("review_ref")
                    else None
                ),
                "source_revision": record.get("source_revision"),
                "dependency_lock": record.get("dependency_lock"),
                "input_schema_version": record.get("input_schema_version") or "job-input.schema.json@1",
                "output_schema_version": record.get("output_schema_version") or "result.schema.json@1",
                "test_evidence": list(record.get("test_evidence") or []) or None,
                "released_at": record.get("released_at"),
                "revoked": bool(record.get("revoked")),
                "revocation_reason": record.get("revocation_reason"),
            }
        )

    if released:
        return released

    return [
        {
            "version": DEFAULT_VERSION,
            "control_plane_state": "approved",
            "control_plane_note": (
                "The control plane may propose this kit and pin it into a manifest. This is a statement "
                "about what may be ASKED FOR, not about what can run."
            ),
            # Not invented. No handler release exists for this kit, so there is
            # nothing to hash and nothing that has been reviewed.
            "handler_digest": None,
            "handler_digest_note": (
                "No reviewed handler release exists for this kit version. The bounded runner will refuse an "
                "unpinned or unreviewed handler, which is the correct outcome: a capability that has not been "
                "built cannot be promised."
            ),
            "security_review": "pending",
            "review_ref": None,
            "source_revision": None,
            "dependency_lock": None,
            "input_schema_version": "job-input.schema.json@1",
            "output_schema_version": "result.schema.json@1",
            "test_evidence": None,
            "released_at": None,
            "revoked": False,
            "revocation_reason": None,
        }
    ]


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
                "versions": _versions_for(kit, problems),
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


def build_runner_catalog(kits: list[dict[str, Any]]) -> dict[str, Any]:
    """The runner's own catalogue: only kits that have handler bytes behind them.

    This is the file ``execution-kits/runner/hopefx_runner/release.py`` reads, and it
    is deliberately *narrower* than the control plane's: a kit appears here only when
    a release record exists for it. The control plane needs to name kits it cannot
    run (that is how a job is proposed and refused by name); the runner has no use
    for a kit it cannot execute, and listing one would invite a reader to think the
    runner implements it.
    """
    runner_kits: list[dict[str, Any]] = []
    for kit in kits:
        versions = [
            {
                "version": version["version"],
                "handler": version.get("handler", "handler.py"),
                "handler_digest": version["handler_digest"],
                "security_review": version["security_review"],
                "review_ref": version.get("review_ref"),
                "test_evidence": version.get("test_evidence") or [],
                "released_at": version.get("released_at"),
                "revoked": version["revoked"],
                "revocation_reason": version.get("revocation_reason"),
            }
            for version in kit["versions"]
            if version["handler_digest"]
        ]
        if versions:
            runner_kits.append({"kit": kit["kit"], "job_type": kit["job_type"], "versions": versions})

    return {
        "_comment": (
            "GENERATED by scripts/build_kit_catalog.py from execution-kits/releases/*/*/release.json — do not "
            "hand-edit. This is the RUNNER's catalogue: the authority for which handler releases the bounded "
            "runner implements. The control plane's approved-kits.json answers a different question (what may be "
            "proposed and pinned) and the runner never reads it."
        ),
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "generator": "scripts/build_kit_catalog.py",
        "boundary": (
            "Every digest here is the measured sha256 of the handler bytes at generation time. The runner "
            "re-measures the bytes before loading any handler and refuses a mismatch, so this file records an "
            "identity rather than granting one."
        ),
        "count": len(runner_kits),
        "kits": runner_kits,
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
        runner_catalog = build_runner_catalog(built["kits"])
        for path, payload in ((OUT, built), (RUNNER_OUT, runner_catalog)):
            if not path.is_file():
                print(f"build_kit_catalog: {path.relative_to(REPO)} is missing — run without --check", file=sys.stderr)
                return 1
            current = json.loads(path.read_text(encoding="utf-8"))
            before = {k: v for k, v in current.items() if k != "generated_at"}
            after = {k: v for k, v in payload.items() if k != "generated_at"}
            if before != after:
                print(
                    f"build_kit_catalog: {path.relative_to(REPO)} is stale — a kit contract, a release record or "
                    "a handler's bytes changed since it was generated. Re-run without --check and review the "
                    "digest diff.",
                    file=sys.stderr,
                )
                return 1
        print(
            f"build_kit_catalog: {built['count']} kit(s) verified against their contracts; "
            f"{runner_catalog['count']} kit(s) with a released handler verified against their bytes"
        )
        return 0

    runner_catalog = build_runner_catalog(built["kits"])
    for path, payload in ((OUT, built), (RUNNER_OUT, runner_catalog)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"build_kit_catalog: wrote {path.relative_to(REPO)} ({payload['count']} kits)")

    released = sum(1 for kit in built["kits"] for v in kit["versions"] if v["handler_digest"])
    print(f"  kits with a released handler: {released} of {built['count']} kit versions")
    if built["uncovered_job_types"]:
        print(f"  runner job types with no kit: {', '.join(built['uncovered_job_types'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
