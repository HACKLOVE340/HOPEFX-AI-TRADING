#!/usr/bin/env bash
# Re-fetch the exact inputs used (pinned revisions) and rebuild the Chronos venv.
# Run from the worktree root. Downloads are data only; nothing in them is executed.
set -euo pipefail
export HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_TELEMETRY=1   # the Xet CAS host is blocked by the proxy here
python -I - <<'PY'
from huggingface_hub import snapshot_download
jobs = {
 "ZombitX64/xauusd-gold-price-historical-data-2004-2025": ("ff6469dc91bad67f3ceea3f1b5e3df1224f26ba7", ["README.md", "XAU_1h_data.jsonl", "XAU_1d_data.jsonl"]),
 "alshahri/xauusd-h1-bid-2019-01-01-2023-05-30": ("ce6ca77cbfd61691b512dcf7a22badcba9bbd095", ["*.csv", "README.md"]),
 "JonusNattapong/xauusd-dataset": ("b514ff412d0149dd4533475cbffb71311d35e10f", ["README.md", "XAUUSD_data.csv", "XAUUSD_full_dataset.csv"]),
 "vichetkao/xauusd_dataset_2026": ("72e87ef64dbdf592ccd7adc169a60ca620b0dce4", ["LICENSE.md", "README.md", "manifest.json", "data/bars_reference/xauusd_D1.parquet", "data/bars_reference/xauusd_H1.parquet", "reports/*"]),
 "bunqi/OANDA_XAUUSD_Gold": ("aeec698ea5214c9a7dcfd8b47767cafade68e1b2", ["60/*.parquet", "D/*.parquet"]),
}
for rid, (rev, pat) in jobs.items():
    snapshot_download(repo_id=rid, repo_type="dataset", revision=rev, allow_patterns=pat,
                      local_dir=f".cache/hf/{rid.replace('/', '__')}", max_workers=4)
PY
# Separate venv for Chronos (CPU torch wheel; never the repository venv).
python3.12 -m venv .cache/chronos-venv
.cache/chronos-venv/bin/pip install -q --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch   # got 2.15.0+cpu
.cache/chronos-venv/bin/pip install -q --no-cache-dir chronos-forecasting pandas pyarrow                     # got chronos-forecasting 3.0.0
# Model weights (amazon/chronos-bolt-small @ 772f3d25d38aec6d914c8949dab4462e2d46f5d8) are fetched by chronos_forecast.py.
