"""``ai.assistant.inference.InferenceEngine`` backend loading and fall-through.

``llama_cpp``, ``neural_text_model``, ``ollama_server`` and ``torch`` are
replaced with fakes in ``sys.modules`` for the duration of each test, and
model "files" are empty temp files, so no weights or network are involved.
"""

from __future__ import annotations

import sys
import types

import pytest

from ai.assistant import inference
from ai.assistant.inference import BackendHealth, InferenceEngine, InferenceStatus

pytestmark = pytest.mark.unit


def fake_module(monkeypatch, name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


class FakeLlama:
    fail_paths: set = set()
    text = " gguf answer "
    raises = None
    loaded: list = []

    def __init__(self, model_path, n_ctx, n_threads):
        if model_path in FakeLlama.fail_paths:
            raise RuntimeError("corrupt gguf")
        FakeLlama.loaded.append((model_path, n_ctx, n_threads))

    def __call__(self, prompt, max_tokens, temperature):
        if FakeLlama.raises:
            raise FakeLlama.raises
        self.last = (prompt, max_tokens, temperature)
        return {"choices": [{"text": FakeLlama.text}]}


@pytest.fixture(autouse=True)
def reset_fakes(monkeypatch):
    FakeLlama.fail_paths, FakeLlama.text, FakeLlama.raises, FakeLlama.loaded = set(), " gguf answer ", None, []
    monkeypatch.setattr(inference, "_engine_singleton", None)
    monkeypatch.delenv("OLLAMA_MODEL_PATH", raising=False)


@pytest.fixture
def gguf_file(tmp_path):
    p = tmp_path / "m.gguf"
    p.write_bytes(b"x")
    return str(p)


@pytest.fixture
def llama_installed(monkeypatch):
    fake_module(monkeypatch, "llama_cpp", Llama=FakeLlama, __version__="0.9.9")


class TestDataclasses:
    def test_to_dict_shapes(self):
        h = BackendHealth(name="gguf", available=True, detail="d", version="1", loaded_at=1.5)
        assert h.to_dict() == {"name": "gguf", "available": True, "detail": "d", "version": "1", "loaded_at": 1.5}
        s = InferenceStatus(backend="gguf", healthy=True, backends=[h], model_name="m", model_path="/p")
        d = s.to_dict()
        assert d["backend"] == "gguf" and d["backends"] == [h.to_dict()] and d["version"] == "1.0.0"


class TestDefaults:
    def test_default_gguf_search_paths_include_env_var(self, monkeypatch):
        monkeypatch.setenv("OLLAMA_MODEL_PATH", "/opt/m.gguf")
        paths = InferenceEngine()._gguf_paths
        assert paths[0] == "/opt/m.gguf"
        assert paths[1].endswith("models/model.gguf") or paths[1].endswith("models\\model.gguf")
        assert len(paths) == 3


class TestLoadGguf:
    def test_loads_first_existing_file(self, llama_installed, gguf_file):
        eng = InferenceEngine(gguf_paths=("", "/definitely/missing.gguf", gguf_file))
        health = eng.load_gguf()
        assert health.available is True
        assert health.version == "0.9.9"
        assert health.detail == f"Loaded from {gguf_file}"
        assert health.loaded_at is not None
        assert FakeLlama.loaded == [(gguf_file, 2048, 4)]
        assert eng._gguf_path == gguf_file

    def test_missing_package_reports_unavailable(self, monkeypatch, gguf_file):
        monkeypatch.setitem(sys.modules, "llama_cpp", None)  # makes `from llama_cpp import Llama` raise ImportError
        health = InferenceEngine(gguf_paths=(gguf_file,)).load_gguf()
        assert health.available is False
        assert health.detail == "llama-cpp-python not installed"

    def test_corrupt_file_falls_to_next_path(self, llama_installed, tmp_path):
        bad = tmp_path / "bad.gguf"
        bad.write_bytes(b"x")
        good = tmp_path / "good.gguf"
        good.write_bytes(b"x")
        FakeLlama.fail_paths = {str(bad)}
        eng = InferenceEngine(gguf_paths=(str(bad), str(good)))
        assert eng.load_gguf().available is True
        assert eng._gguf_path == str(good)

    def test_all_corrupt_means_not_found(self, llama_installed, gguf_file):
        FakeLlama.fail_paths = {gguf_file}
        health = InferenceEngine(gguf_paths=(gguf_file,)).load_gguf()
        assert health.available is False
        assert health.detail == "No GGUF model file found at any search path"

    def test_no_paths_exist(self):
        health = InferenceEngine(gguf_paths=("/nope/a", "")).load_gguf()
        assert (health.available, health.detail) == (False, "No GGUF model file found at any search path")

    def test_version_helper_without_package(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "llama_cpp", None)
        assert inference._gguf_version() == "unavailable"

    def test_version_helper_without_dunder(self, monkeypatch):
        fake_module(monkeypatch, "llama_cpp")
        assert inference._gguf_version() == "unknown"


class FakeGenerator:
    available = True
    text = "lstm answer"
    raises = None

    def __init__(self, path):
        self.path = path

    def generate(self, prompt, max_length, temperature):
        if FakeGenerator.raises:
            raise FakeGenerator.raises
        self.args = (prompt, max_length, temperature)
        return FakeGenerator.text


@pytest.fixture
def lstm_installed(monkeypatch):
    FakeGenerator.available, FakeGenerator.text, FakeGenerator.raises = True, "lstm answer", None
    fake_module(monkeypatch, "neural_text_model", TextGenerator=FakeGenerator)
    fake_module(monkeypatch, "torch", load=lambda path, map_location, weights_only: {"version": "2.5"})


class TestLoadLstm:
    def test_no_checkpoint_anywhere(self):
        health = InferenceEngine(lstm_path="/nope.pt").load_lstm()
        assert (health.available, health.detail) == (False, "No trained LSTM checkpoint found")

    def test_loads_checkpoint_and_reads_version(self, lstm_installed, tmp_path):
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        eng = InferenceEngine(lstm_path=str(ckpt))
        health = eng.load_lstm()
        assert health.available is True
        assert health.version == "2.5"
        assert health.detail == f"Loaded from {ckpt}"

    def test_default_checkpoint_next_to_module_is_used(self, lstm_installed, monkeypatch):
        monkeypatch.setattr(inference.os.path, "isfile", lambda p: p.endswith(".neural_lm_model.pt"))
        eng = InferenceEngine()
        assert eng.load_lstm().available is True
        assert eng._lstm_path.endswith(".neural_lm_model.pt")

    def test_checkpoint_that_fails_to_load(self, lstm_installed, tmp_path):
        FakeGenerator.available = False
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        health = InferenceEngine(lstm_path=str(ckpt)).load_lstm()
        assert (health.available, health.detail) == (False, "LSTM checkpoint exists but failed to load")

    def test_generator_construction_error(self, monkeypatch, tmp_path):
        def boom(path):
            raise RuntimeError("bad weights")

        fake_module(monkeypatch, "neural_text_model", TextGenerator=boom)
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        health = InferenceEngine(lstm_path=str(ckpt)).load_lstm()
        assert health.available is False
        assert health.detail == "Load failed: bad weights"

    def test_version_helper_falls_back_when_torch_fails(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("no")

        fake_module(monkeypatch, "torch", load=boom)
        assert inference._lstm_version("x.pt") == "unknown"

    def test_version_helper_defaults_to_1_0(self, monkeypatch):
        fake_module(monkeypatch, "torch", load=lambda *a, **k: {})
        assert inference._lstm_version("x.pt") == "1.0"


class TestStartupAndGenerate:
    def _engine(self, **kw):
        kw.setdefault("gguf_paths", ())
        eng = InferenceEngine(**kw)
        eng._gguf_paths = kw["gguf_paths"]
        return eng

    def test_deterministic_when_nothing_else_loads(self):
        eng = self._engine(lstm_path="/nope.pt")
        st = eng.startup()
        assert st.backend == "deterministic" and st.healthy is True
        assert [b.name for b in st.backends] == ["gguf", "lstm", "deterministic"]
        assert st.backends[2].available is True
        assert eng.active_backend == "deterministic"

    def test_gguf_wins_over_lstm(self, llama_installed, lstm_installed, gguf_file, tmp_path):
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        eng = self._engine(gguf_paths=(gguf_file,), lstm_path=str(ckpt))
        st = eng.startup()
        assert st.backend == "gguf"
        assert st.model_path == gguf_file

    def test_lstm_selected_when_only_it_loads(self, lstm_installed, tmp_path):
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        eng = self._engine(lstm_path=str(ckpt))
        st = eng.startup()
        assert st.backend == "lstm"
        assert st.model_path == str(ckpt)

    def test_status_property_starts_lazily_and_caches(self):
        eng = self._engine(lstm_path="/nope.pt")
        assert eng._status is None
        first = eng.status
        assert eng.status is first

    def test_shutdown_releases_backends_and_marks_unhealthy(self, llama_installed, gguf_file):
        eng = self._engine(gguf_paths=(gguf_file,))
        eng.startup()
        eng.shutdown()
        assert eng._gguf_llm is None and eng._lstm_generator is None
        assert eng.status.healthy is False

    def test_shutdown_before_startup_is_safe(self):
        eng = self._engine()
        assert eng.shutdown() is None
        # never started, so there is no status to mark and no backend to release
        assert eng._status is None
        assert eng._gguf_llm is None and eng._lstm_generator is None

    def test_generate_uses_gguf_and_strips(self, llama_installed, gguf_file):
        eng = self._engine(gguf_paths=(gguf_file,))
        assert eng.generate("hi", max_tokens=7, temperature=0.1) == "gguf answer"
        assert eng._gguf_llm.last == ("hi", 7, 0.1)

    def test_empty_gguf_text_falls_through_to_deterministic(self, monkeypatch, llama_installed, gguf_file):
        fake_module(monkeypatch, "ollama_server", generate_deterministic=lambda p: f"det:{p}")
        FakeLlama.text = "   "
        eng = self._engine(gguf_paths=(gguf_file,))
        assert eng.generate("q") == "det:q"

    def test_gguf_exception_falls_through(self, monkeypatch, llama_installed, gguf_file):
        fake_module(monkeypatch, "ollama_server", generate_deterministic=lambda p: "det")
        FakeLlama.raises = RuntimeError("oom")
        assert self._engine(gguf_paths=(gguf_file,)).generate("q") == "det"

    def test_generate_uses_lstm(self, lstm_installed, tmp_path):
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        eng = self._engine(lstm_path=str(ckpt))
        assert eng.generate("hello", max_tokens=9, temperature=0.3) == "lstm answer"
        assert eng._lstm_generator.args == ("hello", 9, 0.3)

    def test_lstm_exception_and_blank_fall_through(self, monkeypatch, lstm_installed, tmp_path):
        fake_module(monkeypatch, "ollama_server", generate_deterministic=lambda p: "det")
        ckpt = tmp_path / "m.pt"
        ckpt.write_bytes(b"x")
        eng = self._engine(lstm_path=str(ckpt))
        FakeGenerator.raises = RuntimeError("nan")
        assert eng.generate("q") == "det"
        FakeGenerator.raises = None
        FakeGenerator.text = " "
        assert eng.generate("q") == "det"

    def test_deterministic_backend_calls_ollama_server(self, monkeypatch):
        fake_module(monkeypatch, "ollama_server", generate_deterministic=lambda p: "det-answer")
        assert self._engine(lstm_path="/nope.pt").generate("q") == "det-answer"


class TestSingleton:
    def test_get_inference_engine_creates_and_starts_once(self, monkeypatch):
        started = []
        monkeypatch.setattr(InferenceEngine, "startup", lambda self: started.append(self.model_name))
        a = inference.get_inference_engine("m1")
        b = inference.get_inference_engine("other")
        assert a is b and a.model_name == "m1"
        assert started == ["m1"]
