# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Single-host data platform primitives (crosswalk 3.15.04 / 3.15.05 / 3.15.06).

``bigdata`` (chunked streaming + disk-partitioned group-by), ``warehouse``
(SQLite star schema, SCD2, idempotent batches) and ``lake`` (content-addressed
raw zone + versioned, partitioned JSONL tables with time travel). stdlib only;
nothing reads platform data or is wired into trading.
"""
