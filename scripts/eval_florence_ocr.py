#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""rapidocr (incumbent) vs Florence-2-base <OCR> on the same synthetic text images.

40 strings from a seeded generator (seed 20261130): a symbol, a price with two
decimals and one platform word (e.g. "XAUUSD 2415.30 stop"), rendered black on
white in DejaVuSans 38 px on 520x110, as the 2026-11-09 OCR evidence did.
Score: exact match after whitespace normalisation, and character recall
(longest-common-subsequence over the reference). Both models see the same pixels.
Synthetic and clean: it measures reading of rendered platform text, not photos.

Rule, fixed before running: register Florence-2 OCR as an ADDITIONAL provider,
ahead of rapidocr, only if its exact-match rate beats rapidocr's by >= 0.10 AND
its median latency is <= 3.0 s. rapidocr stays registered either way.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from ai.perception import florence

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "florence-ocr-eval-2026-11-30.json"
SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "XAGUSD")
WORDS = ("stop", "limit", "buy", "sell", "risk", "margin", "equity", "drawdown")


def strings(n: int = 40) -> list[str]:
    rnd = random.Random(20261130)
    return [f"{rnd.choice(SYMBOLS)} {rnd.uniform(1, 3000):.2f} {rnd.choice(WORDS)}" for _ in range(n)]


def render(text: str) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (520, 110), "white")
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 38)
    ImageDraw.Draw(img).text((12, 32), text, fill="black", font=font)
    return np.asarray(img, dtype=np.uint8)


def norm(s: str) -> str:
    return " ".join((s or "").split())


def lcs(a: str, b: str) -> int:
    prev = [0] * (len(b) + 1)
    for ca in a:
        cur = [0]
        for j, cb in enumerate(b):
            cur.append(prev[j] + 1 if ca == cb else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def main() -> int:
    from rapidocr_onnxruntime import RapidOCR

    texts = strings()
    rapid = RapidOCR()
    flo = florence.TransformersFlorence()
    res = {"rapidocr": {"hits": 0, "chars": 0, "lat": [], "examples": []},
           "florence2_ocr": {"hits": 0, "chars": 0, "lat": [], "examples": []}}  # fmt: skip
    total_chars = sum(len(t) for t in texts)
    for t in texts:
        img = render(t)
        for name in res:
            t0 = time.perf_counter()
            if name == "rapidocr":
                out, _ = rapid(img[:, :, ::-1])
                got = " ".join(str(r[1]) for r in sorted(out or [], key=lambda r: min(p[0] for p in r[0])))
            else:
                got = flo.ocr(img)
            res[name]["lat"].append(time.perf_counter() - t0)
            res[name]["hits"] += norm(got) == norm(t)
            res[name]["chars"] += lcs(norm(t), norm(got))
            if norm(got) != norm(t) and len(res[name]["examples"]) < 5:
                res[name]["examples"].append({"truth": t, "read": got})
    summary = {
        k: {"exact_match": round(v["hits"] / len(texts), 3), "char_recall": round(v["chars"] / total_chars, 3),
            "median_latency_s": round(statistics.median(v["lat"]), 3), "misreads": v["examples"]}
        for k, v in res.items()
    }  # fmt: skip
    adopt = (summary["florence2_ocr"]["exact_match"] - summary["rapidocr"]["exact_match"] >= 0.10
             and summary["florence2_ocr"]["median_latency_s"] <= 3.0)  # fmt: skip
    report = {
        "date": "2026-11-30",
        "n": len(texts),
        "results": summary,
        "packages": {"rapidocr-onnxruntime": "1.4.4 (Apache-2.0)"},
        "note": "torch capped at 2 threads; one torch process on the machine",
        "rule": __doc__.split("Rule, fixed before running: ")[1].strip(),
        "adopt": adopt,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    florence.VERDICT_PATH.write_text(
        json.dumps({"adopt": adopt, "evidence": str(OUT.relative_to(ROOT))}, indent=1) + "\n"
    )
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
