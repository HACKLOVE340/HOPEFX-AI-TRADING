"""A campaign measured in years has to survive years of operation.

F260 and F261 made it possible for the campaign to collect a trade at all. That is
necessary and not sufficient: the collection target is 600 trades at roughly one
per five bars, i.e. a multi-year process, and a multi-year process meets every
failure mode that a one-shot script never sees.

Three of those were present here:

1. **State was written once, after the whole loop finished.** With 600 trades as
   the exit condition, "after the loop" is years away — so a crash, a reboot or a
   deploy discarded every observation since the process started.
2. **The write was not atomic.** `write_text` truncates before writing, so a crash
   or a full disk in that window leaves a zero-length state file: the entire
   campaign lost, not just the last tick.
3. **SIGTERM was not handled and sleeps were a single long call,** so a stop
   request waited up to 15 minutes and then killed the process mid-tick.

`--id F262`
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "run_forward_paper_campaign.py"
UNIT = REPO / "deployment" / "hopefx-forward-paper.service"


@pytest.fixture(scope="module")
def campaign():
    spec = importlib.util.spec_from_file_location("forward_campaign_service", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["forward_campaign_service"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def state_dir():
    return Path(tempfile.mkdtemp())


# ---------------------------------------------------------------------------
# Durability: a failed or interrupted write must not destroy the state
# ---------------------------------------------------------------------------


def test_state_is_written_atomically(campaign, state_dir):
    """The file is never observed truncated."""
    path = state_dir / "state.json"
    campaign.save_state(path, {"bars_observed": 1, "trades": []})
    assert json.loads(path.read_text())["bars_observed"] == 1
    assert not [f for f in state_dir.iterdir() if f.name.endswith(".tmp")], (
        "a temp file was left behind; the next save would have to overwrite it"
    )


def test_a_failed_save_leaves_the_previous_state_intact(campaign, state_dir):
    """The failure mode the old `write_text` had: truncate, then fail."""
    path = state_dir / "state.json"
    campaign.save_state(path, {"bars_observed": 42, "trades": [{"side": "long"}]})
    before = path.read_text()

    class Unserialisable:
        pass

    # A set is not JSON-serialisable; json.dumps raises before any write happens.
    with pytest.raises(TypeError):
        campaign.save_state(path, {"bars_observed": 43, "junk": {1, 2}})

    assert path.read_text() == before, "a failed save damaged the existing state file"
    assert not [f for f in state_dir.iterdir() if f.name.endswith(".tmp")]


def test_the_write_is_durable_not_just_present(campaign):
    """fsync must be called, or the rename can land before the bytes do."""
    source = SCRIPT.read_text()
    assert "os.fsync" in source, "state is written without fsync; a power loss can lose it"
    assert "os.replace" in source, "state is not renamed into place; a crash can leave it truncated"


# ---------------------------------------------------------------------------
# Resumption: a restart continues the campaign, it does not restart it
# ---------------------------------------------------------------------------


def test_a_restart_does_not_restart_the_clock(campaign, state_dir):
    path = state_dir / "state.json"
    campaign.save_state(
        path,
        {
            "campaign_kind": "prospective_forward_paper",
            "started_at": "2026-01-01T00:00:00+00:00",
            "last_bar_at": "2026-06-01T00:00:00+00:00",
            "bars_observed": 42,
            "trades": [{"side": "long", "closed_at": "2026-06-01T00:00:00+00:00"}],
            "observations": [],
        },
    )
    resumed = campaign.load_state(path)

    assert resumed["bars_observed"] == 42
    assert len(resumed["trades"]) == 1
    assert resumed["started_at"] == "2026-01-01T00:00:00+00:00", (
        "the campaign start was reset on load; the 30-day clock would restart on every deploy"
    )


def test_a_bar_seen_before_a_restart_is_refused_after_it(campaign, state_dir):
    """The double-counting guard must survive a process boundary."""
    path = state_dir / "state.json"
    campaign.save_state(
        path,
        {
            "started_at": "2026-01-01T00:00:00+00:00",
            "last_bar_at": "2026-06-01T00:00:00+00:00",
            "bars_observed": 42,
            "trades": [],
        },
    )
    resumed = campaign.load_state(path)
    ok, why = campaign.accept_bar(
        resumed,
        datetime(2026, 6, 1, tzinfo=timezone.utc),
        datetime(2026, 6, 2, tzinfo=timezone.utc),
    )
    assert not ok, "a bar observed before a restart was accepted again"
    assert "not newer" in why


# ---------------------------------------------------------------------------
# Long-running mode: it exists, it saves per tick, it stops on SIGTERM
# ---------------------------------------------------------------------------


def test_forever_mode_exists():
    assert "--forever" in SCRIPT.read_text(), "there is no way to run the campaign continuously"


def test_state_is_saved_inside_the_loop_not_only_after_it():
    """The specific bug: `save_state` appeared once, after the `for` loop."""
    source = SCRIPT.read_text()
    loop_at = source.index("while (iterations is None")
    save_at = source.index("save_state(path, state)", loop_at)
    assert save_at > loop_at, "state is not saved inside the main loop"
    # And it must be reached without depending on the loop ending: the save must
    # come BEFORE any `break` inside the body, otherwise a tick that ends the run
    # is the one tick that never gets persisted.
    body_before_save = source[loop_at:save_at]
    assert "break" not in body_before_save, (
        "the loop breaks before reaching save_state, so the final tick is never persisted"
    )
    assert "not args.dry_run" in body_before_save


def test_sleep_is_sliced_so_a_stop_request_is_prompt():
    assert "_sleep_until" in SCRIPT.read_text(), "the loop still sleeps in one long call"


def test_sigterm_runs_the_campaign_and_it_exits_cleanly():
    """An end-to-end process test: start, let it tick, SIGTERM, inspect state."""
    state = Path(tempfile.mkdtemp()) / "state.json"
    proc = subprocess.Popen(
        [
            sys.executable,
            str(SCRIPT),
            "--forever",
            "--interval-seconds",
            "2",
            "--state",
            str(state),
        ],
        cwd=REPO,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env={k: v for k, v in os.environ.items() if not k.endswith("_KEY")},
    )
    try:
        import time

        deadline = time.time() + 40
        while time.time() < deadline and not state.exists():
            time.sleep(0.2)
        assert state.exists(), "the campaign never wrote state while running"
        time.sleep(3)
    finally:
        proc.terminate()
        try:
            output = proc.communicate(timeout=30)[0]
        except subprocess.TimeoutExpired:
            proc.kill()
            output = proc.communicate()[0]
            pytest.fail("the campaign did not exit within 30s of SIGTERM")

    assert "no live feed answered" in output, "the run produced no recognisable tick log"

    # And the run reached a real tick loop, not just one iteration.
    ticks = output.count("no live feed answered")
    assert ticks >= 2, f"only {ticks} tick(s) in a 5s run at a 2s interval"

    saved = json.loads(state.read_text())
    assert saved["started_at"] is not None
    assert "trades" in saved


# ---------------------------------------------------------------------------
# The unit file must match the flags the script actually has
# ---------------------------------------------------------------------------


def test_the_service_unit_uses_flags_the_script_supports():
    """A unit file that passes an unknown flag fails on every restart."""
    text = UNIT.read_text()
    import re

    flags = set(re.findall(r"(--[a-z][a-z-]+)", text))
    assert flags, "the unit file passes no flags"
    source = SCRIPT.read_text()
    for flag in flags:
        assert f'"{flag}"' in source, (
            f"the unit file passes {flag} but the script does not define it"
        )


def test_the_unit_file_supervises_rather_than_runs_once():
    text = UNIT.read_text()
    assert "Restart=always" in text, "the campaign would not survive a crash"
    assert "--forever" in text, "the unit runs a bounded number of iterations and exits"
    assert "KillSignal=SIGTERM" in text


# ---------------------------------------------------------------------------
# The runbook must not tell an operator to run a command that exits immediately
# ---------------------------------------------------------------------------


def test_the_runbook_starts_the_campaign_in_continuous_mode():
    """The previous runbook's command exited after one iteration.

    It said `--interval-seconds 900` and nothing else, so it ran one tick, ended,
    and read as a running campaign. An operator would have collected one bar and
    believed the campaign was under way.
    """
    runbook = (REPO / "docs" / "runbooks" / "forward-paper-campaign.md").read_text()
    assert "--forever" in runbook, "the runbook never mentions continuous mode"
    # Any invocation shown with an interval must also carry --forever.
    import re

    for match in re.finditer(r"run_forward_paper_campaign\.py[^\n`]*--interval-seconds[^\n`]*", runbook):
        line = match.group(0)
        assert "--forever" in line, (
            f"the runbook shows a bounded invocation that exits after one tick: {line.strip()}"
        )


def test_the_runbook_does_not_duplicate_the_service_unit():
    """It used to inline a unit file, which then drifted from the real one."""
    runbook = (REPO / "docs" / "runbooks" / "forward-paper-campaign.md").read_text()
    assert "deployment/hopefx-forward-paper.service" in runbook, (
        "the runbook does not point at the repository's service unit"
    )
    assert "[Service]" not in runbook, "the runbook inlines a second copy of the unit file"


def test_the_runbook_states_the_eight_year_estimate():
    """The corrected figure, and the refusal to hide it."""
    runbook = (REPO / "docs" / "runbooks" / "forward-paper-campaign.md").read_text()
    assert "8 years" in runbook or "eight years" in runbook.lower()
    assert "1.5–2 years" in runbook or "1.5-2 years" in runbook, (
        "the runbook does not record that the earlier estimate was wrong"
    )
