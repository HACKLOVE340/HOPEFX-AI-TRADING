"""The admin switch for which local model answers the presence first.

Owner request 2026-12-16: pick the fine-tuned assistant or Llama 3 in the app.
The choice is `llm_local_model`; these check what may be saved, that the chain
honours it, that Llama 3 stays the default and the fallback, and that a chosen
model the Ollama server does not have is reported, not silently assumed.

Stdlib only: `pytest --noconftest tests/unit/test_presence_local_model_switch.py`.
The route wiring (api/superadmin/platform.py) is checked by reading its source,
because the web stack is not importable everywhere this runs.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.gateway import local_model_choice as choice

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("OLLAMA_MODEL", "LOCAL_MODEL_NAMES", "LOCAL_MODEL_FALLBACKS"):
        monkeypatch.delenv(name, raising=False)
    try:  # the real vision list lives beside the HTTP adapters, which need httpx
        import ai.gateway.adapters  # noqa: F401
    except ImportError:
        from ai.gateway import chain

        monkeypatch.setattr(chain, "_is_vision_family", lambda m: m.split(":", 1)[0].lower().startswith("llava"))


@pytest.mark.parametrize("value", ["hopefx-assistant", "llama3", "llama3:8b", "qwen2.5:3b", "library/llama3", ""])
def test_model_names_are_accepted(value):
    assert choice.validate_local_model(value) == value


def test_none_and_whitespace_mean_the_default():
    assert choice.validate_local_model(None) == ""
    assert choice.validate_local_model("  hopefx-assistant ") == "hopefx-assistant"


@pytest.mark.parametrize(
    "value",
    ["rm -rf /", "llama3; drop", "http://evil/x", "-llama", "a:b:c", "x" * 200, "llama 3", 3, ["llama3"]],
)
def test_what_is_not_a_model_name_is_refused(value):
    with pytest.raises(choice.InvalidLocalModel):
        choice.validate_local_model(value)


def test_default_is_llama3_with_nothing_set():
    report = choice.local_model_report({"llm_local_model": "llama3"}, listed=["llama3:latest"], reachable=True)
    assert report["first"] == "llama3"
    assert report["answering"] == "llama3"
    assert report["source"] == "default"
    assert report["warnings"] == []


def test_choosing_the_assistant_puts_it_first_and_keeps_llama3_behind_it(monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL_NAMES", "llama3")
    report = choice.local_model_report(
        {"llm_local_model": "hopefx-assistant"},
        listed=["hopefx-assistant:latest", "llama3:latest"],
        reachable=True,
    )
    assert [c["model"] for c in report["candidates"]] == ["hopefx-assistant", "llama3"]
    assert report["source"] == "saved"
    assert report["answering"] == "hopefx-assistant"


def test_a_chosen_model_the_server_lacks_is_reported_and_llama3_answers(monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL_NAMES", "llama3")
    report = choice.local_model_report(
        {"llm_local_model": "hopefx-assistant"}, listed=["llama3:latest"], reachable=True
    )
    assert report["candidates"][0] == {"position": 1, "model": "hopefx-assistant", "installed": False}
    assert report["answering"] == "llama3"
    assert any("does not have 'hopefx-assistant'" in w for w in report["warnings"])


def test_unknown_install_state_is_not_reported_as_installed():
    report = choice.local_model_report(
        {"llm_local_model": "hopefx-assistant"},
        listed=None,
        reachable=False,
        unreachable_reason="ollama unreachable (timeout)",
    )
    assert report["installed_known"] is False
    assert all(c["installed"] is None for c in report["candidates"])
    assert report["answering"] is None
    assert report["warnings"] and "did not answer" in report["warnings"][0]


def test_both_choices_are_always_offered_and_vision_models_are_not():
    report = choice.local_model_report({}, listed=["llava:latest", "mistral:latest"], reachable=True)
    names = [o["model"] for o in report["options"]]
    assert names[:2] == ["hopefx-assistant", "llama3"]
    assert "mistral" in names
    assert "llava" not in names


def test_the_route_validates_audits_and_is_superadmin_only():
    src = (ROOT / "api" / "superadmin" / "platform.py").read_text(encoding="utf-8")
    route = src.split('@router.get("/platform/local-models")', 1)[1].split("@router.", 1)[0]
    assert "Depends(_require_superadmin)" in route
    patch = src.split('@router.patch("/platform/config")', 1)[1].split("@router.", 1)[0]
    full = src.split('@router.put("/platform/config/full")', 1)[1].split("@router.", 1)[0]
    for body in (patch, full):
        assert "_refuse_invalid_local_model(" in body
        assert "_audit_local_model_change(" in body
        # Refused before anything is saved.
        assert body.index("_refuse_invalid_local_model(") < body.index("_save_platform_config(")


def test_the_choice_reaches_no_trading_or_approval_code():
    src = (ROOT / "ai" / "gateway" / "local_model_choice.py").read_text(encoding="utf-8")
    for banned in ("risk", "execution", "brokers", "trading", "policy", "signal"):
        assert f"import {banned}" not in src and f"from {banned}" not in src
