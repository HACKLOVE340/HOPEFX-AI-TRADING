"""Stream Henrik404/dukascopy-ticks XAUUSD months (pinned sha) into 1-minute mid bars, then delete the ticks.

Data only: nothing downloaded is executed. Ticks at or after the sealed window (2024-07-10) are
dropped right after parsing, before anything is written. Output: .cache/hf/duka_m1/XAUUSD_YYYY-MM.parquet
with columns close (last mid), n_ticks, spread (mean ask-bid), index = minute OPEN time (UTC).
"""

import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
import pandas as pd
from huggingface_hub import hf_hub_download

from ml.benchmark.data import FROZEN_TEST_START_TS

REPO, REV, POINT = "Henrik404/dukascopy-ticks", "5b39dfc0a8f0eb7196bf092807aba9a15912d54a", 1000.0
ROOT = Path(sys.argv[1])
TMP, OUT = ROOT / "duka_tmp", ROOT / "duka_m1"
OUT.mkdir(parents=True, exist_ok=True)
months = pd.period_range("2016-01", "2024-07", freq="M")
for m in months:
    dest = OUT / f"XAUUSD_{m}.parquet"
    if dest.exists():
        continue
    p = hf_hub_download(REPO, f"data/XAUUSD/XAUUSD_{m}.parquet", repo_type="dataset", revision=REV, local_dir=TMP)
    d = pd.read_parquet(p, columns=["timestamp", "ask", "bid"])
    n_raw = len(d)
    d = d[d["timestamp"] < FROZEN_TEST_START_TS]  # seal: cut immediately after parsing
    mid = (d["ask"].to_numpy("float64") + d["bid"].to_numpy("float64")) / (2 * POINT)
    spr = (d["ask"].to_numpy("float64") - d["bid"].to_numpy("float64")) / POINT
    s = pd.DataFrame({"mid": mid, "spr": spr}, index=pd.DatetimeIndex(d["timestamp"]))
    g = s.resample("1min")
    out = pd.DataFrame(
        {"close": g["mid"].last(), "n_ticks": g["mid"].size(), "spread": g["spr"].mean()}
    )  # healer: ignore: one-off research script, not imported by production
    out = out[out["n_ticks"] > 0]
    out.attrs = {}
    out.to_parquet(dest)
    shutil.rmtree(TMP, ignore_errors=True)  # delete raw ticks + hf metadata
    print(m, n_raw, len(d), len(out), flush=True)
print("done")
