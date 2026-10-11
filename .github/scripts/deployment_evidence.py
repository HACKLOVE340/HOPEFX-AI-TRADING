#!/usr/bin/env python3
"""Create and verify commit-bound CI evidence for deployment.

The evidence is intentionally a small, signed-by-artifact record rather than a
claim that a deployment succeeded. Deployment is allowed only when every
recorded CI conclusion is successful, the commit is the requested commit, the
OCI image config digest is bound to an integrity-checked docker save archive,
and the BuildKit attestation references are present.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
ATTESTATION_KEYS = {
    "provenance": "buildx.build.provenance",
    "sbom": "buildx.build.sbom",
}
SCHEMA_VERSION = 2


class EvidenceError(ValueError):
    """Raised for malformed, incomplete, or non-matching evidence."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise EvidenceError(f"JSON root must be an object: {path}")
    return value


def _require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceError(f"{label} must be a non-empty string")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise EvidenceError(f"cannot read image archive {path}: {exc}") from exc
    return digest.hexdigest()


def _safe_reference(reference: Any, root: Path) -> None:
    text = _require_string(reference, "attestation reference")
    path_text = text.split("#", 1)[0]
    path = Path(path_text)
    if path.is_absolute() or ".." in path.parts:
        raise EvidenceError(f"attestation reference escapes artifact root: {text}")
    if not (root / path).is_file():
        raise EvidenceError(f"attestation reference is not in the downloaded artifact: {text}")


def validate_evidence(
    evidence_path: Path,
    expected_commit: str,
    *,
    artifact_root: Path | None = None,
    expected_digest: str | None = None,
) -> str:
    """Validate evidence and return the bound image digest."""
    if not SHA_RE.fullmatch(expected_commit):
        raise EvidenceError("expected commit must be a 40-character lowercase SHA")
    evidence = _read_json(evidence_path)
    if evidence.get("schema_version") != SCHEMA_VERSION:
        raise EvidenceError("unsupported evidence schema_version")
    if evidence.get("evidence_type") != "ci-deployment":
        raise EvidenceError("evidence_type is not ci-deployment")

    commit_object = evidence.get("commit")
    if not isinstance(commit_object, dict):
        raise EvidenceError("commit must be an object")
    commit = _require_string(commit_object.get("sha"), "commit.sha")
    if not SHA_RE.fullmatch(commit):
        raise EvidenceError("commit.sha must be a 40-character lowercase SHA")
    if commit != expected_commit:
        raise EvidenceError(f"commit mismatch: evidence={commit}, expected={expected_commit}")

    image = evidence.get("image")
    if not isinstance(image, dict):
        raise EvidenceError("image must be an object")
    root = artifact_root or evidence_path.parent
    digest = _require_string(image.get("digest"), "image.digest")
    if not DIGEST_RE.fullmatch(digest):
        raise EvidenceError("image.digest must be a canonical sha256 digest")
    if expected_digest is not None and digest != expected_digest:
        raise EvidenceError(f"image digest mismatch: evidence={digest}, expected={expected_digest}")
    if image.get("digest_kind") != "oci-image-config":
        raise EvidenceError("image.digest_kind must be oci-image-config")
    archive = image.get("archive")
    _safe_reference(archive, root)
    archive_path = root / str(archive).split("#", 1)[0]
    archive_sha256 = _require_string(image.get("archive_sha256"), "image.archive_sha256")
    if not re.fullmatch(r"[0-9a-f]{64}", archive_sha256):
        raise EvidenceError("image.archive_sha256 must be a lowercase SHA-256 hash")
    actual_archive_sha256 = _sha256(archive_path)
    if actual_archive_sha256 != archive_sha256:
        raise EvidenceError(
            f"image archive hash mismatch: evidence={archive_sha256}, actual={actual_archive_sha256}"
        )

    attestations = evidence.get("attestations")
    if not isinstance(attestations, dict):
        raise EvidenceError("attestations must be an object")
    metadata_path = root / "build-metadata.json"
    metadata = _read_json(metadata_path)
    for label, key in ATTESTATION_KEYS.items():
        attestation = attestations.get(label)
        if not isinstance(attestation, dict):
            raise EvidenceError(f"attestations.{label} must be an object")
        ref = attestation.get("reference")
        _safe_reference(ref, root)
        if key not in metadata:
            raise EvidenceError(f"BuildKit metadata is missing {key}; {label} is unverified")

    tests = evidence.get("tests")
    if not isinstance(tests, dict) or not tests:
        raise EvidenceError("tests must be a non-empty object")
    conclusions = tests.get("conclusions")
    if not isinstance(conclusions, dict) or not conclusions:
        raise EvidenceError("tests.conclusions must be a non-empty object")
    non_success = {name: value for name, value in conclusions.items() if value != "success"}
    if non_success:
        raise EvidenceError(f"CI test conclusions are not all successful: {non_success}")
    if tests.get("conclusion") != "success":
        raise EvidenceError("tests.conclusion is not success")

    provenance = attestations["provenance"]
    sbom = attestations["sbom"]
    _require_string(provenance.get("builder"), "attestations.provenance.builder")
    _require_string(sbom.get("format"), "attestations.sbom.format")
    return digest


def create_evidence(args: argparse.Namespace) -> int:
    if not SHA_RE.fullmatch(args.commit):
        raise EvidenceError("--commit must be a 40-character lowercase SHA")
    metadata = _read_json(Path(args.metadata))
    for label, key in ATTESTATION_KEYS.items():
        if key not in metadata:
            raise EvidenceError(f"BuildKit metadata is missing {key}; cannot create {label} reference")
    if not DIGEST_RE.fullmatch(args.image_digest):
        raise EvidenceError("--image-digest must be a canonical sha256 digest")
    image_archive = Path(args.image_archive)
    if not image_archive.is_file():
        raise EvidenceError(f"--image-archive is not a file: {image_archive}")
    try:
        conclusions = json.loads(args.test_conclusions)
    except json.JSONDecodeError as exc:
        raise EvidenceError(f"--test-conclusions is not JSON: {exc}") from exc
    if not isinstance(conclusions, dict) or not conclusions:
        raise EvidenceError("--test-conclusions must be a non-empty JSON object")
    conclusion = "success" if all(value == "success" for value in conclusions.values()) else "failure"
    evidence = {
        "schema_version": SCHEMA_VERSION,
        "evidence_type": "ci-deployment",
        "commit": {"sha": args.commit, "ref": args.ref},
        "image": {
            "name": args.image_name,
            "digest": args.image_digest,
            "digest_kind": "oci-image-config",
            "archive": image_archive.name,
            "archive_sha256": _sha256(image_archive),
        },
        "attestations": {
            "provenance": {
                "reference": "build-metadata.json#buildx.build.provenance",
                "builder": "Docker BuildKit",
            },
            "sbom": {
                "reference": "build-metadata.json#buildx.build.sbom",
                "format": "BuildKit SBOM attestation",
            },
        },
        "tests": {"conclusion": conclusion, "conclusions": conclusions},
        "ci": {
            "repository": args.repository,
            "workflow": args.workflow,
            "run_id": args.run_id,
            "run_attempt": args.run_attempt,
        },
    }
    output = Path(args.output)
    output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create")
    create.add_argument("--commit", required=True)
    create.add_argument("--ref", required=True)
    create.add_argument("--image-name", required=True)
    create.add_argument("--image-digest", required=True)
    create.add_argument("--image-archive", required=True)
    create.add_argument("--metadata", required=True)
    create.add_argument("--test-conclusions", required=True)
    create.add_argument("--repository", required=True)
    create.add_argument("--workflow", required=True)
    create.add_argument("--run-id", required=True)
    create.add_argument("--run-attempt", required=True)
    create.add_argument("--output", required=True)
    verify = subparsers.add_parser("verify")
    verify.add_argument("--evidence", required=True, type=Path)
    verify.add_argument("--expected-commit", required=True)
    verify.add_argument("--artifact-root", type=Path)
    verify.add_argument("--expected-digest")
    verify.add_argument("--print-digest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            return create_evidence(args)
        digest = validate_evidence(
            args.evidence,
            args.expected_commit,
            artifact_root=args.artifact_root,
            expected_digest=args.expected_digest,
        )
        if args.print_digest:
            print(digest)
        return 0
    except EvidenceError as exc:
        print(f"deployment evidence rejected: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
