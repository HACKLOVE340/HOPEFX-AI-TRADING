"""Two escape hatches let model-authored Python into the trading process.

**The sandbox marker was ambient.** `strategies/dynamic_registry._compile_strategy`
compiled and `exec`'d caller-supplied source whenever `HOPEFX_SANDBOX != "1"`
was false — i.e. whenever the variable was *set*, regardless of who set it. The
marker's own comment in `ai/sandbox/runner.py` says it "must never be present in
the trading process environment", and nothing checked. An operator who ran a dry
run in their shell and then started the API from that shell, or a Compose file
that copied the line, would have model code executing inside the trading server.
The marker now only counts when the process *is* the runner's `candidate.py`.

**The LLM agent re-imported the module it had just sandboxed.** `_compile_strategy`
in `brain/llm_agent.py` smoke-tested the source inside `ai/sandbox`, and then, on
success, imported the same bytes into the parent process to get a strategy object
for the backtest — so `LLM_CODE_EXECUTION_ENABLED=true` turned the sandbox from a
containment boundary into a formality. It returns the validated code for review
now and never loads it here.
"""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.unit

SANE = """
import numpy as np


class GeneratedStrategy(BaseStrategy):
    def analyze(self, data):
        return {"close": float(data["candles"][-1]["close"])}

    def generate_signal(self, analysis):
        return Signal(SignalType.BUY, 1.0, "test")
"""


@pytest.fixture()
def registry_mod():
    from strategies import dynamic_registry

    return dynamic_registry


def test_a_leaked_marker_does_not_authorize_compilation(registry_mod, monkeypatch):
    """The regression: `HOPEFX_SANDBOX=1` in the *app* process used to be enough."""
    monkeypatch.setenv("HOPEFX_SANDBOX", "1")
    monkeypatch.setattr(sys, "argv", ["/usr/local/bin/uvicorn", "api.server:app"])
    assert registry_mod._sandbox_marker_is_genuine() is False

    with pytest.raises(RuntimeError, match="DYNAMIC_STRATEGY_EXECUTION_DISABLED"):
        registry_mod.DynamicStrategyRegistry()._compile_strategy("Gen", SANE)


def test_an_api_worker_is_not_the_sandbox_however_it_was_started(registry_mod, monkeypatch):
    for argv0 in ("gunicorn", "pytest", "python", "celery"):
        monkeypatch.setenv("HOPEFX_SANDBOX", "1")
        monkeypatch.setattr(sys, "argv", [argv0])
        assert registry_mod._sandbox_marker_is_genuine() is False, argv0


def test_the_runner_script_is_the_one_process_that_may_compile(registry_mod, monkeypatch):
    """The marker means something only in the process the runner actually spawns."""
    monkeypatch.setenv("HOPEFX_SANDBOX", "1")
    monkeypatch.setattr(sys, "argv", ["/tmp/hopefx-sandbox-abc123/candidate.py"])
    assert registry_mod._sandbox_marker_is_genuine() is True


def test_without_the_marker_the_runner_script_still_cannot_compile(registry_mod, monkeypatch):
    monkeypatch.delenv("HOPEFX_SANDBOX", raising=False)
    monkeypatch.setattr(sys, "argv", ["/tmp/hopefx-sandbox-abc123/candidate.py"])
    assert registry_mod._sandbox_marker_is_genuine() is False


def test_the_agent_returns_validated_code_and_never_loads_it(monkeypatch):
    """`LLM_CODE_EXECUTION_ENABLED=true` must not mean "execute it here"."""
    import importlib

    from brain import llm_agent

    monkeypatch.setenv("LLM_CODE_EXECUTION_ENABLED", "true")
    importlib.reload(llm_agent)
    try:
        code = (
            "class GeneratedStrategy:\n"
            "    def analyze(self, data):\n"
            "        return {}\n"
            "    def generate_signal(self, analysis):\n"
            "        return None\n"
        )
        instance, error = llm_agent._compile_strategy(code)
        assert instance is None, "no strategy object may be created in this process"
        assert error == llm_agent._VALIDATED_NOT_LOADED
    finally:
        monkeypatch.delenv("LLM_CODE_EXECUTION_ENABLED", raising=False)
        importlib.reload(llm_agent)


def test_the_agent_module_has_no_in_process_loader_left():
    """A grep cannot prove containment; it can prove the loader is gone.

    `exec_module` legitimately appears inside the *sandbox child's* script text
    that this function sends to the runner — what must not appear is the
    parent-side import of the same file.
    """
    import inspect

    from brain import llm_agent

    source = inspect.getsource(llm_agent._compile_strategy)
    assert 'spec_from_file_location("_gen_strategy", tmp_path)' not in source, (
        "the parent still imports the generated module by path"
    )
    assert "return cls(), None" not in source, "the parent still instantiates generated code"
