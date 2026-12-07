# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`freeze_market_dataset.verify` may run twice at once without one run failing the other.

Measured 2026-11-26: three concurrent `correction_register.py` runs made
TRAINING-DATA-WAS-NEVER-FROZEN read UNVERIFIED in two of them, with
`FileNotFoundError: data/frozen/.XAUUSD_40Y_frozen.verify.csv`. `verify` wrote
its rebuild to that one fixed name and unlinked it, so a second verification
deleted the first one's scratch file. The register's headline then depended on
how many runs overlapped.

Both tests work on a copy of the committed artifact in `tmp_path`, so nothing
is written under `data/frozen/`.
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "data" / "XAUUSD_40Y.csv"
FROZEN = REPO / "data" / "frozen"


def _out_dir(tmp_path: Path) -> Path:
    if not SOURCE.exists() or not (FROZEN / "XAUUSD_40Y_frozen.manifest.json").exists():
        pytest.skip("the committed source or frozen artifact is not present")
    out = tmp_path / "frozen"
    out.mkdir()
    for name in ("XAUUSD_40Y_frozen.csv", "XAUUSD_40Y_frozen.manifest.json"):
        shutil.copy2(FROZEN / name, out / name)
    return out


def test_verify_does_not_depend_on_a_fixed_scratch_name(tmp_path):
    from scripts.freeze_market_dataset import verify

    out = _out_dir(tmp_path)
    # Another verification's scratch file at the old fixed name.
    (out / ".XAUUSD_40Y_frozen.verify.csv").mkdir()
    ok, message = verify(SOURCE, out)
    assert ok, message


def test_concurrent_verifications_all_succeed_and_leave_no_scratch(tmp_path):
    from scripts.freeze_market_dataset import verify

    out = _out_dir(tmp_path)
    results: list[tuple[bool, str] | BaseException] = []

    def run() -> None:
        try:
            results.append(verify(SOURCE, out))
        except BaseException as exc:  # the failure is the measurement
            results.append(exc)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 4
    assert all(isinstance(r, tuple) and r[0] for r in results), results
    assert sorted(p.name for p in out.iterdir()) == ["XAUUSD_40Y_frozen.csv", "XAUUSD_40Y_frozen.manifest.json"]
