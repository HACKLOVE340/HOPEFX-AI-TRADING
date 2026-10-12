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
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
LINKS = os.path.join(HERE, "links", "links.json")
ROUTES = os.path.join(HERE, "routes.tsv")
OUT = os.path.join(HERE, "links", "link-classification.json")


def inventory():
    known, aliases, detail_pat = set(), set(), []
    for i, ln in enumerate(open(ROUTES, encoding="utf-8")):
        if i == 0 or not ln.strip():
            continue
        f = ln.rstrip("\n").split("\t")
        path, element = f[0], (f[2] if len(f) > 2 else "")
        if "Navigate" in element:
            aliases.add(path)
        elif ":" in path:
            # /positions/:id  ->  ^/positions/[^/]+$
            detail_pat.append(re.compile("^" + re.escape(path).replace(r"\:", ":").replace(":", "[^/]+") + "$"))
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
    d = json.load(open(LINKS, encoding="utf-8"))
    base = d.get("base", "http://127.0.0.1:8000")
    known, aliases, detail_pat = inventory()
    print("inventory: %d routes, %d aliases, %d detail patterns" % (len(known), len(aliases), len(detail_pat)))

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
    json.dump({"base": base, "pages": out, "totals": totals}, open(OUT, "w"), indent=1)

    print("\ntotals across all pages:", json.dumps(totals, indent=1))
    zero = [r["route"] for r in out if "counts" in r and r["counts"].get("detail-route", 0) == 0]
    withdr = [(r["route"], r["detail_routes"]) for r in out if "counts" in r and r["counts"].get("detail-route", 0)]
    print("\npages that link to a record detail route: %d of %d" % (len(withdr), len([r for r in out if 'counts' in r])))
    for r, dr in withdr:
        print("   %-24s %s" % (r, [x["href"] for x in dr][:6]))
    unknown = [(r["route"], r["unknown_routes"]) for r in out if "counts" in r and r["counts"].get("unknown-route", 0)]
    print("\npages linking to an app-internal route not in the inventory: %d" % len(unknown))
    for r, u in unknown[:12]:
        print("   %-24s %s" % (r, [x["href"] for x in u][:5]))
    uniq = sorted({x["href"] for _, us in unknown for x in us})
    print("   distinct unknown hrefs:", uniq)
    return 0


if __name__ == "__main__":
    sys.exit(main())
