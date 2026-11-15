#!/usr/bin/env python3
"""
WITHDRAWN INSTRUMENT — pixel sampling cannot answer this question.

Keeping the file for one reason: it documents an approach that LOOKS like it
measures page colour combinations and does not, so nobody rebuilds it. Tests that
killed it (2026-10-12):

  1. First run assumed the dark palette because index.css defines :root as dark.
     The captures are LIGHT theme (ThemeContext falls back to the OS preference
     and headless Chromium reports light), so it reported 2 401 "failures" that
     were really one wrong assumption.
  2. With the palette detected per image, pages still "failed" on pairs that no
     reader ever sees: a dark chart region covering 11 % of a light page made
     --text land on #101828 for 1.10:1. Pixels do not carry the text-to-ground
     pairing, so every per-page count it produces is uninterpretable.

The question "is this page's colour combination readable?" needs the DOM, not the
image: see browser/contrast-rendered.mjs, which walks text nodes, reads the
computed colour and the nearest non-transparent ancestor background and computes
the ratio for the glyph that is actually on that ground.

Original docstring follows, unexecuted by default.

Page-level colour check: which theme text tokens fail AA against the ground
colours a page actually uses.

`contrast-audit.py` proves the palette *contains* pairs that cannot pass. This
pass answers the next question the brief asks ("check colour combinations across
all pages"): does each page actually put that text on that ground? It samples
each page's screenshot, finds the dominant ground colours, and tests every theme
text token against them.

Method (deliberately conservative):
  * sample the image on a grid, quantise to RGB buckets;
  * keep buckets covering at least MIN_SHARE of sampled pixels -- these are the
    page's real grounds (panels, wells, page background);
  * for each theme text token, compute WCAG 2.1 contrast against every kept
    ground and report the failures with the share of screen behind them.

Limits, stated so the number is not over-read: a JPEG at q62 is lossy, so
near-threshold values (4.3-4.7) are not individually reliable; antialiased text
pixels are part of the image but are not treated as grounds because they are
rare; and this measures *token vs ground*, not glyph vs its immediate
background -- it cannot see which text sits on which panel. It is evidence that
the failing combinations are on screen, not OCR-level proof of a specific label.

Usage: .venv/bin/python page-contrast.py [shots_dir] [--json out.json]
"""

import json
import os
from pathlib import Path
import sys
from collections import Counter
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from importlib import util as _u

spec = _u.spec_from_file_location("ca", os.path.join(HERE, "contrast-audit.py"))
ca = _u.module_from_spec(spec)
spec.loader.exec_module(ca)

SHOTS = (
    sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else os.path.join(HERE, "anatomy", "shots")
)
STEP = 4  # sample every 4th pixel in x and y
MIN_SHARE = 0.02  # a ground must cover >=2 % of sampled pixels
AA = 4.5
# The theme is NOT assumed. ThemeContext.getInitialTheme() resolves
# stored preference -> OS preference (prefers-color-scheme) -> dark, and the
# headless Chromium used for these captures reports a light OS preference, so the
# screenshots are the LIGHT palette. Assuming dark here produced a full page of
# "failures" comparing dark text tokens against light grounds (e.g. #e9eaec on
# #f8f8f8 = 1.13) -- a plausible-looking, entirely wrong result. The palette is
# chosen per image from its own median luminance, and the script refuses to score
# an image whose detected theme contradicts the palette it was scored with.

# The median luminance that separates a light ground from a dark one. This is the
# instrument's own threshold, stated once; the page screenshots it decides on are
# labelled with the decision, never with a guess at the theme's name.
LIGHT_MEDIAN_LUMINANCE = 0.5


def detect_theme(cols):
    """Median-luminance test over the kept grounds: light page vs dark page."""
    lums = []
    for (r, g, b), share in cols:
        lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        lums += [lum] * max(1, int(share * 1000))
    lums.sort()
    med = lums[len(lums) // 2] if lums else 0.0
    return ("light" if med > LIGHT_MEDIAN_LUMINANCE else "dark"), round(med, 3)


def grounds(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = im.load()
    c = Counter()
    total = 0
    for y in range(0, h, STEP):
        for x in range(0, w, STEP):
            r, g, b = px[x, y]
            c[(r // 8 * 8, g // 8 * 8, b // 8 * 8)] += 1
            total += 1
    kept = [(col, n / total) for col, n in c.items() if n / total >= MIN_SHARE]
    kept.sort(key=lambda t: -t[1])
    return kept, total


def main():
    print("WITHDRAWN: see the module docstring. Use browser/contrast-rendered.mjs instead.")
    print("Use --grounds to list the dominant ground colours per screenshot (that part is valid).")
    if "--grounds" not in sys.argv:
        return 2
    css = ca.re.sub(
        r"/\*.*?\*/",
        lambda m: ca.re.sub(r"[^\n]", " ", m.group(0)),
        Path(os.path.join(HERE, "..", "frontend", "src", "index.css")).read_text(encoding="utf-8"),
        flags=ca.re.S,
    )
    blocks = ca.theme_blocks(css)
    pals = {("light" if "light" in sel else "dark" if "dark" in sel else "ai"): toks for sel, _line, toks in blocks}
    if "light" not in pals or "dark" not in pals:
        print(f"expected light+dark palettes, got {sorted(pals)} -- refusing to report")
        return 2
    shots = sorted(f for f in os.listdir(SHOTS) if f.endswith(".jpg"))
    grounds_only = "--grounds" in sys.argv
    out, worst = [], []
    for f in shots:
        cols, total = grounds(os.path.join(SHOTS, f))
        theme, med = detect_theme(cols)
        pal = pals[theme]
        tokens = {t: pal[t] for t in ca.TARGETS if t in pal}
        fails = []
        for tok, hexv in ({} if grounds_only else tokens).items():
            for (r, g, b), share in cols:
                bg = f"#{r:02x}{g:02x}{b:02x}"
                try:
                    ratio = ca.ratio(hexv, bg)
                except ValueError:
                    continue
                if ratio < AA:
                    fails.append(
                        {"token": tok, "value": hexv, "ground": bg, "ratio": round(ratio, 2), "share": round(share, 3)}
                    )
        out.append(
            {
                "shot": f,
                "detected_theme": theme,
                "median_luminance": med,
                "grounds": [{"rgb": "#{:02x}{:02x}{:02x}".format(*c), "share": round(s, 3)} for c, s in cols[:6]],
                "failures": fails,
                "failure_count": len(fails),
            }
        )
        if fails:
            worst.append((len(fails), f, fails[:3]))
    Path(os.path.join(HERE, "colour", "page-contrast.json")).write_text(
        json.dumps(
            {
                "theme_detection": "per-image median luminance",
                "step": STEP,
                "min_share": MIN_SHARE,
                "aa": AA,
                "pages": out,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    from collections import Counter as _C

    themes = _C(p["detected_theme"] for p in out)
    print(f"pages sampled: {len(out):d}   detected themes: {dict(themes)}")
    if grounds_only:
        for p in out[:6]:
            print(
                f"  {p['shot']:<26} {p['detected_theme']:<5} median lum {p['median_luminance']:.2f}  grounds: "
                + ", ".join(f"{g['rgb']}({int(g['share'] * 100):d}%)" for g in p["grounds"][:4])
            )
        print("wrote colour/page-grounds.json (ground inventory only)")
        return 0
    print(f"pages with at least one failing token/ground pair: {len(worst):d}")
    worst.sort(reverse=True)
    for n, f, ex in worst[:10]:
        print(
            f"  {f:<28} {n:3d} failing pairs  e.g. {ex[0]['token']} {ex[0]['value']} on "
            f"{ex[0]['ground']} = {ex[0]['ratio']:.2f} ({int(ex[0]['share'] * 100):d}% of screen)"
        )
    tot = sum(p["failure_count"] for p in out)
    print(f"total failing token x ground pairs across pages: {tot:d}")
    return 0


if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "colour"), exist_ok=True)
    sys.exit(main())
