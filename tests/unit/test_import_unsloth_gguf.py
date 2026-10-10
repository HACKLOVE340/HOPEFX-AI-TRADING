"""The optional Unsloth model import never executes arbitrary shell text."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


_PATH = Path(__file__).resolve().parents[2] / "scripts" / "import_unsloth_gguf.py"
_SPEC = importlib.util.spec_from_file_location("import_unsloth_gguf", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_module = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_module)


def test_import_uses_a_literal_path_and_fixed_argv(tmp_path, monkeypatch):
    gguf = tmp_path / "fine tuned.gguf"
    gguf.write_bytes(b"GGUF")
    calls = []
    monkeypatch.setattr(_module.subprocess, "run", lambda *args, **kwargs: calls.append((args, kwargs)))

    _module.import_model(gguf, "hopefx-assistant:trial", ollama="/usr/bin/ollama")

    (argv,), options = calls[0]
    assert argv[:3] == ["/usr/bin/ollama", "create", "hopefx-assistant:trial"]
    assert options["check"] is True
    assert options["timeout"] == 1800
    assert _module.modelfile_for(gguf) == f'FROM "{gguf}"\n'


def test_import_rejects_bad_name_and_missing_or_wrong_format(tmp_path):
    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"GGUF")
    with pytest.raises(ValueError):
        _module.import_model(gguf, "model; rm -rf /", ollama="ollama")
    with pytest.raises(FileNotFoundError):
        _module.modelfile_for(tmp_path / "missing.gguf")
    wrong = tmp_path / "model.pkl"
    wrong.write_bytes(b"not a GGUF")
    with pytest.raises(ValueError):
        _module.modelfile_for(wrong)
    fake = tmp_path / "fake.gguf"
    fake.write_bytes(b"not a GGUF")
    with pytest.raises(ValueError):
        _module.modelfile_for(fake)


def test_batch_specs_are_data_not_shell_commands(tmp_path):
    name, path = _module.parse_model_spec(f"assistant:trial={tmp_path / 'model one.gguf'}")
    assert name == "assistant:trial"
    assert path.name == "model one.gguf"
    with pytest.raises(ValueError):
        _module.parse_model_spec("bad;command=/tmp/model.gguf")
    with pytest.raises(ValueError):
        _module.parse_model_spec("missing-path=")
