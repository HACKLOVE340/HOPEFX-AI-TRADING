#!/usr/bin/env python3
"""
Build spec/SCORECARD.md — one row per route, and one honest answer per row.

The brief asks, per page: what it renders, what it can be clicked from it, what
features it displays, how deep it goes, and **is it enough** for an institutional
platform. Three of those are measured (depth, links, click outcomes); the fourth
("enough") is a comparison against INSTITUTIONAL-BASELINE.md; the fifth — hidden
capability — is a count of backend endpoints in the page's own domain that no
page calls, which is the most direct measure of "features are hidden".

Inputs (all committed):
  anatomy/superadmin.json   depth + rendered content, per route (superadmin)
  links/links.json          links inside <main>, by href and label
  links/link-classification.json   each link classified offline
  drilldown/drilldown.json  click outcomes where the sweep has reached the route
  spec/page-specs.json      class + the institutional verdict and its add-ons
  api-uncalled.json         endpoints with no front-end caller (MC-12 numbers)
  routes.tsv                the route inventory (the denominator)

Output: spec/SCORECARD.md (+ spec/scorecard.tsv)

The domain→route mapping used for the "hidden capability" column is an explicit
dictionary in this file, not a guess made at render time: where a route has no
entry, the column says `—` rather than borrowing another page's endpoints.
"""

import json
import os
from pathlib import Path
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_MD = os.path.join(HERE, "spec", "SCORECARD.md")
OUT_TSV = os.path.join(HERE, "spec", "scorecard.tsv")

# route segment -> backend domain prefixes whose uncalled endpoints this page
# would naturally present. Explicit and deliberately narrow: a page is only
# credited with capability its own domain serves.
DOMAINS = {
    "/replay": ["/api/replay"],
    "/terminal": ["/api/dom", "/api/timesales", "/api/orderflow", "/api/trading", "/api/orders"],
    "/trade": ["/api/orders", "/api/trading", "/api/risk"],
    "/orders": ["/api/orders", "/api/trading", "/api/transparency"],
    "/portfolio": ["/api/portfolio", "/api/risk"],
    "/analytics": ["/api/portfolio", "/api/analysis", "/api/tca", "/api/research", "/api/performance"],
    "/performance": ["/api/performance", "/api/tca", "/api/pnl"],
    "/pnl": ["/api/pnl", "/api/performance"],
    "/correlation": ["/api/advanced", "/api/analysis", "/api/portfolio"],
    "/risk-calculator": ["/api/risk"],
    "/ai-chart": ["/api/trading", "/api/market-data", "/api/scanner", "/api/custom-indicators"],
    "/watchlist": ["/api/watchlist", "/api/alerts"],
    "/bot": ["/api/strategies", "/api/ml", "/api/bot"],
    "/ai-strategy": ["/api/strategies", "/api/backtesting", "/api/ml"],
    "/backtest": ["/api/backtesting", "/api/hyperopt"],
    "/strategy-builder": ["/api/nocode", "/api/strategies", "/api/custom-indicators"],
    "/superadmin": ["/api/superadmin", "/api/admin"],
    "/master-control": ["/api/superadmin", "/api/admin", "/api/safe-platform"],
    "/operations": ["/api/chaos", "/api/admin", "/api/superadmin/reliability"],
    "/observability": ["/api/observability", "/api/superadmin/reliability", "/api/health"],
    "/system-status": ["/api/superadmin/system-health", "/api/health"],
    "/security": ["/api/security", "/api/superadmin/security"],
    "/kyc": ["/api/kyc", "/api/admin/kyc", "/api/superadmin/compliance"],
    "/settings": ["/api/settings", "/api/2fa", "/api/auth"],
    "/account": ["/api/settings", "/api/billing", "/api/auth/sessions"],
    "/mobile": ["/api/mobile"],
    "/signals": ["/api/signals", "/api/ml"],
    "/journal": ["/api/journal"],
    "/ai-core": ["/api/ai-memory", "/api/ai-notifications", "/api/safe-platform"],
    "/intelligence": ["/api/ml", "/api/brain", "/api/mlops"],
    "/prop-firm": ["/api/risk/prop-firm"],
    "/copy-trading": ["/api/copy-trading"],
    "/research": ["/api/research"],
    "/wallet": ["/api/billing", "/api/accounts", "/api/transactions"],
    "/sub-accounts": ["/api/accounts"],
    "/marketplace": ["/api/monetization/marketplace"],
    "/affiliate": ["/api/monetization/affiliate"],
    "/tca": ["/api/tca", "/api/transparency"],
    "/walk-forward": ["/api/backtesting", "/api/strategies"],
    "/ab-testing": ["/api/ml/ab-tests"],
    "/pattern-detector": ["/api/patterns", "/api/dashboard"],
    "/nuclear": ["/api/nuclear", "/api/nuclear-strategy"],
    "/geopolitical": ["/api/news", "/api/geopolitical"],
}


def load(name, default=None):
    p = os.path.join(HERE, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def main():
    anat = load("anatomy/superadmin.json", {}) or {}
    links = load("links/links.json", {}) or {}
    spec = load("spec/page-specs.json", {}) or {}
    drill = load("drilldown/drilldown.json", {}) or {}
    uncalled = (load("api-uncalled.json", {}) or {}).get("uncalled", [])

    A = {r["route"]: r for r in anat.get("routes", [])}
    L = {p["route"]: p for p in links.get("pages", [])}
    S = {p["route"]: p for p in spec.get("pages", [])}
    D = {p["route"]: p for p in drill.get("pages", [])}

    def hidden(route):
        doms = DOMAINS.get(route)
        if not doms:
            return None, []
        hits = [
            u
            for u in uncalled
            if any(u.startswith(d.rstrip("/") + "/") or u.rstrip("/") == d.rstrip("/") for d in doms)
        ]
        return len(hits), hits

    rows = []
    for route in sorted(A.keys()):
        a = A[route]
        c = a.get("counts_content", {}) or {}
        l = L.get(route) or {}
        s = S.get(route) or {}
        d = D.get(route)
        n_hidden, hits = hidden(route)
        inplace = sum(1 for k in (d or {}).get("clicks", []) if not k.get("left_page") and k.get("text_changed"))
        away = sum(1 for k in (d or {}).get("clicks", []) if k.get("left_page"))
        noop = sum(1 for k in (d or {}).get("clicks", []) if not k.get("left_page") and not k.get("text_changed"))
        rows.append(
            {
                "route": route,
                "rendered": a.get("path") or route,
                "class": s.get("class", "?"),
                "chars": a.get("chars_innerText") or 0,
                "controls": c.get("buttons", 0),
                "links": c.get("links", 0),
                "top_links": len(l.get("top_level_links") or []),
                "tables": c.get("tables", 0),
                "canvases": c.get("canvases", 0),
                "tabs": c.get("tabs_declared", 0),
                "headings": len(a.get("headings") or []),
                "api_calls": a.get("api", {}).get("calls")
                if isinstance(a.get("api", {}).get("calls"), int)
                else len((a.get("api") or {}).get("calls") or []),
                "hidden": n_hidden,
                "clicked": (len(d.get("clicks", [])) if d else None),
                "inplace": inplace if d else None,
                "away": away if d else None,
                "noop": noop if d else None,
                "skipped": (len(d.get("skipped") or []) if d else None),
                "verdict": (s.get("verdict") or "").split(":")[0],
            }
        )

    swept = [r for r in rows if r["clicked"] is not None]
    # The per-route figures overlap (two routes can share a domain), so the total
    # is the DISTINCT set of endpoints, not the sum of the rows — a sum would
    # double-count /api/portfolio for both /portfolio and /analytics.
    distinct = set()
    for r in rows:
        if r["hidden"] is not None:
            distinct.update(hidden(r["route"])[1])
    tot_hidden_sum = sum(r["hidden"] or 0 for r in rows)
    tot_hidden = len(distinct)

    md = [
        "# Per-page scorecard — depth, links, click outcome, hidden capability, verdict",
        "",
        "Generated by `build-scorecard.py` from the committed captures. Role: **superadmin**. "
        "`Chars` is rendered content text; `Ctl` in-page buttons; `Lnk` links inside `<main>`; "
        "`Tab` declared tabs; `API` calls the page made in the capture. The click columns come from "
        "the operating-page sweep and are `—` where it has not reached the route yet.",
        "",
        "`Hidden` counts backend endpoints in the page's own domain that **no page calls** "
        "(`api-uncalled.json`, MC-12) — capability that exists and is not shown. The domain mapping "
        "is the explicit dictionary in the generator; a route without an entry shows `—` rather than "
        "borrowing another page's endpoints.",
        "",
        f"**Swept so far: {len(swept):d} of {len(rows):d} routes** — the rest are pending, not clean.",
        "| Route | Class | Chars | Ctl | Lnk | Tab | API | Hidden | Clicked | In place | Away | No change | Skipped | Verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        rendered = "" if r["rendered"] == r["route"] else " →`" + str(r["rendered"]) + "`"
        cells = [
            "`" + str(r["route"]) + "`" + rendered,
            r["class"],
            r["chars"],
            r["controls"],
            r["links"],
            r["tabs"],
            r["api_calls"],
            r["hidden"] if r["hidden"] is not None else "—",
            r["clicked"] if r["clicked"] is not None else "—",
            r["inplace"] if r["inplace"] is not None else "—",
            r["away"] if r["away"] is not None else "—",
            r["noop"] if r["noop"] is not None else "—",
            r["skipped"] if r["skipped"] is not None else "—",
            (r["verdict"] or "—").replace("|", "\\|")[:64],
        ]
        md.append("| " + " | ".join(str(cell) for cell in cells) + " |")

    mapped = sum(1 for r in rows if r["hidden"] is not None)
    md += [
        "",
        f"Totals over the mapped routes: **{tot_hidden:d} distinct endpoints** with no caller fall inside at least "
        f"one mapped route's domain (the per-route figures overlap and sum to {tot_hidden_sum:d}, which double-counts a "
        f"shared domain such as `/api/portfolio`); {mapped:d} of the {len(rows):d} routes in the inventory have a domain "
        "mapping.",
        "",
        "## Where the hidden capability sits",
        "",
        "| Route | Hidden endpoints in its domain | Examples |",
        "|---|---|---|",
    ]
    for r in sorted([x for x in rows if x["hidden"]], key=lambda x: -x["hidden"]):
        hits = hidden(r["route"])[1][:3]
        md.append(f"| `{r['route']}` | {r['hidden']} | {', '.join(f'`{h}`' for h in hits)} |")
    md.append("")
    md.append(
        "Routes with no domain mapping (their capability is not counted here, which is a gap in this "
        "table rather than a clean bill): {}.".format(
            ", ".join("`{}`".format(r["route"]) for r in rows if r["hidden"] is None)
        )
    )
    md.append("")

    Path(OUT_MD).write_text("\n".join(md) + "\n", encoding="utf-8")
    with open(OUT_TSV, "w", encoding="utf-8") as fh:
        cols = [
            "route",
            "rendered",
            "class",
            "chars",
            "controls",
            "links",
            "top_links",
            "tables",
            "canvases",
            "tabs",
            "headings",
            "api_calls",
            "hidden",
            "clicked",
            "inplace",
            "away",
            "noop",
            "skipped",
        ]
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            fh.write("\t".join(str(r.get(c, "")) for c in cols) + "\n")
    print(f"wrote {OUT_MD} — {len(rows)} routes, {len(swept)} swept, {tot_hidden} hidden endpoints mapped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
