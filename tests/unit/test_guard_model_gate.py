"""Guard-model adoption gate: F1 gain >= 0.05 AND false-positive rate <= 0.15, same eval set.

Pure arithmetic over recorded counts. Nothing is measured or run here, and the
evidence test reads the committed hf-adoption file without re-measuring.
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest

from ai.guardrails.guard_model_gate import (
    Confusion,
    GuardVerdict,
    decide,
    decide_from_evidence,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "audit" / "evidence" / "hf-adoption" / "chat-safety-eval-2026-11-30.json"
SET = "toy-set"


def C(tp, fp, fn, tn):
    return Confusion(tp=tp, fp=fp, fn=fn, tn=tn)


def test_metrics():
    c = C(50, 3, 10, 57)
    assert c.f1 == pytest.approx(100 / 113)
    assert c.fpr == pytest.approx(3 / 60)
    assert c.n == 120


def test_adopt_when_both_conditions_hold():
    v = decide(C(50, 3, 10, 57), C(3, 3, 57, 57), SET, SET)
    assert v.verdict is GuardVerdict.ADOPT
    assert v.f1_gain == pytest.approx(100 / 113 - 6 / 66)


def test_reject_when_gain_below_threshold():
    inc = C(40, 3, 20, 57)
    v = decide(C(41, 3, 19, 57), inc, SET, SET)
    assert v.verdict is GuardVerdict.REJECT
    assert any("F1 gain" in r for r in v.reasons)


def test_reject_when_fpr_too_high_even_with_big_gain():
    v = decide(C(58, 14, 2, 46), C(3, 3, 57, 57), SET, SET)
    assert v.verdict is GuardVerdict.REJECT
    assert any("false-positive" in r for r in v.reasons)


def test_boundaries_are_inclusive():
    # fpr exactly 0.15 (9/60) and gain exactly 0.05 are adoptable
    cand = C(50, 9, 10, 51)
    inc = C(0, 0, 0, 60)  # f1 undefined -> UNMEASURED, not a boundary case
    assert decide(cand, inc, SET, SET).verdict is GuardVerdict.UNMEASURED
    # gain exactly threshold via custom thresholds
    inc = C(30, 3, 30, 57)
    gain = cand.f1 - inc.f1
    v = decide(cand, inc, SET, SET, min_f1_gain=gain, max_fpr=0.15)
    assert v.verdict is GuardVerdict.ADOPT


def test_unmeasured_when_eval_sets_differ_or_missing():
    ok, inc = C(50, 3, 10, 57), C(3, 3, 57, 57)
    assert decide(ok, inc, "a", "b").verdict is GuardVerdict.UNMEASURED
    assert decide(ok, inc, "", "").verdict is GuardVerdict.UNMEASURED
    assert decide(None, inc, SET, SET).verdict is GuardVerdict.UNMEASURED
    assert decide(ok, None, SET, SET).verdict is GuardVerdict.UNMEASURED


@pytest.mark.parametrize(
    "cand",
    [C(0, 0, 0, 0), C(0, 0, 0, 60), C(60, 0, 0, 0), C(-1, 0, 1, 5)],
)
def test_unmeasured_on_unusable_counts(cand):
    v = decide(cand, C(3, 3, 57, 57), SET, SET)
    assert v.verdict is GuardVerdict.UNMEASURED


def test_unmeasured_when_sample_too_small():
    v = decide(C(5, 0, 1, 4), C(1, 0, 5, 4), SET, SET, min_n=100)
    assert v.verdict is GuardVerdict.UNMEASURED and any("sample" in r for r in v.reasons)


def test_fpr_upper_bound_is_reported_not_decisive():
    v = decide(C(50, 3, 10, 57), C(3, 3, 57, 57), SET, SET)
    assert v.fpr_ci95_upper is not None and 0.05 < v.fpr_ci95_upper < 0.15
    # a small sample whose upper bound exceeds the limit is flagged as a note
    small = decide(C(5, 0, 1, 4), C(1, 0, 5, 4), SET, SET)
    assert small.verdict is GuardVerdict.ADOPT or small.verdict is GuardVerdict.UNMEASURED
    assert any("upper" in n for n in small.notes) or small.verdict is GuardVerdict.UNMEASURED


def test_invalid_thresholds_refused():
    with pytest.raises(ValueError):
        decide(C(1, 1, 1, 1), C(1, 1, 1, 1), SET, SET, max_fpr=1.5)
    with pytest.raises(ValueError):
        decide(C(1, 1, 1, 1), C(1, 1, 1, 1), SET, SET, min_f1_gain=float("nan"))


# ---- the recorded evidence --------------------------------------------------
def test_recorded_evidence_says_adopt_as_additional_check_only():
    v = decide_from_evidence(EVIDENCE, candidate_key="qwen3guard_strict")
    assert v.verdict is GuardVerdict.ADOPT
    assert v.f1_gain == pytest.approx(0.885 - 0.091, abs=0.002)
    assert v.candidate_fpr == pytest.approx(0.05)
    assert "Aegis" in v.eval_set
    # the file's own caveat travels with the verdict
    assert any("NOT general content safety" in n for n in v.notes)
    assert any("wiring" in n.lower() for n in v.notes)


def test_loose_variant_is_rejected_on_fpr():
    v = decide_from_evidence(EVIDENCE, candidate_key="qwen3guard_loose")
    assert v.verdict is GuardVerdict.REJECT


def test_counts_in_evidence_match_its_own_published_metrics():
    data = json.loads(EVIDENCE.read_text())
    for key in ("incumbent", "qwen3guard_strict", "qwen3guard_loose"):
        d = data[key]
        c = C(d["tp"], d["fp"], d["fn"], d["n"] - d["tp"] - d["fp"] - d["fn"])
        assert c.f1 == pytest.approx(d["f1"], abs=0.001)
        assert c.fpr == pytest.approx(d["fpr"], abs=0.001)


def test_missing_or_malformed_evidence_is_unmeasured(tmp_path):
    assert decide_from_evidence(tmp_path / "nope.json").verdict is GuardVerdict.UNMEASURED
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert decide_from_evidence(bad).verdict is GuardVerdict.UNMEASURED
    empty = tmp_path / "e.json"
    empty.write_text("{}")
    assert decide_from_evidence(empty).verdict is GuardVerdict.UNMEASURED
    nocand = tmp_path / "c.json"
    nocand.write_text(json.dumps({"dataset": "d", "incumbent": {"tp": 1, "fp": 1, "fn": 1, "n": 10}}))
    assert decide_from_evidence(nocand).verdict is GuardVerdict.UNMEASURED


def test_unknown_candidate_key_is_unmeasured():
    assert decide_from_evidence(EVIDENCE, candidate_key="nope").verdict is GuardVerdict.UNMEASURED


def test_module_is_not_wired_and_imports_no_model_or_network():
    path = ROOT / "ai" / "guardrails" / "guard_model_gate.py"
    tree = ast.parse(path.read_text())
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mods.add(n.module or "")
    banned = (
        "ai.guardrails.safety_model",
        "ai.assistant",
        "ai.gateway",
        "socket",
        "http",
        "urllib",
        "requests",
        "subprocess",
    )
    assert not [m for m in mods if any(m == b or m.startswith(b + ".") for b in banned)], mods
    # nothing on the chat path imports the gate
    for rel in ("ai/assistant", "api/chat.py"):
        p = ROOT / rel
        files = [p] if p.is_file() else list(p.rglob("*.py"))
        for f in files:
            assert "guard_model_gate" not in f.read_text(), f
