# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Item catalogue: the platform's own page catalogue, nothing else."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / "assistant" / "platform_pages.json"


@dataclass(frozen=True)
class Item:
    """A platform page. It carries no price, symbol, size or side by design."""

    item_id: str  # the route path, e.g. "/journal"
    label: str
    group: str
    access: str
    description: str


def load_catalogue(path: str | Path | None = None) -> dict[str, Item]:
    """Load pages from the generated platform catalogue, keyed by route path."""
    data = json.loads(Path(path or _DEFAULT).read_text(encoding="utf-8"))
    items: dict[str, Item] = {}
    for p in data["pages"]:
        items[p["path"]] = Item(
            item_id=p["path"],
            label=p["label"],
            group=p.get("group", ""),
            access=p.get("access", "user"),
            description=p.get("description", ""),
        )
    if not items:
        raise ValueError("page catalogue is empty")
    return items
