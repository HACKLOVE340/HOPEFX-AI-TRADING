"""Measure the owner page's globe land data against Natural Earth 1:10m, and candidates from the Hub.

Part "globe" of docs/ai/presence/HF_ENHANCEMENTS_BY_PART.md. The page draws land from its embedded
`land-data` block: Natural Earth 1:110m via world-atlas, simplified to about 0.8 degrees, stored as
rings of half-degree integers ([lon*2, lat*2, ...]). Candidates are Natural Earth land layers from the Hub
dataset `yuiseki/natural-earth` (public domain), each simplified to a tolerance and encoded in the page's
own format. Metric, fixed before fetching: IoU of the land mask against 1:10m on a 2048x1024
equirectangular grid (whole globe, and the band |lat| <= 60), plus the encoded size in bytes.

    python -I globe_land_eval.py --pinned <owner page .html> --cache <dir> --out <json>

The pinned files are fetched into --cache (never committed) and verified by sha256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
from pathlib import Path

REPO = "yuiseki/natural-earth"
REV = "efdd0668c57c"  # pragma: allowlist secret (a commit id)
PINS = {  # path -> sha256 (Hub LFS object ids, read 2026-12-01)
    "parquet/v5.1.2/110m_physical/ne_110m_land.parquet": "193cbb273ab2b3c4e21d2de66e669bc45f0f753fdb02553cec2bcc02f6bbac0b",  # pragma: allowlist secret
    "parquet/v5.1.2/50m_physical/ne_50m_land.parquet": "53cc63aab1a6f6cb5c66cc5a688e3733d0ee94f9689b894f973a6cf6a2480395",  # pragma: allowlist secret
    "parquet/v5.1.2/10m_physical/ne_10m_land.parquet": "f3efd1407623919e2594f8f37e21a6b9c59232791956ed5b32871a97176b5a35",  # pragma: allowlist secret
}
W, H = 2048, 1024
MIN_RING_POINTS = 3  # a polygon needs three vertices
MIN_RING_INTS = 6  # three vertices, two integers each
HALF_TURN = 180  # degrees of longitude: a larger step between vertices crosses the antimeridian
PAGE_SCALE = 2  # the page stores half-degree integers


def fetch(cache: Path) -> dict[str, Path]:
    cache.mkdir(parents=True, exist_ok=True)
    out = {}
    for path, sha in PINS.items():
        dest = cache / Path(path).name
        if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != sha:
            url = f"https://huggingface.co/datasets/{REPO}/resolve/main/{path}"
            with urllib.request.urlopen(url, timeout=120) as r:  # nosec B310 - pinned by sha256 below
                body = r.read()
            if hashlib.sha256(body).hexdigest() != sha:
                raise SystemExit(f"{path}: sha256 does not match the pin")
            dest.write_bytes(body)
        out[path] = dest
    return out


def load_polys(parquet: Path):
    import pyarrow.parquet as pq
    from shapely import wkb

    t = pq.read_table(parquet)
    col = next(c for c in t.column_names if c.lower() in ("geometry", "geom", "wkb_geometry"))
    return [wkb.loads(g) for g in t.column(col).to_pylist() if g]


def rings_of(geom):
    if geom.geom_type == "Polygon":
        return [list(geom.exterior.coords), *[list(i.coords) for i in geom.interiors]]
    if geom.geom_type == "MultiPolygon":
        return [r for g in geom.geoms for r in rings_of(g)]
    return []


def raster(rings, page_style: bool = False):
    """Fill rings (lon, lat) on the equirectangular grid; returns a boolean array.

    ``page_style`` renders as the page's landTexture() does (m26_geo.js): each ring is its own canvas path,
    filled and unioned, so a ring whose vertices jump across the antimeridian paints a horizontal stripe,
    exactly as on the page. Otherwise rings are combined even-odd (correct for the 1:10m reference, which has
    no antimeridian jumps and whose interior rings are holes).
    """
    import numpy as np
    from PIL import Image, ImageDraw

    acc = np.zeros((H, W), dtype=bool)
    for ring in rings:
        if len(ring) < MIN_RING_POINTS:
            continue
        pts = [((lon + 180) / 360 * W, (90 - lat) / 180 * H) for lon, lat in ring]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, y0 = max(0, int(min(xs)) - 1), max(0, int(min(ys)) - 1)
        x1, y1 = min(W, int(max(xs)) + 2), min(H, int(max(ys)) + 2)
        if x1 <= x0 or y1 <= y0:
            continue
        mask = Image.new("1", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in pts], fill=1)
        if page_style:
            acc[y0:y1, x0:x1] |= np.array(mask, dtype=bool)
        else:
            acc[y0:y1, x0:x1] ^= np.array(mask, dtype=bool)
    return acc


def iou(a, b, band: bool) -> float:
    import numpy as np

    x = np.array(a, dtype=bool)
    y = np.array(b, dtype=bool)
    if band:
        lo, hi = int((90 - 60) / 180 * H), int((90 + 60) / 180 * H)
        x, y = x[lo:hi], y[lo:hi]
    return float((x & y).sum() / max(1, (x | y).sum()))


def encode(rings, scale: int = 2) -> str:
    """The page's land-data format: rings of integers [lon*scale, lat*scale, ...] (the page uses scale 2)."""
    out = []
    for ring in rings:
        flat = []
        prev = None
        for lon, lat in ring:
            p = (round(lon * scale), round(lat * scale))
            if p != prev:
                flat += list(p)
                prev = p
        if len(flat) >= MIN_RING_INTS:
            out.append(flat)
    return json.dumps(out, separators=(",", ":"))


def page_rings(pinned: str):
    block = re.search(r'<script type="text/plain" id="land-data">(.*?)</script>', pinned, re.S).group(1)
    return [[(r[i] / 2, r[i + 1] / 2) for i in range(0, len(r), 2)] for r in json.loads(block)], len(block)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pinned", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    files = fetch(a.cache)
    ref_rings = [r for g in load_polys(files["parquet/v5.1.2/10m_physical/ne_10m_land.parquet"]) for r in rings_of(g)]
    ref = raster(ref_rings)
    rows = []
    base, base_bytes = page_rings(a.pinned.read_text(encoding="utf-8"))
    for name, rings, size in [("page as built (1:110m, ~0.8 deg, half-degree grid)", base, base_bytes)]:
        m = raster(rings, page_style=True)
        jumps = sum(1 for r in rings for i in range(len(r)) if abs(r[i][0] - r[(i + 1) % len(r)][0]) > HALF_TURN)
        rows.append(
            {
                "candidate": name,
                "iou_globe": round(iou(m, ref, False), 4),
                "iou_lat60": round(iou(m, ref, True), 4),
                "bytes": size,
                "rings": len(rings),
                "antimeridian_jumps": jumps,
            }
        )
    plan = [
        ("parquet/v5.1.2/110m_physical/ne_110m_land.parquet", 0.0, 2),
        ("parquet/v5.1.2/50m_physical/ne_50m_land.parquet", 0.25, 2),
        ("parquet/v5.1.2/50m_physical/ne_50m_land.parquet", 0.5, 2),
        ("parquet/v5.1.2/110m_physical/ne_110m_land.parquet", 0.0, 10),
        ("parquet/v5.1.2/50m_physical/ne_50m_land.parquet", 0.1, 10),
        ("parquet/v5.1.2/50m_physical/ne_50m_land.parquet", 0.2, 10),
    ]
    cache_polys: dict[str, list] = {}
    for path, tol, scale in plan:
        polys = cache_polys.setdefault(path, load_polys(files[path]))
        rings = [r for g in polys for r in rings_of(g.simplify(tol, preserve_topology=True) if tol else g)]
        enc = encode(rings, scale)
        dec = [[(r[i] / scale, r[i + 1] / scale) for i in range(0, len(r), 2)] for r in json.loads(enc)]
        m = raster(dec, page_style=True)
        grid = (
            "half-degree grid (the page's format)"
            if scale == PAGE_SCALE
            else f"1/{scale}-degree grid (needs one decode seam)"
        )
        jumps = sum(1 for r in dec for i in range(len(r)) if abs(r[i][0] - r[(i + 1) % len(r)][0]) > HALF_TURN)
        rows.append(
            {
                "candidate": f"{Path(path).stem}, simplified {tol} deg, {grid}",
                "iou_globe": round(iou(m, ref, False), 4),
                "iou_lat60": round(iou(m, ref, True), 4),
                "bytes": len(enc),
                "rings": len(dec),
                "antimeridian_jumps": jumps,
            }
        )
    report = {"reference": "ne_10m_land (Natural Earth 5.1.2, public domain) via " + REPO, "grid": [W, H], "rows": rows}
    a.out.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
