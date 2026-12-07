"""scripts/edge_diagnosis.py reads development rows only and its statistics are sane.

Run with: pytest --noconftest tests/unit/test_edge_diagnosis.py
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("edge_diagnosis", ROOT / "scripts/edge_diagnosis.py")
ed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ed)


def test_ljung_box_separates_noise_from_dependence():
    rng = np.random.default_rng(0)
    noise = rng.standard_normal(3000)
    ar = np.zeros(3000)
    for i in range(1, 3000):
        ar[i] = 0.3 * ar[i - 1] + noise[i]
    assert ed.ljung_box(noise) < 18.307 < ed.ljung_box(ar)


def test_direction_power_divides_out_label_overlap():
    ev = {"trials": [{"target": "direction", "unit": "X", "horizon": 5, "candidate": "c", "n": 1000,
                      "oos_end": "2024-07-08", "accuracy_candidate": 0.5, "accuracy_baseline": 0.5,
                      "status": "FAIL"}]}  # fmt: skip
    row = ed.direction_power(ev)[0]
    assert row["n_eff"] == 200.0 and row["mde_acc_gain_holm"] == row["mde_acc_gain"]  # m=1


def test_main_refuses_evidence_that_does_not_certify_the_frozen_split(tmp_path, monkeypatch):
    bad = tmp_path / "ev.json"
    bad.write_text(json.dumps({"frozen_test_read": True, "trials": []}))
    monkeypatch.setattr(ed, "EVIDENCE", bad)
    with pytest.raises(SystemExit):
        ed.main(["--out", str(tmp_path / "o.json")])


def test_committed_report_reads_only_development_rows():
    rep = json.loads((ROOT / "docs/audit/evidence/edge-diagnosis-2026-12-04.json").read_text())
    assert rep["frozen_test_start"] == "2024-07-10"
    assert all(x["last"] < "2024-07-10" for x in rep["information_content"])
    assert all(x["oos_end"] < "2024-07-10" for x in rep["direction_power"])
