"""TTM r2.1 forecasts of log rv_total (PREREG section 3). Runs in the separate venv .cache/ttm-venv.

    .cache/ttm-venv/bin/python scripts/research/gold_vol_2026_12_06/ttm_forecast.py zeroshot
    .cache/ttm-venv/bin/python scripts/research/gold_vol_2026_12_06/ttm_forecast.py finetune
    .cache/ttm-venv/bin/python scripts/research/gold_vol_2026_12_06/ttm_forecast.py check

Writes .cache/gold-vol/ttm_zs.npz (paths for every origin >= 511) and ttm_ft.npz (one fine-tuned model
per calendar year of OOS origins; for each: paths for every row up to the year's last origin, so the
Duan factor can use the model's own forecasts on its training rows). Scores nothing. Does not import ml.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = ROOT / ".cache" / "gold-vol"
WEIGHTS = ROOT / ".cache" / "hf" / "ttm-r2.1-512-48-ft"
REPO, BRANCH, SHA = (
    "ibm-granite/granite-timeseries-ttm-r2",
    "512-48-ft-r2.1",
    "b972f0c22190b7502764526004d16e2b4ed39e8c",
)
CTX, PRED, FREQ_D = 512, 48, 8
OOS_START = pd.Timestamp("2015-01-01", tz="UTC")
EMBARGO, SEED = 5, 42
torch.set_num_threads(2)


def load_model():
    from tsfm_public.models.tinytimemixer import TinyTimeMixerForPrediction

    m = TinyTimeMixerForPrediction.from_pretrained(str(WEIGHTS))
    assert m.config.context_length == CTX and m.config.prediction_length == PRED
    return m


def windows(x: np.ndarray, ends: np.ndarray) -> torch.Tensor:
    idx = ends[:, None] - CTX + 1 + np.arange(CTX)[None, :]
    return torch.tensor(x[idx][:, :, None], dtype=torch.float32)


def predict(m, x: np.ndarray, ends: np.ndarray, bs: int = 1024) -> np.ndarray:
    m.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(ends), bs):
            e = ends[i : i + bs]
            o = m(past_values=windows(x, e), freq_token=torch.full((len(e),), FREQ_D, dtype=torch.long))
            out.append(o.prediction_outputs[:, :, 0].numpy())
    return np.concatenate(out).astype(np.float64)


def main(mode: str) -> None:
    d = pd.read_parquet(OUT / "oanda_daily.parquet")
    x = np.log(d["rv_total"].to_numpy(float))  # healer: ignore: one-off research script, not imported by production
    n = len(x)
    ends = np.arange(CTX - 1, n)
    if mode == "check":  # prefix truncation / perturbation of the TTM input: forecasts before the cut must not move
        import json

        saved = np.load(OUT / "ttm_zs.npz")["paths"]
        m = load_model()
        res = {}
        rng = np.random.default_rng(SEED)
        for cut in ("2018-06-29", "2021-12-31"):
            c = int(np.searchsorted(d.index, pd.Timestamp(cut, tz="UTC")))
            e = np.arange(CTX - 1, c)
            xt = x[:c]
            xp = x.copy()
            xp[c:] += rng.normal(0, 0.5, n - c)
            res[cut] = {"origins": int(len(e)),
                        "truncate_max_abs_diff": float(np.max(np.abs(predict(m, xt, e) - saved[e]))),
                        "perturb_max_abs_diff": float(np.max(np.abs(predict(m, xp, e) - saved[e])))}  # fmt: skip
        (OUT / "ttm_check.json").write_text(json.dumps(res, indent=1))
        print(res)
        return
    if mode == "zeroshot":
        paths = np.full((n, PRED), np.nan)
        paths[ends] = predict(load_model(), x, ends)
        np.savez_compressed(OUT / "ttm_zs.npz", paths=paths, index=d.index.asi8, sha=SHA, branch=BRANCH)
        print("zero-shot", paths[ends].shape)
        return
    # fine-tune: one model per calendar year of OOS origins
    years = sorted({t.year for t in d.index[d.index >= OOS_START]})
    res = {}
    for yr in years:
        a = int(np.searchsorted(d.index, pd.Timestamp(f"{yr}-01-01", tz="UTC")))
        b = int(np.searchsorted(d.index, pd.Timestamp(f"{yr + 1}-01-01", tz="UTC")))
        tr_ends = np.arange(CTX - 1, a - PRED - EMBARGO)  # whole 48-step future ends before a - 5
        torch.manual_seed(SEED)
        rng = np.random.default_rng(SEED)
        m = load_model()
        for name, p in m.named_parameters():
            p.requires_grad = "head" in name
        opt = torch.optim.AdamW([p for p in m.parameters() if p.requires_grad], lr=1e-4)
        fut = np.stack([x[e + 1 : e + 1 + PRED] for e in tr_ends])
        m.train()
        for _ in range(5):
            perm = rng.permutation(len(tr_ends))
            for i in range(0, len(perm), 64):
                j = perm[i : i + 64]
                o = m(past_values=windows(x, tr_ends[j]),
                      future_values=torch.tensor(fut[j][:, :, None], dtype=torch.float32),
                      freq_token=torch.full((len(j),), FREQ_D, dtype=torch.long))  # fmt: skip
                o.loss.backward()
                opt.step()
                opt.zero_grad()
        rows = np.arange(CTX - 1, b)
        paths = np.full((n, PRED), np.nan)
        paths[rows] = predict(m, x, rows)
        res[str(yr)] = paths
        print("fine-tuned", yr, "train windows", len(tr_ends), "rows", len(rows), flush=True)
    np.savez_compressed(OUT / "ttm_ft.npz", index=d.index.asi8, sha=SHA, branch=BRANCH, **res)


if __name__ == "__main__":
    main(sys.argv[1])
