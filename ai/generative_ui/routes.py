# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which pages a drill-down may open: the generated page catalogue, nothing else.

``ai/assistant/platform_pages.json`` is generated from the frontend's navConfig
by ``scripts/ai_platform_catalogue.py``, so a drill-down can only name a page
that exists in the navigation. A route the model (or a bug) invents is refused
by the schema, not rendered as a dead link.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_CATALOGUE = Path(__file__).resolve().parents[1] / "assistant" / "platform_pages.json"


@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_CATALOGUE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {p["path"]: p for p in data.get("pages", []) if isinstance(p, dict) and isinstance(p.get("path"), str)}


def is_catalogued(route: str) -> bool:
    return isinstance(route, str) and route in catalogue()


def label(route: str, default: str | None = None) -> str:
    page = catalogue().get(route)
    return str(page.get("label")) if page else (default or route)


def access(route: str) -> str | None:
    page = catalogue().get(route)
    return str(page.get("access")) if page else None


__all__ = ["access", "catalogue", "is_catalogued", "label"]
