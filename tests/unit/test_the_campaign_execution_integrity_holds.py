"""Execution integrity: two writers, frozen feeds, and fills that never happened.

Four defects, all of which allow a campaign to accumulate evidence that no market
produced.

1. **No single-instance lock.** Two services on one state file interleave
   read-modify-write, each overwrites the other's ticks, and the observations
   silently vanish. Both processes see a valid file, so neither reports an error —
   the campaign simply comes out shorter than the time it ran.

2. **No staleness test.** `last_bar_at` rejects the SAME bar twice, but not a bar
   that never advances. A feed that freezes — expired key, dead poll loop, cached
   response — keeps returning the same ancient price, which passes every existing
   check the first time it is seen and would be counted as a forward observation.

3. **Fills were assumed at the mid.** A market order crosses the half-spread, and
   crosses it again on exit. The broker's own XAUUSD table puts the half-spread at
   $0.30, so a round trip costs the trade something regardless of direction — but
   the campaign booked entry and exit at the mid price, which is a fill nobody gets.

4. **The cost and the gross return were both measured from the fills**, which
   charges the spread twice. That is the dangerous direction: it looks conservative,
   reconciles arithmetically, and quietly makes every strategy worse than it is.

`--id F264`
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"
FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"


@pytest.fixture(scope="module")
def campaign():
    spec = importlib.util.spec_from_file_location("forward_campaign_integrity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign_integrity"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 1. Single instance
# ---------------------------------------------------------------------------


def test_a_second_instance_refuses_to_start(campaign, tmp_path):
    """Two writers on one state file lose observations with no error anywhere."""
    state = tmp_path / "state.json"
    with campaign.CampaignLock(state):
        with pytest.raises(SystemExit, match="REFUSING to start"):
            with campaign.CampaignLock(state):
                pass


def test_the_lock_names_the_holder(campaign, tmp_path):
    state = tmp_path / "state.json"
    with campaign.CampaignLock(state):
        with pytest.raises(SystemExit) as caught:
            with campaign.CampaignLock(state):
                pass
    assert f"pid={os.getpid()}" in str(caught.value), (
        "the refusal does not say which process holds the lock, so an operator cannot tell "
        "a stale lock from a live campaign"
    )


def test_the_lock_is_released_on_exit(campaign, tmp_path):
    state = tmp_path / "state.json"
    with campaign.CampaignLock(state):
        pass
    # Must be acquirable again.
    with campaign.CampaignLock(state):
        pass


def test_the_lock_is_released_when_the_body_raises(campaign, tmp_path):
    state = tmp_path / "state.json"
    with pytest.raises(RuntimeError):
        with campaign.CampaignLock(state):
            raise RuntimeError("boom")
    with campaign.CampaignLock(state):
        pass


def test_a_real_second_process_fails_with_a_nonzero_exit(tmp_path):
    """End to end: a supervisor must SEE the refusal as a failure."""
    state = tmp_path / "state.json"
    first = subprocess.Popen(
        [
            sys.executable,
            str(SCRIPT),
            "--forever",
            "--interval-seconds",
            "30",
            "--state",
            str(state),
        ],
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 40
        while time.time() < deadline and not Path(str(state) + ".lock").exists():
            time.sleep(0.2)
        second = subprocess.run(
            [sys.executable, str(SCRIPT), "--once", "--state", str(state)],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert second.returncode != 0, "the second instance exited 0, so a supervisor sees success"
        assert "REFUSING to start" in (second.stdout + second.stderr)
    finally:
        first.terminate()
        try:
            first.wait(timeout=30)
        except subprocess.TimeoutExpired:
            first.kill()


# ---------------------------------------------------------------------------
# 2. Staleness
# ---------------------------------------------------------------------------


def test_a_stale_bar_is_refused(campaign):
    """A frozen feed returns the same old bar; the first sighting must be refused."""
    state = {"started_at": "2026-01-01T00:00:00+00:00", "last_bar_at": None}
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    stale = now - timedelta(days=30)

    ok, why = campaign.accept_bar(state, stale, now)
    assert not ok, "a 30-day-old bar was accepted as a forward observation"
    assert "old" in why and "days" in why


def test_a_fresh_bar_is_still_accepted(campaign):
    """The guard must not refuse normal operation."""
    state = {"started_at": "2026-01-01T00:00:00+00:00", "last_bar_at": None}
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    ok, why = campaign.accept_bar(state, now - timedelta(days=1), now)
    assert ok, f"a one-day-old daily bar was refused: {why}"


def test_a_weekend_gap_is_tolerated(campaign):
    """Daily bars: Friday's close is still the newest bar on Sunday."""
    state = {"started_at": "2026-01-01T00:00:00+00:00", "last_bar_at": None}
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)  # Monday
    ok, why = campaign.accept_bar(state, now - timedelta(days=3), now)
    assert ok, f"a three-day gap (weekend) was refused: {why}"


def test_the_staleness_limit_is_stated_not_magic(campaign):
    assert campaign.MAX_BAR_AGE == timedelta(days=3)


# ---------------------------------------------------------------------------
# 3. Fills cross the spread
# ---------------------------------------------------------------------------


def test_a_long_enters_above_and_exits_below_the_mid(campaign):
    half = 0.30
    assert campaign.crossed_fill(4000.0, half, "long", entering=True) == pytest.approx(4000.30)
    assert campaign.crossed_fill(4000.0, half, "long", entering=False) == pytest.approx(3999.70)


def test_a_short_enters_below_and_exits_above_the_mid(campaign):
    half = 0.30
    assert campaign.crossed_fill(4000.0, half, "short", entering=True) == pytest.approx(3999.70)
    assert campaign.crossed_fill(4000.0, half, "short", entering=False) == pytest.approx(4000.30)


def test_the_cost_is_positive_whatever_the_direction(campaign):
    cost, half = campaign.fill_cost("XAUUSD", 4000.0, 4000.0)
    assert cost > 0
    assert half == pytest.approx(0.30), "the campaign is not using the broker's spread table"


def test_the_cost_comes_from_the_broker_table_not_a_constant(campaign):
    """If the broker's spread table changes, the campaign's cost must move with it."""
    from brokers.paper_trading import _DEFAULT_SPREADS

    for symbol in ("XAUUSD", "XAGUSD", "EURUSD"):
        table_half = _DEFAULT_SPREADS[symbol]
        mid = 4000.0 if symbol == "XAUUSD" else 30.0 if symbol == "XAGUSD" else 1.10
        cost, half = campaign.fill_cost(symbol, mid, mid)
        assert half == pytest.approx(table_half)
        assert cost == pytest.approx(2 * table_half / mid)


def test_the_spread_cost_scales_with_price(campaign):
    """A fixed bps assumption would not do this; the spread is in PRICE units."""
    cost_low, _ = campaign.fill_cost("XAUUSD", 2000.0, 2000.0)
    cost_high, _ = campaign.fill_cost("XAUUSD", 4000.0, 4000.0)
    assert cost_low > cost_high, (
        "the cost did not fall as the price rose, so it is being treated as a fixed "
        "fraction rather than a spread in price units"
    )


# ---------------------------------------------------------------------------
# 4. Gross and cost must not double-count the spread
# ---------------------------------------------------------------------------


def test_gross_is_the_market_move_and_cost_is_the_crossing(campaign, tmp_path):
    """The specific trap: measuring both from the fills charges the spread twice."""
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
    assert closed, "no trades to inspect"

    for trade in closed:
        sign = 1.0 if trade["side"] == "long" else -1.0
        mid_move = sign * (trade["exit_mid"] - trade["entry_mid"]) / trade["entry_mid"]
        assert trade["raw_return"] == pytest.approx(mid_move, abs=1e-9), (
            "raw_return is not the mid-to-mid market move, so the cost term and the gross "
            "term overlap"
        )
        # And the fills must be worse than the mids by the spread, on both legs.
        if trade["side"] == "long":
            assert trade["entry_price"] > trade["entry_mid"]
            assert trade["exit_price"] < trade["exit_mid"]
        else:
            assert trade["entry_price"] < trade["entry_mid"]
            assert trade["exit_price"] > trade["exit_mid"]


def test_no_trade_is_cost_free(campaign, tmp_path):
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

    for trade in state["trades"]:
        if not trade.get("closed_at"):
            continue
        assert trade["cost_return"] > 0, (
            f"a trade recorded zero cost; the fills are being taken at the mid, which is not "
            f"a fill any market order gets ({trade})"
        )
