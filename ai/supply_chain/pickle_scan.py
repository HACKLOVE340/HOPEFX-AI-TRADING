# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Static pickle scanner -- re-exported from `core.pickle_scan`.

The implementation moved to `core/pickle_scan.py` (2026-11-24) so that
`ml.load_artifact` can enforce the same denylist at model load time without a
new `ml -> ai` package edge. This module keeps the `ai.supply_chain` surface
unchanged; see `core/pickle_scan.py` for the scanner and its stated limits.
"""

from __future__ import annotations

from core.pickle_scan import (
    DANGEROUS_BUILTINS,
    DANGEROUS_MODULES,
    MAX_INFLATED_BYTES,
    Finding,
    ScanResult,
    scan_directory,
    scan_pickle_bytes,
    scan_pickle_file,
)

__all__ = [
    "DANGEROUS_BUILTINS",
    "DANGEROUS_MODULES",
    "MAX_INFLATED_BYTES",
    "Finding",
    "ScanResult",
    "scan_directory",
    "scan_pickle_bytes",
    "scan_pickle_file",
]
