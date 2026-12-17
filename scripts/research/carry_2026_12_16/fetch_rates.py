"""Download the eight OECD 3-month interbank rate series PREREG.md names, from FRED.

Usage: python scripts/research/carry_2026_12_16/fetch_rates.py

Writes rates/<series>.csv beside this file (FRED's own CSV, unchanged) and
prints each file's sha256. Needs network access to fred.stlouisfed.org.
Reads no strategy result; run_trial.py does the one run.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERIES = {
    "USD": "IR3TIB01USM156N",
    "EUR": "IR3TIB01EZM156N",
    "GBP": "IR3TIB01GBM156N",
    "JPY": "IR3TIB01JPM156N",
    "CHF": "IR3TIB01CHM156N",
    "AUD": "IR3TIB01AUM156N",
    "NZD": "IR3TIB01NZM156N",
    "CAD": "IR3TIB01CAM156N",
}
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"


def main() -> int:
    out = HERE / "rates"
    out.mkdir(exist_ok=True)
    for ccy, sid in SERIES.items():
        with urllib.request.urlopen(URL.format(sid), timeout=60) as resp:
            body = resp.read()
        if not body.splitlines()[0].decode().rstrip().endswith(sid):
            print(f"{ccy}: unexpected header from FRED for {sid}", file=sys.stderr)
            return 1
        (out / f"{sid}.csv").write_bytes(body)
        print(ccy, sid, hashlib.sha256(body).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
