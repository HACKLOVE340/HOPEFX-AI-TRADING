#!/usr/bin/env python3
"""
Turn anatomy/superadmin.json into the per-page institutional-depth table.

Evidence source: audit-2026-10/anatomy/superadmin.json, captured as superadmin,
content-scoped (counts_content + content-scoped label/heading lists; see MC-5).

Outputs (written next to this script):
  depth/per-page.tsv    one row per route: raw content metrics + floor verdict
  depth/SUMMARY.md      the rubric, the per-page verdicts, and the aggregate

The rubric is the AUDIT's, derived from the institutional benchmarks recorded in
RESEARCH-notebook.md. It is deliberately mechanical so any reader can recompute
it from the JSON; it is not a vendor specification and it does not grade taste.

Floors (each page scores 0-5):
  F1 live data surface   >=1 <table> OR >=1 <canvas>/chart element in content
  F2 sectioned structure >=2 content headings (h1/h2/h3 inside <main>)
  F3 operability         >=3 in-page controls (buttons/inputs/forms in content)
  F5 state handling      explicit loading/empty/error/denied marker captured

F4 (drill-down) is NOT scored from this file: anatomy.mjs records link COUNTS in
the content area, not their hrefs, and the probe is not patched mid-sweep because
a dataset captured by two instrument versions cannot be compared page to page.
Drill-down is measured by the dedicated pass (browser/links.mjs + drilldown.mjs),
so this pass scores 4 floors and prints F4 as "pending". The per-page drill-down
verdict is joined in by depth/SUMMARY.md when that pass has run.
"""
import json, os, re, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ANAT = os.path.join(HERE, "anatomy", "superadmin.json")
ROUTES = os.path.join(HERE, "routes.tsv")
OUTDIR = os.path.join(HERE, "depth")

# A link "drills down" if it stays inside the app and points at something more
# specific than a top-level section: /x/<id> or /x?<query>. Bare top-level hrefs
# (/dashboard, /orders) are navigation, not drill-down, and are counted apart.
DETAIL_RE = re.compile(r"^/([a-z0-9-]+)/([^/]+)")


def load_routes():
    meta = {}
    if os.path.exists(ROUTES):
        for i, ln in enumerate(open(ROUTES, encoding="utf-8")):
            if i == 0 or not ln.strip():
                continue
            f = ln.rstrip("\n").split("\t")
            meta[f[0]] = {"gated": f[1] if len(f) > 1 else "",
                          "element": f[2] if len(f) > 2 else "",
                          "src_line": f[3] if len(f) > 3 else ""}
    return meta


def grade(r, links):
    c = r.get("counts_content") or {}
    heads = r.get("headings") or []
    markers = r.get("markers") or {}
    live = (c.get("tables", 0) or 0) + (c.get("canvases", 0) or 0) + (c.get("charts", 0) or 0)
    controls = (c.get("buttons", 0) or 0) + (c.get("inputs", 0) or 0) + (c.get("forms", 0) or 0)
    f1 = live >= 1
    f2 = len(heads) >= 2
    f3 = controls >= 3
    f4 = any(DETAIL_RE.match(h) for h in links)
    f5 = any(markers.get(k) for k in ("loading", "empty_state", "error_state", "access_denied"))
    return [f1, f2, f3, f4, f5], live, controls, len(heads)


def main():
    data = json.load(open(ANAT, encoding="utf-8"))
    meta = load_routes()
    os.makedirs(OUTDIR, exist_ok=True)
    rows, agg = [], Counter()

    for r in data["routes"]:
        route = r["route"]
        if "error" in r and "counts_content" not in r:
            rows.append({"route": route, "fatal": r["error"][:80]})
            agg["capture_failed"] += 1
            continue
        c = r.get("counts_content") or {}
        all_flags, live, controls, nheads = grade(r, c.get("_links", []))
        flags = [all_flags[0], all_flags[1], all_flags[2], all_flags[4]]   # F4 pending
        FLOOR_NUM = {0: 1, 1: 2, 2: 3, 3: 5}          # position -> floor number
        m = meta.get(route, {})
        score = sum(1 for f in flags if f)
        agg["scored"] += 1
        for i, f in enumerate(flags):
            if not f:
                agg["miss_f%d" % FLOOR_NUM[i]] += 1
        agg["tier_%d" % score] += 1
        rows.append({
            "route": route, "score": score,
            "chars": r.get("chars_innerText"),
            "btn": c.get("buttons"), "lnk": c.get("links"), "inp": c.get("inputs"),
            "frm": c.get("forms"), "tbl": c.get("tables"), "trows": c.get("table_rows"),
            "canv": c.get("canvases"), "charts": c.get("charts"), "tabs": c.get("tabs_declared"),
            "cards": c.get("cards"), "li": c.get("list_items"),
            "heads": "; ".join(r.get("headings") or [])[:150],
            "markers": ",".join(k for k, v in (r.get("markers") or {}).items() if v),
            "api": (r.get("api") or {}).get("calls"), "api_fail": len((r.get("api") or {}).get("failed") or []),
            "gated": m.get("gated", ""), "element": m.get("element", ""),
            "F1_live": flags[0], "F2_sections": flags[1], "F3_operable": flags[2],
            "F5_states": flags[3], "F4_drilldown": "pending",
        })

    with open(os.path.join(OUTDIR, "per-page.tsv"), "w", encoding="utf-8") as fh:
        cols = list(rows[0].keys())
        fh.write("\t".join(cols) + "\n")
        for row in rows:
            fh.write("\t".join(str(row.get(c, "")) for c in cols) + "\n")

    scored = [r for r in rows if "score" in r]
    scored.sort(key=lambda r: (r["score"], r["chars"] or 0))
    md = ["# Per-page institutional depth — content-scoped capture",
          "",
          "Source: `anatomy/superadmin.json` (%d of 97 routes captured at the time of this run),"
          " superadmin session, content area only (`<main>`). Rubric: `analyze-anatomy.py`;"
          " benchmarks: `RESEARCH-notebook.md`." % len(data["routes"]),
          "",
          "| Floor | Meaning | Pages failing |",
          "|---|---|---|"]
    names = {1: "live data surface (table/canvas/chart in content)",
             2: ">=2 content headings",
             3: ">=3 in-page controls",
             5: "explicit loading/empty/error/denied state"}
    for i in (1, 2, 3, 5):
        md.append("| F%d | %s | %d of %d |" % (i, names[i], agg["miss_f%d" % i], agg["scored"]))
    md.append("| F4 | drill-down link to a detail route | pending — measured by the link/drill-down pass |")
    md += ["", "Scores (of the 4 floors scored in this pass; F4 pending): " + ", ".join("%d/4 = %d page%s" % (k, agg["tier_%d" % k], "" if agg["tier_%d" % k] == 1 else "s")
                                      for k in sorted(int(k.split("_")[1]) for k in agg if k.startswith("tier_"))),
           "", "## Pages, weakest first", "",
           "| Route | Score (/4) | chars | tbl | canv | charts | btn | inp | links | headings | states |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in scored:
        md.append("| `%s` | %d/4 | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["route"], r["score"], r["chars"], r["tbl"], r["canv"], r["charts"],
            r["btn"], r["inp"], r["lnk"], (r["heads"] or "—")[:60], r["markers"] or "—"))
    open(os.path.join(OUTDIR, "SUMMARY.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")

    print("routes scored: %d  failed captures: %d" % (agg["scored"], agg["capture_failed"]))
    print("floor misses: " + ", ".join("F%d=%d" % (i, agg["miss_f%d" % i]) for i in (1, 2, 3, 5)))
    print("scores: " + ", ".join("%d/4=%d" % (k, agg["tier_%d" % k])
                                 for k in sorted(int(kk.split("_")[1]) for kk in agg if kk.startswith("tier_"))))
    print("wrote depth/per-page.tsv and depth/SUMMARY.md")


if __name__ == "__main__":
    main()
