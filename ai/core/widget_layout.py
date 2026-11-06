"""Saved layout for the AI Core widget workspace.

The workspace is a single, deployment-wide arrangement of read-only widgets. This
module owns the allowlist of widget ids, the validation rules, and the one stored
record. It does not render anything and it does not decide who may write; the
route does that.

Rules, all fail-closed:

* A layout is an ordered list of at most ``MAX_WIDGETS`` unique ids, each from
  ``WIDGET_IDS``. Anything else is refused, not dropped, so a bad client cannot
  leave the grid in a state it did not ask for.
* A stored value that no longer validates is treated as absent. The default is
  shown, and the page says that the saved layout could not be read.
* A save that the database refuses is reported as not saved. It is never
  reported as saved.
"""

from __future__ import annotations

from typing import Any

#: Storage key for the one deployment-wide layout record.
LAYOUT_KEY = "ai_core.widget_layout"

#: Owner decision (widget prototype approved 2026-10-23): at most five widgets.
MAX_WIDGETS = 5

#: The allowlist. Ordering here is the order the picker offers them in.
WIDGET_IDS: tuple[str, ...] = (
    "council",
    "directory",
    "risk",
    "incidents",
    "notify",
    "mcp",
    "review",
    "budget",
)

#: What a new deployment shows before anyone saves a layout.
DEFAULT_LAYOUT: tuple[str, ...] = ("council", "risk", "directory")

#: Column spans a widget may take on a 12-column grid. Anything else is refused.
ALLOWED_SPANS: tuple[int, ...] = (3, 4, 6, 12)

#: Span a widget takes when none is saved for it.
DEFAULT_SPANS: dict[str, int] = {
    "council": 12,
    "directory": 6,
    "risk": 6,
    "incidents": 4,
    "notify": 4,
    "mcp": 4,
    "review": 4,
    "budget": 4,
}


class LayoutError(ValueError):
    """Raised when a proposed layout breaks a rule. The message is safe to show."""


def validate(layout: Any) -> list[str]:
    """Return the layout as a fresh list, or raise LayoutError with the first broken rule."""
    if not isinstance(layout, list):
        raise LayoutError("layout must be a list of widget ids")
    if len(layout) > MAX_WIDGETS:
        raise LayoutError(f"the grid holds at most {MAX_WIDGETS} widgets")
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in layout:
        if not isinstance(item, str):
            raise LayoutError("every widget id must be a string")
        if item not in WIDGET_IDS:
            raise LayoutError(f"unknown widget id: {item[:40]}")
        if item in seen:
            raise LayoutError(f"widget appears twice: {item}")
        seen.add(item)
        cleaned.append(item)
    return cleaned


def validate_sizes(sizes: Any, layout: list[str]) -> dict[str, int]:
    """Return spans for widgets on the layout. Missing ids take their default span."""
    if sizes is None:
        return {widget: DEFAULT_SPANS[widget] for widget in layout}
    if not isinstance(sizes, dict):
        raise LayoutError("sizes must map widget ids to column spans")
    cleaned: dict[str, int] = {}
    for widget in layout:
        span = sizes.get(widget, DEFAULT_SPANS[widget])
        if isinstance(span, bool) or not isinstance(span, int) or span not in ALLOWED_SPANS:
            raise LayoutError(f"span for {widget} must be one of {', '.join(str(x) for x in ALLOWED_SPANS)}")
        cleaned[widget] = span
    for key in sizes:
        if key not in layout:
            raise LayoutError(f"size given for a widget that is not on the grid: {str(key)[:40]}")
    return cleaned


def read_stored(stored: Any) -> tuple[list[str], dict[str, int], str]:
    """Interpret a stored value. Returns (layout, spans, source): source is 'saved', 'default', or 'invalid'."""
    if stored is None:
        return list(DEFAULT_LAYOUT), dict(DEFAULT_SPANS_FOR_DEFAULT), "default"
    try:
        if not isinstance(stored, dict):
            raise LayoutError("stored layout must be a mapping")
        layout = validate(stored.get("layout"))
        spans = validate_sizes(stored.get("sizes"), layout)
        return layout, spans, "saved"
    except LayoutError:
        return list(DEFAULT_LAYOUT), dict(DEFAULT_SPANS_FOR_DEFAULT), "invalid"


DEFAULT_SPANS_FOR_DEFAULT: dict[str, int] = {widget: DEFAULT_SPANS[widget] for widget in DEFAULT_LAYOUT}


__all__ = [
    "DEFAULT_LAYOUT",
    "LAYOUT_KEY",
    "LayoutError",
    "MAX_WIDGETS",
    "WIDGET_IDS",
    "ALLOWED_SPANS",
    "DEFAULT_SPANS",
    "read_stored",
    "validate",
    "validate_sizes",
]
