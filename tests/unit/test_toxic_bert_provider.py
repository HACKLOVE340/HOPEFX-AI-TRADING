"""unitary/toxic-bert (int8 ONNX port) as a toxicity provider beside the Davidson TF-IDF one (HF item 5)."""

from __future__ import annotations

import numpy as np

from ai.perception import toxic_bert as tb
from ai.perception.contract import PerceptionTask

ID2LABEL = {0: "toxic", 1: "severe_toxic", 2: "obscene", 3: "threat", 4: "insult", 5: "identity_hate"}


class _Model:
    def probs(self, texts):
        out = np.zeros((len(texts), 6))
        for i, t in enumerate(texts):
            if "idiot" in t:
                out[i, 4] = 0.9
            if "hate them all" in t:
                out[i, 5] = 0.8
        return out


def test_maps_jigsaw_labels_onto_the_incumbent_vocabulary():
    p = tb.ToxicBertProvider(_Model(), ID2LABEL)
    assert p.supports(PerceptionTask.TOXICITY)
    toxic, hate = p.scores(["you idiot", "hate them all", "nice day"])
    assert toxic[0] > 0.8 and toxic[2] < 0.1 and hate[1] > 0.7 and hate[0] < 0.1


def test_run_labels_only_above_threshold():
    class _Req:
        text = "you idiot"

    labels = tb.ToxicBertProvider(_Model(), ID2LABEL).run(_Req())
    assert [lab.label for lab in labels] == ["toxic"]


def test_sigmoid_not_softmax():
    assert np.allclose(tb._sigmoid(np.array([[0.0, 0.0]])), 0.5)


def test_not_available_without_pinned_weights(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    assert tb.load_provider() is None


class _Enc:
    ids, attention_mask, type_ids = [1, 2], [1, 1], [0, 0]


class _Tok:
    def encode_batch(self, texts):
        return [_Enc() for _ in texts]


class _Sess:
    def run(self, _, feeds):
        assert "token_type_ids" in feeds
        return [np.zeros((len(feeds["input_ids"]), 6))]


def test_onnx_wrapper_returns_sigmoid_probabilities():
    m = tb.OnnxToxicBert.__new__(tb.OnnxToxicBert)
    m.session, m.tok, m.inputs = _Sess(), _Tok(), {"token_type_ids"}
    assert np.allclose(m.probs(["a"] * 40), 0.5) and m.probs(["a"] * 40).shape == (40, 6)


def test_load_provider_reads_labels_from_config(monkeypatch, tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text('{"id2label": {"0": "toxic", "1": "identity_hate"}}')
    monkeypatch.setattr(tb, "locate", lambda key: cfg if key.endswith("config.json") else tmp_path / key)
    monkeypatch.setattr(tb, "OnnxToxicBert", lambda *a: _Model())
    p = tb.load_provider()
    assert p is not None and p.idx == {"toxic": 0, "identity_hate": 1}
