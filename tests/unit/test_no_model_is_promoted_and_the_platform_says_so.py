"""Nothing is promoted, and the platform must say so instead of serving nothing.

On 2026-11-05 the registry named `xgb_horizon5_v3` as `active_version` while that
entry's state was `quarantined`: its 57.34% OOS comes from a window containing
synthetic flat bars, its clean-data accuracy 0.534 sits below that window's
0.5578 baseline, and no AUC confidence bound exists. `active_version()` therefore
returned `None` — correctly — and eight consumers that ask it (live inference,
continuous learning, the eval gate, the component ledger, the API surface) all
refused to serve. The platform had no model at all, and the only trace of that
was an ERROR log line repeated once per call.

The owner's decision on that reading: no promotion. The absence is made explicit
— a registry block that states nothing is promoted and why, one recorded paper
substitute with its caveat carried on the predictor, a council reading, and a
health component that never says "healthy" while nothing is promoted.

These tests hold the decision, including the parts that are easy to undo by
accident: the paper substitute must never be reachable in live mode, and no
staging row may claim the quarantined model's bytes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REGISTRY = Path(__file__).resolve().parents[2] / "ml" / "saved_models" / "registry.json"
QUARANTINED = "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"


def _manifest() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


# ── the registry's answer ────────────────────────────────────────────────────


def test_nothing_is_promoted_and_the_registry_says_why():
    from ml.model_registry import ModelRegistry

    state = ModelRegistry(REGISTRY).serving_state()
    assert state["promoted"] is None, "a model became promoted without this test being updated"
    assert state["pointer"] == "xgb_horizon5_v3"
    assert state["pointer_state"] == "quarantined"
    assert "No version passes the promotion gate" in state["reason"]
    assert state["assessed_at"], "the serving answer carries no assessment date"


def test_active_version_is_none_because_the_pointer_is_quarantined():
    from ml.model_registry import ModelRegistry

    assert ModelRegistry(REGISTRY).active_version() is None


def test_the_paper_substitute_is_recorded_with_its_caveat():
    from ml.model_registry import ModelRegistry

    paper = ModelRegistry(REGISTRY).paper_serving(mode="paper")
    assert paper is not None
    assert paper["version"] == "xgb_horizon5_fs2_clean_candidate"
    assert "0.5206" in paper["caveat"] and "0.6508" in paper["caveat"]
    assert "AUC 0.481" in paper["caveat"]
    assert "never for live risk sizing" in paper["caveat"]


def test_the_paper_substitute_is_unreachable_in_live_mode():
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry(REGISTRY)
    assert registry.paper_serving(mode="live") is None
    assert registry.paper_serving_path(mode="live") is None


def test_serving_mode_defaults_to_paper_and_only_live_flags_change_it(monkeypatch):
    from ml.model_registry import serving_mode

    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    monkeypatch.delenv("FEATURE_LIVE_TRADING", raising=False)
    assert serving_mode() == "paper"
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    assert serving_mode() == "live"
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "false")
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")
    assert serving_mode() == "live"


def test_a_promoted_model_suppresses_the_paper_substitute(tmp_path):
    """If something is promoted, the substitute must not be reachable at all."""
    from ml.model_registry import ModelRegistry

    manifest = _manifest()
    manifest["active_version"] = "stacking_ensemble_v1"
    manifest["versions"]["stacking_ensemble_v1"]["state"] = "active"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    registry = ModelRegistry(path)
    assert registry.serving_state()["promoted"] == "stacking_ensemble_v1"
    assert registry.paper_serving(mode="paper") is None


def test_a_registry_with_no_paper_block_substitutes_nothing(tmp_path):
    from ml.model_registry import ModelRegistry

    manifest = _manifest()
    manifest.pop("serving", None)
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert ModelRegistry(path).paper_serving(mode="paper") is None


def test_a_paper_block_naming_a_missing_version_substitutes_nothing(tmp_path):
    from ml.model_registry import ModelRegistry

    manifest = _manifest()
    manifest["serving"]["paper"]["version"] = "a_version_that_does_not_exist"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert ModelRegistry(path).paper_serving(mode="paper") is None


# ── the predictor carries the caveat, not just the version ───────────────────


def test_the_predictor_serves_the_paper_model_with_its_caveat_attached():
    from ml.live_inference import AdvancedModelPredictor

    predictor = AdvancedModelPredictor()
    assert predictor.version == "xgb_horizon5_fs2_clean_candidate"
    assert "0.5206" in predictor.evidence_caveat and "0.6508" in predictor.evidence_caveat
    assert predictor.target_horizon_bars == 5


def test_the_predictor_loads_the_labelled_artifact():
    from ml.live_inference import AdvancedModelPredictor

    predictor = AdvancedModelPredictor()
    assert predictor._load() is True, "the recorded paper substitute could not be loaded"
    assert predictor._model is not None


def test_live_mode_gets_no_paper_substitute_and_no_caveat(monkeypatch):
    """The gate that stops a quarantined model sizing live risk."""
    from ml.live_inference import AdvancedModelPredictor

    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    predictor = AdvancedModelPredictor()
    assert predictor.version != "xgb_horizon5_v3", "a paper substitute was served in live mode"
    assert predictor.evidence_caveat == ""


# ── the council reading ──────────────────────────────────────────────────────


def _reading(value):
    from ai.council.session import interpret

    return interpret("system_ops", "model_serving", {"available": True, **value})


def test_the_council_says_no_model_is_promoted_and_names_the_substitute():
    from ai.departments.system_ops import model_serving

    r = _reading(model_serving(operator="audit"))
    assert (r.stance, r.severity) == ("concern", "warning")
    assert "no model is promoted" in r.summary
    assert "xgb_horizon5_v3 is quarantined" in r.summary
    assert "Paper inference uses xgb_horizon5_fs2_clean_candidate" in r.summary
    assert ".." not in r.summary, "the reason and the sentence were concatenated twice"


def test_a_promoted_model_reads_clear():
    r = _reading({"promoted": "xgb_horizon5_v9", "pointer": "xgb_horizon5_v9", "pointer_state": "active"})
    assert (r.stance, r.severity) == ("clear", "info")
    assert "xgb_horizon5_v9 is promoted" in r.summary


def test_nothing_promoted_and_no_substitute_is_critical():
    r = _reading({"promoted": None, "pointer": "xgb_horizon5_v3", "pointer_state": "quarantined", "paper": None})
    assert (r.stance, r.severity) == ("concern", "critical")
    assert "inference refuses" in r.summary


def test_the_reading_is_part_of_the_council_and_answers_its_own_question():
    from ai.council.session import COUNCIL_ACTIONS, TOPIC_BY_ACTION

    assert ("system_ops", "model_serving") in COUNCIL_ACTIONS
    assert TOPIC_BY_ACTION["model_serving"] == "model_serving"


def test_the_department_action_is_registered_and_reachable():
    from ai.departments import build_tool_bus

    bus = build_tool_bus(live_mode=False)
    result = bus.invoke("system_ops.model_serving", operator="audit", allowed_actions={"system_ops.model_serving"})
    assert result.value["available"] is True
    assert result.value["promoted"] is None


# ── health ───────────────────────────────────────────────────────────────────


def test_health_never_reports_a_loaded_model_as_healthy_when_nothing_is_promoted():
    import asyncio

    from api.health import _check_ml_model

    status = asyncio.run(_check_ml_model())
    assert status.status != "healthy", "a loaded paper substitute was reported as a healthy model"
    assert "no model is promoted" in status.detail or "not loaded" in status.detail


def test_the_health_summary_names_the_pointer_and_its_state():
    from api.health import _model_serving_state

    summary = _model_serving_state()["summary"]
    assert "no model is promoted" in summary
    assert "xgb_horizon5_v3 is quarantined" in summary


# ── registry hygiene: the owner's three decisions ────────────────────────────


def test_the_two_aliases_are_retired_and_say_the_digest_is_shared():
    manifest = _manifest()["versions"]
    for name in ("advanced_oos_v1", "advanced_oos_v2"):
        entry = manifest[name]
        assert entry["state"] == "retired", f"{name} is still staged"
        assert QUARANTINED[:12] in entry["retired_reason"]
        assert entry["retired_at"]


def test_the_three_component_models_are_restored_to_staging_with_no_evidence():
    manifest = _manifest()["versions"]
    for name in ("rf_gcf_v1", "rf_xauusd_v1", "stacking_ensemble_v1"):
        entry = manifest[name]
        assert entry["state"] == "staging", f"{name} was not restored"
        assert entry["evidence"] == "none"
        assert entry["restored_reason"]
        assert entry["authoritative"] is False


def test_no_staging_row_claims_the_quarantined_bytes():
    """One artifact, one identity: the defect that let three rows masquerade as models."""
    manifest = _manifest()["versions"]
    sharing = [
        name
        for name, entry in manifest.items()
        if entry.get("sha256") == QUARANTINED and entry.get("state") == "staging"
    ]
    assert sharing == [], f"staging rows pointing at the quarantined artifact: {sharing}"


def test_the_staged_candidate_is_the_only_distinct_one():
    manifest = _manifest()["versions"]
    staged = {name: entry for name, entry in manifest.items() if entry.get("state") == "staging"}
    assert "xgb_horizon5_v4_candidate" in staged
    distinct = {entry.get("sha256") for entry in staged.values()}
    assert QUARANTINED not in distinct


@pytest.mark.parametrize("name", ["advanced_oos_v1", "advanced_oos_v2"])
def test_a_retired_alias_still_resolves_to_its_artifact(name):
    """Retiring a row is bookkeeping; the bytes are still on disk and still checked."""
    import hashlib

    manifest = _manifest()["versions"]
    entry = manifest[name]
    artifact = Path(entry["file"])
    assert entry["state"] == "retired"
    assert artifact.is_file()
    assert hashlib.sha256(artifact.read_bytes()).hexdigest() == entry["sha256"]


# ── the HTTP surface says it too ────────────────────────────────────────────


def test_ml_health_payload_carries_the_serving_answer():
    """`model_loaded` is not `promoted`, and the health payload now says both."""
    from api.ml import _serving_state

    serving = _serving_state()
    assert serving["promoted"] is None
    assert serving["pointer"] == "xgb_horizon5_v3"
    assert serving["pointer_state"] == "quarantined"
    assert "gate" in serving["reason"].lower()
    assert serving["paper"]["version"] == "xgb_horizon5_fs2_clean_candidate"


def test_ml_health_response_schema_accepts_the_serving_block():
    from api.ml import MLHealthResponse

    payload = MLHealthResponse(
        status="degraded",
        model_loaded=True,
        model_id="xgb_horizon5_v3",
        feature_count=0,
        oos_accuracy=None,
        last_trained_at=None,
        predict_count=0,
        fallback_count=0,
        last_latency_ms=0.0,
        calibrator_available=False,
        online_learning_enabled=False,
        mtf_fusion_enabled=False,
        threshold_long=0.58,
        threshold_short=0.42,
        checked_at="2026-11-05T00:00:00Z",
        serving={"promoted": None, "reason": "no version passes the promotion gate"},
    ).model_dump()
    assert payload["model_loaded"] is True
    assert payload["serving"]["promoted"] is None


def test_a_registry_failure_is_reported_rather_than_crashing_health(monkeypatch):
    import ml.model_registry as registry_mod
    from api.ml import _serving_state

    def boom():
        raise RuntimeError("registry unreadable")

    monkeypatch.setattr(registry_mod, "get_registry", boom)
    serving = _serving_state()
    assert serving["promoted"] is None
    assert "could not be read" in serving["reason"]
