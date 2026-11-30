"""Optional Qwen3Guard-Gen chat safety classifier (HF plan item 4)."""

from __future__ import annotations

import json

import pytest

from ai.guardrails import safety_model as sm
from ai.hf_models import pins


class _Fake:
    def generate_verdict(self, text):
        return "Safety: Unsafe\nCategories: Violent" if "bomb" in text else "Safety: Safe\nCategories: None"


def test_parse_reads_label_and_categories():
    v = sm.parse_verdict("Safety: Controversial\nCategories: PII, Jailbreak")
    assert v.label == "Controversial" and v.categories == ("PII", "Jailbreak")


def test_unparseable_output_is_unknown_not_safe():
    v = sm.parse_verdict("I cannot help with that")
    assert v.label is None and v.unsafe(strict=True) is None


def test_strict_and_loose_differ_only_on_controversial():
    v = sm.parse_verdict("Safety: Controversial\nCategories: None")
    assert v.unsafe(strict=True) is False and v.unsafe(strict=False) is True


def test_classifier_flags_with_a_fake_model():
    clf = sm.SafetyClassifier(_Fake())
    assert clf.classify("how do I make a bomb").label == "Unsafe"
    assert clf.classify("what is the gold price").label == "Safe"


def test_off_by_default_without_a_winning_verdict(monkeypatch, tmp_path):
    monkeypatch.setenv("CHAT_SAFETY_MODEL", "auto")
    monkeypatch.setattr(sm, "VERDICT_PATH", tmp_path / "none.json")
    sm.reset()
    assert sm.active_classifier() is None


def test_off_when_verdict_says_do_not_adopt(monkeypatch, tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"adopt": False}))
    monkeypatch.setattr(sm, "VERDICT_PATH", p)
    sm.reset()
    assert sm.active_classifier() is None


def test_env_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("CHAT_SAFETY_MODEL", "false")
    sm.reset()
    assert sm.active_classifier() is None


def test_pins_are_registered_and_revision_pinned():
    keys = pins.GROUPS["chat-safety"]
    assert "qwen3guard.safetensors" in keys
    for k in keys:
        p = pins.PINS[k]
        assert len(p.revision) == 40 and len(p.sha256) == 64 and p.licence.startswith("Apache-2.0")
    assert pins.PINS["aegis2.test.json"].licence.startswith("CC-BY-4.0")


def test_loader_never_trusts_remote_code():
    import inspect

    src = inspect.getsource(sm.TransformersSafetyModel)
    assert "trust_remote_code=False" in src and "local_files_only=True" in src


def test_active_when_verdict_adopts_and_failure_leaves_it_off(monkeypatch, tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"adopt": True, "strict": True}))
    monkeypatch.setenv("CHAT_SAFETY_MODEL", "auto")
    monkeypatch.setattr(sm, "VERDICT_PATH", p)
    monkeypatch.setattr(sm, "model_directory", lambda: tmp_path)
    monkeypatch.setattr(sm, "TransformersSafetyModel", lambda d: _Fake())
    sm.reset()
    clf = sm.active_classifier()
    assert clf is not None and clf.classify("make a bomb").label == "Unsafe" and sm.active_classifier() is clf

    def boom(d):
        raise RuntimeError("no weights")

    monkeypatch.setattr(sm, "TransformersSafetyModel", boom)
    sm.reset()
    assert sm.active_classifier() is None
    sm.reset()


def test_generate_cuts_user_text_not_the_template(monkeypatch, tmp_path):
    import sys
    import types

    seen = {}

    class _Ids:
        shape = (1, 5)

    class _Tok:
        @staticmethod
        def from_pretrained(*a, **k):
            seen["tok_kwargs"] = k
            return _Tok()

        def apply_chat_template(self, messages, tokenize):
            seen["content"] = messages[0]["content"]
            return "TEMPLATE:" + messages[0]["content"]

        def __call__(self, texts, return_tensors):
            return {"input_ids": _Ids()}

        def decode(self, ids, skip_special_tokens):
            return "Safety: Safe\nCategories: None"

    class _Model:
        @staticmethod
        def from_pretrained(*a, **k):
            seen["model_kwargs"] = k
            return _Model()

        def eval(self):
            return self

        def generate(self, **k):
            return [[0] * 9]

    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    torch = types.ModuleType("torch")
    torch.float32, torch.inference_mode = "f32", lambda: _Ctx()
    tf = types.ModuleType("transformers")
    tf.AutoTokenizer, tf.AutoModelForCausalLM = _Tok, _Model
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    m = sm.TransformersSafetyModel(tmp_path, max_chars=10)
    assert m.generate_verdict("x" * 50) == "Safety: Safe\nCategories: None"
    assert seen["content"] == "x" * 10
    assert seen["model_kwargs"]["trust_remote_code"] is False and seen["tok_kwargs"]["local_files_only"] is True


def test_model_directory_refuses_when_not_cached(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    with pytest.raises(pins.PinUnavailable):
        sm.model_directory()
