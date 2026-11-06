#!/usr/bin/env python3
"""Read a rendered-contrast census and say what it means, without opening a browser.

`browser/contrast-rendered.mjs` writes one JSON per pass. That file is the evidence, but
it is 96 page records with a dozen counters each, and the questions asked of it repeat
every time:

  * did every route in `routes.txt` get measured? (a row missing from a census is not a
    clean row — check the count against the route list before reading "0 live" as coverage)
  * how many rows carry a live failure, and what is the worst ratio in each?
  * what did this pass change against the previous one — coverage, or a failure?
  * which counters are *exemptions* rather than passes (`disabled` elements are measured
    and excluded by rule; `animating` is informational, and v2 pins those elements to
    their worst frame rather than skipping them)

Usage:
    python3 summarise_census.py /tmp/light97i.json
    python3 summarise_census.py /tmp/light97i.json --against /tmp/light97h.json
    python3 summarise_census.py /tmp/dark97i.json --routes ../browser/routes.txt --fail-on-live

Exit 1 when --fail-on-live is given and a row is live, or when the census is short of the
route list; 2 when the file is not a finished pass (no `finishedAt`).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys


def load(path: str) -> dict:
    data = json.loads(pathlib.Path(path).read_text())
    if not isinstance(data, dict) or "pages" not in data:
        raise SystemExit(f"{path}: not a census artifact (no `pages`)")
    return data


def worst_in(row: dict) -> tuple[float, list[str]]:
    """Lowest ratio in the row, with the examples that carry it."""
    examples = row.get("examples") or []
    pairs = []
    for e in examples:
        r = e.get("ratio")
        if isinstance(r, (int, float)):
            pairs.append((float(r), f"{e.get('tag') or '?'} {e.get('text')!r} {e.get('ratio')}"))
    low = row.get("below_all") or row.get("below") or []
    for b in low:
        r = b.get("ratio") if isinstance(b, dict) else None
        if isinstance(r, (int, float)):
            pairs.append((float(r), f"{b.get('tag') or '?'} {b.get('text')!r} {r}"))
    if not pairs:
        return (float("inf"), [])
    pairs.sort(key=lambda p: p[0])
    return (pairs[0][0], [p[1] for p in pairs[:3]])


def describe(data: dict, routes: list[str] | None = None) -> dict:
    pages = data["pages"]
    live = [p for p in pages if p.get("below_live")]
    measured = [p for p in pages if "measured" in p]
    missing = [p["route"] for p in pages if "measured" not in p]
    skipped = [p["route"] for p in pages if p.get("skipped") and "measured" not in p]
    anim = sum((p.get("skipped") or {}).get("animating", 0) for p in pages)
    exempt = sum(p.get("below_disabled_exempt") or 0 for p in pages)
    report = {
        "theme": data.get("forced_theme"),
        "worst_frame": bool(data.get("worst_frame")),
        "settle_ms": data.get("settle_ms"),
        "finished": bool(data.get("finishedAt")),
        "entries": len(pages),
        "measured_rows": len(measured),
        "elements": sum(p.get("measured") or 0 for p in pages),
        "live_rows": len(live),
        "live": [(p["route"], p.get("below_live"), *worst_in(p)) for p in live],
        "exempt": exempt,
        "animating": anim,
        "unresolved": sum(p.get("below_over_image_unresolved") or 0 for p in pages),
        "unmeasured": missing,
        "skipped": skipped,
        "route_list": routes,
    }
    return report


def print_report(r: dict, against: dict | None = None) -> int:
    rc = 0
    print(f"theme={r['theme']}  worst_frame={r['worst_frame']}  settle={r['settle_ms']}ms  finished={r['finished']}")
    print(f"rows {r['measured_rows']}/{r['entries']} measured · {r['elements']} elements · "
          f"{r['live_rows']} live · {r['exempt']} disabled-exempt · {r['animating']} animating (pinned) · "
          f"{r['unresolved']} unresolved-by-method")
    if r["route_list"] is not None:
        want = len(r["route_list"])
        if r["measured_rows"] < want:
            rc = 1
            print(f"  SHORT: {want} routes in the list, {r['measured_rows']} measured — a missing row is not a clean row")
        else:
            print(f"  coverage: all {want} routes measured")
    for route, n, low, ex in r["live"]:
        print(f"  LIVE {route}: {n} element(s), worst {low:.2f}")
        for line in ex:
            print(f"        {line}")
        rc = 1
    if r["unmeasured"]:
        print(f"  without a measurement: {', '.join(r['unmeasured'])}")

    if against:
        prev_pages = {p["route"]: p for p in against["pages"]}
        cur_pages = {p["route"]: p for p in (r.get("_pages") or [])}
        if cur_pages:
            gained = [rt for rt, p in cur_pages.items()
                      if "measured" in p and "measured" not in prev_pages.get(rt, {})]
            lost = [rt for rt, p in cur_pages.items()
                    if "measured" not in p and "measured" in prev_pages.get(rt, {})]
            was_live = {rt for rt, p in prev_pages.items() if p.get("below_live")}
            now_live = {rt for rt, p in cur_pages.items() if p.get("below_live")}
            if gained:
                print(f"  newly measured vs {against.get('forced_theme')} pass: {', '.join(sorted(gained))}")
            if lost:
                print(f"  lost its measurement: {', '.join(sorted(lost))}")
                rc = 1
            if now_live - was_live:
                print(f"  NEW live rows: {', '.join(sorted(now_live - was_live))}")
            if was_live - now_live:
                print(f"  resolved since: {', '.join(sorted(was_live - now_live))}")
            d_el = r["elements"] - sum(p.get("measured") or 0 for p in against["pages"])
            print(f"  elements {d_el:+d} vs the {against.get('forced_theme')} pass")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("census")
    ap.add_argument("--against", help="an earlier census, to diff route coverage and live rows")
    ap.add_argument("--routes", help="routes.txt this pass should cover")
    ap.add_argument("--fail-on-live", action="store_true", help="exit 1 if any row is live")
    args = ap.parse_args()

    data = load(args.census)
    report = describe(data)
    report["_pages"] = data["pages"]
    if not report["finished"]:
        print(f"{args.census}: no `finishedAt` — a running census is not evidence")
        return 2
    if args.routes:
        report["route_list"] = [l.strip() for l in pathlib.Path(args.routes).read_text().splitlines()
                                if l.strip() and not l.startswith("#")]
    rc = print_report(report, load(args.against) if args.against else None)
    return rc if args.fail_on_live else (rc if rc == 1 and report["unmeasured"] else 0)


if __name__ == "__main__":
    sys.exit(main())
