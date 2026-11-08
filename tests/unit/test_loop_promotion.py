"""WP-4: challenger vs incumbent; promotion only with a margin and a non-proposer human approval."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ml.experiment_tracker import ExperimentStore, TrackerError
from ml.loop.datasets import Row, purged_split
from ml.loop.interfaces import Candidate, Trainer, discover_trainers
from ml.loop.promotion import PromotionDesk, PromotionRefused, evaluate_challenger

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def dataset(n=300):
    rows = []
    for i in range(n):
        x = ((i * 37) % 100) / 100.0
        y = 1.0 if (x > 0.5) != (i % 10 == 0) else 0.0  # 90% separable
        at = T0 + timedelta(days=i)
        rows.append(Row(f"r{i}", at, at + timedelta(days=1), {"x": x}, y))
    return purged_split(rows, consumer="ml_direction", tenant_id="t1", embargo=timedelta(days=1))


GOOD = lambda rows: [r["x"] for r in rows]  # noqa: E731
COIN = lambda rows: [0.5 + 0.01 * ((i * 7) % 3 - 1) for i, _ in enumerate(rows)]  # noqa: E731


def cand(tmp_path: Path, name="challenger") -> Candidate:
    p = tmp_path / f"{name}.bin"
    p.write_bytes(b"artifact-" + name.encode())
    return Candidate(name, "ml_direction", p, GOOD, "fs1", {"k": 1}, 7)


def desk(tmp_path, promoter=None):
    ledger = tmp_path / "ledger.json"
    ledger.write_text(
        json.dumps({"schema": 1, "components": {"direction": {"kind": "model", "metrics": None, "weight": 0.0}}})
    )
    return PromotionDesk(ExperimentStore(tmp_path / "runs.jsonl"), tmp_path / "decisions.jsonl", ledger, promoter)


def proposed(tmp_path, challenger=GOOD, incumbent=COIN, promoter=None):
    ds = dataset()
    ev = evaluate_challenger(challenger, incumbent, ds, margin=0.02)
    d = desk(tmp_path, promoter)
    c = cand(tmp_path)
    c = Candidate(c.name, c.consumer, c.artifact_path, challenger, c.feature_set_id, c.hyperparameters, c.seed)
    prop = d.propose(
        component="direction", candidate=c, evaluation=ev, dataset=ds, proposer="hope-dev", git_commit="abcdef1"
    )
    return d, prop, ev


def test_winner_beats_incumbent_by_margin():
    ev = evaluate_challenger(GOOD, COIN, dataset(), margin=0.02)
    assert ev.won, ev.reasons


def test_loser_is_refused_with_reason():
    ev = evaluate_challenger(COIN, GOOD, dataset(), margin=0.02)
    assert not ev.won and any("does not beat" in r or "base-rate" in r for r in ev.reasons)


def test_leaky_dataset_is_refused():
    ds = dataset()
    leaky = type(ds)(**{**ds.__dict__, "train": ds.train + ds.holdout[:3]})
    ev = evaluate_challenger(GOOD, None, leaky)
    assert not ev.won and ev.reasons[0].startswith("dataset refused")


def test_promotion_without_approval_is_refused(tmp_path):
    d, prop, _ = proposed(tmp_path)
    with pytest.raises(PromotionRefused, match="approver"):
        d.promote(prop.proposal_id)
    assert json.loads(d.ledger_path.read_text())["components"]["direction"]["weight"] == 0.0


def test_proposer_and_automated_identities_cannot_approve(tmp_path):
    d, prop, _ = proposed(tmp_path)
    with pytest.raises(TrackerError):
        d.approve(prop.proposal_id, "hope-dev")
    with pytest.raises(TrackerError):
        d.approve(prop.proposal_id, "claude-agent")


def test_approved_winner_changes_weight_and_is_recorded(tmp_path):
    d, prop, _ = proposed(tmp_path)
    d.approve(prop.proposal_id, "risk-officer")
    rec = d.promote(prop.proposal_id)
    entry = json.loads(d.ledger_path.read_text())["components"]["direction"]
    assert entry["weight"] > 0 and rec["weight"] == entry["weight"]
    assert {r.run_id for r in d.tracker.runs()} >= {prop.challenger_run_id, prop.incumbent_run_id}
    events = [json.loads(line)["event"] for line in d.decision_log.read_text().splitlines()]
    assert events == ["proposed", "approved", "promoted"]


def test_approved_loser_still_refused(tmp_path):
    d, prop, _ = proposed(tmp_path, challenger=COIN, incumbent=GOOD)
    d.approve(prop.proposal_id, "risk-officer")
    with pytest.raises(PromotionRefused):
        d.promote(prop.proposal_id)


def test_registry_failure_leaves_ledger_untouched(tmp_path):
    def boom(name):
        raise RuntimeError("registry gate refused")

    d, prop, _ = proposed(tmp_path, promoter=boom)
    d.approve(prop.proposal_id, "risk-officer")
    before = d.ledger_path.read_text()
    with pytest.raises(RuntimeError):
        d.promote(prop.proposal_id)
    assert d.ledger_path.read_text() == before


def test_tampered_artifact_blocks_promotion(tmp_path):
    d, prop, _ = proposed(tmp_path)
    d.approve(prop.proposal_id, "risk-officer")
    Path(prop.artifact_path).write_bytes(b"swapped")
    with pytest.raises(PromotionRefused, match="hash mismatch"):
        d.promote(prop.proposal_id)


def test_trainer_protocol_and_absent_registry():
    class T:
        name, consumer = "t", "ml_direction"

        def fit(self, dataset, *, workdir, seed):
            raise NotImplementedError

    assert isinstance(T(), Trainer)
    assert discover_trainers("ml.no_such_trainers_pkg") == []
