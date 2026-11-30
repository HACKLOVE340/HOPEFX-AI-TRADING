# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gate M's committed, hash-chained trial ledger, and its development-only window.

Owner decisions 2026-11-30:
(1) the DSR's N comes from an append-only, hash-chained ledger committed to the
    repository, so CI can read it; fewer than two distinct trials is Unmeasured;
(2) identical reruns count once, by configuration hash;
(3) Gate M scores on development data only — no bar on or after
    ``ml.benchmark.data.FROZEN_TEST_START`` is ever read.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pandas as pd
import pytest

from ml.validation import trial_ledger as tl
from ml.validation.selection_bias import Unmeasured

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]


def _metrics(sharpe: float) -> dict[str, float]:
    return {"sharpe": sharpe, "n_obs": 300.0, "skew": 0.0, "kurtosis": 3.0}


def _cfg(i: int) -> dict[str, object]:
    return {"data_sha256": "a" * 64, "horizon": 5, "cost_bps": 2.5, "model": {"n_estimators": i}}


class TestTheChain:
    def test_append_and_verify(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        tl.append(p, _cfg(1), _metrics(0.1))
        tl.append(p, _cfg(2), _metrics(0.05))
        assert tl.verify(p) == []
        assert len(tl.distinct_trials(p)) == 2

    def test_an_edited_entry_breaks_the_chain(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        tl.append(p, _cfg(1), _metrics(0.1))
        tl.append(p, _cfg(2), _metrics(0.05))
        lines = p.read_text().splitlines()
        rec = json.loads(lines[0])
        rec["metrics"]["sharpe"] = 9.9
        lines[0] = json.dumps(rec, sort_keys=True)
        p.write_text("\n".join(lines) + "\n")
        assert tl.verify(p), "an edited trial must be detected"
        assert isinstance(tl.ledger_dsr(p), Unmeasured)

    def test_a_deleted_entry_breaks_the_chain(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        for i in range(3):
            tl.append(p, _cfg(i), _metrics(0.1 * i))
        lines = p.read_text().splitlines()
        p.write_text("\n".join([lines[0], lines[2]]) + "\n")
        assert tl.verify(p)

    def test_append_refuses_to_extend_a_broken_chain(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        tl.append(p, _cfg(1), _metrics(0.1))
        p.write_text(p.read_text().replace('"sharpe": 0.1', '"sharpe": 0.2'))
        with pytest.raises(tl.LedgerError):
            tl.append(p, _cfg(2), _metrics(0.05))


class TestDeduplication:
    def test_an_identical_rerun_is_not_a_new_trial(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        assert tl.append(p, _cfg(1), _metrics(0.1)) is True
        assert tl.append(p, _cfg(1), _metrics(0.1)) is False
        assert len(p.read_text().splitlines()) == 1

    def test_key_order_does_not_change_the_configuration_hash(self) -> None:
        a = {"horizon": 5, "cost_bps": 2.5}
        b = {"cost_bps": 2.5, "horizon": 5}
        assert tl.config_hash(a) == tl.config_hash(b)

    def test_reruns_cannot_turn_unmeasured_into_measured(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        for _ in range(10):
            tl.append(p, _cfg(1), _metrics(0.1))
        out = tl.ledger_dsr(p)
        assert isinstance(out, Unmeasured) and "distinct" in out.reason


class TestTheDsr:
    def test_an_absent_ledger_is_unmeasured(self, tmp_path: Path) -> None:
        assert isinstance(tl.ledger_dsr(tmp_path / "none.jsonl"), Unmeasured)

    def test_a_lucky_best_of_many_fails(self, tmp_path: Path) -> None:
        p = tmp_path / "t.jsonl"
        rng = random.Random(4)
        for i in range(300):
            tl.append(p, _cfg(i), _metrics(rng.gauss(0.0, 0.05)))
        out = tl.ledger_dsr(p)
        assert not isinstance(out, Unmeasured)
        assert out.n_trials == 300
        assert out.dsr < 0.95


class TestTheCommittedLedger:
    def test_it_is_tracked_and_its_chain_verifies(self) -> None:
        import subprocess  # nosec B404

        path = REPO / tl.DEFAULT_LEDGER
        assert path.exists()
        tracked = subprocess.run(  # nosec B603 B607
            ["git", "ls-files", "--error-unmatch", str(tl.DEFAULT_LEDGER)], check=False, cwd=REPO, capture_output=True
        )
        assert tracked.returncode == 0, "the trial ledger must be committed so CI can read it"
        assert tl.verify(path) == []


class TestDevelopmentDataOnly:
    def test_main_never_hands_run_ab_a_bar_on_or_after_the_frozen_split(self, tmp_path, monkeypatch) -> None:
        import ml.ab_baseline as ab
        from ml.benchmark.data import FROZEN_TEST_START

        idx = pd.bdate_range("2023-01-02", "2025-06-30")
        df = ab._synthetic_ohlcv(n=len(idx))
        df.index = idx
        seen: dict[str, pd.Timestamp] = {}

        def spy(frame, **kw):
            seen["max"] = frame.index.max()
            raise SystemExit("spied")

        monkeypatch.setattr(ab, "_synthetic_ohlcv", lambda *a, **k: df)
        monkeypatch.setattr(ab, "run_ab", spy)
        monkeypatch.setattr(sys, "argv", ["ab", "--smoke", "--dev-only"])
        with pytest.raises(SystemExit, match="spied"):
            ab.main()
        assert seen["max"] < pd.Timestamp(FROZEN_TEST_START)

    def test_the_gate_refuses_a_window_reaching_the_frozen_split(self) -> None:
        sys.path.insert(0, str(REPO / "scripts" / "ci"))
        import gate_m_ml_edge as gate_m

        report = {"last_bar_read": "2024-07-10", "dev_only": True}
        assert gate_m._dev_window_problem(report)
        assert gate_m._dev_window_problem({"last_bar_read": "2024-07-09", "dev_only": True}) is None
        assert gate_m._dev_window_problem({}) is not None
