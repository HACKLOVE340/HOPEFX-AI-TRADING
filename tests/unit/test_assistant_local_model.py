"""The owner's fine-tuned assistant can stand in the local slot, and changes nothing else.

Run with ``pytest --noconftest tests/unit/test_assistant_local_model.py``.

Four properties (docs/ai/ASSISTANT_LOCAL_MODEL.md):

1. ``LOCAL_MODEL_NAMES=hopefx-assistant,llama3`` makes the assistant the first local leg and
   llama3 the next one, through the existing chain code;
2. startup never pulls a ``hopefx-`` name: it is built on the machine, and a missing one is
   reported while llama3 still warms;
3. which model answers cannot change what a chat command may do, and a command a model
   proposes always asks the owner;
4. the export writes a Modelfile and VPS steps that match the GGUF, and refuses a run that
   did not finish or an output inside the repository.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


# ── 1. the chain ──────────────────────────────────────────────────────────────


def test_the_assistant_is_the_first_local_leg_and_llama3_the_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.gateway import chain

    monkeypatch.setenv("LOCAL_MODEL_NAMES", "hopefx-assistant,llama3")
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv(chain.LOCAL_MODEL_FALLBACKS_ENV, raising=False)
    # The platform config merges its default `llm_local_model: llama3` in; that default must
    # yield to what the operator listed, or the adapter would never be asked.
    legs = chain._local_legs({"llm_local_model": "llama3"}, "reasoning")
    assert [leg.model for leg in legs] == ["hopefx-assistant", "llama3"]
    assert {leg.provider for leg in legs} == {chain.LOCAL_PROVIDER}


def test_the_default_is_still_llama3(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai import local_model
    from ai.gateway import chain

    monkeypatch.delenv("LOCAL_MODEL_NAMES", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv(chain.LOCAL_MODEL_FALLBACKS_ENV, raising=False)
    assert local_model.configured_models() == ("llama3",)
    assert [leg.model for leg in chain._local_legs({}, "reasoning")] == ["llama3"]


# ── 2. startup ────────────────────────────────────────────────────────────────


def _runtime(monkeypatch: pytest.MonkeyPatch, *, loaded: set[str]):
    from ai import local_model

    monkeypatch.setenv(local_model.AUTOSTART_ENV, "true")
    pulled: list[str] = []
    runtime = local_model.LocalModelRuntime(
        models=("hopefx-assistant", "llama3"),
        tier="1B-4B",
        capacity=lambda: (16.0, 0.0),
        probe=lambda: True,
        launch=lambda: None,
        pull=pulled.append,
        has_model=lambda name: name in loaded,
    )
    return runtime, pulled


def test_a_loaded_assistant_is_ready_and_never_pulled(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, pulled = _runtime(monkeypatch, loaded={"hopefx-assistant"})
    status = asyncio.run(runtime.start())
    assert status.models_ready == ("hopefx-assistant", "llama3")
    assert pulled == ["llama3"]


def test_a_missing_assistant_is_reported_not_downloaded_and_llama3_still_warms(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    runtime, pulled = _runtime(monkeypatch, loaded=set())
    with caplog.at_level("ERROR"):
        status = asyncio.run(runtime.start())
    assert "hopefx-assistant" not in pulled
    assert status.models_failed == ("hopefx-assistant",)
    assert status.models_ready == ("llama3",)
    assert status.started is True
    assert "ollama create hopefx-assistant -f Modelfile" in caplog.text


def test_a_presence_check_that_raises_reads_as_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai import local_model

    def boom(_name: str) -> bool:
        raise OSError("ollama gone")

    monkeypatch.setenv(local_model.AUTOSTART_ENV, "true")
    pulled: list[str] = []
    runtime = local_model.LocalModelRuntime(
        models=("hopefx-assistant",), tier="1B-4B", capacity=lambda: (16.0, 0.0),
        probe=lambda: True, launch=lambda: None, pull=pulled.append, has_model=boom,
    )  # fmt: skip
    status = asyncio.run(runtime.start())
    assert pulled == [] and status.started is False and status.refusal == "no_model_warmed"


@pytest.mark.parametrize(
    ("name", "local"),
    [("hopefx-assistant", True), ("HopeFX-Assistant:trial", True), ("llama3", False), ("qwen3:4b", False)],
)
def test_only_hopefx_names_are_local_builds(name: str, local: bool) -> None:
    from ai.local_model import is_local_build

    assert is_local_build(name) is local


# ── 3. the model cannot change what runs ──────────────────────────────────────


def test_the_gate_has_no_model_argument() -> None:
    import inspect

    from ai.chat.policy import gate

    params = set(inspect.signature(gate).parameters)
    assert params == {"command", "origin"}


def test_a_model_proposal_above_a_read_always_asks() -> None:
    from ai.chat.policy import COMMANDS, VIEW, gate

    for command in COMMANDS.values():
        expected = "run" if command.tier == VIEW else "ask"
        assert gate(command, origin="model") == expected, command.name
    # The owner's own emergency lever keeps working; a model suggesting it does not pull it.
    assert gate(COMMANDS["pause"]) == "run"
    assert gate(COMMANDS["pause"], origin="model") == "ask"
    assert gate(COMMANDS["stop"]) == "ask"


def test_an_unknown_origin_fails_closed() -> None:
    from ai.chat.policy import COMMANDS, gate

    assert gate(COMMANDS["pause"], origin="hopefx-assistant") == "ask"  # type: ignore[arg-type]


def test_the_assistants_tools_stay_read_only_whatever_model_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.assistant import agentic
    from ai.departments import action_by_name
    from core.ai_tool_permissions import ToolRisk

    monkeypatch.setenv("LOCAL_MODEL_NAMES", "hopefx-assistant,llama3")
    tools = [*agentic.CHAT_TOOLS.values(), *agentic.CARD_TOOLS.values()]
    assert tools
    for tool in tools:
        assert action_by_name(tool.action).risk == ToolRisk.READ_ONLY, tool.action


# ── 4. the export ─────────────────────────────────────────────────────────────


def _exporter():
    import importlib.util

    spec = importlib.util.spec_from_file_location("export_assistant_gguf", ROOT / "scripts/export_assistant_gguf.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_the_modelfile_reads_the_gguf_beside_it_and_uses_the_training_prompt() -> None:
    exp = _exporter()
    text = exp.modelfile_text("hopefx-assistant-S-q8_0.gguf")
    assert text.startswith("FROM ./hopefx-assistant-S-q8_0.gguf\n")
    assert "<|im_start|>assistant\n<think>\n\n</think>\n\n" in text  # thinking off, as trained
    assert 'PARAMETER stop "<|im_end|>"' in text
    assert exp.SYSTEM_PROMPT in text
    with pytest.raises(ValueError):
        exp.modelfile_text("../evil.gguf")


def test_the_system_prompt_is_the_one_the_adapter_was_evaluated_with() -> None:
    exp = _exporter()
    source = (ROOT / "scripts/eval_assistant_adapter.py").read_text()
    for fragment in re.findall(r'"([^"]+)"', source.split("SYSTEM_PROMPT = (", 1)[1].split(")", 1)[0]):
        assert fragment in exp.SYSTEM_PROMPT


def test_the_vps_steps_name_the_hash_the_fixed_name_and_the_fallback() -> None:
    exp = _exporter()
    steps = exp.install_steps("hopefx-assistant-S-q8_0.gguf", "ab" * 32)
    assert "ab" * 32 in steps
    assert "ollama create hopefx-assistant -f Modelfile" in steps
    assert "LOCAL_MODEL_NAMES=hopefx-assistant,llama3" in steps
    assert exp.MODEL_NAME == "hopefx-assistant"
    from ai.local_model import is_local_build

    assert is_local_build(exp.MODEL_NAME)  # so startup never pulls it


def test_the_llama_cpp_pin_is_a_full_commit() -> None:
    exp = _exporter()
    assert re.fullmatch(r"[0-9a-f]{40}", exp.LLAMA_CPP_COMMIT)


def test_an_unfinished_or_failed_run_is_refused(tmp_path: Path) -> None:
    exp = _exporter()
    run = tmp_path / "assistant-S-x"
    with pytest.raises(exp.Refused):
        exp.check_run(run)
    (run / "adapter").mkdir(parents=True)
    (run / "adapter" / "adapter_config.json").write_text("{}")
    with pytest.raises(exp.Refused, match="did not finish"):
        exp.check_run(run)
    (run / "summary.json").write_text(json.dumps({"status": "FAILED", "error": "oom"}))
    with pytest.raises(exp.Refused, match="oom"):
        exp.check_run(run)
    (run / "summary.json").write_text(json.dumps({"status": "TRAINED"}))
    assert exp.check_run(run)["status"] == "TRAINED"


def test_the_output_must_be_new_and_outside_the_repository(tmp_path: Path) -> None:
    exp = _exporter()
    with pytest.raises(exp.Refused, match="outside the repository"):
        exp.check_out(ROOT / "ml" / "saved_models")
    (tmp_path / "x").write_text("old")
    with pytest.raises(exp.Refused, match="already has files"):
        exp.check_out(tmp_path)
    exp.check_out(tmp_path / "new")


def test_main_refuses_before_loading_anything(tmp_path: Path) -> None:
    exp = _exporter()
    rc = exp.main(["--size", "S", "--run-dir", str(tmp_path / "missing"), "--model-root", str(tmp_path),
                   "--out", str(tmp_path / "out")])  # fmt: skip
    assert rc == 2


def test_the_notebook_exports_through_the_script_and_is_off_by_default() -> None:
    nb = json.loads((ROOT / "notebooks" / "colab_train_all.ipynb").read_text())
    code = "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")
    assert "scripts/export_assistant_gguf.py" in code
    assert "RUN_EXPORT = False" in code
