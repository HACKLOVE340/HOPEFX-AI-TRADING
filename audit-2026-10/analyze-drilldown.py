#!/usr/bin/env python3
"""
Analyse the operating-page (drill-down) results: does clicking a control produce
its result ON THAT PAGE, or does it send the user somewhere else?

Source: drilldown/drilldown.json (browser/drilldown.mjs, content-scoped snapshots,
per-click API attribution, 12 s settle, destructive labels never clicked).

Output: drilldown/SUMMARY.md + stdout.

The classification per click (mutually exclusive, in this order):
  left-page        the click changed location.pathname — the user was sent away
  in-place-result  stayed, and content text changed — the page showed the result
  no-visible-change stayed, nothing changed — the control did nothing observable
Away-clicks are further split by destination so the "it redirected me to strategy
instead of showing me replay" complaint is quantified rather than described.
"""
import json, os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "drilldown", "drilldown.json")
OUT = os.path.join(HERE, "drilldown", "SUMMARY.md")


def main():
    if not os.path.exists(SRC):
        print("no drilldown.json yet — run browser/drilldown.mjs first")
        return 2
    d = json.load(open(SRC, encoding="utf-8"))
    pages = d.get("pages", [])
    tot = Counter()
    rows = []
    dests = Counter()
    noop_labels = Counter()
    inplace_labels = Counter()

    for p in pages:
        clicks = p.get("clicks") or []
        c = Counter()
        for k in clicks:
            if k.get("left_page"):
                c["left"] += 1
                dests[k.get("to_path") or "?"] += 1
            elif k.get("text_changed"):
                c["in_place"] += 1
                inplace_labels[k.get("label", "?")] += 1
            else:
                c["noop"] += 1
                noop_labels[k.get("label", "?")] += 1
        if c:
            rows.append({"route": p["route"], **c, "controls_offered": p.get("control_count"),
                         "idle_reqs": len(p.get("idle_reqs") or []), "error": p.get("error")})
        tot.update(c)

    total = sum(tot.values())
    lines = ["# Operating-page test — does a click produce its result here?",
             "",
             "Source: `drilldown/drilldown.json` — %d routes probed, %d clicks recorded (content-scoped,"
             % (len([r for r in rows if r.get("controls_offered") is not None]), total),
             "superadmin, 12 s settle, destructive labels never clicked, sidebar and \"WHERE TO NEXT\"",
             "navigation excluded from the click set). Method note: text comparison is exact — an earlier",
             "probe normalised digits and made numeric-only changes look dead.",
             "",
             "| Outcome | Clicks | Share |", "|---|---|---|",
             "| **Left the page** (control navigated away) | %d | %d%% |" % (tot["left"], 100 * tot["left"] // max(1, total)),
             "| Showed its result on the page | %d | %d%% |" % (tot["in_place"], 100 * tot["in_place"] // max(1, total)),
             "| No visible change | %d | %d%% |" % (tot["noop"], 100 * tot["noop"] // max(1, total)),
             ""]
    if dests:
        lines += ["## Where the away-clicks sent the user", "", "| Destination | Clicks |", "|---|---|"]
        for k, v in dests.most_common(15):
            lines.append("| `%s` | %d |" % (k, v))
        lines.append("")
    if noop_labels:
        lines += ["## Controls that produced no visible change (most common labels)", "",
                  "| Label | Clicks |", "|---|---|"]
        for k, v in noop_labels.most_common(15):
            lines.append("| %s | %d |" % (k.replace("|", "\\|")[:60], v))
        lines.append("")
    lines += ["## Per route", "",
              "| Route | Clicks | left page | in-place | no visible change |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda x: (-x.get("left", 0), -x.get("noop", 0))):
        lines.append("| `%s` | %d | %d | %d | %d |" % (r["route"], r.get("left", 0) + r.get("in_place", 0) + r.get("noop", 0),
                                                       r.get("left", 0), r.get("in_place", 0), r.get("noop", 0)))
    open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")

    print("routes with clicks: %d   total clicks: %d" % (len(rows), total))
    print("  left page:      %d" % tot["left"])
    print("  in-place:       %d" % tot["in_place"])
    print("  no visible:     %d" % tot["noop"])
    if dests:
        print("  top destinations: " + ", ".join("%s(%d)" % kv for kv in dests.most_common(6)))
    print("wrote drilldown/SUMMARY.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
