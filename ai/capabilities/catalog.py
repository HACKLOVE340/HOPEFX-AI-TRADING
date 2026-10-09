# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reviewed capability catalogue metadata.

Catalogue entries are data only. Importing or searching this module performs no
installation, network access, subprocess launch, or provider invocation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class CatalogEntry:
    adapter_id: str
    title: str
    kind: str
    official_uri: str
    upstream_status: str
    attribution: str
    review_state: str
    install_side_effect: bool = False


CATALOG: Final[tuple[CatalogEntry, ...]] = (
    CatalogEntry(
        adapter_id="reference.ahmia",
        title="Ahmia official reference",
        kind="reference",
        official_uri="https://ahmia.fi/",
        upstream_status="external_service",
        attribution="Ahmia",
        review_state="reviewed_reference_only",
        install_side_effect=False,
    ),
)


def search_catalog(query: str = "") -> tuple[CatalogEntry, ...]:
    needle = (query or "").strip().casefold()
    if not needle:
        return CATALOG
    return tuple(
        entry
        for entry in CATALOG
        if needle in entry.adapter_id.casefold()
        or needle in entry.title.casefold()
        or needle in entry.kind.casefold()
        or needle in entry.attribution.casefold()
    )


__all__ = ["CATALOG", "CatalogEntry", "search_catalog"]
