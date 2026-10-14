#!/usr/bin/env python3
"""
Classify every rendered content link against the authoritative route inventory.

Why this is a separate step: the in-browser heuristic in links.mjs decided
"drill-down" from the SHAPE of an href (more path segments than the current
route). On "/" every link has more segments than the route, so 32 plain
top-level links to /marketplace, /geopolitical, /status ... were reported as
drill-downs. Classification belongs against the real inventory in routes.tsv,
where /marketplace is simply another page, not a detail record.

Inputs:  links/links.json (raw all_links per page)  +  routes.tsv
Outputs: links/link-classification.json, and the counts printed per route.

Classes:
  detail-route   the href matches a route pattern that takes a parameter
                 (/positions/:id, /profile/:id) with a concrete id -- i.e. a
                 drill-down into one record
  known-route    the href is another page in the inventory
  alias-route    the href is one of the <Navigate> alias paths
  unknown-route  an app-internal href that is not in the inventory
  external / other-scheme / in-page-anchor / unparseable
"""
import json
import os
from pathlib import Path
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Defaults are the standing capture. An argv override exists because a
# re-measurement is a different artifact from the standing one — pointing the
# classifier at /tmp/links96.json must not require overwriting the evidence the
# repo already holds.
LINKS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "links", "links.json")
ROUTES = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "routes.tsv")
OUT = (
    sys.argv[3]
    if len(sys.argv) > 3
    else os.path.join(HERE, "links", "link-classification.json")
)


# routes.tsv columns: path, gated_key, element, src_line
ELEMENT_COLUMN = 2

_PARAM = re.compile(r":[A-Za-z_][A-Za-z0-9_]*")


def _detail_pattern(path: str) -> re.Pattern:
    """Compile an inventory path with parameters into a matching regex.

    `/positions/:id` must become `^/positions/[^/]+$`.

    The previous construction was
    `re.escape(path).replace(r"\\:", ":").replace(":", "[^/]+")`, which assumed
    `re.escape` escapes the colon. Since Python 3.7 it does not — it only escapes
    characters that are special to a regex — so the replacement split *after* the
    parameter name and every pattern came out as `^/positions/[^/]+id$` (same for
    `/alerting/fired/[^/]+eventId$`). No href could ever match, so
    "pages that link to a record detail route" was structurally 0: the number was
    an artifact of this line, not a reading of the platform. Split on the
    parameter token and escape only the literal segments.
    """
    literal = _PARAM.split(path)
    return re.compile("^" + "[^/]+".join(re.escape(part) for part in literal) + "$")


def self_test() -> None:
    """The instrument must be able to say yes before its zeros are believed."""
    ok = _detail_pattern("/profile/:id")
    assert ok.match("/profile/f2f1f9b0-d0aa-4443-ade2-1cc313004678"), ok.pattern
    assert not ok.match("/profile"), ok.pattern
    nested = _detail_pattern("/alerting/rules/:ruleId/incidents")
    assert nested.match("/alerting/rules/7/incidents"), nested.pattern
    assert not nested.match("/alerting/rules/incidents"), nested.pattern
    multi = _detail_pattern("/alerting/fired/:eventId")
    assert multi.match("/alerting/fired/evt-1"), multi.pattern


def inventory():
    known, aliases, detail_pat = set(), set(), []
    for i, ln in enumerate(Path(ROUTES).read_text(encoding="utf-8").splitlines()):
        if i == 0 or not ln.strip():
            continue
        f = ln.rstrip("\n").split("\t")
        path, element = f[0], (f[ELEMENT_COLUMN] if len(f) > ELEMENT_COLUMN else "")
        if "Navigate" in element:
            aliases.add(path)
        elif ":" in path:
            detail_pat.append(_detail_pattern(path))
        else:
            known.add(path)
    return known, aliases, detail_pat


def classify(href, base_origin, known, aliases, detail_pat):
    if not href:
        return "no-href"
    if href.startswith("#"):
        return "in-page-anchor"
    if re.match(r"^(mailto|tel|javascript):", href, re.I):
        return "other-scheme"
    if href.startswith("http"):
        return "external" if not href.startswith(base_origin) else "app-absolute"
    path = href.split("?")[0].split("#")[0]
    path = path.rstrip("/") or "/"
    if path in aliases:
        return "alias-route"
    for p in detail_pat:
        if p.match(path):
            return "detail-route"
    if path in known:
        return "known-route"
    return "unknown-route"


def main():
    self_test()
    d = json.loads(Path(LINKS).read_text(encoding="utf-8"))
    base = d.get("base", "http://127.0.0.1:8000")
    known, aliases, detail_pat = inventory()
    print(f'inventory: {len(known):d} routes, {len(aliases):d} aliases, {len(detail_pat):d} detail patterns')

    out, totals = [], {}
    for p in d["pages"]:
        links = p.get("all_links")
        if links is None:
            out.append({"route": p["route"], "error": "no all_links field (older capture)"})
            continue
        counts, dr, unknown = {}, [], []
        for l in links:
            c = classify(l.get("href"), base, known, aliases, detail_pat)
            counts[c] = counts.get(c, 0) + 1
            totals[c] = totals.get(c, 0) + 1
            if c == "detail-route":
                dr.append(l)
            if c == "unknown-route":
                unknown.append(l)
        out.append({"route": p["route"], "total": len(links), "counts": counts,
                    "detail_routes": dr, "unknown_routes": unknown})
    Path(OUT).write_text(
        json.dumps({"base": base, "pages": out, "totals": totals}, indent=1), encoding="utf-8"
    )

    print("\ntotals across all pages:", json.dumps(totals, indent=1))
    [r["route"] for r in out if "counts" in r and r["counts"].get("detail-route", 0) == 0]
    withdr = [(r["route"], r["detail_routes"]) for r in out if "counts" in r and r["counts"].get("detail-route", 0)]
    print(f"\npages that link to a record detail route: {len(withdr):d} of {len([r for r in out if 'counts' in r]):d}")
    for r, dr in withdr:
        print(f'   {r:<24s} {[x["href"] for x in dr][:6]}')
    unknown = [(r["route"], r["unknown_routes"]) for r in out if "counts" in r and r["counts"].get("unknown-route", 0)]
    print(f'\npages linking to an app-internal route not in the inventory: {len(unknown):d}')
    for r, u in unknown[:12]:
        print(f'   {r:<24s} {[x["href"] for x in u][:5]}')
    uniq = sorted({x["href"] for _, us in unknown for x in us})
    print("   distinct unknown hrefs:", uniq)
    return 0


if __name__ == "__main__":
    sys.exit(main())
