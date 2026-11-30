"""The benchmark harness: baselines, purged walk-forward, Holm over the family, UNMEASURED, ledger."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.benchmark import data as bdata
from ml.benchmark.harness import (
    NOT_RUN,
    PASS,
    UNMEASURED,
    BenchmarkSpec,
    folds_by_date,
    run_benchmark,
)
from ml.experiment_tracker import ExperimentStore, sha256_file
from ml.validation.multiple_testing import holm_adjust
from tests.unit.ml_benchmark_synthetic import write_h1

START, END = dt.date(2021, 1, 4), dt.date(2024, 6, 28)
SMALL = {"min_train": 200, "block_dates": 10, "n_boot": 200}


@pytest.fixture(autouse=True, scope="module")
def _one_openmp_thread():
    """Fit the benchmark models on one OpenMP thread.

    Test speed only: the harness code, data and assertions are unchanged. With
    the default thread count, HistGradientBoosting's OpenMP workers contend for
    the CPU on a loaded host, and under the coverage gate's tracer this module
    exceeded the 120 s per-test limit (measured 2026-11-30: 61 s -> 28 s for
    the gate's 64-test set on one thread; it timed out at load average 6).
    """
    from threadpoolctl import threadpool_limits

    with threadpool_limits(limits=1, user_api="openmp"):
        yield


@pytest.fixture(scope="module")
def raw(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("raw")
    write_h1(d, "EURUSD", start=START, end=END, seed=1)
    write_h1(d, "GBPUSD", start=START, end=END, seed=2)
    write_h1(d, "USDJPY", start=dt.date(2024, 1, 2), end=END, seed=3)  # too short
    return d


@pytest.fixture(scope="module")
def report(raw: Path) -> dict:
    spec = BenchmarkSpec(
        symbols=("EURUSD", "GBPUSD", "USDJPY", "XAGUSD"),
        targets={"vol": (1,), "adverse": (5,), "direction": (1,)},
        **SMALL,
    )
    return run_benchmark(spec, raw_dir=raw)


def _rows(report: dict, **match) -> list[dict]:
    return [t for t in report["trials"] if all(t[k] == v for k, v in match.items())]


def test_har_beats_persistence_on_persistent_volatility(report: dict) -> None:
    for unit in ("EURUSD", "GBPUSD", "POOLED"):
        (t,) = _rows(report, unit=unit, target="vol", candidate="har", baseline="persistence")
        assert t["status"] == PASS, t
        assert t["mse_candidate"] < t["mse_baseline"]
        assert t["diff"]["ci_low"] > 0
        assert t["oos_end"] < bdata.FROZEN_TEST_START.isoformat()


def test_a_symbol_without_history_is_unmeasured_with_the_reason_never_skipped(report: dict) -> None:
    rows = _rows(report, unit="XAGUSD")
    assert rows, "a missing symbol must still appear in the report"
    for t in rows:
        if t["target"] == "direction":
            continue
        assert t["status"] == UNMEASURED
        assert "no committed H1 history" in t["reason"]
        assert t["p"] is None
        assert "mse_candidate" not in t and "accuracy_candidate" not in t  # nothing zero-filled
    assert report["data"]["XAGUSD"]["status"] == UNMEASURED


def test_a_symbol_with_too_little_history_is_unmeasured(report: dict) -> None:
    for t in _rows(report, unit="USDJPY", target="vol"):
        assert t["status"] == UNMEASURED
        assert "usable development dates" in t["reason"]


def test_direction_is_run_now_that_the_owner_approved_it(report: dict) -> None:
    # Owner, 2026-11-29: direction training per symbol is approved, development rows only.
    rows = _rows(report, target="direction")
    assert rows and not any(t["status"] == NOT_RUN for t in rows)
    assert report["trained_scope"] == ["adverse", "direction", "regime", "vol"]


def test_holm_runs_over_every_declared_trial_including_unmeasured(report: dict) -> None:
    family = [t for t in report["trials"] if t["status"] != NOT_RUN]
    assert report["family_size"] == len(family)
    assert len(family) > 10
    assert [t["p_holm"] for t in family] == pytest.approx(holm_adjust([t["p"] for t in family]))
    for t in family:
        assert t["p_holm"] >= (t["p"] if t["p"] is not None else 1.0) - 1e-12
    assert all(t["p_holm"] == 1.0 for t in family if t["status"] == UNMEASURED)


def test_a_trial_needs_both_the_ci_and_the_holm_p_to_pass(report: dict) -> None:
    alpha = report["spec"]["alpha"]
    for t in report["trials"]:
        if t["status"] == PASS:
            assert t["diff"]["ci_low"] > 0 and t["p_holm"] < alpha


def test_the_report_has_no_nan_and_round_trips_as_json(report: dict) -> None:
    text = json.dumps(report, allow_nan=False)
    assert json.loads(text)["schema"] == "hopefx.ml_benchmark/1"


def test_direction_runs_and_reports_a_deflated_sharpe_when_in_scope(raw: Path) -> None:
    spec = BenchmarkSpec(symbols=("EURUSD", "GBPUSD"), targets={"direction": (1,)}, pooled=False, **SMALL)
    rep = run_benchmark(spec, raw_dir=raw, trained_scope=frozenset({"direction"}))
    rows = rep["trials"]
    assert len(rows) == 4 and all(t["status"] in ("PASS", "FAIL") for t in rows)
    for t in rows:
        assert "skill_over_base_rate" in t
        assert t["deflated_sharpe"].get("n_trials") == 4 or "unmeasured" in t["deflated_sharpe"]
        assert "_strategy_returns" not in t
    # A random walk has no direction skill: nothing may pass.
    assert not any(t["status"] == PASS for t in rows)


def test_each_run_is_one_ledger_entry_with_the_report_as_its_hashed_artifact(raw: Path, tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "runs.jsonl")
    out = tmp_path / "report.json"
    spec = BenchmarkSpec(symbols=("EURUSD",), targets={"vol": (1,)}, pooled=False, **SMALL)
    rep = run_benchmark(spec, raw_dir=raw, report_path=out, store=store, author="Analyst", git_commit="abc1234")
    (run,) = store.runs()
    assert run.run_id == rep["ledger_run_id"] == json.loads(out.read_text())["ledger_run_id"]
    assert run.artifacts == {str(out): sha256_file(out)}
    assert run.metrics["family_size"] == 3.0
    assert "sha256:" + run.datasets[0].sha256 == rep["data"]["EURUSD"]["development_bars_digest"]
    assert run.approvals == ()  # the harness never approves anything


def test_a_ledger_entry_without_an_author_is_refused(raw: Path, tmp_path: Path) -> None:
    spec = BenchmarkSpec(symbols=("EURUSD",), targets={"vol": (1,)}, pooled=False, **SMALL)
    with pytest.raises(ValueError, match="author"):
        run_benchmark(spec, raw_dir=raw, report_path=tmp_path / "r.json", store=ExperimentStore(tmp_path / "s"))


def test_walk_forward_folds_are_purged_embargoed_and_only_look_back() -> None:
    dates = np.repeat(pd.bdate_range("2020-01-01", periods=400).to_numpy(), 2)  # two symbols per date
    spec = BenchmarkSpec(min_train=150, n_folds=4, embargo=5)
    ud = np.unique(dates)
    folds = list(folds_by_date(dates, horizon=5, spec=spec))
    assert len(folds) == 4
    for tr, va in folds:
        last_train = np.searchsorted(ud, dates[tr].max())
        first_val = np.searchsorted(ud, dates[va].min())
        assert last_train + 5 + 5 <= first_val  # purge = horizon, then the embargo
        assert not set(dates[tr]) & set(dates[va])


def test_features_do_not_look_ahead(tmp_path: Path) -> None:
    write_h1(tmp_path, "EURUSD", start=START, end=END, seed=4)
    daily, _ = bdata.daily_from_h1(bdata.load_h1("EURUSD", raw_dir=tmp_path))
    base = bdata.symbol_table(daily, "EURUSD")
    cut = len(daily) - 60
    bumped = daily.copy()
    bumped.iloc[cut:, bumped.columns.get_indexer(["open", "high", "low", "close", "rv"])] *= 3.0
    after = bdata.symbol_table(bumped, "EURUSD")
    feats = bdata.VOL_X + bdata.regime_features(5) + bdata.adverse_features(5)
    feats += [c for c in base.columns if c.startswith("dir_")]
    pd.testing.assert_frame_equal(base.loc[: cut - 1, feats], after.loc[: cut - 1, feats])
    assert not base.loc[cut:, "lrv_d"].equals(after.loc[cut:, "lrv_d"])  # the perturbation is real


def test_unknown_targets_and_bad_horizons_are_refused() -> None:
    with pytest.raises(ValueError):
        BenchmarkSpec(targets={"price": (1,)})
    with pytest.raises(ValueError):
        BenchmarkSpec(targets={"vol": (0,)})
