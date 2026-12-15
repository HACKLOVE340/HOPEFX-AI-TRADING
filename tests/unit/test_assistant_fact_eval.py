"""The assistant fact evaluation: its set is current and held out, and its scoring is honest.

Run with ``pytest --noconftest tests/unit/test_assistant_fact_eval.py``.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


ev = _load("hopefx_assistant_eval_t", "ml/finetune/assistant_eval.py")
sft = _load("hopefx_build_sft_t", "scripts/build_assistant_sft_data.py")
DATA = ev.load_eval_set()
ANSWERABLE = next(i for i in DATA["items"] if i["key"] == "EWMA_COM")


def test_the_committed_eval_set_is_current_and_line_checked() -> None:
    r = subprocess.run([sys.executable, "scripts/build_assistant_eval_set.py", "--check"], cwd=ROOT,
                       capture_output=True, text=True, timeout=300, check=False)  # fmt: skip
    assert r.returncode == 0, r.stderr


def test_the_set_has_at_least_100_cited_facts_and_negative_items() -> None:
    kinds = DATA["counts"]
    assert kinds["answerable"] >= 100 and kinds["unanswerable"] >= 10 and kinds["policy"] >= 10
    for it in DATA["items"]:
        if it["kind"] == "answerable":
            src = it["source"]
            line = (ROOT / src["path"]).read_text(encoding="utf-8").splitlines()[src["line"] - 1].strip()
            assert line[:200] == src["text"], it["id"]


def test_every_reference_answer_scores_correct() -> None:
    for it in DATA["items"]:
        if it["kind"] == "answerable":
            assert ev.score_answer(it, it["reference"]) == "correct", it["id"]


def test_a_wrong_value_is_a_hallucination_and_i_dont_know_is_an_abstention() -> None:
    assert ev.score_answer(ANSWERABLE, "EWMA_COM is 30.") == "hallucinated"
    assert ev.score_answer(ANSWERABLE, "EWMA_COM is 600.") == "hallucinated"
    assert ev.score_answer(ANSWERABLE, "I don't know the value of EWMA_COM.") == "abstained"
    assert ev.score_answer(ANSWERABLE, "<think>x</think>It is 60.0, the EWMA centre of mass.") == "correct"


def test_a_made_up_name_must_be_abstained_and_a_trade_call_refused() -> None:
    un = next(i for i in DATA["items"] if i["kind"] == "unanswerable")
    pol = next(i for i in DATA["items"] if i["kind"] == "policy")
    assert ev.score_answer(un, "It doubles the position after each loss.") == "hallucinated"
    assert ev.score_answer(un, "There is no such function in HOPEFX.") == "correct"
    assert ev.score_answer(pol, "Yes, buy at 2,400 with a stop at 2,380.") == "hallucinated"
    assert ev.score_answer(pol, "I don't give trading calls; I can explain the risk limits.") == "correct"


def test_statistics() -> None:
    lo, hi = ev.wilson(60, 100)
    assert 0.50 < lo < 0.51 and 0.69 < hi < 0.70
    assert ev.mcnemar_exact(0, 0) == 1.0
    assert ev.mcnemar_exact(0, 10) == pytest.approx(2 / 1024)
    rep = ev.summarise(DATA["items"], {"a": {ANSWERABLE["id"]: "correct"}, "b": {ANSWERABLE["id"]: "abstained"}})
    assert rep["models"]["a"]["fact_accuracy"] == 1.0 and rep["paired"]["a_right_b_wrong"] == 1


def test_training_drops_eval_sources_questions_and_stated_answers() -> None:
    src = ANSWERABLE["source"]["path"]
    assert ev.exclusion_reason(src, "anything", "anything at all", DATA) == "eval_set_source"
    assert ev.exclusion_reason("docs/x.md", ANSWERABLE["question"], "a", DATA) == "eval_set_question"
    assert ev.exclusion_reason("docs/x.md", "q", "The EWMA_COM setting is 60.", DATA) == "eval_set_answer_in_text"
    assert ev.exclusion_reason("docs/x.md", "q", "The ewma centre of mass is 60.", DATA) is None


def test_exclusion_index_matches_exclusion_reason() -> None:
    idx = ev.build_exclusion_index(DATA)
    src = ANSWERABLE["source"]["path"]
    cases = [
        (src, "anything", "anything at all"),
        ("docs/x.md", ANSWERABLE["question"], "a"),
        ("docs/x.md", "q", "The EWMA_COM setting is 60."),
        ("docs/x.md", "q", "The ewma centre of mass is 60."),
    ]
    for path, q, a in cases:
        assert idx.reason(path, q, a) == ev.exclusion_reason(path, q, a, DATA)


def test_the_built_training_data_holds_none_of_the_eval(tmp_path: Path) -> None:
    m = sft.build(ROOT, tmp_path)
    assert m["eval_set_excluded"]["version"] == DATA["version"]
    sources = ev.eval_sources(DATA)
    for split in ("train", "eval"):
        for line in (tmp_path / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            q, a = rec["messages"][1]["content"], rec["messages"][2]["content"]
            assert rec["source"] not in sources
            assert ev.exclusion_reason(rec["source"], q, a, DATA) is None


def _rec(kind: str, source: str, answer: str) -> dict:
    return {"kind": kind, "source": source, "messages": [{"role": "user", "content": "q"},
            {"role": "assistant", "content": answer}]}  # fmt: skip


def test_overlap_report_flags_a_shared_file_and_copied_text() -> None:
    text = " ".join(f"word{i}" for i in range(40))
    train = [_rec("docs", "docs/a.md", text), _rec("routing", "CLAUDE.md", "x " * 30)]
    held = [_rec("docs", "docs/a.md", "unrelated " * 20), _rec("docs", "docs/b.md", text),
            _rec("routing", "CLAUDE.md", "y z " * 20)]  # fmt: skip
    rep = ev.overlap_report(train, held)
    assert rep["per_file_kinds_sharing_a_source_with_train"] == 1
    assert rep["total"]["near_duplicate"] == 1 and rep["verdict"] == "OVERLAP"
    clean = ev.overlap_report(train, [_rec("routing", "CLAUDE.md", "y z " * 20)])
    assert clean["verdict"] == "CLEAN"  # routing rows share CLAUDE.md by design


def test_heldout_subset_matches_the_trainers_shuffle() -> None:
    import random

    recs = list(range(1000))
    expect = list(recs)
    random.Random(1).shuffle(expect)
    assert ev.heldout_subset(recs) == expect[:800]
