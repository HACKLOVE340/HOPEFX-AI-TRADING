"""Financial sentiment candidate (HF plan item 10 replacement; owner rejected mrm8488)."""

from __future__ import annotations

import json

import numpy as np

from ai.hf_models import pins
from ai.nlp import fin_sentiment as fs


def test_pins_are_clean_licences_and_revision_pinned():
    for k in pins.GROUPS["fin-sentiment"] + pins.GROUPS["eval-fin-sentiment"]:
        p = pins.PINS[k]
        assert len(p.revision) == 40 and len(p.sha256) == 64
        assert p.licence.split(" ")[0] in {"MIT", "Apache-2.0"}, k


def test_no_phrasebank_anywhere_in_the_chain():
    text = json.dumps(fs.PROVENANCE).lower()
    assert "phrasebank" in text  # it is named, as excluded
    assert all("phrasebank" not in d.lower() for d in fs.PROVENANCE["training_data"])


def test_labels_come_from_config_order():
    probs = fs._softmax(np.array([[0.0, 3.0, 0.0]]))
    assert fs.label_of(probs[0], ("bearish", "bullish", "neutral")) == "bullish"


def test_incumbent_core_maps_score_to_three_labels():
    assert fs.incumbent_label(0.5) == "bullish"
    assert fs.incumbent_label(-0.5) == "bearish"
    assert fs.incumbent_label(0.0) == "neutral"


def test_off_without_a_winning_verdict(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "VERDICT_PATH", tmp_path / "none.json")
    fs.reset()
    assert fs.active_model() is None


def test_dataset_label_ids_match_card():
    assert fs.DATASET_LABELS == {0: "bearish", 1: "bullish", 2: "neutral"}


class _Enc:
    def __init__(self, n):
        self.ids, self.attention_mask, self.type_ids = [1] * n, [1] * n, [0] * n


class _Tok:
    def encode_batch(self, texts):
        return [_Enc(3) for _ in texts]


class _Sess:
    def __init__(self):
        self.feeds = None

    def run(self, _out, feeds):
        self.feeds = feeds
        return [np.array([[0.0, 0.0, 5.0], [5.0, 0.0, 0.0]])]


def test_predict_reads_labels_and_feeds_token_types():
    m = fs.OnnxFinSentiment.__new__(fs.OnnxFinSentiment)
    m.session, m.tok, m.labels = _Sess(), _Tok(), ("bearish", "bullish", "neutral")
    m.inputs = {"input_ids", "attention_mask", "token_type_ids"}
    assert m.predict(["a", "b"]) == ["neutral", "bearish"]
    assert m.session.feeds["token_type_ids"].shape == (2, 3)


def test_active_when_the_verdict_adopts(tmp_path, monkeypatch):
    p = tmp_path / "v.json"
    p.write_text('{"adopt": true}')
    monkeypatch.setattr(fs, "VERDICT_PATH", p)
    monkeypatch.setattr(fs, "load_model", lambda: "model")
    fs.reset()
    assert fs.active_model() == "model" and fs.active_model() == "model"


def test_absent_weights_leave_it_off(tmp_path, monkeypatch):
    p = tmp_path / "v.json"
    p.write_text('{"adopt": true}')
    monkeypatch.setattr(fs, "VERDICT_PATH", p)

    def boom():
        raise pins.PinUnavailable("absent")

    monkeypatch.setattr(fs, "load_model", boom)
    fs.reset()
    assert fs.active_model() is None
    fs.reset()


def test_init_reads_id2label_order_from_config(tmp_path, monkeypatch):
    import sys
    import types

    class _In:
        def __init__(self, name):
            self.name = name

    ort = types.ModuleType("onnxruntime")
    ort.InferenceSession = lambda *a, **k: types.SimpleNamespace(get_inputs=lambda: [_In("input_ids")])
    tk = types.ModuleType("tokenizers")

    class _T:
        @staticmethod
        def from_file(_p):
            return types.SimpleNamespace(enable_truncation=lambda n: None, enable_padding=lambda: None)

    tk.Tokenizer = _T
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    monkeypatch.setitem(sys.modules, "tokenizers", tk)
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"id2label": {"1": "bullish", "0": "bearish", "2": "neutral"}}))
    m = fs.OnnxFinSentiment(tmp_path / "m.onnx", tmp_path / "t.json", cfg)
    assert m.labels == ("bearish", "bullish", "neutral") and m.inputs == {"input_ids"}
