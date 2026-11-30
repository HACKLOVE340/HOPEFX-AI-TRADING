"""turn_timing can score exported presence turns against the committed CANDOR aggregate.

Only aggregates may be committed (CANDOR licence 3(b)(iii)), so the reference
the evaluator reads from the repository is the p10/p90 band in an evidence
file, not per-turn gaps. Absent or unmeasured, the result is UNMEASURED with
the reason, never a borrowed figure.
"""

from __future__ import annotations

import json

from ai.evals import turn_timing as tt


def _ref(tmp_path, **over):
    body = {"status": "MEASURED", "n": 1000, "quantiles_ms": {"p10": -200.0, "p50": 200.0, "p90": 900.0}}
    body.update(over)
    p = tmp_path / "candor.json"
    p.write_text(json.dumps(body))
    return p


def _export(tmp_path, turns):
    p = tmp_path / "turns.json"
    p.write_text(json.dumps({"format": "hopefx.presence.turns/1", "turns": turns}))
    return p


def test_the_band_comes_from_the_committed_aggregate(tmp_path):
    band = tt.load_reference_band(_ref(tmp_path))
    assert band["status"] == "MEASURED" and band["band_ms"] == (-200.0, 900.0)


def test_an_absent_or_unmeasured_reference_is_unmeasured(tmp_path):
    assert tt.load_reference_band(tmp_path / "nope.json")["status"] == "UNMEASURED"
    assert tt.load_reference_band(_ref(tmp_path, status="UNMEASURED"))["status"] == "UNMEASURED"
    r = tt.evaluate_exported_turns(
        _export(tmp_path, [{"user_end_ms": 0, "reply_start_ms": 300}]), tmp_path / "nope.json"
    )
    assert r["status"] == "UNMEASURED" and "reference" in r["reason"]


def test_exported_turns_are_scored_against_the_band(tmp_path):
    turns = [
        {"user_end_ms": 0, "reply_start_ms": 300, "user_barged_in": False, "presence_stopped": False},
        {"user_end_ms": 0, "reply_start_ms": 2000, "user_barged_in": False, "presence_stopped": False},
        {"user_end_ms": 0, "reply_start_ms": -500, "user_barged_in": False, "presence_stopped": False},
        {"user_end_ms": 0, "reply_start_ms": None, "user_barged_in": True, "presence_stopped": False},
    ]
    r = tt.evaluate_exported_turns(_export(tmp_path, turns), _ref(tmp_path))
    assert r["status"] == "MEASURED" and r["n"] == 3
    assert r["overlap"] == 1 / 3 and r["early_share"] == 1 / 3 and r["late_share"] == 1 / 3
    assert r["missed_barge_ins"] == 1 and r["human_band_ms"] == (-200.0, 900.0)
    assert r["reference"].endswith("candor.json")


def test_band_scoring_matches_gap_scoring_on_the_same_band():
    gaps = [float(g) for g in range(-1000, 2001, 10)]
    turns = [tt.Turn(0.0, 100.0), tt.Turn(0.0, 5000.0)]
    a = tt.evaluate_turn_timing(turns, gaps)
    b = tt.evaluate_turn_timing_against_band(turns, a["human_band_ms"])
    assert (a["overlap"], a["early_share"], a["late_share"]) == (b["overlap"], b["early_share"], b["late_share"])


def test_an_export_in_another_format_is_refused(tmp_path):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"format": "something/else", "turns": []}))
    r = tt.evaluate_exported_turns(p, _ref(tmp_path))
    assert r["status"] == "UNMEASURED" and "format" in r["reason"]


def test_the_default_reference_path_is_the_evidence_file():
    assert tt.DEFAULT_REFERENCE.as_posix().endswith("docs/audit/evidence/candor-reply-gaps.json")
