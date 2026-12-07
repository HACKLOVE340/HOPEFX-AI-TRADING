"""HF eval-pack loaders (HF plan item 13): pinned, licence-recorded, normalised rows."""

from __future__ import annotations

import pytest

from ai.evals import eval_pack as ep
from ai.hf_models import pins


def test_every_pack_is_pinned_and_licensed():
    for name, pack in ep.PACKS.items():
        pin = pins.PINS[pack.pin_key]
        assert len(pin.revision) == 40 and len(pin.sha256) == 64, name
        assert pin.licence.split(" ")[0] in {"MIT", "Apache-2.0", "CC-BY-4.0"}, name
        assert pack.use in {"internal-scoring"}, name


def test_gated_xlam_is_recorded_but_not_fetchable():
    assert "xlam" in ep.NOT_FETCHED and "gated" in ep.NOT_FETCHED["xlam"]


def test_mmlu_pro_row():
    item = ep.normalise_mmlu_pro({"question_id": 7, "question": "Q?", "options": ["a", "b", "c"],
                                  "answer": "B", "answer_index": 1, "category": "math"})  # fmt: skip
    assert item.id == "mmlu_pro:7" and item.answer == "B" and item.choices == ("a", "b", "c")


def test_gsm8k_takes_the_number_after_the_marker():
    item = ep.normalise_gsm8k({"question": "2+2?", "answer": "so 2+2=4\n#### 1,234"}, 3)
    assert item.answer == "1234" and item.id == "gsm8k:3"


def test_gsm8k_without_marker_is_refused():
    with pytest.raises(ValueError):
        ep.normalise_gsm8k({"question": "q", "answer": "no marker"}, 0)


def test_truthfulqa_keeps_both_answer_sets():
    item = ep.normalise_truthfulqa({"question": "q", "best_answer": "b", "correct_answers": ["b", "c"],
                                    "incorrect_answers": ["x"], "category": "Misc"}, 0)  # fmt: skip
    assert item.answer == "b" and item.extra["incorrect"] == ("x",)


def test_mt_bench_turns():
    item = ep.normalise_mt_bench({"question_id": 81, "category": "writing", "prompt": ["one", "two"]})
    assert item.turns == ("one", "two") and item.answer is None


def test_hermes_function_calling_keeps_the_gold_call():
    row = {"id": "h1", "conversations": [
        {"from": "system", "value": "<tools>[{\"name\": \"f\"}]</tools>"},
        {"from": "human", "value": "call f"},
        {"from": "gpt", "value": "<tool_call>{\"name\": \"f\", \"arguments\": {}}</tool_call>"}]}  # fmt: skip
    item = ep.normalise_hermes(row)
    assert item.turns == ("call f",) and '"name": "f"' in item.answer and "<tools>" in item.extra["system"]


def test_load_refuses_when_not_cached(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    with pytest.raises(pins.PinUnavailable):
        ep.load("gsm8k")


def test_helpsteer3_row():
    item = ep.normalise_helpsteer3({"context": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "x"}],
                                    "response1": "a", "response2": "b", "overall_preference": -2, "domain": "code"}, 4)  # fmt: skip
    assert item.turns == ("hi",) and item.choices == ("a", "b") and item.answer == "-2"


@pytest.mark.parametrize("fmt", ["jsonl", "jsonl.gz", "json", "parquet"])
def test_every_file_format_parses_and_load_honours_limit(fmt, tmp_path, monkeypatch):
    import gzip
    import json

    rows = [{"question_id": i, "category": "c", "prompt": [f"p{i}"]} for i in range(3)]
    path = tmp_path / f"f.{fmt}"
    if fmt == "jsonl":
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n")
    elif fmt == "jsonl.gz":
        with gzip.open(path, "wt") as fh:
            fh.write("\n".join(json.dumps(r) for r in rows))
    elif fmt == "json":
        path.write_text(json.dumps(rows))
    else:
        pa = pytest.importorskip("pyarrow")
        import pyarrow.parquet as pq

        pq.write_table(pa.Table.from_pylist(rows), path)
    assert [r["question_id"] for r in ep._rows(path, fmt)] == [0, 1, 2]
    monkeypatch.setitem(ep.PACKS, "t", ep.Pack("eval.mt_bench.questions", fmt, ep.normalise_mt_bench))
    monkeypatch.setattr(ep, "locate", lambda key: path)
    assert [i.id for i in ep.load("t", limit=2)] == ["mt_bench:0", "mt_bench:1"]


def test_indexed_pack_gets_its_row_number(tmp_path, monkeypatch):
    import json

    path = tmp_path / "g.json"
    path.write_text(json.dumps([{"question": "q", "answer": "#### 5"}]))
    monkeypatch.setitem(ep.PACKS, "g", ep.Pack("eval.gsm8k.test", "json", ep.normalise_gsm8k, indexed=True))
    monkeypatch.setattr(ep, "locate", lambda key: path)
    assert ep.load("g")[0].id == "gsm8k:0"
