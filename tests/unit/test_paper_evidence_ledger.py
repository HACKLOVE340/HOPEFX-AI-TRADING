# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The paper ledger refuses what it cannot prove, and its output is accepted by the real gate reader.

Two halves, and the second is the one that matters:

* the refusals -- an unmeasured fill is excluded and counted, not imputed; a net that does not
  reconcile to `raw - cost` fails at write time; a duplicate id with different numbers is a conflict
  rather than a shrug; rows from another artifact or another commit are refused because that is how a
  study flatters itself without meaning to; and under 600 trades the gate's filename is not written;
* the round-trip -- `scripts/paper_evidence_ledger.py` builds a document and
  `ml.verify_model.validate_trade_evidence`, the reader the promotion gate actually calls, accepts it.
  Without that second half this file would only prove the writer agrees with itself, which is the
  easiest green in the world and worth nothing.

The 600 rows in the round-trip are synthetic on purpose: they exist to prove the *shape* is right,
not to claim an edge. They never touch `ml/saved_models` (everything is under `tmp_path`), and the
gate stays red for the real candidate -- `gate_d_model_accuracy` fails today because no such ledger
has been earned by a live paper run, and a test that generated its way past that would be the exact
fabrication the register refuses to ship.
"""

from __future__ import annotations

import importlib.util
import json
import math
import statistics
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "paper_evidence_ledger", ROOT / "scripts" / "paper_evidence_ledger.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ledger_mod = _load()
MODEL_SHA = "a" * 64
GIT_SHA = "b" * 40


def _row(i: int, *, raw: float = 0.002, cost: float = 0.0004, **overrides):
    row = {
        "trade_id": f"t-{i}",
        "symbol": "XAUUSD",
        "side": "buy",
        "git_sha": GIT_SHA,
        "model_sha256": MODEL_SHA,
        "raw_return": raw,
        "cost_return": cost,
        "requested_price": 2000.0,
        "fill_price": 2000.25,
        "quantity": 1.0,
        "open_date": "2026-11-01",
    }
    row.update(overrides)
    return row


# ─────────────────────────────────────────── recording ───────────────────────────────────────────
def test_a_row_is_rejected_when_its_net_does_not_reconcile(tmp_path):
    """The gate's own arithmetic, enforced at the moment the row is written."""
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.append(tmp_path / "l.jsonl", _row(1, net_return=0.009))
    assert "does not reconcile" in str(excinfo.value)
    assert not (tmp_path / "l.jsonl").exists(), "a refused row must not reach the file"


def test_a_missing_fill_is_recorded_and_excluded_rather_than_invented(tmp_path):
    """The central rule: "the venue never answered" is not "the venue filled at our price"."""
    path = tmp_path / "l.jsonl"
    _, kept = ledger_mod.append(path, _row(1, raw=0.004))
    _, hole = ledger_mod.append(path, _row(2, raw=0.001, fill_price=None))
    _, second = ledger_mod.append(path, _row(3, raw=-0.002))
    assert kept["reconciled"] is True
    assert hole["reconciled"] is False
    assert "fill_price" in hole["unreconciled_reason"]
    rows = ledger_mod.read(path)
    assert len(rows) == 3, "the unmeasured trade is still in the ledger -- it is a fact about the run"
    assert second["reconciled"] is True
    evidence = ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=2)
    ids = [t["id"] for g in evidence["symbols"] for t in g["trades"]]
    assert ids == ["t-1", "t-3"], "an unmeasured execution must not be scored"
    assert evidence["excluded_unreconciled"] == 1, "and the exclusion has to be visible, not silent"


def test_recording_the_same_trade_twice_is_a_no_op_but_a_different_one_is_a_conflict(tmp_path):
    path = tmp_path / "l.jsonl"
    ledger_mod.append(path, _row(7))
    outcome, _ = ledger_mod.append(path, _row(7))
    assert outcome == "duplicate"
    assert len(ledger_mod.read(path)) == 1, "an idempotent append must not double-count a return"
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.append(path, _row(7, raw_return=0.5))
    assert "already recorded with different values" in str(excinfo.value)


@pytest.mark.parametrize(
    ("patch", "fragment"),
    [
        ({"git_sha": ""}, "git_sha is required"),
        ({"model_sha256": "not-a-digest"}, "64-hex"),
        ({"symbol": ""}, "symbol is required"),
        ({"cost_return": -0.01}, "cost_return must be >= 0"),
        ({"raw_return": float("nan")}, "must be finite"),
        ({"trade_id": None}, "trade_id is required"),
    ],
)
def test_unattributable_or_impossible_rows_are_refused(tmp_path, patch, fragment):
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.append(tmp_path / "l.jsonl", {**_row(1), **patch})
    assert fragment in str(excinfo.value)


# ────────────────────────────────────────── binding ──────────────────────────────────────────
def test_a_ledger_cannot_mix_two_models_or_two_commits(tmp_path):
    path = tmp_path / "l.jsonl"
    ledger_mod.append(path, _row(1))
    ledger_mod.append(path, _row(2, model_sha256="c" * 64))
    ledger_mod.append(path, _row(3, git_sha="d" * 40))
    rows = ledger_mod.read(path)
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=1)
    assert "other artifacts" in str(excinfo.value)
    # and once the foreign model row is gone, the foreign *commit* row is what stops it
    only_git_mismatch = [r for r in rows if r["model_sha256"] == MODEL_SHA]
    with pytest.raises(ledger_mod.LedgerRefused) as second:
        ledger_mod.build_evidence(only_git_mismatch, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=1)
    assert "other commits" in str(second.value)


def test_short_trades_are_refused_and_the_refusal_names_the_way_to_archive_them(tmp_path):
    rows = [ledger_mod.normalise(_row(i, raw=0.004 if i % 2 else -0.002)) for i in range(3)]
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=600)
    message = str(excinfo.value)
    assert "n_trades=3 < required 600" in message
    assert "--allow-insufficient" in message and "trade_evidence.insufficient.json" in message


def test_a_ledger_of_only_holes_says_so_rather_than_reporting_zero_trades():
    rows = [ledger_mod.normalise(_row(i, fill_price=None)) for i in range(5)]
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=1)
    assert "nothing to say about execution" in str(excinfo.value)


# ─────────────────────────── the round-trip: the real gate reader accepts this ───────────────────────────
def test_the_repositories_own_verifier_accepts_what_the_ledger_builds(tmp_path):
    """600 synthetic reconciled trades through the writer, then through `validate_trade_evidence`.

    This is the test that makes the module worth having: the promotion gate does not read this file's
    code, it reads `ml/verify_model`. If the two disagree about a field name, a tolerance, or the
    annualization factor, the gate stays red no matter how careful the writer is -- and that mismatch
    is precisely what a self-consistent unit test cannot see.
    """
    from ml.verify_model import validate_trade_evidence

    rows = []
    for i in range(900):
        # 60 % winners at +0.0064 gross, 40 % losers at -0.0046, all charged 0.0004 of cost: mean/sd
        # lands at ~0.30 per trade, which annualises to Sharpe ~3.0 -- inside the gate's band, whose
        # upper bound is not Sharpe but `se <= 0.10`, i.e. sqrt((1 + 0.5*sharpe^2)/n). A synthetic
        # ledger with suspiciously consistent wins produces a huge Sharpe and a huge SE, and the gate
        # refuses it; the numbers here are chosen against that arithmetic, not around it.
        raw = 0.0064 if i % 5 < 3 else -0.0046
        rows.append(ledger_mod.normalise(_row(i, raw=raw, cost=0.0004)))
    evidence = ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=600)

    artifact = tmp_path / "model.bin"
    artifact.write_bytes(b"not a real model -- a shape fixture")
    sha = ledger_mod.sha256_file(artifact)
    evidence["model_sha256"] = sha  # bound to a hash this test computed, not to MODEL_SHA
    destination = tmp_path / ledger_mod.EVIDENCE_NAME
    destination.write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")

    verified, reason, metrics = validate_trade_evidence(destination, sha, expected_symbol="XAUUSD")
    assert verified, f"the gate's reader rejected what the writer produced: {reason}"
    assert metrics["n_trades"] == 900, metrics
    assert metrics["sharpe"] > 0 and math.isfinite(metrics["sharpe"]), metrics
    # The writer's Sharpe is at the ledger's own cost; the gate also judges it at
    # the measured cost (ml.trade_costs), which can only be lower or equal.
    recorded = metrics["sharpe_at_recorded_cost"]
    assert abs(recorded - evidence["sharpe"]) < 5e-3, (recorded, evidence["sharpe"])
    assert metrics["sharpe"] <= recorded + 1e-12


def test_the_verifier_still_refuses_a_tampered_net_even_though_the_writer_agreed(tmp_path):
    """Two checks that look redundant and are not: one is over rows as appended, one over a file.

    The writer's arithmetic runs against the row in the minute it is created. The reader's runs against
    bytes on disk that may since have been edited, re-serialised, or hand-patched to make a number
    work. Only the second one fires when the file alone changes -- which is what this proves, and why
    the gate must not trust the writer.
    """
    from ml.verify_model import validate_trade_evidence

    rows = [ledger_mod.normalise(_row(i, raw=0.004 if i % 3 else -0.001)) for i in range(600)]
    evidence = ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=600)
    evidence["model_sha256"] = "e" * 64
    evidence["symbols"][0]["trades"][0]["net_return"] = 9.0  # the tempting edit
    path = tmp_path / ledger_mod.EVIDENCE_NAME
    path.write_text(json.dumps(evidence), encoding="utf-8")
    verified, reason, _ = validate_trade_evidence(path, "e" * 64, expected_symbol="XAUUSD")
    assert not verified
    assert "does not reconcile" in reason, reason


def test_an_incomplete_study_cannot_be_written_where_the_gate_would_find_it(tmp_path, monkeypatch, capsys):
    """`--allow-insufficient` writes a file the promotion path never reads.

    The naming is the control, so it is tested as a command rather than as a constant: build with 3
    trades and no flag -> refused; with the flag -> a file whose *name* is not `trade_evidence.json`,
    and the gate's reader rejects its contents on the count anyway. Two independent reasons a partial
    run cannot become a promotion.
    """
    monkeypatch.chdir(ROOT)
    # `main` binds the evidence to `head_git_sha()`, so the rows must carry that same commit or the
    # run-binding refusal fires first -- which is itself proof the check works, from the other side.
    real_sha = ledger_mod.head_git_sha()
    if not real_sha:
        pytest.skip("no git HEAD available to attribute these synthetic rows to")
    path = tmp_path / "l.jsonl"
    for i in range(3):
        ledger_mod.append(path, _row(i, raw=0.004 if i % 2 else -0.002, git_sha=real_sha))

    refused = ledger_mod.main(
        ["build", "--ledger", str(path), "--model-sha256", MODEL_SHA, "--out", str(tmp_path / ledger_mod.EVIDENCE_NAME)]
    )
    assert refused == 2
    assert "REFUSED" in capsys.readouterr().err

    allowed = ledger_mod.main(
        [
            "build",
            "--ledger",
            str(path),
            "--model-sha256",
            MODEL_SHA,
            "--allow-insufficient",
            "--out",
            str(tmp_path / ledger_mod.INSUFFICIENT_NAME),
        ]
    )
    assert allowed == 0
    written = tmp_path / ledger_mod.INSUFFICIENT_NAME
    assert written.exists() and written.name != ledger_mod.EVIDENCE_NAME
    from ml.verify_model import validate_trade_evidence

    verified, reason, metrics = validate_trade_evidence(written, MODEL_SHA, expected_symbol="XAUUSD")
    assert not verified and "n_trades=3" in reason, (reason, metrics)


# ───────────────────────────────────────── rollup ─────────────────────────────────────────
def test_the_daily_rollup_reports_the_measures_and_the_holes_together(tmp_path):
    path = tmp_path / "l.jsonl"
    for i, (day, raw) in enumerate(
        # day one nets +0.012; day two is two losers, so the cumulative curve is below its peak and
        # the drawdown figure has something to be wrong about.
        [
            ("2026-11-01", 0.01),
            ("2026-11-01", -0.002),
            ("2026-11-01", 0.004),
            ("2026-11-02", -0.003),
            ("2026-11-02", -0.006),
        ]
    ):
        ledger_mod.append(path, _row(i, raw=raw, open_date=day))
    ledger_mod.append(path, _row(99, open_date="2026-11-02", fill_price=None))  # a hole in day two

    days = ledger_mod.daily_rollup(ledger_mod.read(path))
    assert [d["date"] for d in days] == ["2026-11-01", "2026-11-02"]
    first, second = days
    # Every figure below is computed from NET returns (raw minus the 0.0004 cost), because that is
    # what a day actually earned. Stating them from the gross numbers is the mistake this test nearly
    # made, and it is the kind of mistake a rollup exists to make impossible.
    day1 = [0.01 - 0.0004, -0.002 - 0.0004, 0.004 - 0.0004]
    day2 = [-0.003 - 0.0004, -0.006 - 0.0004]
    assert first["trades"] == 3 and second["trades"] == 2
    assert first["unreconciled_excluded"] == 0 and second["unreconciled_excluded"] == 1
    assert first["win_rate"] == pytest.approx(2 / 3)
    assert first["profit_factor"] == pytest.approx(sum(v for v in day1 if v > 0) / abs(sum(v for v in day1 if v < 0)))
    assert first["expectancy_mean_net"] == pytest.approx(statistics.fmean(day1))
    assert second["win_rate"] == 0.0 and second["profit_factor"] == 0.0, second
    assert second["sortino"] is not None and second["sortino"] < 0, second
    # day one peaked at sum(day1); day two ends below it, and the gap is the drawdown carried
    assert second["max_drawdown_to_date"] == pytest.approx(abs(sum(day2))), second
    assert first["expectancy_ci95"] is not None and len(first["expectancy_ci95"]) == 2
    assert first["expectancy_ci95"] is not None and len(first["expectancy_ci95"]) == 2


def test_the_rollup_is_reproducible_from_the_same_ledger(tmp_path):
    """A CI that moved between two runs of identical data would be reporting the RNG, not the study."""
    path = tmp_path / "l.jsonl"
    for i in range(30):
        ledger_mod.append(path, _row(i, raw=0.002 * (1 if i % 2 else -0.6), open_date=f"2026-11-{(i % 5) + 1:02d}"))
    rows = ledger_mod.read(path)
    assert ledger_mod.daily_rollup(rows) == ledger_mod.daily_rollup(rows)


def test_a_flat_ledger_is_reported_as_undispersed_not_as_a_perfect_sharpe(tmp_path):
    rows = [ledger_mod.normalise(_row(i, raw=0.003, cost=0.0)) for i in range(600)]
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=600)
    assert "zero dispersion" in str(excinfo.value), excinfo.value
    sharpe, se = ledger_mod._sharpe([0.1] * 5)
    assert math.isnan(sharpe) and se == 0.0


def test_the_qualification_report_counts_days_trades_and_holes_against_the_directives_numbers(tmp_path):
    path = tmp_path / "l.jsonl"
    for day_index in range(31):
        day = f"2026-{10 + day_index // 28 + 1:02d}-{day_index % 28 + 1:02d}"
        for k in range(7):
            ledger_mod.append(path, _row(day_index * 7 + k, raw=0.002 if k % 2 else -0.0005, open_date=day))
    report = ledger_mod.qualification(ledger_mod.daily_rollup(ledger_mod.read(path)))
    assert report["checks"]["days_observed"]["value"] == 31
    assert report["checks"]["days_observed"]["met"] is True
    assert report["checks"]["reconciled_trades"]["value"] == 217
    assert report["checks"]["no_unreconciled_rows"]["met"] is True
    assert set(report["checks"]) == {
        "days_observed",
        "reconciled_trades",
        "all_days_ci_excludes_zero",
        "no_unreconciled_rows",
    }

    # a single hole anywhere makes the run not-qualified, and says which check it failed
    ledger_mod.append(path, _row(9999, open_date="2026-11-05", fill_price=None))
    second = ledger_mod.qualification(ledger_mod.daily_rollup(ledger_mod.read(path)))
    assert second["qualified"] is False
    assert second["checks"]["no_unreconciled_rows"]["met"] is False
    assert second["checks"]["no_unreconciled_rows"]["value"] == 1


def test_the_ledger_survives_a_torn_write_by_refusing_loudly(tmp_path):
    """`fsync` is the promise; a half line must be an error, not a silently dropped trade.

    The read path skipping unparsable lines would turn a crash mid-append into "the study had 599
    trades", which is the difference between an honest shortfall and a fabricated one.
    """
    path = tmp_path / "l.jsonl"
    ledger_mod.append(path, _row(1))
    path.write_text(path.read_text() + '{"trade_id": "t-2", "raw_re', encoding="utf-8")
    with pytest.raises(ledger_mod.LedgerRefused) as excinfo:
        ledger_mod.read(path)
    assert "torn write" in str(excinfo.value)


def test_the_writer_declares_what_the_reader_requires():
    """The writer's labels must be values the gate accepts, and the weaker plane.

    `validate_trade_evidence` refuses a ledger with no `evidence_kind` or `evidence_plane`.
    This writer declared neither, so every file it built was refused by the reader it feeds.
    And it must not claim `venue_practice`: its rows carry no venue order id or account type,
    so that label would be an upgrade by editing, which the gate refuses as well.
    """
    from ml.verify_model import EVIDENCE_PLANES, REALIZED_EVIDENCE_KINDS

    rows = [ledger_mod.normalise(_row(i, raw=0.002 + 0.0001 * (i % 7))) for i in range(3)]
    evidence = ledger_mod.build_evidence(rows, model_sha256=MODEL_SHA, git_sha=GIT_SHA, required_trades=3)

    assert evidence.get("evidence_kind") in REALIZED_EVIDENCE_KINDS, evidence.get("evidence_kind")
    assert evidence.get("evidence_plane") in EVIDENCE_PLANES, evidence.get("evidence_plane")
    assert evidence["evidence_plane"] == "paper_broker", "the writer cannot prove a venue fill"
    assert "venue_evidence" not in evidence
