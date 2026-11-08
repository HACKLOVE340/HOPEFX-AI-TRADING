#!/usr/bin/env python3
"""
Settle the ground colour from the painted pixels, not from computed styles.

Why: computed-style background resolution cannot see a background painted by a
DESCENDANT layer (the Buy button's green sits on a child span), a gradient, or
canvas pixels. On /terminal it called a white-on-green Buy button 1.12:1. The DOM
supplies the text-to-ground PAIRING (which element has which text colour, and
where it is); the screenshot supplies the GROUND it was painted on.

Method: for each below-floor element the probe recorded, sample the page
screenshot inside the element's rect, take the modal colour (the background
dominates a text box), and recompute the ratio against the element's computed
foreground. Then classify:
  confirmed      sampled ground is close to the computed ground, still below floor
  resolved       sampling shows a different ground whose ratio passes the floor
                 (a false positive of the computed-style method)
  indistinguishable foreground and ground are within 25 levels in each channel --
                 text is genuinely not readable there
  out-of-range   the rect maps outside the image (scale/scroll mismatch); dropped

Usage: .venv/bin/python sample-ground.py <contrast.json> <shots_dir>
"""

import json
import os
import sys
from collections import Counter
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))


# WCAG 2.1 relative-luminance transfer function, same breakpoint as contrast-audit.py.
SRGB_LINEAR_CUTOFF = 0.04045
# A rect thinner than this cannot be sampled: the modal colour of a two-pixel box is
# noise, not a ground.
MIN_SAMPLABLE_PX = 2
# A sampled ground within this many levels (0-255) of the computed one confirms the
# computed-style failure; a foreground within 25 levels of its ground is text nobody
# can read whatever the ratio says. Both are the method's stated tolerances.
NEAR_GROUND_LEVELS = 24
INDISTINGUISHABLE_LEVELS = 25


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def lin(c):
    c /= 255
    return c / 12.92 if c <= SRGB_LINEAR_CUTOFF else ((c + 0.055) / 1.055) ** 2.4


def lum(rgb):
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def ratio(a, b):
    l1, l2 = lum(a), lum(b)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def main():
    # The default input used to be /tmp/c6q.json: a file that exists on no machine
    # after a reset, is named after nothing, and made this instrument unrunnable
    # from the repository alone. The capture it wants is the one the committed
    # browser probe writes, so that is the default, and a missing capture is named
    # rather than raised as a FileNotFoundError nobody can act on.
    args = sys.argv[1:]
    src = args[0] if args else os.path.join(HERE, "colour", "contrast-rendered.json")
    shots = args[1] if len(args) > 1 else os.path.join(HERE, "colour", "shots")
    if not os.path.exists(src):
        print(f"no capture at {src} — run browser/contrast-rendered.mjs, or pass a capture as the first argument")
        return 2
    with open(src, encoding="utf-8") as fh:
        d = json.load(fh)
    out = []
    for p in d["pages"]:
        if not p.get("below_all"):
            continue
        shot = os.path.join(shots, p.get("screenshot") or "")
        if not os.path.exists(shot):
            print("  (no screenshot for {})".format(p["route"]))
            continue
        im = Image.open(shot).convert("RGB")
        W, H = im.size
        px = im.load()
        cls = Counter()
        rows = []
        for e in p["below_all"]:
            r = e.get("rect")
            if not r:
                continue
            x, y, w, h = r["x"], r["y"], r["w"], r["h"]
            if x < 0 or y < 0 or x + w > W or y + h > H or w < MIN_SAMPLABLE_PX or h < MIN_SAMPLABLE_PX:
                cls["out-of-range"] += 1
                continue
            c = Counter()
            step = max(1, min(w, h) // 8)
            for yy in range(y + 1, y + h - 1, step):
                for xx in range(x + 1, x + w - 1, step):
                    cr, cg, cb = px[xx, yy]
                    c[(cr // 8 * 8, cg // 8 * 8, cb // 8 * 8)] += 1
            if not c:
                continue
            ground = c.most_common(1)[0][0]
            fg = hex_to_rgb(e["fg"])
            sampled = ratio(fg, ground)
            floor = e.get("floor", 4.5)
            computed_bg = hex_to_rgb(e["bg"])
            near = all(abs(ground[i] - computed_bg[i]) <= NEAR_GROUND_LEVELS for i in range(3))
            within = all(abs(fg[i] - ground[i]) <= INDISTINGUISHABLE_LEVELS for i in range(3))
            if within:
                verdict = "indistinguishable"
            elif sampled >= floor:
                verdict = "resolved"  # computed-style false positive
            elif near or sampled < floor:
                verdict = "confirmed"
            cls[verdict] += 1
            rows.append(
                {
                    "text": e.get("text"),
                    "fg": e["fg"],
                    "computed_bg": e["bg"],
                    "sampled_ground": "#{:02x}{:02x}{:02x}".format(*ground),
                    "computed_ratio": e["ratio"],
                    "sampled_ratio": round(sampled, 2),
                    "verdict": verdict,
                }
            )
        out.append({"route": p["route"], "counts": dict(cls), "rows": rows})
        tot = sum(cls.values())
        print(
            f"  {p['route']:<14} {tot:3d} checked | confirmed {cls['confirmed']:3d} | "
            f"resolved {cls['resolved']:3d} | indistinguishable {cls['indistinguishable']:3d} | "
            f"out-of-range {cls['out-of-range']:2d}"
        )
    with open(os.path.join(HERE, "colour", "ground-sampling.json"), "w", encoding="utf-8") as fh:
        json.dump({"pages": out}, fh, indent=1)
    tc = sum(sum(v for k, v in p["counts"].items() if k == "confirmed") for p in out)
    tr = sum(sum(v for k, v in p["counts"].items() if k == "resolved") for p in out)
    ti = sum(sum(v for k, v in p["counts"].items() if k == "indistinguishable") for p in out)
    print(f"\nTOTAL confirmed {tc:d} | resolved-as-passing {tr:d} | indistinguishable {ti:d}")
    print("wrote colour/ground-sampling.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
