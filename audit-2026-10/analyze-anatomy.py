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

F4 is supplemental, not part of the historical four-floor denominator. Pass
--links-classification from the same measurement run to join actual record links
from link-classify.py. An absent or failed capture stays pending, not false.
The default never silently combines the standing anatomy with a newer link run.
"""

import argparse
import json
import os
from pathlib import Path
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ANAT = os.path.join(HERE, "anatomy", "superadmin.json")
ROUTES = os.path.join(HERE, "routes.tsv")
OUTDIR = os.path.join(HERE, "depth")


def load_routes():
    meta = {}
    if os.path.exists(ROUTES):
        for i, ln in enumerate(Path(ROUTES).read_text(encoding="utf-8").splitlines()):
            if i == 0 or not ln.strip():
                continue
            f = ln.rstrip("\n").split("\t")
            meta[f[0]] = {
                "gated": f[1] if len(f) > 1 else "",
                "element": f[ELEMENT_COLUMN] if len(f) > ELEMENT_COLUMN else "",
                "src_line": f[SRC_LINE_COLUMN] if len(f) > SRC_LINE_COLUMN else "",
            }
    return meta


# routes.tsv columns: path, gated_key, element, src_line
ELEMENT_COLUMN = 2
SRC_LINE_COLUMN = 3
# Depth floors for this pass: a page with one heading has no structure to read,
# and a page with fewer than three controls cannot be operated from itself.
MIN_HEADINGS_FOR_STRUCTURE = 2
MIN_CONTROLS_FOR_OPERABILITY = 3


def grade(r):
    c = r.get("counts_content") or {}
    heads = r.get("headings") or []
    markers = r.get("markers") or {}
    live = (c.get("tables", 0) or 0) + (c.get("canvases", 0) or 0) + (c.get("charts", 0) or 0)
    controls = (c.get("buttons", 0) or 0) + (c.get("inputs", 0) or 0) + (c.get("forms", 0) or 0)
    f1 = live >= 1
    f2 = len(heads) >= MIN_HEADINGS_FOR_STRUCTURE
    f3 = controls >= MIN_CONTROLS_FOR_OPERABILITY
    f5 = any(markers.get(k) for k in ("loading", "empty_state", "error_state", "access_denied"))
    return [f1, f2, f3, f5], live, controls, len(heads)


def drilldown_verdict(page):
    """True/False for a classified page; absent or inconsistent evidence is pending."""
    if not isinstance(page, dict) or "counts" not in page or "error" in page:
        return "pending"
    counts = page["counts"]
    details = page.get("detail_routes")
    if not isinstance(counts, dict) or not isinstance(details, list):
        return "pending"
    count = counts.get("detail-route", 0)
    if not isinstance(count, int) or isinstance(count, bool) or count < 0 or count != len(details):
        return "pending"
    return count > 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anatomy", default=ANAT)
    parser.add_argument("--links-classification", help="link-classify.py output from this same capture; F4 only")
    parser.add_argument("--out-dir", default=OUTDIR)
    args = parser.parse_args(argv)
    anatomy_path, outdir = args.anatomy, args.out_dir
    drilldowns = {}
    if args.links_classification:
        classified = json.loads(Path(args.links_classification).read_text(encoding="utf-8"))
        drilldowns = {p["route"]: p for p in classified.get("pages", []) if "route" in p}
    data = json.loads(Path(anatomy_path).read_text(encoding="utf-8"))
    meta = load_routes()
    os.makedirs(outdir, exist_ok=True)
    rows, agg = [], Counter()

    for r in data["routes"]:
        route = r["route"]
        if "error" in r and "counts_content" not in r:
            rows.append({"route": route, "fatal": r["error"][:80]})
            agg["capture_failed"] += 1
            continue
        c = r.get("counts_content") or {}
        flags, live, controls, nheads = grade(r)
        FLOOR_NUM = {0: 1, 1: 2, 2: 3, 3: 5}  # position -> floor number
        m = meta.get(route, {})
        score = sum(1 for f in flags if f)
        agg["scored"] += 1
        for i, f in enumerate(flags):
            if not f:
                agg[f"miss_f{FLOOR_NUM[i]:d}"] += 1
        agg[f"tier_{score:d}"] += 1
        rows.append(
            {
                "route": route,
                "score": score,
                "chars": r.get("chars_innerText"),
                "btn": c.get("buttons"),
                "lnk": c.get("links"),
                "inp": c.get("inputs"),
                "frm": c.get("forms"),
                "tbl": c.get("tables"),
                "trows": c.get("table_rows"),
                "canv": c.get("canvases"),
                "charts": c.get("charts"),
                "tabs": c.get("tabs_declared"),
                "cards": c.get("cards"),
                "li": c.get("list_items"),
                "heads": "; ".join(r.get("headings") or [])[:150],
                "markers": ",".join(k for k, v in (r.get("markers") or {}).items() if v),
                "api": (r.get("api") or {}).get("calls"),
                "api_fail": len((r.get("api") or {}).get("failed") or []),
                "gated": m.get("gated", ""),
                "element": m.get("element", ""),
                "F1_live": flags[0],
                "F2_sections": flags[1],
                "F3_operable": flags[2],
                "F5_states": flags[3],
                "F4_drilldown": drilldown_verdict(drilldowns.get(route)),
            }
        )

    with open(os.path.join(outdir, "per-page.tsv"), "w", encoding="utf-8") as fh:
        cols = list(rows[0].keys())
        fh.write("\t".join(cols) + "\n")
        for row in rows:
            fh.write("\t".join(str(row.get(c, "")) for c in cols) + "\n")

    scored = [r for r in rows if "score" in r]
    scored.sort(key=lambda r: (r["score"], r["chars"] or 0))
    md = [
        "# Per-page institutional depth — content-scoped capture",
        "",
        f"Source: `{Path(anatomy_path).name}` ({len(data['routes'])} captured route entries in this run),"
        " superadmin session, content area only (`<main>`). Rubric: `analyze-anatomy.py`;"
        " benchmarks: `RESEARCH-notebook.md`.",
        "",
        "| Floor | Meaning | Pages failing |",
        "|---|---|---|",
    ]
    names = {
        1: "live data surface (table/canvas/chart in content)",
        2: ">=2 content headings",
        3: ">=3 in-page controls",
        5: "explicit loading/empty/error/denied state",
    }
    for i in (1, 2, 3, 5):
        md.append(f"| F{i:d} | {names[i]} | {agg[f'miss_f{i:d}']:d} of {agg['scored']:d} |")
    f4_measured = [r for r in scored if isinstance(r["F4_drilldown"], bool)]
    f4_misses = sum(not r["F4_drilldown"] for r in f4_measured)
    md.append(
        f"| F4 | drill-down link to a detail route (supplemental) | "
        f"{f4_misses} failing of {len(f4_measured)} measured; "
        f"{len(scored) - len(f4_measured)} pending |"
    )
    tiers = ", ".join(
        f"{k:d}/4 = {agg[f'tier_{k:d}']:d} page{'' if agg[f'tier_{k:d}'] == 1 else 's'}"
        for k in sorted(int(k.split("_")[1]) for k in agg if k.startswith("tier_"))
    )
    md += [
        "",
        "Scores (of the 4 historical floors; F4 supplemental, not added to the denominator): " + tiers,
        "",
        "## Pages, weakest first",
        "",
        "| Route | Score (/4) | chars | tbl | canv | charts | btn | inp | links | headings | states | F4 (supplemental) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in scored:
        md.append(
            f"| `{r['route']}` | {r['score']}/4 | {r['chars']} | {r['tbl']} | {r['canv']} | "
            f"{r['charts']} | {r['btn']} | {r['inp']} | {r['lnk']} | {(r['heads'] or '—')[:60]} | "
            f"{r['markers'] or '—'} | {r['F4_drilldown']} |"
        )
    Path(os.path.join(outdir, "SUMMARY.md")).write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"routes scored: {agg['scored']:d}  failed captures: {agg['capture_failed']:d}")
    print("floor misses: " + ", ".join(f"F{i:d}={agg[f'miss_f{i:d}']:d}" for i in (1, 2, 3, 5)))
    print(
        "scores: "
        + ", ".join(
            f"{k:d}/4={agg[f'tier_{k:d}']:d}"
            for k in sorted(int(kk.split("_")[1]) for kk in agg if kk.startswith("tier_"))
        )
    )
    print(f"wrote {outdir}/per-page.tsv and SUMMARY.md")
    return 0


if __name__ == "__main__":
    main()
