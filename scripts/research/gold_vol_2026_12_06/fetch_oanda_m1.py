"""Download bunqi/OANDA_XAUUSD_Gold M1 chunks that START before the sealed window (pinned sha).

Data only: nothing downloaded is executed. Rows >= 2024-07-10 are dropped again at parse time.
"""

import os
import sys

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
from huggingface_hub import HfApi, hf_hub_download

REPO, REV = "bunqi/OANDA_XAUUSD_Gold", "aeec698ea5214c9a7dcfd8b47767cafade68e1b2"
DEST = sys.argv[1]
api = HfApi()
files = [s.rfilename for s in api.dataset_info(REPO, revision=REV).siblings if s.rfilename.startswith("1/")]
keep = [f for f in files if f.split("_1_")[1][:10] < "2024-07-10"]
for f in keep:
    hf_hub_download(REPO, f, repo_type="dataset", revision=REV, local_dir=DEST)
print("downloaded", len(keep), "of", len(files))
