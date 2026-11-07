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
  api-route      the href names a real endpoint of this deployment (matched
                 against api-inventory.json, the 1100 paths read from the live
                 /openapi.json). Pages link these on purpose to hand the reader
                 the raw JSON -- "JSON API" on /status, "Raw data:
                 /api/performance/public" on /performance. They are not pages,
                 but they resolve, so they are not unknown routes either.
  unknown-route  an app-internal href that is neither a page nor an endpoint:
                 the app points at something that does not exist
  external / other-scheme / in-page-anchor / unparseable
"""

# ruff: noqa: PLR2004 — dated audit artefact, kept byte-faithful to what ran:
# PLR2004 are measurement thresholds and scratch paths recorded as-is,
# not patterns to copy; structural findings are fixed in place.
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
OUT = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "links", "link-classification.json")


# routes.tsv columns: path, gated_key, element, src_line
ELEMENT_COLUMN = 2

# The deployment's own endpoint list, so a deliberate link to raw JSON is not
# filed as an unknown route. Optional: without the file, api-route is simply
# never produced (and no href is misclassified as a page).
API_INVENTORY = os.path.join(HERE, "api-inventory.json")

_PARAM = re.compile(r":[A-Za-z_][A-Za-z0-9_]*")
_BRACE_PARAM = re.compile(r"\{[^/{}]+\}")


def _param_pattern(path: str, token: re.Pattern) -> re.Pattern:
    """Compile a parameterised path into a matching regex.

    `/positions/:id` (router source) and `/api/accounts/teams/{team_id}` (OpenAPI)
    both become `^/positions/[^/]+$` / `^/api/accounts/teams/[^/]+$`.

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
    literal = token.split(path)
    return re.compile("^" + "[^/]+".join(re.escape(part) for part in literal) + "$")


def _detail_pattern(path: str) -> re.Pattern:
    return _param_pattern(path, _PARAM)


def api_inventory():
    """(static paths, parameterised patterns) for this deployment's endpoints."""
    try:
        d = json.loads(Path(API_INVENTORY).read_text(encoding="utf-8"))
    except OSError:
        return set(), []
    paths = d.get("paths", []) if isinstance(d, dict) else list(d)
    static, pat = set(), []
    for p in paths:
        if not isinstance(p, str):
            continue
        norm = p.rstrip("/") or "/"
        if _BRACE_PARAM.search(p):
            pat.append(_param_pattern(norm, _BRACE_PARAM))
        else:
            static.add(norm)
    return static, pat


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

    # api-route: a real endpoint resolves, a fabricated one still reports unknown
    api_static, api_pat = {"/api/status/json"}, [_param_pattern("/api/orders/{id}", _BRACE_PARAM)]
    assert api_pat[0].match("/api/orders/7d844975-9129-45ba-962a-4105cc2c7906"), api_pat[0].pattern
    assert not api_pat[0].match("/api/orders"), api_pat[0].pattern
    args = (set(), set(), [])
    assert classify("/api/status/json", "http://x", *args, api_static, api_pat) == "api-route"
    assert classify("/api/orders/9", "http://x", *args, api_static, api_pat) == "api-route"
    assert classify("/api/no-such-endpoint", "http://x", *args, api_static, api_pat) == "unknown-route"
    assert classify("/ai-operations", "http://x", *args, api_static, api_pat) == "unknown-route"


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


def classify(href, base_origin, known, aliases, detail_pat, api_static=frozenset(), api_pat=()):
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
    if path in api_static or any(p.match(path) for p in api_pat):
        return "api-route"
    return "unknown-route"


def main():
    self_test()
    d = json.loads(Path(LINKS).read_text(encoding="utf-8"))
    base = d.get("base", "http://127.0.0.1:8000")
    known, aliases, detail_pat = inventory()
    api_static, api_pat = api_inventory()
    print(f"inventory: {len(known):d} routes, {len(aliases):d} aliases, {len(detail_pat):d} detail patterns")
    print(f"api inventory: {len(api_static):d} endpoints, {len(api_pat):d} parameterised patterns")

    out, totals = [], {}
    for p in d["pages"]:
        links = p.get("all_links")
        if links is None:
            out.append({"route": p["route"], "error": "no all_links field (older capture)"})
            continue
        counts, dr, unknown = {}, [], []
        for l in links:
            c = classify(l.get("href"), base, known, aliases, detail_pat, api_static, api_pat)
            counts[c] = counts.get(c, 0) + 1
            totals[c] = totals.get(c, 0) + 1
            if c == "detail-route":
                dr.append(l)
            if c == "unknown-route":
                unknown.append(l)
        out.append(
            {"route": p["route"], "total": len(links), "counts": counts, "detail_routes": dr, "unknown_routes": unknown}
        )
    Path(OUT).write_text(json.dumps({"base": base, "pages": out, "totals": totals}, indent=1), encoding="utf-8")

    print("\ntotals across all pages:", json.dumps(totals, indent=1))
    [r["route"] for r in out if "counts" in r and r["counts"].get("detail-route", 0) == 0]
    withdr = [(r["route"], r["detail_routes"]) for r in out if "counts" in r and r["counts"].get("detail-route", 0)]
    print(f"\npages that link to a record detail route: {len(withdr):d} of {len([r for r in out if 'counts' in r]):d}")
    for r, dr in withdr:
        print(f"   {r:<24s} {[x['href'] for x in dr][:6]}")
    api = [(r["route"], r["counts"]["api-route"]) for r in out if "counts" in r and r["counts"].get("api-route", 0)]
    print(f"\npages linking to a raw endpoint of this deployment (api-route): {len(api):d}")
    for r, n in api[:12]:
        print(f"   {r:<24s} {n}")
    unknown = [(r["route"], r["unknown_routes"]) for r in out if "counts" in r and r["counts"].get("unknown-route", 0)]
    print(f"\npages linking to an app-internal route not in the inventory: {len(unknown):d}")
    for r, u in unknown[:12]:
        print(f"   {r:<24s} {[x['href'] for x in u][:5]}")
    uniq = sorted({x["href"] for _, us in unknown for x in us})
    print("   distinct unknown hrefs:", uniq)
    return 0


if __name__ == "__main__":
    sys.exit(main())
