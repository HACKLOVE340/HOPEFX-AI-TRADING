"""Regression tests for scripts/enable_live_trading.py — the real-money gate.

These tests exist because the gate shipped with three defects (see
docs/audit/2026-10-08-full-repo-verification.md, findings C2, C3 and L5):

  C2  "Zero execution errors" PASSED when no log existed at all — an absent
      log was counted as zero errors, so the only check that passed did so
      because there was no evidence, and no component has ever written
      ``logs/paper_trading.log``.
  C3  The 30-day requirement read the same missing file and returned 0 on
      every non-log path, so it could never open. Its CSV fallback returned 0
      from both of its branches.
  L5  The operator runbook quoted a confirmation phrase the script rejects,
      and described a ``paper_trading_started_at`` timestamp that exists
      nowhere in the codebase.

The invariant under test: **the gate fails closed.** Absence of evidence is
not evidence of safety, and a passing check must name the file it measured.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "enable_live_trading.py"

# Env vars the checks read. Anything not cleared could leak in from the
# repo's own .env, which the module loads at import time, or from the shell.
_GATE_ENV = (
    "OANDA_API_KEY",
    "BROKER_OANDA_TOKEN",
    "OANDA_ACCOUNT_ID",
    "BROKER_OANDA_ACCOUNT",
    "OANDA_PRACTICE",
    "RISK_MAX_POSITION_SIZE_PCT",
    "RISK_MAX_DRAWDOWN_PCT",
)


@pytest.fixture()
def gate(tmp_path, monkeypatch):
    """Import the gate script fresh, with its evidence dirs pointed at tmp_path."""
    spec = importlib.util.spec_from_file_location("enable_live_trading_under_test", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    for name in _GATE_ENV:
        monkeypatch.delenv(name, raising=False)

    # raising=False keeps this fixture working against the pre-repair script,
    # which resolved its log path inline instead of reading module attributes.
    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setattr(mod, "_LOG_DIR", logs, raising=False)
    monkeypatch.setattr(mod, "_DATA_DIR", tmp_path / "data", raising=False)

    # Credentials are out of scope here; the network test must never run.
    monkeypatch.setattr(mod, "_test_oanda_connection", lambda *a, **k: True)
    return mod


def _text_log(gate, first: str, last: str, *extra: str, name: str = "hopefx_all.log") -> Path:
    """Write a hopefx_all.log-shaped file spanning first..last with extras in between."""
    path = gate._LOG_DIR / name
    path.write_text(
        "".join(
            [
                f"{first} 09:00:00 INFO    hopefx.app | paper loop started\n",
                *[f"{last} 12:00:00 {line}\n" for line in extra],
                f"{last} 17:30:00 INFO    hopefx.app | paper loop tick\n",
            ]
        ),
        encoding="utf-8",
    )
    return path


# ── C2: absence of evidence must fail closed ─────────────────────────────────


def test_no_log_at_all_fails_closed(gate):
    """The original bug: no log ⇒ count 0 ⇒ PASS. Must now fail."""
    results = gate.run_checks()
    assert results["no_errors"] is False, "an absent log must not pass the error check"


def test_no_log_at_all_fails_the_gate(gate):
    """main() requires every check to pass, so `all()` is the gate."""
    results = gate.run_checks()
    assert all(results.values()) is False


def test_error_lines_fail_the_check(gate):
    _text_log(gate, "2026-01-01", "2026-02-10", "ERROR   hopefx.execution | order submit failed")
    assert gate.run_checks()["no_errors"] is False


def test_critical_lines_fail_the_check(gate):
    _text_log(gate, "2026-01-01", "2026-02-10", "CRITICAL hopefx.risk | kill switch tripped")
    assert gate.run_checks()["no_errors"] is False


def test_the_level_word_inside_a_message_is_not_an_error(gate):
    """The old counter was `content.count("ERROR")`, which this line would trip."""
    _text_log(gate, "2026-01-01", "2026-02-10", "INFO    hopefx.app | wrote ERROR_CODE_BACKOFF=3")
    assert gate.run_checks()["no_errors"] is True


def test_second_real_world_log_format_is_read(gate):
    """config_manager's format puts the logger between the timestamp and level."""
    path = gate._LOG_DIR / "hopefx_all.log"
    path.write_text(
        "2026-01-01 09:00:00,315 - app - INFO - [app.py:115] - started\n"
        "2026-02-10 17:30:00,315 - hopefx.execution - ERROR - [broker.py:88] - order rejected\n",
        encoding="utf-8",
    )
    assert gate.run_checks()["no_errors"] is False


def test_clean_log_spanning_thirty_days_passes_both_checks(gate):
    _text_log(gate, "2026-01-01", "2026-02-10")
    results = gate.run_checks()
    assert results["no_errors"] is True
    assert results["paper_duration"] is True


def test_unreadable_log_fails_closed(gate, monkeypatch):
    """The old `except Exception: return 0` reported a read failure as zero errors."""
    path = _text_log(gate, "2026-01-01", "2026-02-10")
    path.chmod(0o000)
    try:
        if os.access(path, os.R_OK):  # running as root: the bit is meaningless
            pytest.skip("cannot make a file unreadable as this user")
        assert gate.run_checks()["no_errors"] is False
    finally:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)


# ── C3: the 30-day clock must measure something real ────────────────────────


def test_short_span_fails_the_duration_check(gate):
    _text_log(gate, "2026-01-01", "2026-01-06")
    results = gate.run_checks()
    assert results["paper_duration"] is False
    assert results["no_errors"] is True


def test_force_still_skips_only_the_duration_check(gate):
    _text_log(gate, "2026-01-01", "2026-01-06", "ERROR   hopefx.execution | order submit failed")
    results = gate.run_checks(force=True)
    assert results["paper_duration"] is True, "--force is the documented dev escape hatch"
    assert results["no_errors"] is False, "--force must never bypass the error evidence"


def test_a_recent_data_csv_is_not_paper_trading_evidence(gate, monkeypatch):
    """The old fallback returned 0 from both branches and named a missing file."""
    data_dir = gate._DATA_DIR
    data_dir.mkdir()
    (data_dir / "XAUUSD_2Y.csv").write_text("time,open,high,low,close\n", encoding="utf-8")

    assert gate.run_checks()["paper_duration"] is False

    evidence = gate._read_paper_trading_evidence()
    assert evidence.errors is None, "a CSV proves data is fresh, not that trades ran"
    assert evidence.source is None
    assert "no evidence" in evidence.detail.lower()
    # And the CSV is still inspected, now as an honest advisory.
    assert "does not count" in gate._data_csv_advisory()


def test_rotated_logs_extend_the_span_without_double_counting(gate):
    """Rotation moves lines between files; a 40-day proof needs both files."""
    gate._LOG_DIR.joinpath("hopefx_all.log.1").write_text(
        "2026-01-01 09:00:00 INFO    hopefx.app | first evidence\n", encoding="utf-8"
    )
    gate._LOG_DIR.joinpath("hopefx_all.log").write_text(
        "2026-02-10 17:30:00 INFO    hopefx.app | latest evidence\n"
        "2026-02-10 17:31:00 ERROR   hopefx.execution | order rejected\n",
        encoding="utf-8",
    )
    evidence = gate._read_paper_trading_evidence()
    assert evidence.days is not None and evidence.days >= 30
    assert evidence.errors == 1, "the same line must not be counted once per rotated file"


# ── JSON evidence (hopefx_events.jsonl, hopefx_errors.log) ─────────────────


def test_json_events_are_accepted_as_evidence(gate):
    (gate._LOG_DIR / "hopefx_events.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"event": "observability_installed", "level": "INFO", "ts": "2026-01-01T09:00:00+00:00"}),
                json.dumps({"event": "order_rejected", "level": "ERROR", "ts": "2026-02-10T17:30:00+00:00"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    evidence = gate._read_paper_trading_evidence()
    assert evidence.errors == 1
    assert evidence.kind == "jsonl"


def test_clean_json_events_satisfy_the_error_check(gate):
    (gate._LOG_DIR / "hopefx_events.jsonl").write_text(
        json.dumps({"event": "tick", "level": "INFO", "ts": "2026-02-10T17:30:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    evidence = gate._read_paper_trading_evidence()
    assert evidence.errors == 0
    assert gate.run_checks()["no_errors"] is True


def test_the_evidence_names_its_source(gate):
    """A passing check must be able to say what it measured."""
    _text_log(gate, "2026-01-01", "2026-02-10")
    evidence = gate._read_paper_trading_evidence()
    assert evidence.source is not None
    assert evidence.source.name == "hopefx_all.log"
    assert "hopefx_all.log" in evidence.detail


def test_unparseable_file_with_no_timestamps_cannot_satisfy_duration(gate):
    (gate._LOG_DIR / "hopefx_all.log").write_text("binary garbage\x00\n", encoding="utf-8")
    assert gate.run_checks()["paper_duration"] is False


# ── L5: the runbook must match the code ─────────────────────────────────────


def _runbook_section() -> str:
    return (REPO_ROOT / "docs" / "live_trading_gate.md").read_text(encoding="utf-8")


def test_runbook_quotes_the_real_confirmation_phrase(gate):
    """An operator who types the documented phrase must not be rejected."""
    doc = _runbook_section()
    marked = [ln for ln in doc.splitlines() if "Ask you to type" in ln]
    assert marked, "the runbook must still tell the operator what to type"
    quoted = marked[0].split("**")[1].strip("`")
    assert quoted == gate._CONFIRM_PHRASE


def test_runbook_does_not_claim_machinery_that_does_not_exist(gate):
    doc = _runbook_section()
    assert "paper_trading_started_at" not in doc, "no Python file emits this name"


def test_docs_point_at_the_logs_the_app_writes():
    """The app writes hopefx*.log; nothing writes logs/paper_trading.log."""
    for name in ("live_trading_gate.md", "oanda_paper_trading_setup.md"):
        doc = (REPO_ROOT / "docs" / name).read_text(encoding="utf-8")
        assert "hopefx_all.log" in doc or "hopefx_events.jsonl" in doc, name
        assert "logs/paper_trading.log" not in doc, f"{name} still names a file nothing writes"


def test_the_gate_no_longer_reads_a_log_nothing_writes():
    """Code must not reference it; the comment recording the history may."""
    code_lines = [
        line
        for line in SCRIPT_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    offenders = [line for line in code_lines if "paper_trading.log" in line]
    assert not offenders, offenders


def test_the_operator_can_actually_see_the_checks(tmp_path):
    """Running the script must show which checks failed, not just how many.

    Credentials are forced empty so the reachability check cannot make a real
    network call, and `load_dotenv` will not override vars that already exist.
    """
    env = dict(os.environ)
    for name in (*_GATE_ENV, "BROKER_OANDA_TOKEN", "BROKER_OANDA_ACCOUNT"):
        env[name] = ""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--check-only"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=tmp_path,
        env=env,
    )
    output = proc.stdout + proc.stderr
    assert "Zero execution errors in paper trading logs" in output, output
    assert "Paper trading ≥ 30 days" in output, output
    assert proc.returncode == 1, "checks must fail with no credentials and no .env in cwd"


def test_script_still_logs_via_logger_not_print():
    """Logging discipline: this script reports through `logging`, not stdout."""
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "print(" not in source
    assert logging.getLogger("scripts.enable_live_trading") is not None
