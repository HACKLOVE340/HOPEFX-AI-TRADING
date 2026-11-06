#!/usr/bin/env python3
"""
Build `api/panel_registry.json` from `audit-2026-10/spec/DISPLAY-PLAN.md`.

Why generate it instead of typing it: the plan already names, for all 64 panels,
what the panel displays, the controls it carries, what it drills into and — the
part this file exists for — **the endpoints that would feed it**. Those 206
citations were themselves validated against the platform's route inventory when
the plan was built. Hand-copying them into a Python dict would create a second
list that can silently disagree with the first, which is the failure mode this
repository keeps finding (a projection that dropped a field, a duplicate
declaration of the frontend artifact, a queue that was never registered).

So the registry is derived, once, by this script, and the derivation is checked:
`api/evidence.py` re-validates every endpoint against the **running** app's own
route table at assembly time, so a panel cannot cite an endpoint the platform
does not serve — including when someone later removes one.

Two things this script deliberately does NOT do:

  * It does not invent metadata the plan does not state. `permission`,
    `source_dataset`, `model_version` and `related_entity_ids` are the plan's
    business and it is silent on them; the registry carries `null`/`[]` and the
    endpoint reports exactly which fields the plan left unstated, rather than
    filling them with something plausible.
  * It does not guess a panel's `type` silently. A documented keyword rule maps
    the panel's own words onto the surface vocabulary, and a panel that matches
    no rule is recorded as `unknown` with the basis saying so. An absent type is
    absent; it is not "chart".

Usage:
    python scripts/build_panel_registry.py            # write the registry
    python scripts/build_panel_registry.py --check     # exit 1 if it is stale
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = os.path.join(REPO, "audit-2026-10", "spec", "DISPLAY-PLAN.md")
OUT = os.path.join(REPO, "api", "panel_registry.json")

# ── type vocabulary ──────────────────────────────────────────────────────────
# The surface kinds a panel can be. Ordered: the first rule that matches wins, so
# "correlation matrix" is a matrix rather than a chart.
TYPE_RULES = [
    ("ladder", ("depth ladder", "price ladder", "ladder")),
    ("tape", ("time & sales", "time and sales", "tape")),
    ("matrix", ("matrix", "correlation", "heat table", "heatmap", "co-movement")),
    ("ladder_book", ("order book", "book depth")),
    ("strip", ("strip", "tiles", "stat tile")),
    ("form", ("ticket", "editor", "form", "builder")),
    ("timeline", ("timeline", "lifecycle", "audit trail")),
    ("table", ("table", "blotter", "grid", "queue", "history", "list", "blotter grid")),
    ("chart", ("chart", "curve", "series", "distribution", "histogram", "profile", "gauge")),
]


def panel_type(title: str, purpose: str) -> tuple[str, str | None]:
    """The panel's surface kind, and the basis for it (`None` when unmatched)."""
    hay = f"{title} {purpose}".lower()
    for kind, needles in TYPE_RULES:
        for needle in needles:
            if needle in hay:
                return kind, f"keyword '{needle}' in the panel's own title/purpose"
    return "unknown", None


def slug(text: str) -> str:
    text = re.sub(r"[`*]", "", text)
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:60]


def parse_plan(text: str) -> list[dict]:
    """Every panel row of the plan, in document order."""
    panels: list[dict] = []
    section_title: str | None = None
    section_routes: list[str] = []

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            section_title = line[3:].strip()
            section_routes = []
            continue
        if line.startswith("Routes:"):
            section_routes = re.findall(r"`(/[^`]+)`", line)
            continue
        if not line.startswith("| **"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue  # not a 5-column panel row
        title = cells[0].strip("*").strip()
        purpose, controls, drill, fed_by = cells[1], cells[2], cells[3], cells[4]
        endpoints = re.findall(r"`(/api[^`]+)`", fed_by)
        if not endpoints:
            continue  # a row without a feeding endpoint is not a panel contract
        kind, basis = panel_type(title, purpose)
        panels.append(
            {
                "title": title,
                "page": section_routes[0] if section_routes else None,
                "routes": section_routes,
                "page_class": section_title,
                "purpose": purpose,
                "controls": controls,
                "drill_down": drill,
                "endpoints": endpoints,
                "type": kind,
                "type_basis": basis,
                # Named so a reader of the API knows these were never stated,
                # rather than reading a null as "we forgot".
                "unstated": [
                    field
                    for field, value in (
                        ("permission", None),
                        ("source_dataset", None),
                        ("calculation_or_model_version", None),
                        ("related_entity_ids", None),
                    )
                ],
            }
        )
    return panels


def assign_ids(panels: list[dict]) -> None:
    """Stable, unique ids. A repeated title is qualified by its page, not by an index."""
    seen: dict[str, int] = {}
    for panel in panels:
        base = slug(panel["title"])
        if base in seen:
            seen[base] += 1
            qualifier = slug(panel["page"] or "") or f"variant-{seen[base]}"
            base = f"{base}--{qualifier}"
            while base in seen:
                seen[base] += 1
                base = f"{base}-{seen[base]}"
        seen[base] = 1
        panel["panel_id"] = base


def build() -> dict:
    with open(PLAN, encoding="utf-8") as fh:
        panels = parse_plan(fh.read())
    if not panels:
        raise SystemExit(f"no panels parsed from {PLAN} — the plan's table shape changed")
    assign_ids(panels)

    duplicates = len({p["panel_id"] for p in panels}) != len(panels)
    if duplicates:
        raise SystemExit("panel ids collided — refusing to write an ambiguous registry")

    return {
        "generated_from": "audit-2026-10/spec/DISPLAY-PLAN.md",
        "generated_by": "scripts/build_panel_registry.py",
        "schema": 1,
        "panel_count": len(panels),
        "panel_ids": [p["panel_id"] for p in panels],
        "panels": panels,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify the committed registry is current")
    args = ap.parse_args()

    registry = build()
    rendered = json.dumps(registry, indent=2, ensure_ascii=False) + "\n"

    if args.check:
        try:
            with open(OUT, encoding="utf-8") as fh:
                current = fh.read()
        except FileNotFoundError:
            print(f"panel registry missing: {OUT}", file=sys.stderr)
            return 1
        if current != rendered:
            print(
                f"panel registry is stale: {OUT} differs from the plan "
                f"({registry['panel_count']} panels). Re-run without --check.",
                file=sys.stderr,
            )
            return 1
        print(
            f"panel registry current: {registry['panel_count']} panels, "
            f"{sum(len(p['endpoints']) for p in registry['panels'])} endpoint citations"
        )
        return 0

    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(rendered)
    typed = sum(1 for p in registry["panels"] if p["type"] != "unknown")
    print(
        f"wrote {OUT}: {registry['panel_count']} panels, "
        f"{sum(len(p['endpoints']) for p in registry['panels'])} endpoint citations, "
        f"{typed} with a derived type and {registry['panel_count'] - typed} recorded as unknown"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
