"""Capital allocation requires trades tied to the exact serving model bytes."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from portfolio import strategy_allocator as allocator


def _evidence(tmp_path):
    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"candidate model")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    evidence = tmp_path / "trade_evidence.json"
    trades = [
        {
            "id": f"trade-{i}",
            "raw_return": 0.0132 if i % 2 else -0.0088,
            "cost_return": 0.0002,
            "net_return": 0.013 if i % 2 else -0.009,
        }
        for i in range(600)
    ]
    evidence.write_text(
        json.dumps(
            {
                "model_sha256": digest,
                "evidence_kind": "realized_trades",
                # F268 (8df9957b1): a realised ledger must also say whose fills
                # these were; `paper_broker` is the honest plane for a fixture.
                "evidence_plane": "paper_broker",
                "annualization_factor": 10,
                "symbols": [{"symbol": "XAUUSD", "trades": trades}],
            }
        )
    )
    from ml.verify_model import validate_trade_evidence

    valid, reason, metrics = validate_trade_evidence(evidence, digest)
    assert valid, reason
    return artifact, evidence, digest, metrics


def _pod(tmp_path):
    artifact, evidence, digest, metrics = _evidence(tmp_path)
    return allocator.StrategyPod(
        name="verified",
        oos_sharpe=metrics["sharpe"],
        oos_n=metrics["n_trades"],
        oos_se=metrics["sharpe_se"],
        model_artifact=str(artifact),
        model_sha256=digest,
        trade_evidence_path=str(evidence),
    )


def test_allocator_reconciles_claimed_sharpe_count_and_se(tmp_path):
    pod = _pod(tmp_path)
    assert pod.gate_passed

    pod.oos_sharpe += 0.5
    assert not pod.gate_passed
    pod.oos_sharpe -= 0.5

    pod.oos_n += 1
    assert not pod.gate_passed
    pod.oos_n -= 1

    pod.oos_se -= 0.01
    assert not pod.gate_passed


def test_registry_revalidates_loaded_pods_and_cached_weights_after_artifact_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr(allocator, "REGISTRY_PATH", tmp_path / "pods.json")
    pod = _pod(tmp_path)
    registry = allocator.ValidatedEdgeRegistry()
    registry.register(pod)
    assert [p.name for p in registry.validated_pods()] == [pod.name]

    loaded = allocator.ValidatedEdgeRegistry()
    assert loaded.get(pod.name).model_sha256 == pod.model_sha256
    instance = allocator.StrategyAllocator.__new__(allocator.StrategyAllocator)
    instance.registry = loaded
    instance._corr_engine = allocator.CorrelationMatrix()
    instance._optimiser = allocator.MeanVarianceOptimiser()
    instance._last_weights = {}
    instance._last_corr = []
    instance._computed_at = None
    assert instance.get_pod_weight(pod.name) > 0

    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"tampered model")
    assert instance.get_pod_weight(pod.name) == 0
    assert instance.compute_weights() == {}
    assert instance._last_weights == {}


def test_pod_without_full_trade_evidence_cannot_receive_capital(tmp_path, monkeypatch):
    monkeypatch.setattr(allocator, "REGISTRY_PATH", tmp_path / "pods.json")
    pod = allocator.StrategyPod("claimed", 2.0, 600, 0.02)
    registry = allocator.ValidatedEdgeRegistry()
    registry.register(pod)
    assert pod.to_dict()["gate_passed"] is False
    assert registry.validated_pods() == []


def test_allocator_denies_evidence_with_different_digest(tmp_path):
    pod = _pod(tmp_path)
    path = tmp_path / "trade_evidence.json"
    data = json.loads(path.read_text())
    data["model_sha256"] = "f" * 64
    path.write_text(json.dumps(data))
    assert not pod.gate_passed


def test_production_pod_revokes_old_version_after_registry_switch(tmp_path, monkeypatch):
    saved = tmp_path / "ml" / "saved_models"
    saved.mkdir(parents=True)
    artifact, evidence, digest, metrics = _evidence(saved)
    pointer = saved / "current.pkl"
    pointer.symlink_to(artifact.name)
    manifest = saved / "registry.json"
    manifest.write_text(
        json.dumps({"active_version": "v1", "versions": {"v1": {"file": str(artifact), "sha256": digest}}})
    )
    monkeypatch.setattr(allocator, "__file__", str(tmp_path / "portfolio" / "strategy_allocator.py"))
    pod = allocator.StrategyPod(
        "xgb_horizon5",
        metrics["sharpe"],
        metrics["n_trades"],
        metrics["sharpe_se"],
        model_artifact=str(artifact),
        model_sha256=digest,
        trade_evidence_path=str(evidence),
    )
    assert pod.gate_passed

    next_artifact = saved / "next.pkl"
    next_artifact.write_bytes(b"new serving model")
    next_digest = hashlib.sha256(next_artifact.read_bytes()).hexdigest()
    manifest.write_text(
        json.dumps({"active_version": "v2", "versions": {"v2": {"file": str(next_artifact), "sha256": next_digest}}})
    )
    pointer.unlink()
    pointer.symlink_to(next_artifact.name)
    assert artifact.is_file()  # old artifact still exists and remains intact
    assert not pod.gate_passed


def test_api_register_contract_includes_model_provenance_fields(tmp_path):
    from api.portfolio_allocator import PodRegisterRequest

    pod = _pod(tmp_path)
    body = PodRegisterRequest(
        name=pod.name,
        oos_sharpe=pod.oos_sharpe,
        oos_n=pod.oos_n,
        oos_se=pod.oos_se,
        model_artifact=pod.model_artifact,
        model_sha256=pod.model_sha256,
        trade_evidence_path=pod.trade_evidence_path,
    )
    assert body.model_sha256 == pod.model_sha256


@pytest.mark.asyncio
async def test_api_register_preserves_evidence_and_rechecks_it(tmp_path, monkeypatch):
    import api.portfolio_allocator as api

    pod = _pod(tmp_path)
    monkeypatch.setattr(allocator, "REGISTRY_PATH", tmp_path / "pods.json")
    registry = allocator.ValidatedEdgeRegistry()
    service = SimpleNamespace(registry=registry)
    monkeypatch.setattr(api, "_get_allocator", lambda: service)
    body = api.PodRegisterRequest(
        name=pod.name,
        oos_sharpe=pod.oos_sharpe,
        oos_n=pod.oos_n,
        oos_se=pod.oos_se,
        model_artifact=pod.model_artifact,
        model_sha256=pod.model_sha256,
        trade_evidence_path=pod.trade_evidence_path,
    )
    result = await api.register_pod(body, user=SimpleNamespace(sub="admin"))
    assert result["gate_passed"] is True
    assert registry.get(pod.name).gate_passed
    (tmp_path / "trade_evidence.json").unlink()
    assert not registry.get(pod.name).gate_passed
