"""Gate B item g: the reply-timing evaluation (GATE_A_REPORT 5b).

Modelled on Nuance's "overlap with human reply timing" metric (R-92), with our
own baseline reported honestly: with no recorded turns the result is
UNMEASURED, never a number.
"""

from __future__ import annotations

import pytest

from ai.evals.turn_timing import Turn, evaluate_turn_timing

HUMAN = [200 + 10 * i for i in range(100)]  # reference reply gaps, ms: 200..1190


def test_no_recorded_turns_is_unmeasured_not_zero():
    r = evaluate_turn_timing([], HUMAN)
    assert r["status"] == "UNMEASURED"
    assert r["overlap"] is None
    assert "no recorded" in r["reason"]


def test_no_human_reference_is_unmeasured():
    r = evaluate_turn_timing([Turn(user_end_ms=0, reply_start_ms=500)], [])
    assert r["status"] == "UNMEASURED"


def test_overlap_is_the_share_inside_the_central_human_band():
    band_lo, band_hi = 290, 1100  # roughly the 10th..90th percentile of HUMAN
    turns = [Turn(0, 500)] * 6 + [Turn(0, 50)] * 2 + [Turn(0, 3000)] * 2
    r = evaluate_turn_timing(turns, HUMAN, seed=1)
    assert r["status"] == "MEASURED"
    assert r["n"] == 10
    assert r["overlap"] == pytest.approx(0.6)
    assert r["early_share"] == pytest.approx(0.2)
    assert r["late_share"] == pytest.approx(0.2)
    assert band_lo - 20 <= r["human_band_ms"][0] <= band_lo + 20
    assert band_hi - 20 <= r["human_band_ms"][1] <= band_hi + 20
    lo, hi = r["overlap_ci95"]
    assert lo <= r["overlap"] <= hi


def test_barge_ins_are_counted():
    turns = [
        Turn(0, 500, user_barged_in=True, presence_stopped=True),
        Turn(0, 500, user_barged_in=True, presence_stopped=False),  # missed: talked over the user
        Turn(0, 500, user_barged_in=False, presence_stopped=True),  # false: stopped on noise
    ]
    r = evaluate_turn_timing(turns, HUMAN)
    assert r["missed_barge_ins"] == 1
    assert r["false_barge_ins"] == 1


def test_a_turn_with_no_reply_audio_is_not_scored_as_instant():
    r = evaluate_turn_timing([Turn(0, None), Turn(0, 500)], HUMAN)
    assert r["n"] == 1
    assert r["no_reply"] == 1
