"""The fresh pre-seal replay reads no sealed bar and agrees with the committed record.

Needs the repository's ML stack (xgboost, scikit-learn, scipy); skipped without it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("xgboost")
pytest.importorskip("sklearn")

from scripts import replay_paper_campaign_pre_seal as replay

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO / "ml" / "saved_models" / "paper_evidence_pre_seal_replay.json"


def test_the_replay_frame_stops_before_the_seal():
    df = replay.pre_seal_frame()
    assert str(df.index.max().date()) < "2024-07-10"


@pytest.mark.slow  # builds features three times and scores the model (~80 s)
def test_a_fresh_replay_matches_the_committed_record():
    committed = json.loads(REPORT.read_text())
    fresh = replay.run(None, with_broker=False)
    assert fresh["model_sha256_matches_registry"] is True
    assert fresh["trades"] == committed["trades"]
    assert fresh["look_ahead_check"]["look_ahead_found"] is committed["look_ahead_check"]["look_ahead_found"]
    assert fresh["comparison_with_matched_trade_rescore"]["identical_entry_exit_and_direction"]
    for t in fresh["trades"]:
        assert t["exit_bar"] < "2024-07-10"
