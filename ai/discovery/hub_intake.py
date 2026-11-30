# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hugging Face Hub metadata into the discovery queue (HF adoption plan item 15).

Input is the JSON the Hub API returns for a repo (``/api/models/<id>``); this
module never fetches it -- ``scripts/hub_licence_intake.py`` does. The Hub's
licence field is the uploader's claim, so it is recorded as ``hub-claimed:<id>``
and the card or LICENSE file must still be read before anything ships.

Owner rule (2026-11-30): until reviewed, only Apache, MIT, BSD and CC-BY are
allowed. Licence ids are matched EXACTLY: a prefix test on ``cc-by`` would admit
``cc-by-nc-*``. Anything else, a missing licence, or a gated repo is suggested
UNSUITABLE with the reason in the description. Intake only shapes ``suggested``;
``classification`` stays with a human reviewer.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from ai.discovery.queue import Candidate, Classification, DiscoveryQueue, Kind, Maturity

PERMISSIVE = frozenset(
    {"apache-2.0", "mit", "bsd", "bsd-2-clause", "bsd-3-clause", "bsd-3-clause-clear", "cc-by-3.0", "cc-by-4.0"}
)


class LicenceVerdict(str, Enum):
    PERMISSIVE = "permissive"
    NON_COMMERCIAL = "non-commercial"
    NEEDS_REVIEW = "needs-review"


def hub_licence(meta: dict[str, Any]) -> str:
    """The claimed licence id: card metadata first, then a ``license:`` tag, else ``""``."""
    card = meta.get("cardData") or {}
    lic = card.get("license") if isinstance(card, dict) else None
    if isinstance(lic, list):
        lic = lic[0] if lic else None
    if isinstance(lic, str) and lic.strip():
        return lic.strip().lower()
    for tag in meta.get("tags") or ():
        if isinstance(tag, str) and tag.startswith("license:"):
            return tag.removeprefix("license:").strip().lower()
    return ""


def classify_hub_licence(licence: str, *, gated: Any) -> LicenceVerdict:
    lic = (licence or "").strip().lower()
    if "-nc" in lic or "noncommercial" in lic.replace("-", "") or "non-commercial" in lic:
        return LicenceVerdict.NON_COMMERCIAL
    if gated not in (False, None, "", "false"):
        return LicenceVerdict.NEEDS_REVIEW
    return LicenceVerdict.PERMISSIVE if lic in PERMISSIVE else LicenceVerdict.NEEDS_REVIEW


def intake_hub_metadata(
    queue: DiscoveryQueue, meta: dict[str, Any], *, submitted_by: str, kind: Kind = Kind.MODEL
) -> Candidate:
    repo = str(meta.get("id") or meta.get("modelId") or "").strip()
    if not repo or "/" not in repo:
        raise ValueError("Hub metadata carries no '<owner>/<name>' repo id")
    lic = hub_licence(meta)
    gated = meta.get("gated", False)
    verdict = classify_hub_licence(lic, gated=gated)
    prefix = "datasets/" if kind is Kind.DATASET else ""
    note = (
        f"Hub repo {repo} at revision {meta.get('sha') or 'unknown'}; "
        f"pipeline={meta.get('pipeline_tag') or 'n/a'}; gated={gated}; licence verdict={verdict.value}."
    )
    if verdict is not LicenceVerdict.PERMISSIVE:
        note += " Not permitted until a reviewer reads the licence (owner rule 2026-11-30)."
    c = queue.submit(
        name=repo,
        source_url=f"https://huggingface.co/{prefix}{repo}",
        kind=kind,
        licence=f"hub-claimed:{lic}" if lic else "",
        maturity=Maturity.UNKNOWN,
        submitted_by=submitted_by,
        description=note,
    )
    if verdict is not LicenceVerdict.PERMISSIVE and c.pending:
        c.suggested = Classification.UNSUITABLE
    return c
