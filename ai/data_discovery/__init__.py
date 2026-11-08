# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Automated data discovery (crosswalk 3.15.20).

Walks a directory under an explicit root and profiles every CSV / JSON-lines
file it finds: columns, inferred type per column, null rate, row count,
candidate timestamp column and its range, and a content sha256. It reads
files only; it registers nothing. Registering a discovered file as a
knowledge source (and deciding whether it may be retrieved or trained on) is
a separate human step through ``ai.knowledge`` -- every profile reports
``can_train=False`` until that happens.
"""

from ai.data_discovery.profile import DatasetProfile, discover, profile_file

__all__ = ["DatasetProfile", "discover", "profile_file"]
