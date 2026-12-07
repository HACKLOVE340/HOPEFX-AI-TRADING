#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""yolox_nano (incumbent) vs RT-DETR r18 on the same 60 COCO val2017 images.

Images: ``ai/perception/coco_eval_manifest.json`` (seed 20261130, commercial-use
Flickr licences only), non-crowd ground-truth boxes from instances_val2017.
Both models are run at score threshold 0.05 for AP; pooled AP@0.5
(``rtdetr.ap50``) and median CPU latency per image are reported. Same images,
same matcher. COCO is RT-DETR's and YOLOX's training distribution (val split,
not train), so this measures in-distribution quality only.

Rule, fixed before running: register RT-DETR as an ADDITIONAL detection provider
only if its AP50 beats yolox_nano's by >= 0.05 AND its median latency is <= 1.0 s.
yolox_nano stays registered either way.
"""

from __future__ import annotations

import io
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from PIL import Image

from ai.hf_models.pins import locate
from ai.perception import rtdetr
from ai.perception.contract import PerceptionRequest, PerceptionTask
from ai.perception.providers import YoloxOnnxProvider
from ai.vision.contract import ImageInput

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "detection-eval-2026-11-30.json"


def main() -> int:
    import torch

    torch.set_num_threads(2)
    man = [{"image_id": iid} for _f, iid, _l, _s, _z in rtdetr.COCO_IMAGES]
    inst = json.loads(locate("coco.instances_val2017").read_text())
    names = {c["id"]: c["name"] for c in inst["categories"]}
    want = {m["image_id"] for m in man}
    gt: dict[int, list] = {i: [] for i in want}
    for a in inst["annotations"]:
        if a["image_id"] in want and not a["iscrowd"]:
            x, y, w, h = a["bbox"]
            gt[a["image_id"]].append((rtdetr.coco_name(names[a["category_id"]]), (x, y, x + w, y + h)))
    yolox = YoloxOnnxProvider(score_threshold=0.05)
    rt = rtdetr.RTDetrProvider(score_threshold=0.05)
    preds = {"yolox_nano": {}, "rtdetr_r18": {}}
    lat = {"yolox_nano": [], "rtdetr_r18": []}
    for m in man:
        rgb = np.asarray(Image.open(io.BytesIO(locate(f"coco.{m['image_id']}").read_bytes())).convert("RGB"))
        req = PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(ImageInput(rgb, "coco-eval"),))
        for name, run in (("yolox_nano", lambda: yolox.run(req)), ("rtdetr_r18", lambda: rt.detect_array(rgb))):
            t0 = time.perf_counter()
            labels = run()
            lat[name].append(time.perf_counter() - t0)
            preds[name][m["image_id"]] = [(rtdetr.coco_name(lab.label), lab.confidence, lab.box) for lab in labels]
    res = {k: {"ap50": round(rtdetr.ap50(gt, preds[k]), 3), "median_latency_s": round(statistics.median(lat[k]), 3)}
           for k in preds}  # fmt: skip
    adopt = (
        res["rtdetr_r18"]["ap50"] - res["yolox_nano"]["ap50"] >= 0.05 and res["rtdetr_r18"]["median_latency_s"] <= 1.0
    )
    report = {
        "date": "2026-11-30",
        "class_names": "normalised by rtdetr.coco_name for both models and the ground truth",
        "superseded_first_run": {
            "yolox_nano_ap50": 0.36,
            "rtdetr_r18_ap50": 0.612,
            "defect": "class names not normalised: yolox 15 underscore names, RT-DETR 6 VOC names",
        },
        "images": len(man),
        "gt_boxes": sum(len(v) for v in gt.values()),
        "results": res,
        "note": "CPU shared with two other evals (4 cores); latency is an upper bound",
        "rule": __doc__.split("Rule, fixed before running: ")[1].strip(),
        "adopt": adopt,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    rtdetr.VERDICT_PATH.write_text(
        json.dumps({"adopt": adopt, "evidence": str(OUT.relative_to(ROOT))}, indent=1) + "\n"
    )
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
