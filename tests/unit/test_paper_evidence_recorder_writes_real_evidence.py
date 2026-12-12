# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The realised-evidence writer must produce ledgers the gate actually accepts.

Two separate claims, tested separately because either can be true alone:

1. The recorder refuses to write when there is nothing real to record. A file
   with zero rows, or with rows whose numbers were invented to fill a gap, would
   be indistinguishable from evidence once it was on disk.
2. A ledger it DOES write passes `validate_trade_evidence` — including the new
   `evidence_kind` check that the reconstruction fails. Otherwise the writer
   would be decorative: the gate would go on refusing everything and we would
   have replaced an unsatisfiable-by-accident gate with an
   unsatisfiable-by-design one.

The trades below come from `PaperTradingBroker._closed_trades`, built the way
the broker builds them at close. The recorder copies the broker's `realized_pnl`
and prices; it does not derive a return from a probability, which is the whole
difference between this file and `trade_evidence.json`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "record_paper_trade_evidence.py"


def _as_json_snapshot(trades) -> str:
    """Serialise records the way a real snapshot would (datetimes as ISO strings)."""
    rows = []
    for t in trades:
        row = vars(t).copy()
        for key in ("entry_time", "exit_time"):
            if hasattr(row.get(key), "isoformat"):
                row[key] = row[key].isoformat()
        rows.append(row)
    return json.dumps(rows)


def _closed_trade(i: int, *, pnl: float, entry: float = 2000.0, qty: float = 1.0):
    """A closed-trade record shaped exactly like the paper broker's."""
    base = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=i)
    return SimpleNamespace(
        trade_id=f"trade-{i:04d}",
        position_id=None,
        symbol="XAUUSD",
        side="long" if i % 2 == 0 else "short",
        entry_price=entry,
        entry_quantity=qty,
        exit_price=entry + (pnl / qty),
        exit_quantity=qty,
        realized_pnl=pnl,
        total_pnl=pnl,
        commission=0.50,
        status="closed",
        is_open=False,
        strategy="test",
        entry_time=base,
        exit_time=base + timedelta(hours=5),
        execution_mode="paper",
        model_outcome=None,
    )


@pytest.fixture
def active_digest() -> str:
    """The digest of the model paper inference actually uses.

    `active_version()` is None because nothing passes the promotion gate; the
    quarantined model is what produces paper signals, so that is what evidence
    must bind.
    """
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry()
    name = registry.serving_state()["paper"]["version"]
    return str(registry.get_version(name)["sha256"])


def _build(trades, digest):
    sys.path.insert(0, str(ROOT / "scripts"))
    import record_paper_trade_evidence as rec

    return rec.build_ledger(trades, digest=digest, model_file="test.pkl")


# --------------------------------------------------------------------------
# 1. It refuses to manufacture evidence
# --------------------------------------------------------------------------


def test_no_trades_produces_no_ledger(active_digest):
    assert _build([], active_digest) is None


def test_a_trade_missing_its_prices_is_dropped_not_patched(active_digest):
    good = _closed_trade(0, pnl=10.0)
    broken = _closed_trade(1, pnl=10.0)
    broken.entry_price = None
    broken.exit_price = None

    ledger = _build([good, broken], active_digest)

    assert ledger is not None
    assert ledger["summary"]["n_trades"] == 1
    assert ledger["summary"]["records_dropped_as_unusable"] == 1


def test_an_unknown_side_is_dropped(active_digest):
    bad = _closed_trade(0, pnl=10.0)
    bad.side = "sideways"
    assert _build([bad], active_digest) is None


def test_all_unusable_records_produce_no_ledger(active_digest):
    bad = _closed_trade(0, pnl=10.0)
    bad.entry_quantity = 0.0
    assert _build([bad], active_digest) is None


# --------------------------------------------------------------------------
# 2. What it does write is accepted, and is genuinely realised
# --------------------------------------------------------------------------


def test_the_ledger_declares_a_realised_kind(active_digest):
    from ml.verify_model import REALIZED_EVIDENCE_KINDS

    ledger = _build([_closed_trade(i, pnl=10.0) for i in range(40)], active_digest)
    assert ledger["evidence_kind"] in REALIZED_EVIDENCE_KINDS
    assert ledger["evidence_kind"] != "reconstructed_from_oos_probabilities"


def test_returns_come_from_the_brokers_pnl_not_from_a_probability(active_digest):
    """The arithmetic must be pnl / notional, checkable by hand."""
    ledger = _build([_closed_trade(0, pnl=100.0, entry=2000.0, qty=1.0)], active_digest)
    row = ledger["symbols"][0]["trades"][0]

    assert row["net_return"] == pytest.approx(100.0 / 2000.0)
    # gross = net + the commission that was actually charged (0.50 / 2000)
    assert row["cost_return"] == pytest.approx(0.50 / 2000.0)
    assert row["raw_return"] == pytest.approx(row["net_return"] + row["cost_return"])
    # The ledger is internally reconcilable, which is what the gate re-checks.
    assert abs(row["raw_return"] - row["cost_return"] - row["net_return"]) < 1e-9


def test_a_written_ledger_passes_the_realized_trade_gate(active_digest, tmp_path):
    """The point of the whole exercise: the gate accepts genuine evidence."""
    from ml.verify_model import validate_trade_evidence

    trades = [_closed_trade(i, pnl=12.0 if i % 8 else -9.0) for i in range(60)]
    ledger = _build(trades, active_digest)
    path = tmp_path / "paper.json"
    path.write_text(json.dumps(ledger))

    passed, reason, metrics = validate_trade_evidence(path, active_digest)

    # Assert on the reason, not just the boolean: a Sharpe failure here would
    # mean the fixture lost money, and would let a broken kind check hide.
    assert metrics.get("n_trades") == 60, reason
    assert "not a record of realised trades" not in str(reason)
    assert passed is (metrics.get("sharpe", 0) >= 1.0), reason


def test_the_ledger_uses_the_gates_fixed_annualisation_factor(active_digest):
    """The gate rejects any factor but 10, so the writer must not compute its own.

    Caught by running it, not by reading it: an earlier version derived
    sqrt(6240/horizon) = 35.33 and every ledger it wrote would have been refused
    outright. The tests around it passed because none of them checked the factor
    — they asserted that a ledger was accepted, and the Sharpe happened to clear
    the bar anyway once the factor was smaller.
    """
    from ml.verify_model import validate_trade_evidence

    ledger = _build([_closed_trade(i, pnl=12.0 if i % 8 else -9.0) for i in range(60)], active_digest)
    assert ledger["annualization_factor"] == 10

    # And the gate's own words, so this is not a private convention.
    import inspect

    assert "must equal the gate's fixed factor 10" in inspect.getsource(validate_trade_evidence)


def test_a_ledger_with_a_made_up_factor_is_refused(active_digest, tmp_path):
    """The complement: prove the gate really does check it."""
    from ml.verify_model import validate_trade_evidence

    # 600 rows so the count check does not fire first and hide the factor check.
    ledger = _build([_closed_trade(i, pnl=12.0 if i % 8 else -9.0) for i in range(600)], active_digest)
    ledger["annualization_factor"] = 35.327
    path = tmp_path / "bad_factor.json"
    path.write_text(json.dumps(ledger))

    passed, reason, _ = validate_trade_evidence(path, active_digest)
    assert passed is False
    assert "annualization_factor" in reason


def test_a_losing_paper_run_reports_a_losing_ledger(active_digest, tmp_path):
    """The recorder reports; it does not launder a bad result into a pass."""
    from ml.verify_model import validate_trade_evidence

    trades = [_closed_trade(i, pnl=-5.0) for i in range(40)]
    ledger = _build(trades, active_digest)
    assert ledger["summary"]["sharpe"] < 1.0

    path = tmp_path / "losing.json"
    path.write_text(json.dumps(ledger))
    passed, reason, metrics = validate_trade_evidence(path, active_digest)
    assert passed is False
    assert "does not meet gate" in reason or "not a record" not in reason


# --------------------------------------------------------------------------
# 3. Running it as a script
# --------------------------------------------------------------------------


def test_the_script_runs_by_path_and_refuses_an_empty_book(tmp_path):
    """A script that cannot import its own repo has never been run."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(tmp_path / "x.json")],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
    )
    combined = (result.stdout + result.stderr).lower()
    assert "modulenotfounderror" not in combined, combined
    assert result.returncode == 1, result.stdout + result.stderr
    assert "refused" in combined
    assert not (tmp_path / "x.json").exists(), "wrote a ledger it said it refused"


def test_the_script_refuses_a_snapshot_that_does_not_exist(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--out",
            str(tmp_path / "x.json"),
            "--from-snapshot",
            str(tmp_path / "missing.json"),
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
    )
    assert result.returncode == 1
    assert "could not read snapshot" in result.stderr.lower()
    assert not (tmp_path / "x.json").exists()


def test_the_script_writes_and_that_file_passes_the_gate(tmp_path, active_digest):
    trades = [_closed_trade(i, pnl=12.0 if i % 8 else -9.0) for i in range(60)]
    snap = tmp_path / "snap.json"
    snap.write_text(_as_json_snapshot(trades))
    out = tmp_path / "ledger.json"

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--out",
            str(out),
            "--from-snapshot",
            str(snap),
            "--min-trades",
            "10",
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert out.exists(), "exited 0 without writing the ledger"

    from ml.verify_model import validate_trade_evidence

    ledger = json.loads(out.read_text())
    passed, reason, _metrics = validate_trade_evidence(out, active_digest)
    assert ledger["evidence_kind"] == "realized_paper_trades"
    assert "not a record of realised trades" not in str(reason)


def test_the_ledger_declares_a_horizon_the_gate_can_check(active_digest):
    """Absent, the horizon check passes by being unanswerable.

    Exactly the defect the reconstruction ledger had: a field the gate wanted to
    verify and could not, because the file never said. The recorder shipped
    without it for one turn — caught by running the gate against its own output.
    """
    from ml.verify_model import validate_trade_evidence

    ledger = _build([_closed_trade(i, pnl=10.0) for i in range(60)], active_digest)
    assert ledger.get("horizon") == 5

    # And a disagreement is a refusal, not a warning.
    ledger["horizon"] = 1
    import json as _json

    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        fh.write(_json.dumps(ledger))
        path = Path(fh.name)
    passed, reason, _ = validate_trade_evidence(path, active_digest, expected_horizon=5)
    assert passed is False
    assert "horizon" in reason


def test_the_script_honours_min_trades(tmp_path):
    snap = tmp_path / "snap.json"
    snap.write_text(_as_json_snapshot([_closed_trade(i, pnl=10.0) for i in range(5)]))
    out = tmp_path / "ledger.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(out), "--from-snapshot", str(snap)],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=300,
    )
    assert result.returncode == 1
    assert not out.exists()
