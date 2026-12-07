"""ml asks ml.training_clearance; ai.knowledge owns the rule; no policy means no training."""

from __future__ import annotations

from datetime import datetime, timezone

from ml import training_clearance as tc
from ml.canonical_json import sha256_json


def test_unregistered_policy_clears_nothing(monkeypatch):
    monkeypatch.setattr(tc, "_policy", None)
    assert tc.can_train(object()) is False


def test_importing_the_knowledge_registry_installs_its_rule():
    import ai.knowledge.registry as reg

    assert tc._policy is reg.can_train


def test_clearance_follows_the_knowledge_rule_not_a_copy():
    from ai.knowledge import Asset, can_train
    from ai.knowledge.sources import Source

    import ai.knowledge  # noqa: F401  (ensures the policy is registered)

    asset = Asset.__new__(Asset)  # attributes are never read for this identity check
    seen = []
    old = tc._policy
    tc.register_training_policy(lambda a: seen.append(a) or True)
    try:
        assert tc.can_train(asset) is True and seen == [asset]
    finally:
        tc.register_training_policy(old)
    assert callable(can_train) and Source is not None


def test_ml_packages_do_not_import_ai():
    import pathlib

    for rel in ("finetune/pipeline.py", "governed_training/contract.py", "loop/datasets.py", "pretraining/plan.py"):
        text = (pathlib.Path(__file__).resolve().parents[2] / "ml" / rel).read_text(encoding="utf-8")
        assert "from ai." not in text and "import ai" not in text, rel


def test_outcome_hash_definition_is_shared():
    from ai.learning import outcomes

    value = {"b": 1, "a": [datetime(2030, 1, 1, tzinfo=timezone.utc)]}
    assert outcomes.sha256_json(value) == sha256_json(value)
    assert outcomes.sha256_json is sha256_json
