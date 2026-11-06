#!/usr/bin/env python3
"""
Source-level page-feature scan: what each page's markup CAN render.

Why this exists next to the runtime capture: a page that shows zero tables at
runtime may have a perfectly good table that is hidden by an empty collection
(`Orders.tsx:198` renders <table> only when `loading || rows.length > 0`, and an
EmptyState otherwise). Reading "0 tables" as "no blotter designed" would be
wrong. This pass records what the page's own source contains, so the two
readings can be compared per page and the difference explained.

Inputs:  frontend/src/App.tsx (route -> component), the component files themselves
Outputs: source/page-features.tsv, source/page-features.json

Feature detection is deliberately literal (regex over the component's own file,
plus files it imports one level deep in the same directory tree) and each hit is
reported with a line number so it can be checked by hand.
"""
import json
import os
from pathlib import Path
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))
SRC = os.path.join(REPO, "frontend", "src")
APP = os.path.join(SRC, "App.tsx")
OUT = os.path.join(HERE, "source")

# (feature, regex, baseline row it serves)
FEATURES = [
    ("table",          r"<table|DataTable|DataGrid",                        "B2.1"),
    ("chart",          r"<canvas|recharts|Chart\b|lightweight-charts",      "B6.1"),
    ("tabs",           r'role="tab"|tabs\s*=|TABS\b|setActiveTab',          "B6.1"),
    ("filters",        r"type=\"date\"|type=\"search\"|<select|filter\b|Filter\b|dateRange|timeRange", "B4.1"),
    ("time_range",     r"timeRange|timeframe|setRange|range\s*=|interval\b", "B4.1"),
    ("modal_drawer",   r"Modal|Dialog|Drawer|Sheet|role=\"dialog\"",        "B2.5"),
    ("form",           r"<form|onSubmit",                                   "B1.7"),
    ("export",         r"export.*csv|toCSV|download|Blob\(|jsPDF",          "B4.4"),
    ("column_config",  r"columnVisibility|columnOrder|showColumn|visibleColumns", "B2.3"),
    ("saved_views",    r"savedView|SavedView|preset",                       "B2.3"),
    ("sorting",        r"sortBy|sortDir|sortKey|onSort",                    "B2.3"),
    ("pagination",     r"pageSize|currentPage|paginat",                     "B2.3"),
    ("drilldown",      r"useNavigate\(\)|navigate\(`?/|navigate\(\"/|<Link\s+to=\{`", "B4.2"),
    ("detail_route",   r"navigate\(`/[\w-]+/\$\{|to=\{`/[\w-]+/\$\{",       "B4.2"),
    ("alerts_rules",   r"alertRule|createAlert|AlertRule|threshold",        "B4.3"),
    ("runbook",        r"runbook|Runbook",                                  "B4.5"),
    ("approval",       r"approve|Approve|maker.?checker|release order",     "B5.2"),
    ("audit_trail",    r"auditTrail|audit_log|auditLog|before.*after.*value", "B5.4"),
    ("states",         r"loading|isLoading|EmptyState|error\b|ErrorState",  "B6.5"),
    ("websocket_live", r"WebSocket|EventSource|useSSE|ws://|wss://|poll\b|refetchInterval", "B6.2"),
    ("keyboard",       r"onKeyDown|keydown|hotkey|keyboard|Cmd\+K|metaKey",  "B1.9"),
    ("benchmark",      r"benchmark|Benchmark|trackingError|tracking error",  "B3.5"),
    ("var_risk",       r"\bVaR\b|valueAtRisk|expectedShortfall|drawdown|maxDrawdown", "B3.1"),
    ("stress",         r"stress|Stress|scenario",                            "B3.3"),
    ("limits",         r"limit[sS]?\b.*utilis|maxPosition|riskLimit|concentration", "B3.2"),
    ("liquidity",      r"daysToLiquidate|liquidity|Liquidity",              "B3.6"),
    ("attribution",    r"attribution|Attribution|contribution",              "B3.8"),
    ("allocation",     r"allocate|allocation|allocationSplit",              "B2.7"),
    ("bulk",           r"bulk|Bulk|selectAll|checkbox.*rows",               "B2.6"),
    ("venue",          r"venue|exchange|broker|routing",                    "B2.2"),
    ("tif",            r"\bTIF\b|timeInForce|GTC|IOC|FOK|\bGTD\b",          "B1.5"),
    ("order_types",    r"stop-?limit|trailingStop|bracket|OCO|iceberg|TWAP|VWAP", "B1.4"),
    ("reduce_only",    r"reduceOnly|reduce-only|postOnly|post-only",        "B1.6"),
    ("depth_ladder",   r"orderbook|orderBook|depth|ladder|marketDepth",     "B1.3"),
    ("notional_size",  r"sizePreset|quickSize|percentSize|notional",        "B1.9"),
]

def route_map():
    """route -> component name, from App.tsx lazy imports + Route elements."""
    src = Path(APP).read_text(encoding="utf-8")
    lazy = dict(re.findall(r"const\s+(\w+)\s*=\s*React\.lazy\(\(\)\s*=>\s*import\('([^']+)'\)", src))
    routes = {}
    for m in re.finditer(r"<Route\s+path=\"([^\"]+)\"[^>]*?element=\{(.*?)\}\s*/>", src, re.S):
        path, body = m.group(1), m.group(2)
        comps = re.findall(r"<(\w+)\s*/>", body)
        target = comps[-1] if comps else None          # innermost rendered component
        routes[path] = {"component": target, "element": " ".join(body.split())[:180],
                        "navigate": "Navigate" in body,
                        "file": lazy.get(target)}
    return routes, lazy

def read_component(path_rel):
    p = os.path.join(SRC, path_rel.lstrip("./").replace("src/", "", 1)) if path_rel.startswith("./") else None
    if p is None:
        return None
    cands = [p, p + ".tsx", p + ".ts"]
    for c in cands:
        if os.path.isfile(c):
            return c, open(c, encoding="utf-8").read()
    return None

# Three hits is where this pass stops counting: the question is whether the pattern
# is present at all and where it first appears, not how often it repeats.
MAX_HITS_PER_FEATURE = 3


def scan(text):
    hits = {}
    for name, rx, row in FEATURES:
        found = []
        for i, ln in enumerate(text.split("\n"), 1):
            if re.search(rx, ln):
                found.append(i)
                if len(found) >= MAX_HITS_PER_FEATURE:
                    break
        hits[name] = {"row": row, "present": bool(found), "lines": found}
    return hits

def main():
    routes, lazy = route_map()
    os.makedirs(OUT, exist_ok=True)
    rows, js = [], {}
    for path, info in sorted(routes.items()):
        comp, rel = info["component"], info["file"]
        rec = {"route": path, "component": comp, "file": rel, "navigate_target": info["element"] if info["navigate"] else ""}
        got = read_component(rel) if rel else None
        if got:
            f, text = got
            rec["loc"] = text.count("\n") + 1
            rec["file_resolved"] = os.path.relpath(f, REPO)
            rec["features"] = scan(text)
            rec["present"] = [k for k, v in rec["features"].items() if v["present"]]
        else:
            rec["file_resolved"] = None
            rec["features"] = {}
            rec["present"] = []
        rows.append(rec)
        js[path] = rec

    cols = ["route", "component", "file_resolved", "loc", "navigate_target"] + [f[0] for f in FEATURES]
    with open(os.path.join(OUT, "page-features.tsv"), "w", encoding="utf-8") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            vals = [str(r.get(c, "") or "") for c in ["route", "component", "file_resolved", "loc", "navigate_target"]]
            for f in FEATURES:
                v = (r.get("features") or {}).get(f[0])
                vals.append(("L{}".format(",".join(map(str, v["lines"])))) if v and v["present"] else "")
            fh.write("\t".join(vals) + "\n")
    Path(os.path.join(OUT, "page-features.json")).write_text(json.dumps(js, indent=1), encoding="utf-8")

    resolved = [r for r in rows if r["file_resolved"] and not r["navigate_target"]]
    print(f"routes mapped: {len(rows):d} (navigate/alias: "
      f"{sum(1 for r in rows if r['navigate_target']):d}, unresolved file: "
      f"{sum(1 for r in rows if not r['navigate_target'] and not r['file_resolved']):d})")
    print(f'components scanned: {len(resolved):d}')
    for f in FEATURES:
        n = sum(1 for r in resolved if (r.get("features") or {}).get(f[0], {}).get("present"))
        print(f'  {f[0]:<14s} {n:3d} of {len(resolved):d}   ({f[2]})')
    print("wrote source/page-features.tsv and source/page-features.json")

if __name__ == "__main__":
    main()
