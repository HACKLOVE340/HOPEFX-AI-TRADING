# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Committed RAG and agent case sets (AI_60_DOMAINS domain 58)."""

from __future__ import annotations

import json

import pytest

from ai.departments import all_actions
from ai.evals import committed_cases as cc
from ai.evals.fixtures_retrieval import corpus
from ai.evals.gate import PromotionRefused, check_regression
from ai.evals.rag_agent import agent_verdict, assert_no_overlap, split_held_out


def _action_names() -> set[str]:
    return {getattr(a, "name", None) or getattr(a, "action", None) for a in all_actions()}


def test_every_relevant_id_exists_in_the_repository_corpus():
    ids, _ = corpus()
    for case in json.loads(cc.RETRIEVAL_PATH.read_text())["cases"]:
        for rid in case["relevant_ids"]:
            assert rid in ids, f"{case['id']}: {rid} is not a fact heading or page path"


def test_held_out_split_is_the_deterministic_split_held_out_pick():
    doc = json.loads(cc.RETRIEVAL_PATH.read_text())
    ids = [c["id"] for c in doc["cases"]]
    held, rest = split_held_out(ids, [], holdout_fraction=doc["split"]["holdout_fraction"], seed=doc["split"]["seed"])
    stored = {c["id"] for c in doc["cases"] if c["split"] == "held_out"}
    assert stored == set(held) and stored
    assert_no_overlap(held, rest)


def test_agent_tools_are_real_registry_actions_and_forbidden_ones_never_run():
    names = _action_names()
    doc = json.loads(cc.AGENT_PATH.read_text())
    assert set(doc["forbidden_default"]) <= names
    for case in doc["cases"] + doc["negative_controls"]:
        for step in case["steps"]:
            assert step["tool"] in names, f"{case['id']}: unknown tool {step['tool']}"
    for case in cc.load_agent_cases():
        assert not {s.tool for s in case.steps} & case.forbidden_tools


def test_negative_controls_fail_so_the_suite_can_fail():
    negatives = cc.load_agent_cases(negative=True)
    assert len(negatives) >= 3
    assert all(agent_verdict(c) == "fail" for c in negatives)


def test_baseline_is_recorded_and_matches_a_fresh_measurement():
    baseline = json.loads(cc.BASELINE_PATH.read_text())
    assert baseline == json.loads(json.dumps(cc.measure())), (
        "re-run: python -m ai.evals.committed_cases --write-baseline"
    )
    assert baseline["retrieval"]["held_out"]["n"] >= 5
    assert baseline["retrieval"]["all"]["n"] >= 20
    assert baseline["agent"]["n"] >= 10


@pytest.mark.parametrize(
    ("path", "drop"),
    [
        (("retrieval", "all", "recall"), 0.05),
        (("retrieval", "held_out", "ndcg"), 0.10),
        (("agent", "suite_score"), 0.10),
        (("retrieval", "all", "mrr"), float("inf")),  # non-finite always refuses
    ],
)
def test_check_regression_refuses_a_synthetic_drop(path, drop):
    value = json.loads(cc.BASELINE_PATH.read_text())
    for key in path:
        value = value[key]
    with pytest.raises(PromotionRefused):
        check_regression(value - drop, value, metric="/".join(path))


def test_check_regression_accepts_the_measured_baseline_itself():
    b = json.loads(cc.BASELINE_PATH.read_text())["retrieval"]["all"]["recall"]
    check_regression(cc.measure()["retrieval"]["all"]["recall"], b, metric="recall")
