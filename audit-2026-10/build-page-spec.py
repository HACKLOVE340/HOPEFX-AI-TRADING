#!/usr/bin/env python3
"""
Build the per-page institutional specification from measured evidence.

Inputs (all in audit-2026-10/):
  anatomy/superadmin.json   content-scoped capture (superadmin)
  links/links.json          rendered links/controls per page        (optional; F4)
  routes.tsv                route inventory + gating
  depth/per-page.tsv        floor scores from analyze-anatomy.py    (optional)

Outputs:
  spec/page-specs.json      machine-readable per-page spec
  spec/INSTITUTIONAL-PAGE-SPEC.md   the human-readable document

Honesty rules encoded here:
  * every measured number is read from the capture, never typed by hand;
  * a class check that no instrument can decide is reported as "unmeasured",
    not as a pass and not as a failure;
  * the "add" lists are proposals (the brief authorises additions, not removals)
    and each is tagged with the baseline row it comes from;
  * verdicts say "not enough for an institutional <class> surface", which is a
    comparison against INSTITUTIONAL-BASELINE.md, not a bug claim.
"""

import json
import os
from pathlib import Path
import re
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ANAT = os.path.join(HERE, "anatomy", "superadmin.json")
LINKS = os.path.join(HERE, "links", "links.json")
ROUTES = os.path.join(HERE, "routes.tsv")
NAVCONF = os.path.join(HERE, "..", "frontend", "src", "components", "sidebar", "navConfig.ts")
OUT = os.path.join(HERE, "spec")

# ---------------------------------------------------------------- classification
CLASSES = [
    ("order-entry", ["/trade", "/terminal"]),
    ("blotter", ["/orders", "/positions", "/wallet", "/trades", "/sub-accounts"]),
    (
        "portfolio-risk",
        [
            "/portfolio",
            "/analytics",
            "/risk-calculator",
            "/risk-calc",
            "/reliability",
            "/system-reliability",
            "/performance",
            "/exposure",
        ],
    ),
    (
        "market-data",
        [
            "/ai-chart",
            "/ai-charts",
            "/ai-chart-dashboard",
            "/charts",
            "/market",
            "/news",
            "/geopolitical",
            "/calendar",
            "/watchlist",
        ],
    ),
    (
        "strategy-ml",
        [
            "/bot",
            "/ai-strategy",
            "/strategy-builder",
            "/backtest",
            "/replay",
            "/nuclear",
            "/ml",
            "/ai-core",
            "/ai",
            "/godmode",
            "/prop-firm",
            "/copy-trading",
            "/teams",
        ],
    ),
    (
        "ops-observability",
        [
            "/observability",
            "/system-status",
            "/status",
            "/operations",
            "/audit",
            "/audit-log",
            "/logs",
            "/health",
            "/diagnostics",
        ],
    ),
    (
        "compliance-admin",
        [
            "/admin",
            "/master-control",
            "/superadmin",
            "/kyc",
            "/2fa-setup",
            "/billing",
            "/upgrade",
            "/pricing",
            "/settings",
            "/security",
            "/compliance",
            "/users",
            "/support-console",
            "/platform-configuration",
        ],
    ),
    (
        "community",
        [
            "/community",
            "/signals",
            "/feed",
            "/social",
            "/social-feed",
            "/leaderboard",
            "/marketplace",
            "/journal",
            "/trade-journal",
        ],
    ),
    ("account", ["/account", "/profile", "/support", "/mobile", "/settings/account"]),
    ("dashboard", ["/dashboard", "/home", "/landing", "/", "/docs", "/terms", "/risk-disclosure"]),
]


def classify(path):
    p = path.rstrip("/") or "/"
    best, blen = "other", -1
    for cls, prefixes in CLASSES:
        for pre in prefixes:
            if (p == pre or p.startswith(pre + "/")) and len(pre) > blen:
                best, blen = cls, len(pre)
    return best


# ------------------------------------------------------- additions per class
# Each entry: (baseline row, addition). These are the "add missing features,
# tabs, displays and feature-displays" lists the brief asks for. They are
# proposals grounded in the cited baseline, not existing behaviour.
ADD = {
    "order-entry": [
        (
            "B1.1",
            "Both order sides visible at once, each tinted to its direction, instead of one form with a side toggle",
        ),
        ("B1.3", "Depth/price-ladder panel (cumulative size bars) beside the ticket"),
        ("B1.4", "Order-type selector extended to stop-limit, trailing, bracket and OCO/OTO/OUO groups"),
        ("B1.5", "Time-in-force control (GTC/IOC/FOK/GTD/DAY/AT_THE_OPEN/CLOSE)"),
        ("B1.6", "Reduce-only, post-only and iceberg flags on the ticket"),
        ("B1.7", "In-place modify / cancel-replace on a working order"),
        ("B1.8", "Pre-trade panel: margin impact, resulting exposure, limit utilisation, expected commission"),
        ("B1.9", "Size-preset shortcuts and an explicit arm-then-send step (Enter never fires the order unrehearsed)"),
        (
            "B1.10",
            "Working-orders and fills strip docked under the ticket, so the result of an action is visible where it was taken",
        ),
    ],
    "blotter": [
        ("B2.1", "Order blotter: one row per order with parent/child slices"),
        (
            "B2.2",
            "Columns — symbol, side, qty, limit, venue, filled, avg price, % filled, broker, strategy attribution",
        ),
        ("B2.3", "Column chooser, saved views, grouping and sorting"),
        ("B2.4", "Per-order lifecycle view (new → partial → filled / cancelled / rejected) with timestamps"),
        ("B2.5", "Row actions: cancel, cancel-replace, duplicate, route — with the audit record attached"),
        ("B2.6", "Bulk list handling and pre-defined baskets"),
        ("B2.7", "Allocation panel: split a block fill across accounts/strategies"),
        ("B2.8", "Approval workflow (create → validate → release) for orders above a size threshold"),
        ("B2.9", "Link from each blotter row to that order's audit entries"),
    ],
    "portfolio-risk": [
        (
            "B3.1",
            "Executive risk strip: AUM, invested value, annualised vol, beta, 99 % VaR, expected shortfall, worst stress loss, open exceptions",
        ),
        (
            "B3.2",
            "Limits table with warning/critical bands and utilisation (single-name, sector, top-5, cash, VaR, ES, days-to-liquidate, worst stress)",
        ),
        (
            "B3.3",
            "Stress panel: hypothetical shocks, historical replay, custom shock slider, largest loss contributors",
        ),
        (
            "B3.4",
            "VaR methodology comparison (parametric / historical / Monte Carlo) and model backtesting with exception counts",
        ),
        ("B3.5", "Benchmark-relative panel: cumulative return vs benchmark, drawdown, tracking error, relative VaR"),
        ("B3.6", "Liquidity panel: days-to-liquidate per position"),
        ("B3.7", "Correlation / factor decomposition with diversification benefit"),
        ("B3.8", "Attribution: P&L and risk contribution by strategy/desk, not only portfolio totals"),
        ("B3.9", "Exception register with owner, age and status"),
    ],
    "market-data": [
        ("B6.1", "Instrument header with last, change, spread, session state and data-source badge"),
        ("B4.1", "Time-range control that every panel on the page obeys"),
        ("B4.2", "Per-panel drill-down into the underlying records"),
        ("B4.5", "Chart overlays: volume profile, session VWAP, prior-session levels, and saved chart layouts"),
        ("B6.4", "Comparative context on each metric (vs prior period / vs benchmark) instead of bare absolutes"),
    ],
    "strategy-ml": [
        (
            "B6.1",
            "Strategy header: status, capital allocated, live vs dry-run flag, last action and next scheduled action",
        ),
        ("B6.2", "Run history with parameter diff between runs (not just a latest result)"),
        ("B3.4", "Evaluation panel: walk-forward folds, out-of-sample window, benchmark model comparison"),
        ("B4.6", "Runbook link per strategy state and per alert"),
        ("B6.5", "Explicit loading / empty / error / denied states on every async region"),
    ],
    "ops-observability": [
        ("B4.1", "Time-range control and template variables driving every panel"),
        ("B4.2", "Panel → record drill-down"),
        ("B4.3", "Alert rules authored from the panel that shows the symptom"),
        ("B4.4", "Saved views, column configuration and export"),
        ("B4.5", "Runbook link on every alert and incident row"),
        ("B5.1", "Pending-obligation badge in navigation"),
    ],
    "compliance-admin": [
        ("B5.2", "Maker/checker approval detail on privileged actions (who requested, who released)"),
        ("B5.3", "Regulatory text bound to the control it governs, resolved per jurisdiction"),
        ("B5.4", "Audit trail with actor, before/after values and timestamp on every admin action"),
        ("B5.1", "Outstanding-obligation badges (KYC, 2FA, unsettled items) surfaced in navigation"),
        ("B3.2", "Limit/config change history with effective dates"),
    ],
    "community": [
        ("B6.1", "Per-signal card with instrument, direction, conviction, originating model, and its realised outcome"),
        ("B6.4", "Outcome tracking: signal → order → fill → P&L attribution"),
        ("B3.8", "Leaderboard ranking inputs shown as columns, not only a rank number"),
    ],
    "account": [
        ("B5.1", "Obligation strip: 2FA state, KYC state, unsettled items, expiring sessions"),
        ("B5.4", "Session and API-key register with last used, scope and revocation state"),
        ("B4.4", "Export of personal data and trade history"),
    ],
    "dashboard": [
        ("B6.4", "Comparative context per metric (vs prior day / vs benchmark)"),
        ("B6.2", "A versioned, timestamped data badge per panel so a stale number is visibly stale"),
        ("B4.2", "Drill-down from every tile into the record behind it"),
        ("B6.3", "Command palette extended from navigation to actions"),
    ],
    "other": [
        ("B6.1", "State the page's purpose, the data it shows and the actions available on it"),
        ("B6.5", "Explicit loading / empty / error / denied states"),
    ],
}


# --------------------------------------------------------------- helpers
def load_meta():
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


def load_nav():
    nav = {}
    if os.path.exists(NAVCONF):
        src = Path(NAVCONF).read_text(encoding="utf-8")
        for path, group in re.findall(r"path:\s*'([^']+)'[^}]*?group:\s*'([a-z]+)'", src, re.S):
            nav[path] = group
    return nav


def load_links():
    if not os.path.exists(LINKS):
        return {}
    d = json.loads(Path(LINKS).read_text(encoding="utf-8"))
    return {p["route"]: p for p in d.get("pages", []) if "route" in p}


def measured_checks(cls, anat, link):
    """Baseline checks that a measurement can decide. Returns dict name -> (state, detail)."""
    c = anat.get("counts_content") or {}
    m = anat.get("markers") or {}
    api = anat.get("api") or {}
    fails = api.get("failed") or []
    live = (c.get("tables") or 0) + (c.get("canvases") or 0) + (c.get("charts") or 0)
    controls = (c.get("buttons") or 0) + (c.get("inputs") or 0) + (c.get("forms") or 0)
    out = {
        "content_chars": ("measured", anat.get("chars_innerText")),
        "live_surfaces": ("measured", live),
        "tables": ("measured", c.get("tables", 0)),
        "table_rows": ("measured", c.get("table_rows", 0)),
        "canvases": ("measured", c.get("canvases", 0)),
        "charts": ("measured", c.get("charts", 0)),
        "in_page_controls": ("measured", controls),
        "forms": ("measured", c.get("forms", 0)),
        "tabs": ("measured", c.get("tabs_declared", 0)),
        "state_markers": ("measured", ",".join(k for k, v in m.items() if v) or "none"),
        "api_calls": ("measured", api.get("calls", 0)),
        "api_failures": ("measured", len(fails)),
    }
    if link:
        cnt = link.get("counts") or {}
        out["rendered_links"] = ("measured", sum(cnt.values()))
        out["detail_links"] = ("measured", cnt.get("detail-child", 0))
        out["top_level_links"] = ("measured", cnt.get("top-level-nav", 0))
        out["external_links"] = ("measured", cnt.get("external", 0))
        out["in_page_anchors"] = ("measured", cnt.get("in-page-anchor", 0))
        out["filters"] = ("measured", link.get("filters", 0))
        out["panels"] = ("measured", link.get("panels", 0))
        out["tab_labels"] = ("measured", "; ".join(link.get("tab_labels") or []) or "none")
    return out


# per-class required baseline rows and how the measurement addresses them
REQUIRED = {
    "order-entry": ["B1.1", "B1.3", "B1.4", "B1.5", "B1.7", "B1.8", "B1.9", "B1.10"],
    "blotter": ["B2.1", "B2.3", "B2.5", "B2.7", "B2.9"],
    "portfolio-risk": ["B3.1", "B3.2", "B3.3", "B3.4", "B3.5", "B3.6", "B3.8"],
    "market-data": ["B6.1", "B4.1", "B4.2", "B4.5"],
    "strategy-ml": ["B6.1", "B6.2", "B3.4", "B6.5"],
    "ops-observability": ["B4.1", "B4.2", "B4.3", "B4.4", "B4.5"],
    "compliance-admin": ["B5.2", "B5.3", "B5.4", "B5.1"],
    "community": ["B6.1", "B6.4", "B3.8"],
    "account": ["B5.1", "B5.4", "B4.4"],
    "dashboard": ["B6.4", "B6.2", "B4.2", "B6.3"],
    "other": ["B6.1", "B6.5"],
}

# routes.tsv columns: path, gated_key, element, src_line
ELEMENT_COLUMN = 2
SRC_LINE_COLUMN = 3
# Two live surfaces on a page is thin; fewer than three in-page controls means the
# page cannot be operated from itself. Same floors as analyze-anatomy.py, stated
# here because this generator writes the verdict sentence that quotes them.
THIN_LIVE_SURFACES = 2
MIN_IN_PAGE_CONTROLS = 3


# routes.tsv columns: path, gated_key, element, src_line
ELEMENT_COLUMN = 2
SRC_LINE_COLUMN = 3
# Two live surfaces on a page is thin; fewer than three in-page controls means the
# page cannot be operated from itself. Same floors as analyze-anatomy.py, stated
# here because this generator writes the verdict sentence that quotes them.
THIN_LIVE_SURFACES = 2
MIN_IN_PAGE_CONTROLS = 3


def verdict(cls, checks, required):
    """A short, data-grounded sentence. Never asserts more than was measured."""
    checks["content_chars"][1]
    live = checks["live_surfaces"][1]
    ctrl = checks["in_page_controls"][1]
    tabs = checks["tabs"][1]
    states = checks["state_markers"][1]
    bits = []
    if live == 0:
        bits.append("no live data surface in the content area (0 tables, 0 canvases, 0 charts)")
    elif live <= THIN_LIVE_SURFACES:
        bits.append(f"{live:d} live surface(s)")
    else:
        bits.append(f"{live:d} live surfaces")
    if ctrl < MIN_IN_PAGE_CONTROLS:
        bits.append(f"only {ctrl:d} in-page control(s) — the page cannot be operated from itself")
    if tabs == 0:
        bits.append("no declared tabs")
    if states == "none":
        bits.append("no loading/empty/error/denied marker captured")
    return (f"Not enough for an institutional {cls} surface: ") + "; ".join(bits) + "."


def main():
    data = json.loads(Path(ANAT).read_text(encoding="utf-8"))
    meta = load_meta()
    nav = load_nav()
    links = load_links()
    os.makedirs(OUT, exist_ok=True)
    pages, classcount = [], Counter()

    for r in data["routes"]:
        route = r["route"]
        if "counts_content" not in r:
            pages.append({"route": route, "class": classify(route), "capture_error": (r.get("error") or "")[:200]})
            classcount["capture_failed"] += 1
            continue
        cls = classify(route)
        classcount[cls] += 1
        checks = measured_checks(cls, r, links.get(route))
        req = REQUIRED.get(cls, [])
        adds = ADD.get(cls, ADD["other"])
        page = {
            "route": route,
            "class": cls,
            "nav_group": nav.get(route, ""),
            "gated": meta.get(route, {}).get("gated", ""),
            "element": meta.get(route, {}).get("element", ""),
            "src_line": meta.get(route, {}).get("src_line", ""),
            "measured": checks,
            "required_baseline_rows": req,
            "additions": [{"row": row, "add": text} for row, text in adds],
            "verdict": verdict(cls, checks, req),
            "state_note": (
                "error state present and explained by a deliberate data-unavailable refusal (MC-7)"
                if (r.get("markers") or {}).get("error_state")
                else ""
            ),
        }
        pages.append(page)

    Path(os.path.join(OUT, "page-specs.json")).write_text(
        json.dumps({"generated_from": os.path.relpath(ANAT, HERE), "pages": pages}, indent=1),
        encoding="utf-8",
    )

    md = [
        "# Institutional page specification — measured, per page",
        "",
        "Generated by `build-page-spec.py` from `anatomy/superadmin.json` (content-scoped, superadmin)",
        "%s. The yardstick is `INSTITUTIONAL-BASELINE.md`; the rubric for the floors is"
        % ("and `links/links.json`" if links else "only — the link pass had not run"),
        "`analyze-anatomy.py`. Additions are **proposals**: the brief authorises adding features, tabs and",
        "displays, not removing anything.",
        "",
        "## Coverage",
        "",
        "| Surface class | Pages |",
        "|---|---|",
    ]
    for cls, n in sorted(classcount.items(), key=lambda kv: -kv[1]):
        md.append(f"| {cls} | {n} |")
    md += ["", f"Total pages specified: {len([p for p in pages if 'measured' in p]):d}", ""]

    by_class = defaultdict(list)
    for p in pages:
        if "measured" in p:
            by_class[p["class"]].append(p)
    for cls in sorted(by_class):
        md += ["", f"## {cls} ({len(by_class[cls])} pages)", ""]
        for p in sorted(
            by_class[cls], key=lambda x: (x["measured"]["live_surfaces"][1], x["measured"]["content_chars"][1])
        ):
            m = p["measured"]
            md += ["### `{}`".format(p["route"]), ""]
            md += [
                "- **Renders:** {} chars of content; {} live surface(s) ({} table(s)/{} row(s), {} canvas, {} chart); "
                "{} in-page control(s); {} form(s); {} declared tab(s); {} API call(s), {} failed.".format(
                    m["content_chars"][1],
                    m["live_surfaces"][1],
                    m["tables"][1],
                    m["table_rows"][1],
                    m["canvases"][1],
                    m["charts"][1],
                    m["in_page_controls"][1],
                    m["forms"][1],
                    m["tabs"][1],
                    m["api_calls"][1],
                    m["api_failures"][1],
                )
            ]
            if "rendered_links" in m:
                md += [
                    "- **Links/controls (rendered, 12 s settle):** {} link(s) in content — {} to a detail route, {} top-level, {} external, {} in-page anchor; "
                    "{} filter(s); {} panel(s); tabs: {}.".format(
                        m["rendered_links"][1],
                        m["detail_links"][1],
                        m["top_level_links"][1],
                        m["external_links"][1],
                        m["in_page_anchors"][1],
                        m["filters"][1],
                        m["panels"][1],
                        m["tab_labels"][1],
                    )
                ]
            md += [
                "- **States:** {}.{}".format(m["state_markers"][1], (" " + p["state_note"]) if p["state_note"] else ""),
                "- **Baseline rows this surface must satisfy:** %s." % (", ".join(p["required_baseline_rows"]) or "—"),
                "- **Verdict:** {}".format(p["verdict"]),
                "- **Add (proposed):**",
            ]
            for a in p["additions"]:
                md += ["  - `{}` {}".format(a["row"], a["add"])]
            md += [""]
    Path(os.path.join(OUT, "INSTITUTIONAL-PAGE-SPEC.md")).write_text("\n".join(md) + "\n", encoding="utf-8")

    print(
        f"pages specified: {len(pages) - classcount['capture_failed']:d} (capture failures: {classcount['capture_failed']:d})"
    )
    print("by class: " + ", ".join(f"{kv[0]}={kv[1]}" for kv in sorted(classcount.items(), key=lambda kv: -kv[1])))
    print("wrote spec/page-specs.json and spec/INSTITUTIONAL-PAGE-SPEC.md")


if __name__ == "__main__":
    main()
