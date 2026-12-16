"""Installing the presence's local model from inside the platform (owner request 2026-12-16).

Instead of `ollama create` on the VPS, a superadmin presses Install. These run the
real installer against a fake Ollama: the export folder is checked against
export.json's sha256 before anything is sent, only the two known names install,
one install runs at a time, a failure is reported, and installing never changes
which model answers.

`pytest --noconftest tests/unit/test_local_model_install_in_app.py`
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ai import local_model_install as lmi

ROOT = Path(__file__).resolve().parents[2]

MODELFILE = (
    "FROM ./hopefx-assistant-q8_0.gguf\n"
    'TEMPLATE """{{- if .System }}<|im_start|>system\n{{ .System }}<|im_end|>\n{{ end }}'
    '<|im_start|>user\n{{ .Prompt }}<|im_end|>\n"""\n'
    'SYSTEM """You are the HOPEFX assistant."""\n'
    'PARAMETER stop "<|im_end|>"\n'
    'PARAMETER stop "<|im_start|>"\n'
    "PARAMETER temperature 0.7\n"
    "PARAMETER top_k 20\n"
    "PARAMETER num_ctx 4096\n"
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def export(tmp_path, monkeypatch):
    gguf = b"GGUF-fake-weights"
    (tmp_path / "hopefx-assistant-q8_0.gguf").write_bytes(gguf)
    (tmp_path / "Modelfile").write_text(MODELFILE, encoding="utf-8")
    record = {
        "ollama_name": "hopefx-assistant",
        "files": {"hopefx-assistant-q8_0.gguf": _sha(gguf), "Modelfile": _sha(MODELFILE.encode())},
    }
    (tmp_path / "export.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv(lmi.EXPORT_DIR_ENV, str(tmp_path))
    return tmp_path


class FakeOllama:
    def __init__(self, *, has_blob=False, final="success", error=None):
        self._has_blob = has_blob
        self.final = final
        self.error = error
        self.pushed: list[str] = []
        self.calls: list[tuple[str, dict]] = []

    def has_blob(self, digest):
        return self._has_blob

    def push_blob(self, digest, path):
        assert Path(path).is_file()
        self.pushed.append(digest)

    def stream(self, path, payload):
        self.calls.append((path, payload))
        yield {"status": "pulling manifest"}
        yield {"status": "downloading", "total": 100, "completed": 50}
        if self.error:
            yield {"error": self.error}
            return
        yield {"status": self.final}


def _installer(fake):
    return lmi.LocalModelInstaller(client_factory=lambda: fake)


def test_assistant_is_uploaded_then_created_with_the_modelfile_settings(export):
    fake = FakeOllama()
    inst = _installer(fake)
    inst.begin("hopefx-assistant", "owner")
    result = inst.run("hopefx-assistant")
    assert result["state"] == "succeeded", result
    digest = _sha(b"GGUF-fake-weights")
    assert fake.pushed == [digest]
    path, payload = fake.calls[0]
    assert path == "/api/create"
    assert payload["model"] == "hopefx-assistant"
    assert payload["files"] == {"hopefx-assistant-q8_0.gguf": f"sha256:{digest}"}
    assert payload["system"] == "You are the HOPEFX assistant."
    assert payload["parameters"] == {
        "stop": ["<|im_end|>", "<|im_start|>"],
        "temperature": 0.7,
        "top_k": 20,
        "num_ctx": 4096,
    }
    assert "<|im_start|>user" in payload["template"]


def test_a_blob_ollama_already_has_is_not_uploaded_again(export):
    fake = FakeOllama(has_blob=True)
    inst = _installer(fake)
    inst.begin("hopefx-assistant", "owner")
    assert inst.run("hopefx-assistant")["state"] == "succeeded"
    assert fake.pushed == []


def test_a_tampered_gguf_is_refused_before_anything_reaches_ollama(export):
    (export / "hopefx-assistant-q8_0.gguf").write_bytes(b"something else")
    fake = FakeOllama()
    inst = _installer(fake)
    inst.begin("hopefx-assistant", "owner")
    result = inst.run("hopefx-assistant")
    assert result["state"] == "failed"
    assert "does not match the sha256" in result["error"]
    assert fake.pushed == [] and fake.calls == []


def test_a_missing_export_says_where_it_must_be(tmp_path, monkeypatch):
    monkeypatch.setenv(lmi.EXPORT_DIR_ENV, str(tmp_path / "nowhere"))
    inst = _installer(FakeOllama())
    inst.begin("hopefx-assistant", "owner")
    result = inst.run("hopefx-assistant")
    assert result["state"] == "failed"
    assert "export.json is missing" in result["error"]


def test_llama3_is_pulled():
    fake = FakeOllama()
    inst = _installer(fake)
    inst.begin("llama3", "owner")
    result = inst.run("llama3")
    assert result["state"] == "succeeded"
    assert fake.calls == [("/api/pull", {"model": "llama3"})]
    assert result["total"] == 100 and result["completed"] == 50


def test_an_ollama_error_or_no_success_line_is_a_failure():
    inst = _installer(FakeOllama(error="pull model manifest: file does not exist"))
    inst.begin("llama3", "owner")
    assert inst.run("llama3")["state"] == "failed"
    inst = _installer(FakeOllama(final="writing manifest"))
    inst.begin("llama3", "owner")
    result = inst.run("llama3")
    assert result["state"] == "failed" and "did not report success" in result["error"]


@pytest.mark.parametrize("name", ["mistral", "", "../etc/passwd", "hopefx-assistant; rm"])
def test_unknown_names_are_refused(name):
    with pytest.raises(lmi.InstallRefused):
        _installer(FakeOllama()).begin(name, "owner")


def test_one_install_at_a_time():
    inst = _installer(FakeOllama())
    inst.begin("llama3", "owner")
    with pytest.raises(lmi.InstallRefused, match="already running"):
        inst.begin("hopefx-assistant", "owner")


@pytest.mark.parametrize(
    "bad",
    ["FROM llama3\n", "FROM ./x.gguf\nADAPTER ./a.bin\n", "FROM ./x.gguf\nPARAMETER seed 1\n", 'SYSTEM """x"""\n'],
)
def test_modelfiles_outside_the_export_shape_are_refused(bad):
    with pytest.raises(lmi.InstallRefused):
        lmi.parse_modelfile(bad)


def test_installing_never_changes_which_model_answers():
    src = (ROOT / "ai" / "local_model_install.py").read_text(encoding="utf-8")
    assert "llm_local_model" not in src.split('"""', 2)[2]  # only the docstring mentions it
    for banned in ("risk", "execution", "brokers", "trading"):
        assert f"from {banned}" not in src and f"import {banned}" not in src


def test_the_install_routes_are_superadmin_only_and_audited():
    src = (ROOT / "api" / "superadmin" / "platform.py").read_text(encoding="utf-8")
    get = src.split('@router.get("/platform/local-models/install")', 1)[1].split("@router.", 1)[0]
    post = src.split('@router.post("/platform/local-models/install")', 1)[1].split("@router.", 1)[0]
    assert "Depends(_require_superadmin)" in get and "Depends(_require_superadmin)" in post
    assert '"local_model_install_started"' in post and '"local_model_install_finished"' in post
    assert post.index("installer.begin(") < post.index('"local_model_install_started"')
