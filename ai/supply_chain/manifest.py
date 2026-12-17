# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HMAC-signed artifact manifests -- re-exported from `core.artifact_manifest`.

The implementation moved to `core/artifact_manifest.py` (2026-12-16) so that
`ml._verify_checksum` can verify a signed manifest without an `ml -> ai`
package edge, the same move `core/pickle_scan.py` made on 2026-11-24. This
module keeps the `ai.supply_chain` surface unchanged.
"""

from __future__ import annotations

from core.artifact_manifest import (
    KEY_ENV,
    MIN_KEY_BYTES,
    ArtifactEntry,
    Manifest,
    ManifestError,
    SigningKeyMissing,
    VerificationReport,
    build_manifest,
    verify_manifest,
)

__all__ = [
    "KEY_ENV",
    "MIN_KEY_BYTES",
    "ArtifactEntry",
    "Manifest",
    "ManifestError",
    "SigningKeyMissing",
    "VerificationReport",
    "build_manifest",
    "verify_manifest",
]
