#!/usr/bin/env python3
"""Score a drilldown artifact without moving the goalposts.

The operating-page test asks one question per click: **did the result appear on that page, or did the
browser leave it?** That is the audit's own criterion and this script does not change it. What it adds
is the distinction a reader of the numbers needs to judge the repair:

  * ``away_undeclared`` — the click left the page and the control did not say it would. This is F-35.
  * ``away_declared``   — the click left the page through a control that *names* the destination and
    carries the outward affordance (the figures' ``figure-door-link``, kept so nothing that was
    reachable before became unreachable). Navigation is what it says it does.
  * ``in_place_answer`` — stayed, and something on the page changed.
  * ``dead``            — stayed, and nothing changed: a control that does nothing at all.

Both artifacts are scored by the same rule, so a before/after comparison is apples to apples. The raw
counts are printed too — a reader who rejects the distinction can still read the column the audit
always published.

Usage::

    python audit-2026-10/browser/score-drilldown.py <artifact.json> [more.json ...]

Exit code is always 0: this is a reading, not a gate.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: The class the in-place repair gives a figure's kept destination link. A click through one of
#: these says where it goes (accessible name "… — open <what the page answers>") and draws the
#: outward arrow, so it is navigation rather than a control that failed to act.
DECLARED_DOOR_CLASS = "figure-door-link"


def classify(click: dict) -> str:
    if click.get("left_page") is True:
        classes = str(click.get("clicked_cls") or "")
        return "away_declared" if DECLARED_DOOR_CLASS in classes else "away_undeclared"
    return "in_place_answer" if click.get("text_changed") else "dead"


def score(path: Path) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    pages = document.get("pages") or []
    totals = {"away_undeclared": 0, "away_declared": 0, "in_place_answer": 0, "dead": 0}
    per_page: list[tuple[str, dict]] = []
    for page in pages:
        counts = dict.fromkeys(totals, 0)
        for click in page.get("clicks") or []:
            if not isinstance(click, dict):
                continue
            counts[classify(click)] += 1
        for key, value in counts.items():
            totals[key] += value
        per_page.append((str(page.get("route")), counts))
    return {"source": str(path), "routes": len(pages), "totals": totals, "per_page": per_page}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 0
    for raw in argv[1:]:
        path = Path(raw)
        if not path.exists():
            print(f"{path}: not present — nothing to score yet")
            continue
        result = score(path)
        clicks = sum(result["totals"].values())
        print(f"\n{path}")
        print(f"  routes {result['routes']} · clicks {clicks}")
        for key in ("away_undeclared", "away_declared", "in_place_answer", "dead"):
            value = result["totals"][key]
            print(f"  {key:<16} {value:>4}  ({value / clicks * 100:5.1f} %)" if clicks else f"  {key}: {value}")
        worst = sorted(result["per_page"], key=lambda item: -item[1]["away_undeclared"])[:5]
        if worst and worst[0][1]["away_undeclared"]:
            print("  pages with the most undeclared departures:")
            for route, counts in worst:
                if counts["away_undeclared"] == 0:
                    break
                print(
                    f"    {route:<24} undeclared {counts['away_undeclared']} · declared {counts['away_declared']} · in place {counts['in_place_answer']} · dead {counts['dead']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
