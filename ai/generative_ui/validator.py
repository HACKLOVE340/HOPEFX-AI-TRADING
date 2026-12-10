# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The server-side gate every descriptor passes before it is stored or sent.

``validate`` re-checks a descriptor against ``ui/1.0`` (a saved one is
re-validated on read, so a schema change cannot replay an old shape).
``attach`` builds a card for each tool outcome of a turn and chooses the
presentation. Neither raises: a card that fails becomes text.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from ai.generative_ui.builders import build
from ai.generative_ui.schema import CONTAINERS, ComponentId, Presentation, UIDescriptor

logger = logging.getLogger(__name__)

#: Refusals since process start, by reason. Read by the status/metrics surface.
REFUSALS: Counter[str] = Counter()

#: Above this many cards in one answer, they are offered as a carousel.
CAROUSEL_AT = 3


def validate(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        REFUSALS["not_an_object"] += 1
        return None
    try:
        return UIDescriptor.model_validate(raw).model_dump(mode="json")
    except ValidationError as exc:
        REFUSALS["schema"] += 1
        logger.info("generative_ui: descriptor refused (%d errors)", exc.error_count())
        return None


def select_presentation(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Inline by default; many cards in one answer become one carousel.

    Full screen and floating are never chosen for the user: they are offered as
    actions (``open_fullscreen`` / ``open_floating``) the user takes.
    """
    out = list(cards)
    if len(out) >= CAROUSEL_AT and not any(c["component"] in {c.value for c in CONTAINERS} for c in out):
        carousel = validate(
            {
                "id": "carousel-" + out[0]["id"][:60],
                "component": ComponentId.CONVERSATION_CAROUSEL.value,
                "presentation": Presentation.CAROUSEL.value,
                "title": f"{len(out)} results",
                "props": {"children": out[:8]},
            }
        )
        if carousel is not None:
            return [carousel]
    return out


def attach(outcomes: list[dict[str, Any]], *, read_at: str | None = None) -> list[dict[str, Any]]:
    """Add ``ui`` (a validated descriptor, or absent) to each tool outcome. Mutates and returns ``outcomes``."""
    read_at = read_at or datetime.now(UTC).isoformat()
    for index, outcome in enumerate(outcomes or []):
        if not isinstance(outcome, dict):
            continue
        existing = outcome.get("ui")
        card = validate(existing) if existing is not None else build(outcome, index=index, read_at=read_at)
        if card is None:
            outcome.pop("ui", None)
        else:
            outcome["ui"] = card
    return outcomes


__all__ = ["CAROUSEL_AT", "REFUSALS", "attach", "select_presentation", "validate"]
