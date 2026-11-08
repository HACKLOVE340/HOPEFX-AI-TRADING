#!/usr/bin/env python3
"""
Analyse the operating-page (drill-down) results: does clicking a control produce
its result ON THAT PAGE, or does it send the user somewhere else?

Source: drilldown/drilldown.json (browser/drilldown.mjs, content-scoped
snapshots, per-click API attribution, per-click element identity, destructive
labels never clicked).

Output: drilldown/SUMMARY.md + stdout.

Classification per click (mutually exclusive, in this order):
  left-page         the click changed location.pathname — the user was sent away
  in-place-result   stayed, and content text changed — the page showed the result
  no-visible-change stayed, nothing changed — the control did nothing observable

Three things this analyser refuses to do, because the previous probe did them and
produced numbers that had to be retracted:
  * count a whole-document measurement as a page measurement (snapshots are taken
    inside <main>; the body figures are kept in the JSON but never summarised);
  * treat "0 clicks recorded" as "0 controls" (coverage — enumerated, eligible,
    clicked, skipped-by-reason — is reported for every route);
  * treat an empty request list as proof that a control did nothing (an idle page
    that fetches nothing makes every click match the idle set; `idle_evidence` is
    reported only when the click made at least one request).
"""

import json
import os
from pathlib import Path
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "drilldown", "drilldown.json")
OUT = os.path.join(HERE, "drilldown", "SUMMARY.md")


def pct(n, d):
    return f"{100 * n // d}%" if d else "—"


def esc(s, n=70):
    return (s or "?").replace("|", "\\|")[:n]


def main():
    if not os.path.exists(SRC):
        print("no drilldown.json yet — run browser/drilldown.mjs first")
        return 2
    d = json.loads(Path(SRC).read_text(encoding="utf-8"))
    pages = d.get("pages", [])

    tot = Counter()
    dests = Counter()
    noop_labels = Counter()
    inplace_labels = Counter()
    away_labels = Counter()
    skip_reasons = Counter()
    rows = []

    enumerated = eligible = clicked = skipped = 0
    mismatched_labels = 0
    late_bounces = []
    aliased = []

    for p in pages:
        clicks = p.get("clicks") or []
        skips = p.get("skipped") or []
        c = Counter()
        for k in clicks:
            if k.get("left_page"):
                c["left"] += 1
                dests[k.get("to_path") or "?"] += 1
                away_labels[k.get("label", "?")] += 1
            elif k.get("text_changed"):
                c["in_place"] += 1
                inplace_labels[k.get("label", "?")] += 1
            else:
                c["noop"] += 1
                noop_labels[k.get("label", "?")] += 1
            if k.get("late_bounce"):
                late_bounces.append(
                    {
                        "route": p["route"],
                        "label": k.get("label"),
                        "to": k.get("to_path"),
                        "back_to": k.get("path_after2"),
                    }
                )
            if k.get("label_matches_click") is False:
                mismatched_labels += 1
        for s in skips:
            skip_reasons[s.get("reason", "?")] += 1

        enumerated += p.get("controls_all") or 0
        eligible += p.get("control_count") or 0
        clicked += len(clicks)
        skipped += len(skips)
        tot.update(c)

        rendered = (p.get("baseline") or {}).get("path") or p["route"]
        if rendered != p["route"]:
            aliased.append((p["route"], rendered))

        rows.append(
            {
                # explicit zero defaults: `c` only carries the keys that occurred, and
                # a route with no in-place click must read 0, not KeyError (it did).
                "route": p["route"],
                "rendered": rendered,
                "left": c.get("left", 0),
                "in_place": c.get("in_place", 0),
                "noop": c.get("noop", 0),
                "controls_all": p.get("controls_all"),
                "controls_eligible": p.get("control_count"),
                "clicks": len(clicks),
                "skipped": len(skips),
                "relogins": p.get("session_recoveries") or 0,
                "logged_out_on_entry": bool(p.get("logged_out_on_entry")),
                "idle_reqs": len(p.get("idle_reqs") or []),
                "error": p.get("error"),
            }
        )

    total = sum(tot.values())
    L = []
    L += [
        "# Operating-page test — does a click produce its result here?",
        "",
        f"Source: `drilldown/drilldown.json` — **{len(pages):d} routes probed, {total:d} clicks recorded** "
        "(content-scoped, superadmin, destructive labels never clicked, sidebar / footer / "
        '"WHERE TO NEXT" navigation excluded from the click set).',
        "",
        "## Coverage (denominators, so an empty cell is never read as a pass)",
        "",
        "| Measure | Count |",
        "|---|---|",
        f"| Routes probed | {len(pages):d} |",
        f"| Controls enumerated inside `<main>` (before filters) | {enumerated:d} |",
        f"| Controls eligible after removing chrome and destructive labels | {eligible:d} |",
        f"| Clicks attempted and measured | {clicked:d} |",
        f"| Controls skipped (could not be re-found / restored) | {skipped:d} |",
        f"| Clicks whose recorded label did not match the element actually clicked | {mismatched_labels:d} |",
        f"| Session re-logins required mid-sweep | {d.get('session_recoveries') or 0:d} |",
        "",
    ]
    if skip_reasons:
        L += ["| Skip reason | Controls |", "|---|---|"]
        for k, v in skip_reasons.most_common():
            L.append(f"| `{k}` | {v:d} |")
        L.append("")

    L += [
        "## Outcome of every measured click",
        "",
        "| Outcome | Clicks | Share |",
        "|---|---|---|",
        f"| **Left the page** (control navigated away) | {tot['left']:d} | {pct(tot['left'], total)} |",
        f"| Showed its result on the page | {tot['in_place']:d} | {pct(tot['in_place'], total)} |",
        f"| No visible change | {tot['noop']:d} | {pct(tot['noop'], total)} |",
        "",
    ]

    if dests:
        L += ["## Where the away-clicks sent the user", "", "| Destination | Clicks |", "|---|---|"]
        for k, v in dests.most_common(20):
            L.append(f"| `{k}` | {v:d} |")
        L.append("")
        L += ["| Control label that sent the user away | Clicks |", "|---|---|"]
        for k, v in away_labels.most_common(15):
            L.append(f"| {esc(k)} | {v:d} |")
        L.append("")

    # The user's criterion: a page must be operable on its own.
    dead = [r for r in rows if r["clicks"] > 0 and r["in_place"] == 0 and r["left"] > 0]
    if dead:
        L += [
            "## Pages where every measured control left the page",
            "",
            "Every click that produced anything navigated the user elsewhere; nothing on the page "
            "showed a result in place. This is the reported complaint, measured per page.",
            "",
            "| Route | Rendered as | Clicks | Away | No visible change |",
            "|---|---|---|---|---|",
        ]
        for r in sorted(dead, key=lambda r: -r["left"]):
            L.append(f"| `{r['route']}` | `{r['rendered']}` | {r['clicks']:d} | {r['left']:d} | {r['noop']:d} |")
        L.append("")

    if noop_labels:
        L += [
            "## Controls that produced no visible change (most common labels)",
            "",
            "A control that neither navigates nor changes the page it is on. Some are genuinely "
            "disabled or waiting on data (this environment serves several 503s by design — see MC-7); "
            "each still has to be justified, because from the user's seat it is a dead button.",
            "",
            "| Label | Clicks |",
            "|---|---|",
        ]
        for k, v in noop_labels.most_common(20):
            L.append(f"| {esc(k)} | {v:d} |")
        L.append("")

    if late_bounces:
        L += [
            "## Clicks that navigated and then came back",
            "",
            "The path 5.5 s after the click differed from the path 4 s after it — the app moved the "
            "user a second time without another click.",
            "",
            "| Route | Label | To | Ended on |",
            "|---|---|---|---|",
        ]
        for b in late_bounces[:20]:
            L.append("| `{}` | {} | `{}` | `{}` |".format(b["route"], esc(b["label"], 40), b["to"], b["back_to"]))
        L.append("")

    if aliased:
        L += ["## Routes that render a different page than their path", "", "| Requested | Rendered |", "|---|---|"]
        for a, b in aliased:
            L.append(f"| `{a}` | `{b}` |")
        L.append("")

    L += [
        "## Per-route detail",
        "",
        "`Rendered` is the path the route actually displays (an alias renders a different page). "
        "`Skipped` counts controls the probe could not re-find or restore — a coverage loss, never a result.",
        "",
        "| Route | Rendered as | Controls (all / eligible) | Clicked | In place | Away | No change | Skipped | Re-logins |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        L.append(
            f"| `{r['route']}` | `{r['rendered']}` | {r['controls_all']} / {r['controls_eligible']} | "
            f"{r['clicks']} | {r['in_place']} | {r['left']} | {r['noop']} | {r['skipped']} | {r['relogins']}"
            f"{' ⚠' if r['logged_out_on_entry'] else ''} |"
        )
    L.append("")

    if d.get("routes_logged_out_on_entry"):
        L += [
            "## Routes entered already logged out",
            "",
            "The session was dropped before the route was measured, so the probe re-authenticated. "
            "The mid-sweep session drop is recorded as evidence in its own right; here it is a caveat "
            "on the affected rows.",
            "",
        ]
        for r in d["routes_logged_out_on_entry"]:
            L.append(f"- `{r}`")
        L.append("")

    L += [
        "## What this does not claim",
        "",
        "- Not every control on every page was clicked: at most ten per route (the priority list), "
        "and the skipped counts above are unresolved coverage, not passes.",
        "- Environment: paper account with no orders and no reachable market data, so a control whose "
        "result depends on live data can look inert here for reasons unrelated to its design (MC-6, MC-7).",
        "- 'No visible change' means no change in `<main>`'s text, dialogs, rows, canvases or API calls "
        "within 5.5 s. A change invisible to those five measures (a colour, a caret) would be missed.",
        "- Clicking was programmatic (`el.click()`), which bypasses pointer-only affordances.",
        "",
    ]

    md = "\n".join(L)
    Path(OUT).write_text(md + "\n", encoding="utf-8")
    print(md[:4000])
    print("\n... wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
