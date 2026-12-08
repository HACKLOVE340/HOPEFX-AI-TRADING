#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Incumbent memory-write scanner vs GLiNER2-PII, same inputs.

Positives: a seeded sample of gretelai/synthetic_pii_finance_multilingual English
test documents (every one carries labelled PII spans). Negatives: the non-heading
paragraphs of ``ai/assistant/platform_facts.md`` (our own curated text, no PII).
Incumbent: ``ai.guardrails.output.scan_output`` (what memory writes run today);
document-level only, because it raises without spans.
Candidate: GLiNER2-PII over ``pii_model.LABELS`` at threshold 0.5; document-level
and label-agnostic span overlap against the gold spans. Gold labels outside our
14 requested labels (e.g. ``company``, ``date``) still count as gold, so recall is
conservative.

Rule, fixed before running: adopt as an ADDITIONAL redaction step only if the
candidate's document recall beats the incumbent's by >= 0.20 AND its span F1 is
>= 0.50 AND its false-positive rate on the negatives is <= 0.10.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.guardrails import pii_model as pm
from ai.guardrails.output import GuardrailViolation, scan_output
from ai.hf_models.pins import locate

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "pii-filter-eval-2026-11-30.json"


def incumbent_flags(text: str) -> bool:
    try:
        scan_output(text)
    except GuardrailViolation:
        return True
    return False


def overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def main() -> int:
    import pyarrow.parquet as pq

    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=150)
    ap.add_argument("--record", action="store_true")
    args = ap.parse_args()
    rows = pq.read_table(locate("gretel_pii.english_test")).to_pylist()
    rows = random.Random(20261130).sample(rows, args.limit)
    facts = (ROOT / "ai" / "assistant" / "platform_facts.md").read_text(encoding="utf-8").split("\n\n")
    negatives = [p.strip() for p in facts if p.strip() and not p.lstrip().startswith("#") and len(p.strip()) > 40]

    import torch

    torch.set_num_threads(2)
    clf = pm.PiiFilter(pm.load_model(), threshold=0.5)
    t0 = time.perf_counter()
    tp = fp = fn = gold_n = 0
    doc_hit = inc_hit = 0
    for r in rows:
        text = r["generated_text"]
        gold = [(s["start"], s["end"]) for s in json.loads(r["pii_spans"])]
        pred = [(s.start, s.end) for s in clf.spans(text)]
        gold_n += len(gold)
        doc_hit += bool(pred)
        inc_hit += incumbent_flags(text)
        tp += sum(any(overlap(p, g) for g in gold) for p in pred)
        fp += sum(not any(overlap(p, g) for g in gold) for p in pred)
        fn += sum(not any(overlap(g, p) for p in pred) for g in gold)
    secs = (time.perf_counter() - t0) / len(rows)
    neg_model = sum(bool(clf.spans(t)) for t in negatives)
    neg_inc = sum(incumbent_flags(t) for t in negatives)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = (gold_n - fn) / gold_n if gold_n else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    m_doc_rec, i_doc_rec = doc_hit / len(rows), inc_hit / len(rows)
    m_fpr, i_fpr = neg_model / len(negatives), neg_inc / len(negatives)
    adopt = (m_doc_rec - i_doc_rec >= 0.20) and f1 >= 0.50 and m_fpr <= 0.10
    report = {
        "date": "2026-11-30",
        "positives": f"gretelai/synthetic_pii_finance_multilingual@7b844d16 English test, seeded sample n={len(rows)}",
        "negatives": f"ai/assistant/platform_facts.md paragraphs, n={len(negatives)}",
        "incumbent_scan_output": {"doc_recall": round(i_doc_rec, 3), "fp_rate": round(i_fpr, 3)},
        "gliner2_pii": {
            "doc_recall": round(m_doc_rec, 3),
            "fp_rate": round(m_fpr, 3),
            "span_precision": round(prec, 3),
            "span_recall": round(rec, 3),
            "span_f1": round(f1, 3),
            "threshold": 0.5,
            "labels": list(pm.LABELS),
        },
        "cpu_seconds_per_doc": round(secs, 3),
        "rule": __doc__.split("Rule, fixed before running: ")[1].strip(),
        "adopt": adopt,
        "note": "the incumbent is a credential scanner, not a PII detector; it is kept either way",
    }
    print(json.dumps(report, indent=1))
    if args.record:
        OUT.write_text(json.dumps(report, indent=1) + "\n")
        pm.VERDICT_PATH.write_text(json.dumps({"adopt": adopt, "threshold": 0.5,
                                               "evidence": str(OUT.relative_to(ROOT))}, indent=1) + "\n")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
