"""The campaign could declare itself qualified without the gate ever seeing its evidence.

Two defects, both in the same direction: the campaign was the sole judge of its own
evidence.

1. **The evidence was never in the gate's schema.** `state["trades"]` held
   `side`/`entry_price`/`net_return` and nothing else. `ml.verify_model` requires
   `id`, `raw_return`, `cost_return`, `net_return` reconciling to within 1e-9, and
   `model_sha256` binding the ledger to an artifact. None of that was produced, so
   the campaign could have run to completion and still handed the gate a document
   it had to reject — months of work, refused on schema.

2. **`qualifies_release` was computed by the campaign itself**, as
   ``len(trades) >= 600 and days >= 30``. That consults no gate, checks no binding,
   cross-checks no digest, and would report `True` for 600 rows of anything at all.
   The campaign could therefore announce qualification for evidence the gate would
   have refused — which is the substitution the whole release-gate design exists to
   prevent, occurring inside the component that produces the evidence.

`--id F263`
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"

DIGEST = "cb49df1d13aec621c942691253d7570ac3d382f08f10c6de91a948f15920f8ad"


@pytest.fixture(scope="module")
def campaign():
    spec = importlib.util.spec_from_file_location("forward_campaign_evidence", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign_evidence"] = module
    spec.loader.exec_module(module)
    return module


def _trade(i: int, **overrides):
    cost = 2.5 / 10_000.0
    raw = 0.0019 + 0.0001 * ((i % 7) - 3)
    row = {
        "id": f"fwd-XAUUSD-2026-01-{i:03d}",
        "symbol": "XAUUSD",
        "side": "long",
        "confidence": 0.6,
        "entry_price": 2000.0,
        "exit_price": 2002.0,
        "raw_return": raw,
        "cost_return": cost,
        "net_return": raw - cost,
        "entry_at": "2025-12-01T00:00:00+00:00",
        "closed_at": f"2026-01-{i % 28 + 1:02d}T00:00:00+00:00",
        "model_sha256": DIGEST,
        "model_version": "xgb_horizon5_fs2",
        "horizon": 5,
        "bars_held": 5,
    }
    row.update(overrides)
    return row


def _state(trades, started="2025-01-01T00:00:00+00:00"):
    return {
        "trades": trades,
        "started_at": started,
        "campaign_kind": "prospective_forward_paper",
        "bars_observed": len(trades) * 5,
    }


# ---------------------------------------------------------------------------
# The schema: the gate must be able to CONSUME what the campaign emits
# ---------------------------------------------------------------------------


def test_the_export_is_accepted_structurally_by_the_gate(campaign, tmp_path):
    """Not "looks right" — actually passed to validate_trade_evidence.

    With 620 rows the gate must get all the way to its Sharpe test. If it stops
    earlier, the ledger is malformed and the campaign could never produce
    qualifying evidence no matter how long it ran.
    """
    from ml.verify_model import validate_trade_evidence

    rows = [_trade(i) for i in range(620)]
    document = campaign.build_evidence(_state(rows))
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(document))

    passed, reason, metrics = validate_trade_evidence(
        path, DIGEST, require_realized=True, expected_horizon=5
    )
    assert metrics.get("n_trades") == 620, f"the gate did not count the rows: {reason}"
    assert "n_trades" not in reason or "required 600" not in reason, (
        f"the gate rejected the ledger on shape, not on edge: {reason}"
    )
    # It may pass or fail the Sharpe test; what matters is that it GOT there.
    assert "sharpe" in metrics, f"the gate never reached the Sharpe test: {reason}"


def test_the_export_declares_realized_paper_trades(campaign):
    document = campaign.build_evidence(_state([_trade(1)]))
    assert document["evidence_kind"] == "realized_paper_trades"
    assert document["evidence_kind"] in {
        "realized_trades",
        "realized_paper_trades",
    }


def test_every_row_carries_the_fields_the_gate_reconciles(campaign):
    document = campaign.build_evidence(_state([_trade(i) for i in range(5)]))
    rows = document["symbols"][0]["trades"]
    for row in rows:
        for field in ("id", "raw_return", "cost_return", "net_return"):
            assert field in row, f"row is missing {field}, which the gate requires"
        assert abs(row["raw_return"] - row["cost_return"] - row["net_return"]) < 1e-9


def test_the_ledger_binds_the_model_that_produced_it(campaign):
    """Without this the gate cannot bind the rows to an artifact at all."""
    document = campaign.build_evidence(_state([_trade(1)]))
    assert document["model_sha256"] == DIGEST


def test_a_trade_records_the_digest_at_open_time(campaign):
    """Binding at export would bind whatever is loaded THEN, not what scored."""
    source = SCRIPT.read_text()
    assert '"model_sha256": _SCORED_WITH.get("model_sha256")' in source, (
        "trades do not record the digest of the model that scored them; an export would "
        "bind the ledger to whatever artifact happened to be loaded at export time"
    )


# ---------------------------------------------------------------------------
# The exporter refuses what it cannot honestly emit
# ---------------------------------------------------------------------------


def test_export_refuses_a_trade_with_no_model_digest(campaign):
    row = _trade(1)
    del row["model_sha256"]
    with pytest.raises(SystemExit, match="does not record the model digest"):
        campaign.build_evidence(_state([row]))


def test_export_refuses_trades_from_two_models(campaign):
    rows = [_trade(1), _trade(2, model_sha256="deadbeef")]
    with pytest.raises(SystemExit, match="more than one model"):
        campaign.build_evidence(_state(rows))


def test_export_refuses_an_unreconciled_row(campaign):
    with pytest.raises(SystemExit, match="does not reconcile"):
        campaign.build_evidence(_state([_trade(1, net_return=0.5)]))


def test_export_refuses_a_duplicate_trade_id(campaign):
    rows = [_trade(1), _trade(1)]
    with pytest.raises(SystemExit, match="duplicate trade id"):
        campaign.build_evidence(_state(rows))


def test_export_refuses_negative_cost(campaign):
    raw = 0.01
    with pytest.raises(SystemExit, match="negative cost"):
        campaign.build_evidence(
            _state([_trade(1, cost_return=-0.001, raw_return=raw, net_return=raw + 0.001)])
        )


def test_export_refuses_when_nothing_closed(campaign):
    with pytest.raises(SystemExit, match="no closed trades"):
        campaign.build_evidence(_state([_trade(1, closed_at=None)]))


# ---------------------------------------------------------------------------
# The campaign must not certify its own evidence
# ---------------------------------------------------------------------------


def test_counts_met_without_gate_agreement_does_not_qualify(campaign, tmp_path):
    """THE defect. 620 trades, 400 days, gate refuses -> must NOT qualify."""
    rows = [_trade(i) for i in range(620)]
    state = _state(rows)
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(campaign.build_evidence(state)))
    state["_evidence_out"] = str(path)
    state["_evidence_digest"] = DIGEST

    report = campaign.report(state, datetime(2026, 2, 1, tzinfo=timezone.utc))

    assert report["campaign_counts_met"] is True, "the fixture should meet the counts"
    assert report["gate_consulted"] is True
    assert report["gate_passed"] is False, "the gate should refuse this ledger"
    assert report["qualifies_release"] is False, (
        "the campaign reported qualification while the gate refused its evidence. "
        "qualifies_release must require the gate's verdict, not just a trade count."
    )


def test_no_export_means_gate_not_consulted_not_refused(campaign):
    """"The gate has not spoken" is not "the gate said no"."""
    report = campaign.report(_state([_trade(1)]), datetime(2026, 2, 1, tzinfo=timezone.utc))
    assert report["gate_consulted"] is False
    assert report["gate_passed"] is None
    assert "no evidence has been exported" in report["gate_reason"]
    assert report["qualifies_release"] is False


def test_the_report_carries_the_gates_reason_verbatim(campaign, tmp_path):
    rows = [_trade(i) for i in range(620)]
    state = _state(rows)
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(campaign.build_evidence(state)))
    state["_evidence_out"] = str(path)
    state["_evidence_digest"] = DIGEST
    report = campaign.report(state, datetime(2026, 2, 1, tzinfo=timezone.utc))
    assert report["gate_reason"], "the gate's reason was dropped"
    assert "sharpe" in report["gate_reason"].lower() or "n_trades" in report["gate_reason"]


def test_qualification_requires_counts_and_gate(campaign, monkeypatch, tmp_path):
    """Every combination, so 'requires all three' is measured, not asserted."""
    rows = [_trade(i) for i in range(620)]
    state = _state(rows)
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(campaign.build_evidence(state)))
    state["_evidence_out"] = str(path)
    state["_evidence_digest"] = DIGEST

    later = datetime(2026, 6, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(campaign, "gate_verdict", lambda s: (True, "gate says yes"))
    assert campaign.report(state, later)["qualifies_release"] is True, (
        "counts met and the gate agreed, so it must qualify"
    )

    monkeypatch.setattr(campaign, "gate_verdict", lambda s: (False, "gate says no"))
    assert campaign.report(state, later)["qualifies_release"] is False

    monkeypatch.setattr(campaign, "gate_verdict", lambda s: (None, "not consulted"))
    assert campaign.report(state, later)["qualifies_release"] is False, (
        "an unconsulted gate must not read as qualification"
    )

    # Counts not met, gate happy: still not qualified.
    monkeypatch.setattr(campaign, "gate_verdict", lambda s: (True, "gate says yes"))
    short = _state([_trade(i) for i in range(5)])
    short["_evidence_out"] = str(path)
    short["_evidence_digest"] = DIGEST
    assert campaign.report(short, later)["qualifies_release"] is False


# ---------------------------------------------------------------------------
# End to end through the real loop, on a real fixture
# ---------------------------------------------------------------------------


def test_real_trades_reach_the_export_and_the_gate_reads_them(campaign, tmp_path):
    """The whole chain: bar -> trade -> export -> gate consumption."""
    if not FROZEN.exists():
        pytest.skip("frozen dataset absent")
    frame = pd.read_csv(FROZEN).tail(420).reset_index(drop=True)

    class Args:
        min_confidence = 0.55
        symbol = "XAUUSD"

    state = campaign.load_state(tmp_path / "absent.json")
    state["started_at"] = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat()

    for n in range(320, 342):
        bars = [
            {
                "time": pd.Timestamp(row["Date"], tz="UTC"),
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "volume": row["volume"],
            }
            for _, row in frame.iloc[:n].iterrows()
        ]
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, bars, now, Args(), dry_run=True)

    closed = [t for t in state["trades"] if t.get("closed_at")]
    assert closed, "no trades were produced, so the export cannot be exercised"
    for trade in closed:
        assert trade["model_sha256"] == DIGEST, (
            "a trade produced by the real decision path does not record the artifact digest"
        )

    document = campaign.build_evidence(state)
    out = tmp_path / "trade_evidence.json"
    out.write_text(json.dumps(document))

    from ml.verify_model import validate_trade_evidence

    passed, reason, metrics = validate_trade_evidence(
        out, DIGEST, require_realized=True, expected_horizon=5
    )
    assert passed is False
    assert "n_trades" in reason, (
        f"the gate rejected the ledger for a reason other than sample size: {reason}"
    )
    assert metrics["n_trades"] == len(closed)


# ---------------------------------------------------------------------------
# Owner decision 2026-11-18: "paper now, venue later, same schema"
#
# The schema must not change when the plane does, AND the plane must not be a
# label the exporter can set at will — otherwise a later swap would silently
# upgrade what the same document means.
# ---------------------------------------------------------------------------


def test_the_ledger_records_which_plane_produced_its_fills(campaign):
    document = campaign.build_evidence(_state([_trade(1)]))
    assert document["evidence_plane"] == campaign.EVIDENCE_PLANE_PAPER
    assert "paper broker" in document["evidence_plane_reason"]


def test_the_plane_does_not_change_the_schema(campaign):
    """A paper ledger and a venue ledger must be readable by the same gate."""
    paper = campaign.build_evidence(_state([_trade(1)]))
    venue_state = _state([_trade(1)])
    venue_state["evidence_plane"] = campaign.EVIDENCE_PLANE_VENUE
    venue_state["venue_evidence"] = {"account_type": "practice", "order_ids": ["o-1"]}
    venue = campaign.build_evidence(venue_state)

    assert set(paper) == set(venue), "the schema changed with the plane"
    assert paper["evidence_kind"] == venue["evidence_kind"] == "realized_paper_trades"
    assert paper["evidence_plane"] != venue["evidence_plane"]


def test_claiming_venue_fills_without_venue_proof_is_refused(campaign):
    """The label must not be settable by the party being judged."""
    state = _state([_trade(1)])
    state["evidence_plane"] = campaign.EVIDENCE_PLANE_VENUE
    with pytest.raises(SystemExit, match="no venue proof is attached"):
        campaign.build_evidence(state)


def test_an_unknown_plane_is_refused(campaign):
    state = _state([_trade(1)])
    state["evidence_plane"] = "imaginary"
    with pytest.raises(SystemExit, match="is not one of"):
        campaign.build_evidence(state)


def test_venue_proof_requires_practice_not_live(campaign):
    """A LIVE account's fills are not practice evidence and must not be labelled so."""
    state = _state([_trade(1)])
    state["evidence_plane"] = campaign.EVIDENCE_PLANE_VENUE
    state["venue_evidence"] = {"account_type": "live", "order_ids": ["o-1"]}
    with pytest.raises(SystemExit, match="no venue proof"):
        campaign.build_evidence(state)


# ---------------------------------------------------------------------------
# The plane must be validated AT THE GATE, not only by the producer
#
# The campaign validating its own label stops the campaign from lying. It stops
# nobody else: `trade_evidence.json` is a file a human can edit, and a paper
# ledger relabelled `venue_practice` would be an upgrade from "our simulator says
# so" to "a venue confirmed it". Validation that only runs in the producer is not
# validation of the artifact.
# ---------------------------------------------------------------------------


def _realized_document(campaign, **overrides):
    document = campaign.build_evidence(_state([_trade(1)]))
    document["evidence_kind"] = "realized_paper_trades"
    document.update(overrides)
    return document


@pytest.mark.parametrize(
    ("label", "mutate", "expected"),
    [
        ("no plane", lambda d: d.pop("evidence_plane", None), "declares no evidence_plane"),
        ("bogus plane", lambda d: d.update(evidence_plane="imaginary"), "is not one of"),
        ("venue, no proof", lambda d: d.update(evidence_plane="venue_practice"), "no venue_evidence"),
        (
            "venue, live account",
            lambda d: d.update(
                evidence_plane="venue_practice",
                venue_evidence={"account_type": "live", "order_ids": ["o-1"]},
            ),
            "not 'practice'",
        ),
        (
            "venue, no order ids",
            lambda d: d.update(
                evidence_plane="venue_practice",
                venue_evidence={"account_type": "practice", "order_ids": []},
            ),
            "no order_ids",
        ),
    ],
)
def test_the_gate_refuses_a_ledger_that_lies_about_its_plane(
    campaign, tmp_path, label, mutate, expected
):
    from ml.verify_model import validate_trade_evidence

    document = _realized_document(campaign)
    mutate(document)
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(document))

    passed, reason, _ = validate_trade_evidence(
        path, DIGEST, require_realized=True, expected_horizon=5
    )
    assert passed is False, f"the gate accepted a ledger with {label}"
    assert expected in reason, f"the gate refused for the wrong reason: {reason}"


def test_the_gate_accepts_an_honest_paper_plane(campaign, tmp_path):
    """The guard must not make honest paper evidence unusable."""
    from ml.verify_model import validate_trade_evidence

    document = _realized_document(campaign, evidence_plane="paper_broker")
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(document))

    passed, reason, metrics = validate_trade_evidence(
        path, DIGEST, require_realized=True, expected_horizon=5
    )
    assert metrics.get("n_trades") == 1, f"the gate never got past the plane check: {reason}"


def test_the_gate_accepts_a_proven_venue_plane(campaign, tmp_path):
    from ml.verify_model import validate_trade_evidence

    document = _realized_document(
        campaign,
        evidence_plane="venue_practice",
        venue_evidence={"account_type": "practice", "order_ids": ["o-1"]},
    )
    path = tmp_path / "trade_evidence.json"
    path.write_text(json.dumps(document))

    passed, reason, metrics = validate_trade_evidence(
        path, DIGEST, require_realized=True, expected_horizon=5
    )
    assert metrics.get("n_trades") == 1, f"the gate never got past the plane check: {reason}"
