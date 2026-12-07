"""Owner decision 2026-11-30: Dukascopy price data stays out of git.

Dukascopy's Terms of Use license downloads "ONLY for your own personal,
non-commercial use" and forbid redistribution. The files may remain in a local,
gitignored development cache; a loader that finds them absent must say how to
restore them, never fall back to something else silently.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _tracked() -> set[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return set(out.splitlines())


def _dukascopy_price_files() -> set[str]:
    manifest = json.loads((ROOT / "data/approved_sources/manifest.json").read_text())
    paths: set[str] = set()
    for export in manifest["exports"]:
        if export.get("source") == "Dukascopy":
            paths.add(export["path"])
            if export.get("raw_path"):
                paths.add(export["raw_path"])
    paths.add("data/approved_sources/ohlcv/XAUUSD_D1_training.csv")
    return paths


def test_no_dukascopy_price_file_is_tracked() -> None:
    tracked = _tracked()
    leaked = sorted(p for p in _dukascopy_price_files() if p in tracked)
    leaked += sorted(
        p
        for p in tracked
        if "/dukascopy/" in p and p.startswith("data/fresh_holdout/") and ("/ohlcv/" in p or "/raw/" in p)
    )
    assert leaked == [], f"Dukascopy price data is committed: {leaked[:5]}"


def test_dukascopy_paths_are_gitignored() -> None:
    probe = [
        "data/approved_sources/ohlcv/EURUSD_D1.csv.gz",
        "data/approved_sources/raw/XAUUSD_H1_raw.csv",
        "data/approved_sources/ohlcv/XAUUSD_D1_training.csv",
        "data/fresh_holdout/2026-10-31_to_2026-11-02/dukascopy/ohlcv/AUDUSD_D1.csv.gz",
    ]
    res = subprocess.run(
        ["git", "check-ignore", "--no-index", *probe], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert sorted(res.stdout.split()) == sorted(probe)


def test_coinbase_files_are_not_swept_up() -> None:
    # Coinbase is a separate owner decision: its existing files stay as they are.
    res = subprocess.run(
        ["git", "check-ignore", "--no-index", "data/approved_sources/ohlcv/BTCUSD_D1.csv.gz"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.stdout.strip() == ""


def test_absent_dukascopy_series_says_how_to_restore_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ml import cached_series as cs

    monkeypatch.setattr(cs, "_DATA", tmp_path)
    with pytest.raises(FileNotFoundError) as err:
        cs.load_cached_daily("EURUSD")
    msg = str(err.value)
    assert "scripts/fetch_approved_market_exports.py" in msg
    assert "personal, non-commercial" in msg
