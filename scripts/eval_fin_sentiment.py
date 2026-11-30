#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Incumbent sentiment core vs tinydistill MiniLM on twitter-financial-news validation.

Same 2,388 texts (validation split; the candidate was trained on the train split).
Incumbent core: ``GoldSentimentScorer``'s VADER compound + ``_apply_gold_amplifiers``
with its own +/-0.15 label thresholds, WITHOUT the gold-relevance gate (with the
gate almost every tweet is "neutral", which measures relevance, not sentiment).
This measures generic financial sentiment only, not gold direction.

Rule, fixed before running: adopt as an optional, uncalled model only if its
macro-F1 beats the incumbent core's by >= 0.05. Weight in gold scoring stays 0
either way (different task).
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.hf_models.pins import locate
from ai.nlp import fin_sentiment as fs
from data_layer.sentiment import scorer as sc

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "fin-sentiment-eval-2026-11-30.json"
LABELS = ("bearish", "bullish", "neutral")


def macro(pred: list[str], gold: list[str]) -> dict:
    per = {}
    for lab in LABELS:
        tp = sum(p == lab and g == lab for p, g in zip(pred, gold, strict=True))
        fp = sum(p == lab and g != lab for p, g in zip(pred, gold, strict=True))
        fn = sum(p != lab and g == lab for p, g in zip(pred, gold, strict=True))
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        per[lab] = round(2 * pr * rc / (pr + rc) if pr + rc else 0.0, 3)
    acc = sum(p == g for p, g in zip(pred, gold, strict=True)) / len(gold)
    return {"accuracy": round(acc, 3), "macro_f1": round(sum(per.values()) / 3, 3), "f1_per_label": per}


def main() -> int:
    with locate("tfns.valid.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    texts = [r["text"] for r in rows]
    gold = [fs.DATASET_LABELS[int(r["label"])] for r in rows]
    scorer = sc.GoldSentimentScorer()
    if not scorer._vader_available:
        raise SystemExit("vaderSentiment not installed: the incumbent cannot be measured as it runs")

    def core(t: str) -> str:
        return fs.incumbent_label(sc._apply_gold_amplifiers(t, scorer._vader.polarity_scores(t)["compound"]))

    inc = [core(t) for t in texts]
    model = fs.load_model()
    t0 = time.perf_counter()
    cand = [lab for i in range(0, len(texts), 64) for lab in model.predict(texts[i : i + 64])]
    secs = (time.perf_counter() - t0) / len(texts)
    m_inc, m_c = macro(inc, gold), macro(cand, gold)
    adopt = m_c["macro_f1"] - m_inc["macro_f1"] >= 0.05
    report = {
        "date": "2026-11-30",
        "dataset": "zeroshot/twitter-financial-news-sentiment@ccbe24de sent_valid.csv",
        "n": len(texts),
        "label_counts": {lab: gold.count(lab) for lab in LABELS},
        "incumbent_core": m_inc,
        "tinydistill_minilm_int8": m_c,
        "cpu_seconds_per_text": round(secs, 5),
        "rule": __doc__.split("Rule, fixed before running: ")[1].strip(),
        "adopt": adopt,
        "scope": "generic financial sentiment; NOT gold direction; not wired into data_layer.sentiment",
        "provenance": fs.PROVENANCE,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    fs.VERDICT_PATH.write_text(json.dumps({"adopt": adopt, "evidence": str(OUT.relative_to(ROOT))}, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
