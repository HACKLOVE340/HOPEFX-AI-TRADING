"""``scripts/learning_cycle.py`` resolves each decision against its own symbol's bars.

Before: ``--bars`` took one file and ``bars_from_series`` ignores the symbol it
is asked for, so a EURUSD decision was labelled with gold's prices. Now
``--bars SYM=PATH`` may repeat, a decision for a symbol with no bars stays
pending, and the datasets stage reports each symbol separately.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone

import pytest

from scripts import learning_cycle

pytestmark = pytest.mark.unit

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _write_bars(path, closes):
    lines = ["date,close"] + [f"{(T0 + timedelta(days=i)).date().isoformat()},{c}" for i, c in enumerate(closes)]
    path.write_text("\n".join(lines) + "\n")


def _decisions(path, symbols, n=6):
    rows = []
    for s in symbols:
        for i in range(n):
            rows.append(
                {
                    "tenant_id": "platform",
                    "decision_id": f"{s}-{i}",
                    "producer": "p",
                    "component_name": "direction",
                    "component_kind": "model",
                    "symbol": s,
                    "decided_at": (T0 + timedelta(days=i)).isoformat(),
                    "horizon_s": 3 * 86400.0,
                    "direction": 1,
                    "p_up": 0.6,
                }
            )
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def _args(tmp_path, bars, **kw):
    ns = dict(
        tenant="platform",
        decisions=str(tmp_path / "d.jsonl"),
        bars=bars,
        bars_symbol="XAUUSD",
        from_capture=False,
        stages="resolve,datasets",
        component="direction",
        verifier="outcome-resolver",
        proposer="learning-cycle",
        outcomes=str(tmp_path / "o.jsonl"),
        tracker=str(tmp_path / "t.jsonl"),
        decision_log=str(tmp_path / "dl.jsonl"),
        workdir=str(tmp_path / "w"),
        margin=0.01,
        seed=7,
    )
    ns.update(kw)
    return argparse.Namespace(**ns)


def _labels(tmp_path):
    from ai.learning.outcomes import OutcomeLedger

    return {o.decision_id: o for o in OutcomeLedger(tmp_path / "o.jsonl").labelled("platform")}


def test_each_symbol_is_labelled_from_its_own_bars(tmp_path):
    # Gold rises every day, EURUSD falls every day.
    _write_bars(tmp_path / "xau.csv", [100 + i for i in range(20)])
    _write_bars(tmp_path / "eur.csv", [1.2 - 0.01 * i for i in range(20)])
    _decisions(tmp_path / "d.jsonl", ["XAUUSD", "EURUSD"])

    learning_cycle.run_cycle(_args(tmp_path, [f"XAUUSD={tmp_path / 'xau.csv'}", f"EURUSD={tmp_path / 'eur.csv'}"]))

    labels = _labels(tmp_path)
    assert labels["XAUUSD-0"].label == "up"
    assert labels["EURUSD-0"].label == "down", "a EURUSD decision was labelled from gold's bars"


def test_a_symbol_without_bars_stays_pending_rather_than_borrowing_another(tmp_path):
    _write_bars(tmp_path / "xau.csv", [100 + i for i in range(20)])
    _decisions(tmp_path / "d.jsonl", ["XAUUSD", "EURUSD"])

    summary = learning_cycle.run_cycle(_args(tmp_path, [str(tmp_path / "xau.csv")]))

    labels = _labels(tmp_path)
    assert not any(k.startswith("EURUSD") for k in labels)
    assert summary["resolution"]["pending"] >= 6


def test_datasets_are_reported_per_symbol(tmp_path):
    _write_bars(tmp_path / "xau.csv", [100 + (i % 3) for i in range(20)])
    _write_bars(tmp_path / "eur.csv", [1.2 + 0.01 * (i % 2) for i in range(20)])
    _decisions(tmp_path / "d.jsonl", ["XAUUSD", "EURUSD"])

    summary = learning_cycle.run_cycle(
        _args(tmp_path, [f"XAUUSD={tmp_path / 'xau.csv'}", f"EURUSD={tmp_path / 'eur.csv'}"])
    )

    assert set(summary["datasets_by_symbol"]) == {"XAUUSD", "EURUSD"}
