"""Regression promotion gate: baseline CI, Holm over a required family, margin, human approval, no activation."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.experiment_tracker import ExperimentStore, TrackerError
from ml.loop.regression_promotion import (
    METRIC,
    Forecast,
    OOSEvidence,
    RegressionPromotionDesk,
    RegressionPromotionRefused,
    evaluate_regression_challenger,
)
import itertools

REPO = Path(__file__).resolve().parents[2]
N_DATES, H, EMBARGO = 600, 1, 5
FAST = {"block_dates": 10, "n_boot": 300}


def _walk_forward(n: int, *, min_train: int = 200, n_folds: int = 4) -> tuple:
    edges = np.linspace(min_train, n, n_folds + 1).astype(int)
    return tuple((tuple(range(0, a - H - EMBARGO)), tuple(range(a, b))) for a, b in itertools.pairwise(edges))


def _world(seed: int = 0):
    rng = np.random.default_rng(seed)
    axis = tuple(str(d.date()) for d in pd.bdate_range("2018-01-01", periods=N_DATES))
    signal = np.cumsum(rng.standard_normal(N_DATES)) * 0.1
    y_all = signal + rng.standard_normal(N_DATES) * 0.5
    folds = _walk_forward(N_DATES)
    scored = sorted({i for _, va in folds for i in va})
    ev = OOSEvidence(
        dataset_id="synthetic-vol",
        y=tuple(float(y_all[i]) for i in scored),
        dates=tuple(axis[i] for i in scored),
        folds=folds,
        label_end=tuple(min(i + H, N_DATES - 1) for i in range(N_DATES)),
        all_dates=axis,
    )
    sig = np.asarray([signal[i] for i in scored])
    persistence = np.asarray([y_all[i - 1] for i in scored])
    return ev, sig, persistence, rng


def _fc(name: str, values) -> Forecast:
    return Forecast(name, tuple(float(v) for v in values))


def test_a_clearly_better_forecast_wins_against_baseline_with_no_incumbent() -> None:
    ev, sig, pers, _ = _world()
    res = evaluate_regression_challenger(
        ev, challenger=_fc("har", sig), baseline=_fc("persistence", pers), incumbent=None, family_pvalues=(), **FAST
    )
    assert res.won, res.reasons
    assert res.challenger_metrics[METRIC] > 0.3
    assert res.family_size == 1


def test_the_family_is_required_and_has_no_default() -> None:
    ev, sig, pers, _ = _world()
    with pytest.raises(TypeError):
        evaluate_regression_challenger(ev, challenger=_fc("c", sig), baseline=_fc("b", pers), incumbent=None)
    with pytest.raises(TypeError):
        evaluate_regression_challenger(
            ev, challenger=_fc("c", sig), baseline=_fc("b", pers), incumbent=None, family_pvalues=None
        )


def test_holm_over_the_declared_family_can_turn_a_raw_pass_into_a_fail() -> None:
    ev, sig, pers, _ = _world(seed=1)
    alone = None
    noise = np.random.default_rng(5).standard_normal(len(sig))
    for scale in np.linspace(0.1, 0.3, 21):  # a small, real improvement blurred by noise
        weak = pers + 0.1 * (sig - pers) + scale * noise
        res = evaluate_regression_challenger(
            ev,
            challenger=_fc("weak", weak),
            baseline=_fc("p", pers),
            incumbent=None,
            family_pvalues=(),
            margin=0.0,
            **FAST,
        )
        if res.won and 1e-6 < res.challenger_metrics["oos_p_vs_baseline"] < 0.01:
            alone = res
            break
    assert alone is not None, "no noise scale gave a marginal single-trial pass"
    p = alone.challenger_metrics["oos_p_vs_baseline"]
    family = [0.9] * math.ceil(0.05 / p)
    crowded = evaluate_regression_challenger(
        ev,
        challenger=_fc("weak", weak),
        baseline=_fc("p", pers),
        incumbent=None,
        family_pvalues=family,
        margin=0.0,
        **FAST,
    )
    assert not crowded.won
    assert any("Holm-adjusted" in r for r in crowded.reasons)
    assert crowded.family_size == len(family) + 1


def test_worse_than_baseline_fails_on_the_ci() -> None:
    ev, sig, pers, _ = _world()
    res = evaluate_regression_challenger(
        ev, challenger=_fc("bad", pers + 0.5), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), **FAST
    )
    assert not res.won
    assert any("does not beat baseline" in r for r in res.reasons)


def test_a_challenger_must_beat_the_incumbent_by_the_margin() -> None:
    ev, sig, pers, rng = _world()
    tie = sig + rng.standard_normal(len(sig)) * 1e-4
    res = evaluate_regression_challenger(
        ev,
        challenger=_fc("new", tie),
        baseline=_fc("p", pers),
        incumbent=_fc("old", sig),
        family_pvalues=(),
        margin=0.01,
        **FAST,
    )
    assert not res.won
    assert any("incumbent + margin" in r for r in res.reasons)
    assert any("does not beat incumbent" in r for r in res.reasons)
    assert res.incumbent_metrics is not None


def test_with_no_incumbent_the_bar_is_the_baseline_plus_the_margin() -> None:
    ev, sig, pers, rng = _world(seed=2)
    weak = pers + 0.07 * (sig - pers)
    res = evaluate_regression_challenger(
        ev, challenger=_fc("weak", weak), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), margin=0.5, **FAST
    )
    assert not res.won
    assert any("baseline + margin 0.5000" in r for r in res.reasons)


def test_a_leaking_fold_refuses_the_evaluation() -> None:
    ev, sig, pers, _ = _world()
    (tr, va), *rest = ev.folds
    leaky = ((tuple(range(0, min(va) + 3)), va), *rest)  # trains on its own validation dates
    bad = OOSEvidence(ev.dataset_id, ev.y, ev.dates, leaky, ev.label_end, all_dates=ev.all_dates)
    res = evaluate_regression_challenger(
        bad, challenger=_fc("c", sig), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), **FAST
    )
    assert not res.won
    assert any("leaks" in r for r in res.reasons)


def test_an_unpurged_label_window_refuses_the_evaluation() -> None:
    ev, sig, pers, _ = _world()
    (tr, va), *rest = ev.folds
    unpurged = ((tuple(range(0, min(va))), va), *rest)  # last train label (t+1) reaches the validation start
    bad = OOSEvidence(ev.dataset_id, ev.y, ev.dates, unpurged, ev.label_end, all_dates=ev.all_dates)
    res = evaluate_regression_challenger(
        bad, challenger=_fc("c", sig), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), **FAST
    )
    assert any("leaks" in r for r in res.reasons)


def test_in_sample_rows_refuse_the_evaluation() -> None:
    ev, sig, pers, _ = _world()
    extra = ev.all_dates[10]  # a training date, never in a validation fold
    bad = OOSEvidence(ev.dataset_id, (*ev.y, 0.0), (*ev.dates, extra), ev.folds, ev.label_end, all_dates=ev.all_dates)
    res = evaluate_regression_challenger(
        bad,
        challenger=_fc("c", [*sig, 0.0]),
        baseline=_fc("p", [*pers, 0.0]),
        incumbent=None,
        family_pvalues=(),
        **FAST,
    )
    assert any("in-sample" in r for r in res.reasons)


def test_a_non_finite_prediction_refuses_the_evaluation() -> None:
    ev, sig, pers, _ = _world()
    broken = sig.copy()
    broken[5] = np.nan
    res = evaluate_regression_challenger(
        ev, challenger=_fc("c", broken), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), **FAST
    )
    assert not res.won and any("non-finite" in r for r in res.reasons)


# ---------------------------------------------------------------- the desk


def _desk(tmp_path: Path) -> RegressionPromotionDesk:
    clock = lambda: datetime(2026, 11, 24, tzinfo=timezone.utc)  # noqa: E731
    return RegressionPromotionDesk(
        ExperimentStore(tmp_path / "runs.jsonl", clock=clock), tmp_path / "decisions.jsonl", clock=clock
    )


def _winning(tmp_path: Path):
    ev, sig, pers, _ = _world()
    res = evaluate_regression_challenger(
        ev, challenger=_fc("har", sig), baseline=_fc("persistence", pers), incumbent=None, family_pvalues=(), **FAST
    )
    art = tmp_path / "har.json"
    art.write_text('{"coef": [1, 2, 3]}')
    return res, art


PROTECTED = [
    REPO / "ml/component_skill_ledger.json",
    REPO / "ml/saved_models/registry.json",
    REPO / "ml/saved_models/model_checksums.json",
]


def test_approved_winner_is_only_declared_eligible_and_nothing_is_activated(tmp_path: Path) -> None:
    before = {p: p.read_bytes() for p in PROTECTED if p.is_file()}
    assert before, "the protected files must exist for this test to mean anything"
    desk = _desk(tmp_path)
    res, art = _winning(tmp_path)
    prop = desk.propose(
        component="har_vol",
        artifact_path=art,
        evaluation=res,
        proposer="Analyst",
        git_commit="abc1234",
        feature_set_id="ml.benchmark.data:v1",
    )
    desk.approve(prop.proposal_id, "Owner")
    record = desk.promote(prop.proposal_id)
    assert record["event"] == "eligible" and record["activated"] is False
    assert {p: p.read_bytes() for p in before} == before
    assert "eligible" in (tmp_path / "decisions.jsonl").read_text()


def test_promotion_without_a_human_approval_is_refused(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    res, art = _winning(tmp_path)
    prop = desk.propose(
        component="har_vol",
        artifact_path=art,
        evaluation=res,
        proposer="Analyst",
        git_commit="abc1234",
        feature_set_id="fs",
    )
    with pytest.raises(RegressionPromotionRefused, match="human approver"):
        desk.promote(prop.proposal_id)


@pytest.mark.parametrize("approver", ["Analyst", "analyst", "claude", "ci-bot", "agent-7"])
def test_the_proposer_and_automated_identities_cannot_approve(tmp_path: Path, approver: str) -> None:
    desk = _desk(tmp_path)
    res, art = _winning(tmp_path)
    prop = desk.propose(
        component="har_vol",
        artifact_path=art,
        evaluation=res,
        proposer="Analyst",
        git_commit="abc1234",
        feature_set_id="fs",
    )
    with pytest.raises(TrackerError):
        desk.approve(prop.proposal_id, approver)


def test_a_losing_evaluation_is_refused_even_with_approval(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    ev, sig, pers, _ = _world()
    res = evaluate_regression_challenger(
        ev, challenger=_fc("bad", pers + 0.5), baseline=_fc("p", pers), incumbent=None, family_pvalues=(), **FAST
    )
    art = tmp_path / "bad.json"
    art.write_text("{}")
    prop = desk.propose(
        component="v", artifact_path=art, evaluation=res, proposer="Analyst", git_commit="abc1234", feature_set_id="fs"
    )
    desk.approve(prop.proposal_id, "Owner")
    with pytest.raises(RegressionPromotionRefused, match="did not win"):
        desk.promote(prop.proposal_id)


def test_a_tampered_artifact_is_refused_after_approval(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    res, art = _winning(tmp_path)
    prop = desk.propose(
        component="v", artifact_path=art, evaluation=res, proposer="Analyst", git_commit="abc1234", feature_set_id="fs"
    )
    desk.approve(prop.proposal_id, "Owner")
    art.write_text('{"coef": [9]}')
    with pytest.raises(RegressionPromotionRefused, match="hash mismatch"):
        desk.promote(prop.proposal_id)
