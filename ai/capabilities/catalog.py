# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reviewed capability catalogue metadata (CA-09).

Catalogue entries are data only. Importing or searching this module performs
no installation, network access, subprocess launch, or provider invocation.

Every entry carries the auditable metadata required by CA-09: source URL,
upstream version/status, attribution, license/terms evidence, prerequisites,
and review state. No catalog import may execute an installer or perform an
external operation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class CatalogEntry:
    """A reviewed capability source, represented as auditable metadata.

    These are catalog records, not installed adapters. An entry's presence
    here does not mean the capability is installed, healthy, or authorized.
    """

    adapter_id: str
    title: str
    kind: str  # "reference" | "osint" | "active_tool" | "email"
    official_uri: str
    upstream_status: str  # e.g. "external_service", "archived", "active"
    attribution: str
    review_state: str  # e.g. "reviewed_reference_only", "review_required"
    install_side_effect: bool = False
    license_terms: str = ""
    prerequisites: str = ""
    upstream_version: str = ""


CATALOG: Final[tuple[CatalogEntry, ...]] = (
    # ── Reference adapters (network-free, review-complete) ──────────────────
    CatalogEntry(
        adapter_id="reference.ahmia",
        title="Ahmia official reference",
        kind="reference",
        official_uri="https://ahmia.fi/",
        upstream_status="external_service",
        attribution="Ahmia",
        review_state="reviewed_reference_only",
        install_side_effect=False,
        license_terms="Ahmia is a free public service; reference-only link, no scraping.",
        prerequisites="None — network-free metadata lookup only.",
        upstream_version="1.0.0",
    ),
    # ── Osiris (read-only GET adapters, review-required) ────────────────────
    CatalogEntry(
        adapter_id="osiris.reference",
        title="Osiris read-only reference",
        kind="active_tool",
        official_uri="https://github.com/xmendez/Osiris",
        upstream_status="external_service",
        attribution="Osiris (xmendez)",
        review_state="review_required",
        install_side_effect=False,
        license_terms="Upstream project license; must be self-hosted separately.",
        prerequisites=(
            "A separately configured/self-hosted Osiris service. "
            "Requires an explicit service URL validated against an allowlist. "
            "Scanner/recon routes excluded from the first release."
        ),
        upstream_version="review_pending",
    ),
    # ── EmailOSINT (opt-in, disabled by default) ────────────────────────────
    CatalogEntry(
        adapter_id="emailosint.reference",
        title="EmailOSINT opt-in reference",
        kind="email",
        official_uri="https://osint.tools/emailosint",
        upstream_status="external_service",
        attribution="EmailOSINT (osint.tools)",
        review_state="review_required",
        install_side_effect=False,
        license_terms=(
            "Terms and quota apply. Requires explicit allowed purpose, "
            "quota/terms configuration, and retention choice."
        ),
        prerequisites=(
            "Server-side API key, explicit allowed purpose, quota/terms "
            "configuration, retention choice, and authorization. "
            "Remains disabled without all of the above."
        ),
        upstream_version="review_pending",
    ),
    # ── HackingTool archived entries (metadata only, no execution) ──────────
    CatalogEntry(
        adapter_id="hackingtool.archive",
        title="HackingTool archived inventory",
        kind="active_tool",
        official_uri="https://github.com/anhmv/HackingTool",
        upstream_status="archived",
        attribution="HackingTool (anhmv)",
        review_state="review_required",
        install_side_effect=False,
        license_terms="Upstream project license; metadata import only, no installation.",
        prerequisites="None for metadata. Active execution requires CA-13 worker contract.",
        upstream_version="archived",
    ),
)


def search_catalog(query: str = "") -> tuple[CatalogEntry, ...]:
    """Search catalog entries by adapter_id, title, kind, or attribution.

    Returns all entries when *query* is empty or whitespace.
    """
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
