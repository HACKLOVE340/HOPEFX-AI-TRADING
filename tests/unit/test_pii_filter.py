"""Optional GLiNER2 PII filter before memory/knowledge writes (HF plan item 9)."""

from __future__ import annotations

import json

import pytest

from ai.guardrails import pii_model as pm
from ai.hf_models import pins


class _Fake:
    def extract_entities(self, text, labels, **kw):
        out = {lab: [] for lab in labels}
        i = text.find("john@acme.com")
        if i >= 0:
            out["email"] = [{"text": "john@acme.com", "start": i, "end": i + 13, "confidence": 0.99}]
        return {"entities": out}


def test_spans_are_flattened_and_thresholded():
    f = pm.PiiFilter(_Fake(), threshold=0.5)
    spans = f.spans("mail john@acme.com now")
    assert [(s.label, s.start, s.end) for s in spans] == [("email", 5, 18)]


def test_redact_replaces_spans_with_labels():
    assert pm.PiiFilter(_Fake()).redact("mail john@acme.com now") == "mail [EMAIL] now"


def test_clean_text_is_unchanged():
    assert pm.PiiFilter(_Fake()).redact("gold rose 2%") == "gold rose 2%"


def test_a_config_with_auto_map_is_refused(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"auto_map": {"AutoModel": "x.Y"}}))
    with pytest.raises(pm.RemoteCodeRefused):
        pm.refuse_remote_code(tmp_path)


def test_pinned_configs_carry_no_auto_map():
    keys = pins.GROUPS["pii"]
    assert {"gliner2_pii.config.json", "gliner2_pii.encoder_config.json"} <= set(keys)
    for k in keys:
        assert pins.PINS[k].licence.startswith("Apache-2.0") and len(pins.PINS[k].revision) == 40


def test_off_without_a_winning_verdict(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "VERDICT_PATH", tmp_path / "none.json")
    pm.reset()
    assert pm.active_filter() is None


def test_env_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("MEMORY_PII_MODEL", "off")
    pm.reset()
    assert pm.active_filter() is None


def test_overlapping_spans_keep_the_first(monkeypatch):
    class _Two:
        def extract_entities(self, text, labels, **kw):
            return {"entities": {"person": [{"text": "Jane Doe", "start": 0, "end": 8, "confidence": 0.9}],
                                 "username": [{"text": "Doe", "start": 5, "end": 8, "confidence": 0.9}],
                                 "email": ["not-a-dict"]}}  # fmt: skip

    assert pm.PiiFilter(_Two()).redact("Jane Doe here") == "[PERSON] here"


def test_unreadable_json_is_ignored_by_the_remote_code_check(tmp_path):
    (tmp_path / "bad.json").write_text("{not json")
    (tmp_path / "list.json").write_text("[1, 2]")
    pm.refuse_remote_code(tmp_path)


def test_load_model_checks_pins_refuses_remote_code_and_goes_offline(monkeypatch, tmp_path):
    import sys
    import types

    (tmp_path / "model.safetensors").write_bytes(b"")
    monkeypatch.setattr(pm, "locate", lambda key: tmp_path / "model.safetensors")
    fake = types.ModuleType("gliner2")
    fake.GLiNER2 = types.SimpleNamespace(from_pretrained=lambda d: ("loaded", d))
    monkeypatch.setitem(sys.modules, "gliner2", fake)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    assert pm.load_model() == ("loaded", str(tmp_path))
    import os

    assert os.environ["HF_HUB_OFFLINE"] == "1"
    (tmp_path / "config.json").write_text('{"auto_map": {}}')
    with pytest.raises(pm.RemoteCodeRefused):
        pm.load_model()


def test_active_when_adopted_and_off_on_failure(monkeypatch, tmp_path):
    p = tmp_path / "v.json"
    p.write_text('{"adopt": true, "threshold": 0.6}')
    monkeypatch.setenv("MEMORY_PII_MODEL", "auto")
    monkeypatch.setattr(pm, "VERDICT_PATH", p)
    monkeypatch.setattr(pm, "load_model", lambda: _Fake())
    pm.reset()
    f = pm.active_filter()
    assert f is not None and f.threshold == 0.6 and pm.active_filter() is f

    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(pm, "load_model", boom)
    pm.reset()
    assert pm.active_filter() is None
    pm.reset()
