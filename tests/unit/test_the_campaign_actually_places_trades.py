"""The forward campaign observed bars and never opened a position.

`scripts/run_forward_paper_campaign.py` read `state["trades"]` in three places
(`report`, the short-by calculation, the verdict) and never wrote to it. There was
no scoring step, no decision, no entry and no exit: `_tick` accepted a bar, appended
it to `observations`, and returned.

`trades_recorded` was therefore structurally pinned at 0 regardless of how long the
campaign ran, how good the feed was, or whether a key was set. Combined with the
feed-read defect (`F260`), the campaign could not accumulate a single trade, so the
600-trade bar F240 waits on was unreachable through the mechanism built to reach it.

The second half of the defect is subtler and matters more. The SERVED model
(`xgb_horizon5_v3`) is feature set 1; the current builder emits feature set 2, in
which `inst_poc`/`inst_vah`/`inst_val` were REMOVED because they were raw price
levels. So "score the served model" is not a near miss that a small patch fixes —
`ml/feature_set.py` refuses it on purpose. A campaign must score a feature-set-2
artifact (`xgb_horizon5_fs2`), and say so when it cannot.

`--id F261`
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"


@pytest.fixture(scope="module")
def campaign():
    spec = importlib.util.spec_from_file_location("forward_campaign_trade_path", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign_trade_path"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def frame():
    """40 days of the frozen artifact, used ONLY as a feed fixture — never as campaign input."""
    if not FROZEN.exists():
        pytest.skip("frozen dataset absent")
    return pd.read_csv(FROZEN).tail(420).reset_index(drop=True)


def _bars(frame, n):
    return [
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


@pytest.fixture()
def state(campaign, tmp_path):
    fresh = campaign.load_state(tmp_path / "absent.json")
    fresh["started_at"] = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat()
    return fresh


class _Args:
    min_confidence = 0.55


# ---------------------------------------------------------------------------
# The defect: nothing ever wrote to state["trades"]
# ---------------------------------------------------------------------------


def test_the_campaign_has_a_decision_step():
    source = SCRIPT.read_text()
    assert "def decide(" in source, "the campaign has no scoring/decision step"
    assert "def _load_scoring_model(" in source, "the campaign has no way to obtain a scorer"


def test_a_bar_can_become_a_trade(campaign, frame, state):
    """The whole point: accepting bars must be able to produce a trade."""
    for n in range(320, 342):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)

    assert state["trades"], (
        "20 accepted bars produced zero trades. The campaign still records bars without "
        "ever opening a position, which pins trades_recorded at 0 forever."
    )
    assert state["bars_observed"] == 22


def test_recorded_trades_have_the_fields_the_gate_reads(campaign, frame, state):
    for n in range(320, 335):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)

    for trade in state["trades"]:
        assert trade["side"] in ("long", "short")
        assert trade["entry_price"] > 0
        assert 0.5 <= trade["confidence"] <= 1.0
        assert trade["horizon"] == campaign.HORIZON


# ---------------------------------------------------------------------------
# The holding period must be exact — an off-by-one biases every return
# ---------------------------------------------------------------------------


def test_a_position_is_held_for_exactly_the_horizon(campaign, frame, state):
    """Regression: the first version exited one bar early.

    It compared `len(bar_index) - 1 - entry_index` BEFORE appending the current bar,
    so a 5-bar horizon closed after 4 bars. That biases every recorded return and is
    invisible in the trade count — which is why it is asserted, not eyeballed.
    """
    for n in range(320, 342):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)

    closed = [t for t in state["trades"] if t["closed_at"]]
    assert closed, "no trade closed, so the horizon cannot be checked"
    for trade in closed:
        assert trade["bars_held"] == trade["horizon"], (
            f"a position was held {trade['bars_held']} bars against a horizon of "
            f"{trade['horizon']}"
        )


def test_net_return_applies_the_side_and_the_cost(campaign, frame, state):
    for n in range(320, 342):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)

    closed = [t for t in state["trades"] if t["closed_at"]]
    assert closed, "no trade closed, so returns cannot be checked"

    for trade in closed:
        # The cost model changed with F264: cost is the CROSSED SPREAD, not a flat
        # 2.5 bps, and gross is the mid-to-mid move rather than fill-to-fill. Both
        # terms are asserted against `fill_cost`, which reads the broker's table.
        cost, _ = campaign.fill_cost("XAUUSD", trade["entry_mid"], trade["exit_mid"])
        assert trade["cost_return"] == pytest.approx(cost, abs=1e-9), (
            "the recorded cost is not the crossed spread the broker's table implies"
        )
        sign = 1.0 if trade["side"] == "long" else -1.0
        gross = sign * (trade["exit_mid"] - trade["entry_mid"]) / trade["entry_mid"]
        assert trade["net_return"] == pytest.approx(
            round(round(gross, 10) - round(cost, 10), 10), abs=1e-9
        ), (
            "a recorded return does not match its own mids/side — the number the gate "
            "will read is not the number the trade made"
        )

    # The side must be USED, and asserted independently of the cost. Computing
    # `gross` from `trade["side"]` and comparing it to `net_return` cannot detect a
    # dropped sign, because both sides of the comparison drop it together — a
    # mutation that forced `sign = 1.0` passed this test until the assertions below
    # were added.
    for trade in closed:
        raw = (trade["exit_mid"] - trade["entry_mid"]) / trade["entry_mid"]
        cost, _ = campaign.fill_cost("XAUUSD", trade["entry_mid"], trade["exit_mid"])
        expected_sign = 1.0 if trade["side"] == "long" else -1.0
        assert trade["net_return"] + cost == pytest.approx(expected_sign * raw, abs=1e-9), (
            f"a {trade['side']} recorded a return of the wrong sign: the raw move was "
            f"{raw:+.6f} and the recorded net return implies {trade['net_return']:+.6f}"
        )


def test_only_one_position_is_open_at_a_time(campaign, frame, state):
    for n in range(320, 360):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)
        open_now = [t for t in state["trades"] if not t["closed_at"]]
        assert len(open_now) <= 1, "the campaign opened overlapping positions"


# ---------------------------------------------------------------------------
# The scorer must be one the builder can actually feed
# ---------------------------------------------------------------------------


def test_the_served_model_is_not_scorable_and_the_code_says_why(campaign):
    """Do not let a later 'simplification' restore scoring the served model."""
    source = SCRIPT.read_text()
    assert "xgb_horizon5_fs2" in source, "the campaign no longer names a scorable artifact"
    assert "feature set 1" in source, "the reason the served model cannot be used is unrecorded"


def test_no_model_means_a_stated_error_not_zero_trades(campaign, monkeypatch):
    """A silent zero is the failure mode; an explicit refusal is the fix."""
    monkeypatch.setattr(campaign, "_load_scoring_model", lambda deficit=None: None)
    bars = _bars(pd.read_csv(FROZEN).tail(200), 200) if FROZEN.exists() else None
    if bars is None:
        pytest.skip("frozen dataset absent")
    with pytest.raises(campaign.FeedUnavailable, match="records bars and no trades"):
        campaign.decide(bars)


def test_decide_refuses_when_history_is_too_short(campaign):
    assert campaign.decide([]) is None
    assert campaign.decide([{"close": 1.0}] * 10) is None


def test_decide_refuses_an_unconfident_model(campaign, frame):
    """A confidence floor of 1.0 can never be met, so nothing should be returned."""
    assert campaign.decide(_bars(frame, 400), confidence_floor=1.0) is None


def test_decide_produces_a_side_and_a_confidence(campaign, frame):
    decision = campaign.decide(_bars(frame, 400), confidence_floor=0.5)
    if decision is None:
        pytest.skip("no signal at this fixture bar; the shape test needs one")
    assert decision["side"] in ("long", "short")
    assert decision["confidence"] >= 0.5
    assert np.isfinite(decision["close"]) and decision["close"] > 0


def test_a_short_is_recorded_with_the_opposite_sign(campaign, frame, state, monkeypatch):
    """Force a SHORT, because every signal in this fixture is long.

    The cost/return test above compares a return computed from `trade["side"]`
    against the recorded one, so forcing `sign = 1.0` makes both sides wrong
    together and the test still passes. Mutation testing caught exactly that: the
    sign mutation survived. It survives on this fixture for a second reason too —
    every signal it produces is long, so the short branch is never exercised.

    Forcing the decision makes the short path observable, which is what turns the
    assertion from decoration into a measurement.
    """
    monkeypatch.setattr(
        campaign,
        "decide",
        lambda bars, confidence_floor=0.55: {
            "side": "short",
            "confidence": 0.9,
            "bar_time": str(bars[-1]["time"]),
            "close": float(bars[-1]["close"]),
        },
    )
    for n in range(320, 342):
        now = pd.Timestamp(frame.iloc[n - 1]["Date"], tz="UTC").to_pydatetime() + timedelta(days=1)
        campaign._tick(state, _bars(frame, n), now, _Args(), dry_run=True)

    shorts = [t for t in state["trades"] if t["side"] == "short"]
    assert shorts, "the forced short never produced a trade"
    closed = [t for t in shorts if t["closed_at"]]
    assert closed, "the forced short never closed"

    for trade in closed:
        raw = (trade["exit_mid"] - trade["entry_mid"]) / trade["entry_mid"]
        cost, _ = campaign.fill_cost("XAUUSD", trade["entry_mid"], trade["exit_mid"])
        # A short EARNS the negative of the mid-to-mid move, less the crossed spread.
        assert trade["net_return"] == pytest.approx(
            round(round(-raw, 10) - round(cost, 10), 10), abs=1e-9
        ), (
            f"a short recorded {trade['net_return']:+.8f} where the inverse of the raw move "
            f"({raw:+.8f}) less cost was required — the side sign is not being applied"
        )
