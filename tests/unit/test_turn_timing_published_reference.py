"""The published human band (Levinson & Torreira 2015: bulk -100..500 ms; a gap over 600 ms
invites inference) is turn_timing's default reference, beside the CANDOR band."""

from __future__ import annotations

import json

from ai.evals import turn_timing as tt


def test_the_published_band_is_the_default_and_is_sourced():
    assert tt.PUBLISHED_BAND_MS == (-100.0, 500.0)
    assert tt.PUBLISHED_LONG_GAP_MS == 600.0
    ev = json.loads(tt.PUBLISHED_REFERENCE.read_text())
    ids = {f["id"]: f for f in ev["figures"]}
    assert ids["lt-bulk-range"]["value_ms"] == [-100, 500] and ids["lt-gap-inference"]["value_ms"] == 600


def test_load_reference_band_defaults_to_published_when_candor_is_unmeasured(tmp_path):
    missing = tmp_path / "none.json"
    b = tt.load_reference_band(missing, fallback="published")
    assert b["status"] == "MEASURED" and b["band_ms"] == (-100.0, 500.0) and b["source"] == "published"


def test_exported_turns_are_scored_against_both_and_long_gaps_are_flagged(tmp_path):
    p = tmp_path / "t.json"
    turns = [{"user_end_ms": 0, "reply_start_ms": g} for g in (200, 700, 450)]
    p.write_text(json.dumps({"format": tt.EXPORT_FORMAT, "turns": turns}))
    r = tt.evaluate_exported_turns_all(p, candor_path=tmp_path / "none.json")
    assert r["published"]["status"] == "MEASURED" and r["published"]["overlap"] == 2 / 3
    assert r["published"]["long_gaps"] == 1
    assert r["candor"]["status"] == "UNMEASURED"


def test_backchannel_rows_are_not_turns_without_a_reply(tmp_path):
    p = tmp_path / "t.json"
    rows = [
        {"kind": "turn", "user_end_ms": 0, "reply_start_ms": 200},
        {"kind": "backchannel", "user_end_ms": 900, "reply_start_ms": None, "speech_ms": 250},
        {
            "kind": "interruption",
            "user_end_ms": 0,
            "reply_start_ms": 300,
            "user_barged_in": True,
            "presence_stopped": True,
        },
    ]
    p.write_text(json.dumps({"format": tt.EXPORT_FORMAT, "turns": rows}))
    r = tt.evaluate_exported_turns_all(p, candor_path=tmp_path / "none.json")["published"]
    assert r["n"] == 2 and r["no_reply"] == 0 and r["backchannels"] == 1
    assert r["kinds"] == {"turn": 1, "backchannel": 1, "interruption": 1}
