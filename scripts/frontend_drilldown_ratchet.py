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
``--adopt`` enforces that: it refuses to bank a key the baseline never agreed
to, so widening a zero contract takes ``--force`` and a visible decision.

Both counts are taken over CODE, with comments and string literals blanked
first. This was raw ``text.count(".map(")``, which made the gate injectable:
one comment line — ``// TODO: add an onClick here`` — cleared a display-only
page without adding an affordance of any kind. That is F255, the checker
reading prose as code, and this repository has paid for it four times.

Caveats baked into the output, because a measurement must say what it did not
probe: interactivity may live in a CHILD component (Hub.tsx delegates to
SubPageGrid), so every ``display-only`` row is a question, not a verdict — the
audit report carries the hand-verified subset.

Usage:
    python scripts/frontend_drilldown_ratchet.py --check   # print + compare debt
    python scripts/frontend_drilldown_ratchet.py --adopt   # bank a lower baseline
    python scripts/frontend_drilldown_ratchet.py --adopt --force  # bank NEW debt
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


# Same stripper as frontend_page_shell_ratchet.py, which went on to parse TSX
# with the TypeScript compiler after this regex mis-read a regex literal that
# contained a backtick. That compiler probe costs a node process per file and
# this scan runs over 173 files on every commit, so it stays a regex — but it
# reads code, not prose, which is the half that was missing.
_PROSE = re.compile(
    r"""
      (?P<block>  /\*[\s\S]*?\*/ )
    | (?P<line>   //[^\n]* )
    | (?P<single> '(?:\\.|[^'\\\n])*' )
    | (?P<double> "(?:\\.|[^"\\\n])*" )
    | (?P<tmpl>   `(?:\\.|[^`\\])*` )
    """,
    re.VERBOSE,
)


def _code(text: str) -> str:
    """Blank out comments and string literals, keeping line structure."""
    return _PROSE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def measure() -> dict[str, dict]:
    out: dict[str, dict] = {}
    seen = 0
    for root in SCAN:
        for f in sorted(root.rglob("*.tsx")):
            seen += 1
            t = _code(f.read_text(errors="ignore"))
            maps = t.count(".map(")
            if not maps:
                continue
            clicks = len(re.findall(r"onClick", t))
            navs = len(re.findall(r"navigate\(|<Link|useNavigate", t))
            links = len(re.findall(r"<a |href=", t))
            inter = clicks + navs + links
            rel = str(f.relative_to(ROOT))
            if inter == 0:
                out[rel] = {"class": "display-only", "lists": maps}
            elif inter <= 1 and maps >= 2:
                out[rel] = {"class": "thin", "lists": maps, "affordances": inter}
    if not seen:
        # A glob that stops matching reports zero findings, and zero findings
        # from a ratchet is indistinguishable from success. `frontend_colour_
        # ratchet` learned that the hard way and `scripts/pre_commit_coverage.py`
        # twice; this is the same floor.
        raise SystemExit(
            "frontend_drilldown_ratchet: matched no .tsx files under "
            + ", ".join(str(r) for r in SCAN)
            + " — refusing to report a clean tree from a broken measurement."
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--adopt", action="store_true")
    ap.add_argument(
        "--force",
        action="store_true",
        help="with --adopt: bank debt the baseline never agreed to (a deliberate widening)",
    )
    args = ap.parse_args()

    measured = measure()
    display = {k: v for k, v in measured.items() if v["class"] == "display-only"}
    thin = {k: v for k, v in measured.items() if v["class"] == "thin"}

    if args.adopt:
        # The number may only fall. Without a baseline there is no number to
        # fall from, so the first adopt writes one; from then on a key that the
        # baseline never agreed to is a widening, and widening is a decision
        # rather than a side effect of running the tool.
        owed: set[str] = set()
        if DEBT.exists():
            prior = json.loads(DEBT.read_text())
            owed = set(prior.get("display_only", {})) | set(prior.get("thin", {}))
        grew = sorted(set(measured) - owed)
        if grew and not args.force:
            print("REFUSING to adopt: the debt may only fall, and these keys are new:")
            for key in grew:
                print(f"  + {key} ({measured[key]['class']}, {measured[key]['lists']} list(s))")
            print("Fix the file so it drills down, or pass --force to bank the widening deliberately.")
            return 1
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
        if grew:
            print(f"  FORCED: {len(grew)} key(s) banked that the previous baseline did not carry")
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
        # The other half of "may only fall": an entry whose file no longer has
        # the debt is a standing permission for work that is already done.
        stale = sorted(owed - now)
        if stale:
            print("DRILLDOWN DEBT FILE CARRIES ENTRIES THAT DESCRIBE NOTHING:")
            for k in stale:
                print(f"  - {k} (delete its line)")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
