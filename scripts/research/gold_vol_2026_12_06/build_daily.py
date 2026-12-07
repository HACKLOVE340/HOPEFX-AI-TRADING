"""Build and cache the cleaned daily realized measures for OANDA and Dukascopy (research only)."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vol_data as vd

OUT = vd.ROOT / ".cache" / "gold-vol"
OUT.mkdir(parents=True, exist_ok=True)
meta = {}
for name, loader, start in (("oanda", vd.load_oanda_m1, vd.START), ("duka", vd.load_duka_m1, "2016-01-01")):
    if name == "duka" and not list((vd.CACHE / "duka_m1").glob("*.parquet")):
        continue
    s, info = loader()
    raw = vd.daily_measures(s, start=start)
    d, ci = vd.clean(raw)
    raw.to_parquet(OUT / f"{name}_daily_raw.parquet")
    d.to_parquet(OUT / f"{name}_daily.parquet")
    meta[name] = {
        "load": info,
        "clean": ci,
        "daily_sha256": vd.frame_sha256(d, ["rv_total", "rv", "gap2", "rs_pos", "rs_neg", "bpv", "r_cc"]),
    }
    print(name, json.dumps(meta[name]))
(OUT / "build_meta.json").write_text(json.dumps(meta, indent=1))
