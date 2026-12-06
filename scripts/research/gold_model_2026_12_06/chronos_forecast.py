"""Zero-shot Chronos-Bolt quantile forecasts at each OOS origin (PREREG §3C).

Runs in the SEPARATE venv (.cache/chronos-venv); imports nothing from the repository.
Context for origin t = the last 512 closes up to and including t (never later bars).
Model weights are safetensors loaded by the chronos library (no remote code).

    HF_HUB_DISABLE_XET=1 .cache/chronos-venv/bin/python scripts/research/gold_model_2026_12_06/chronos_forecast.py [model]
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[3]
WORK = ROOT / ".cache" / "gold-research"
os.environ.setdefault("HF_HOME", str(ROOT / ".cache" / "hf" / "home"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

MODEL = sys.argv[1] if len(sys.argv) > 1 else "amazon/chronos-bolt-small"
REVISIONS = {
    "amazon/chronos-bolt-small": "772f3d25d38aec6d914c8949dab4462e2d46f5d8",
}
CTX = 512
BATCH = 256
BUDGET_S = 3600.0


def main() -> None:
    from chronos import BaseChronosPipeline

    torch.set_num_threads(2)
    rev = REVISIONS.get(MODEL)
    pipe = BaseChronosPipeline.from_pretrained(MODEL, revision=rev, device_map="cpu", torch_dtype=torch.float32)
    for kind in ("D1", "H1"):
        z = np.load(WORK / f"chronos_input_{kind}.npz", allow_pickle=False)
        close, origins, hmax = z["close"], z["origins"], int(z["hmax"])
        # timing probe decides the stride (PREREG: from timing alone, never from results)
        probe = origins[: min(BATCH, len(origins))]
        t0 = time.time()
        _forecast(pipe, close, probe, hmax)
        per = (time.time() - t0) / len(probe)
        est = per * len(origins)
        stride = max(1, int(np.ceil(est / BUDGET_S)))
        use = origins[::stride]
        print(
            kind,
            f"probe {per * 1000:.1f} ms/origin, est {est:.0f}s for {len(origins)}; stride={stride} -> {len(use)}",
            flush=True,
        )
        qs = []
        t0 = time.time()
        for i in range(0, len(use), BATCH):
            qs.append(_forecast(pipe, close, use[i : i + BATCH], hmax))
        meta = {"model": MODEL, "revision": rev, "context": CTX, "stride": stride, "n_origins": int(len(use)),
                "seconds": round(time.time() - t0, 1), "torch": torch.__version__}  # fmt: skip
        np.savez(WORK / f"chronos_output_{kind}.npz", origins=use, quantiles=np.concatenate(qs), meta=json.dumps(meta))
        print(kind, meta, flush=True)


def _forecast(pipe, close: np.ndarray, origins: np.ndarray, hmax: int) -> np.ndarray:
    ctx = [torch.tensor(close[max(0, o + 1 - CTX) : o + 1], dtype=torch.float32) for o in origins]
    with torch.no_grad():
        q, _ = pipe.predict_quantiles(ctx, prediction_length=hmax)
    return q.numpy().astype(np.float64)  # (batch, hmax, 9)


if __name__ == "__main__":
    main()
