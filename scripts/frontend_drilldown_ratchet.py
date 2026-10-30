# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""Drill-down ratchet: pages that render lists but give the user nothing to open.

The 2026-10-09 frontend audit (docs/audit/FRONTEND_AUDIT_2026-10-09.md) found the
owner's core complaint was systemic: data is displayed but cannot be extended —
news items with no article view, price rows that do not open the instrument,
calendar events with no detail, tables with no row drill-in.

This script MEASURES that shape the way frontend_colour_ratchet.py measures
colour literals: it reads code, not prose. A file is

  * ``display-only`` when it renders one or more ``.map(`` lists yet carries no
    onClick / navigate / <Link / <a affordance at all, and
  * ``thin`` when it renders two or more lists with at most one affordance.

Companion debt file: docs/FRONTEND_DRILLDOWN_DEBT.json. The number may only
fall; a file reaching zero must have its line DELETED from the debt file rather
than left at 0 — an entry describing nothing is how a ratchet stops being one.

Caveats baked into the output, because a measurement must say what it did not
probe: interactivity may live in a CHILD component (Hub.tsx delegates to
SubPageGrid), so every ``display-only`` row is a question, not a verdict — the
audit report carries the hand-verified subset.

Usage:
    python scripts/frontend_drilldown_ratchet.py --check   # print + compare debt
    python scripts/frontend_drilldown_ratchet.py --adopt   # bank a lower baseline
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEBT = ROOT / "docs" / "FRONTEND_DRILLDOWN_DEBT.json"
SCAN = [
    ROOT / "frontend/src/pages",
    ROOT / "frontend/src/components/panels",
    ROOT / "frontend/src/components/intelligence",
]


def measure() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for root in SCAN:
        for f in sorted(root.rglob("*.tsx")):
            t = f.read_text(errors="ignore")
            maps = t.count(".map(")
            if not maps:
                continue
            clicks = len(re.findall(r"onClick", t))
            navs = len(re.findall(r"navigate\(|<Link|useNavigate", t))
            links = len(re.findall(r"<a |href=", t))
            # A form control the user can change is an affordance: a radio
            # group, a select or a disclosure extends what is on screen just
            # as a click does. Omitting them counted an interactive list as
            # inert (WorkspacePrototype's preview-mode radios), which is a
            # false positive of exactly the kind this script's docstring
            # warns about.
            controls = len(re.findall(r"onChange|onSubmit|<select|<details", t))
            inter = clicks + navs + links + controls
            rel = str(f.relative_to(ROOT))
            if inter == 0:
                out[rel] = {"class": "display-only", "lists": maps}
            elif inter <= 1 and maps >= 2:
                out[rel] = {"class": "thin", "lists": maps, "affordances": inter}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--adopt", action="store_true")
    args = ap.parse_args()

    measured = measure()
    display = {k: v for k, v in measured.items() if v["class"] == "display-only"}
    thin = {k: v for k, v in measured.items() if v["class"] == "thin"}

    if args.adopt:
        DEBT.write_text(
            json.dumps(
                {
                    "_comment": (
                        "Lists rendered without drill-down. May only fall; delete a "
                        "line when its file reaches zero affordance debt. "
                        "display-only rows are hand-verified in "
                        "docs/audit/FRONTEND_AUDIT_2026-10-09.md — interactivity can "
                        "live in a child component, so measure first, then read."
                    ),
                    "display_only": display,
                    "thin": thin,
                },
                indent=1,
            )
            + "\n"
        )
        print(f"adopted: {len(display)} display-only, {len(thin)} thin")
        return 0

    print(f"frontend_drilldown_ratchet: {len(display)} display-only, {len(thin)} thin")
    for k, v in sorted(display.items()):
        print(f"  display-only | {v['lists']} list(s) | {k}")
    for k, v in sorted(thin.items()):
        print(f"  thin         | {v['lists']} list(s), {v['affordances']} affordance | {k}")

    if args.check and DEBT.exists():
        debt = json.loads(DEBT.read_text())
        owed = set(debt.get("display_only", {})) | set(debt.get("thin", {}))
        now = set(measured)
        grew = now - owed
        if grew:
            print("DRILLDOWN DEBT GREW since baseline:")
            for k in sorted(grew):
                print(f"  + {k}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
