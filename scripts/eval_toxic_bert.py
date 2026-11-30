#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""toxic-bert vs the incumbent Davidson TF-IDF provider on the incumbent's own held-out split.

Same 20% stratified split (seed 0) the incumbent reports. The incumbent is IN-distribution
there (trained on the other 80% of Davidson tweets); toxic-bert never saw Davidson. The
reverse direction (Jigsaw test) is not measured: the Kaggle data was not fetched.
Rule, fixed before running: toxic-bert replaces the incumbent only if its toxic AUC AND
hate AUC are both higher on this split.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sklearn.metrics import f1_score, roc_auc_score
from sklearn.model_selection import train_test_split

from ai.perception import toxic_bert
from ai.perception.providers import TfidfToxicityProvider

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "toxicity-eval-2026-11-30.json"


def main() -> int:
    inc = TfidfToxicityProvider()
    inc._load()
    texts, cls = inc.load_corpus()
    y = (cls != 2).astype(int)
    _, x_te, _, y_te, _, c_te = train_test_split(texts, y, cls, test_size=0.2, random_state=0, stratify=cls)
    prov = toxic_bert.load_provider()
    t0 = time.perf_counter()
    pt, ph = prov.scores(list(x_te))
    secs = (time.perf_counter() - t0) / len(x_te)
    cand = {
        "toxic_auc": float(roc_auc_score(y_te, pt)),
        "toxic_f1": float(f1_score(y_te, pt >= 0.5)),
        "hate_auc": float(roc_auc_score(c_te == 0, ph)),
        "hate_f1": float(f1_score(c_te == 0, ph >= 0.5)),
    }
    replace = cand["toxic_auc"] > inc.metrics["toxic_auc"] and cand["hate_auc"] > inc.metrics["hate_auc"]
    res = {
        "split": "Davidson 2017, 20% stratified, random_state=0",
        "n_test": len(x_te),
        "incumbent_tfidf_davidson": {k: round(v, 3) for k, v in inc.metrics.items()},
        "toxic_bert_int8": {k: round(v, 3) for k, v in cand.items()},
        "seconds_per_text": round(secs, 4),
        "replace_incumbent": replace,
        "rule": "toxic AUC and hate AUC both higher on the incumbent's own split",
        "caveats": [
            "incumbent is in-distribution on this split; toxic-bert is out-of-distribution (Jigsaw-trained)",
            "Davidson labels 'offensive' (slurs in casual use) differ from Jigsaw 'toxic'",
            "reverse direction (Jigsaw test set) not measured",
        ],
    }
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
