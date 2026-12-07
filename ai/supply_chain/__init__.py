# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""AI supply-chain security (spec 4.13): signed manifests, SBOM, pickle scan.

Nothing here is wired into trading, loads a model, or unpickles anything.
The pickle scanner is implemented in `core.pickle_scan` and re-exported here;
`ml.load_artifact` calls that same scanner before it unpickles a model.
"""

from ai.supply_chain.manifest import (
    ArtifactEntry,
    Manifest,
    ManifestError,
    SigningKeyMissing,
    VerificationReport,
    build_manifest,
    verify_manifest,
)
from ai.supply_chain.pickle_scan import Finding, ScanResult, scan_directory, scan_pickle_bytes, scan_pickle_file
from ai.supply_chain.sbom import generate_sbom

__all__ = [
    "ArtifactEntry",
    "Finding",
    "Manifest",
    "ManifestError",
    "ScanResult",
    "SigningKeyMissing",
    "VerificationReport",
    "build_manifest",
    "generate_sbom",
    "scan_directory",
    "scan_pickle_bytes",
    "scan_pickle_file",
    "verify_manifest",
]
