"""The four rollback strategies, the trigger loop, and the history record.

``AutoRollbackManager`` is the last line of defence when a deployment goes bad.
Each strategy does something irreversible or user-visible (flips live-trading
flags, checks files out of git, resets to a tag), so these tests replace every
side effect: feature flags, git, the self-healer, and the history file. They
assert which steps run, in which order, and what a failure records.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import resilience.auto_rollback as ar


@pytest.fixture
def sandbox(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Redirect every file and external effect into tmp_path."""
    monkeypatch.setattr(ar, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(ar, "ROLLBACK_HISTORY_PATH", tmp_path / "data" / "rollback_history.json")
    flags = SimpleNamespace(enable_live_trading=True, enable_auto_trading=True, enable_ml_signals=True, other=1)
    import config.feature_flags as ff

    monkeypatch.setattr(ff, "flags", flags, raising=False)
    healer = MagicMock(name="healer")
    # The rollback schedules these with asyncio.create_task, so they must be coroutines.
    healer._run_code_analysis = AsyncMock(name="_run_code_analysis")
    healer.rebuild_baseline = AsyncMock(name="rebuild_baseline")
    healer._drift_events = []
    healer._code_issues = []
    import security.self_healer as sh

    monkeypatch.setattr(sh, "get_healer", lambda: healer)
    # The publish and history paths talk to Redis; keep them off the network.
    redis = importlib.import_module("redis")

    def _no_redis(*a, **k):
        raise ConnectionError("no redis in unit tests")

    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(_no_redis))
    ran: list[list[str]] = []

    def _git(cmd, **kwargs):
        ran.append(list(cmd))
        return SimpleNamespace(returncode=0, stdout="v1.2.3\n", stderr="")

    monkeypatch.setattr(subprocess, "run", _git)
    return SimpleNamespace(flags=flags, healer=healer, ran=ran, root=tmp_path)


def _manager() -> ar.AutoRollbackManager:
    return ar.AutoRollbackManager()


# ── soft ────────────────────────────────────────────────────────────────────


def test_soft_rollback_disables_the_risky_flags_and_records_each(sandbox) -> None:
    mgr = _manager()
    result = asyncio.run(mgr.rollback(strategy=ar.RollbackStrategy.SOFT, reason="manual"))
    assert result.success is True
    assert sandbox.flags.enable_live_trading is False
    assert sandbox.flags.enable_auto_trading is False
    assert sandbox.flags.enable_ml_signals is False
    assert sandbox.flags.other == 1  # unrelated flags are untouched
    assert any("ENABLE_LIVE_TRADING" in a for a in result.actions_taken)


def test_soft_rollback_resets_an_open_broker_breaker(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    import resilience.service_circuit_breakers as scb

    breaker = MagicMock()
    breaker.is_open = True
    monkeypatch.setattr(scb, "broker_breaker", breaker)
    result = asyncio.run(_manager().rollback(strategy="soft"))
    breaker.force_close.assert_called_once_with()
    assert "Force-closed broker circuit breaker" in result.actions_taken
    assert result.success is True


def test_soft_rollback_leaves_a_closed_broker_breaker_alone(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    import resilience.service_circuit_breakers as scb

    breaker = MagicMock()
    breaker.is_open = False
    monkeypatch.setattr(scb, "broker_breaker", breaker)
    result = asyncio.run(_manager().rollback(strategy="soft"))
    breaker.force_close.assert_not_called()
    assert breaker.is_open is False
    assert not any("Force-closed broker circuit breaker" in action for action in result.actions_taken)
    assert result.success is True


def test_soft_rollback_records_a_flag_failure_without_aborting(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    import config.feature_flags as ff

    class _Broken:
        def __getattr__(self, name):
            raise RuntimeError("flags store unreadable")

    monkeypatch.setattr(ff, "flags", _Broken(), raising=False)
    result = asyncio.run(_manager().rollback(strategy="soft"))
    assert result.success is False
    assert any("Feature flag disable failed" in e for e in result.errors)


# ── medium ──────────────────────────────────────────────────────────────────


def test_medium_rollback_restores_the_known_good_config(sandbox) -> None:
    data = sandbox.root / "data"
    data.mkdir(parents=True)
    (data / "auto_healing_config.json").write_text(json.dumps({"max_fixes": 2}))
    result = asyncio.run(_manager().rollback(strategy="medium"))
    assert result.success is True
    assert any("config" in a.lower() for a in result.actions_taken)


def test_medium_rollback_reports_an_unreadable_config(sandbox) -> None:
    data = sandbox.root / "data"
    data.mkdir(parents=True)
    (data / "auto_healing_config.json").write_text("{not json")
    result = asyncio.run(_manager().rollback(strategy="medium"))
    assert result.success is False
    assert any("Config restore failed" in e for e in result.errors)


# ── hard ────────────────────────────────────────────────────────────────────


def test_hard_rollback_checks_out_named_files_from_git(sandbox) -> None:
    result = asyncio.run(_manager().rollback(strategy="hard", target_files=["ai/core.py", "risk/manager.py"]))
    checkouts = [c for c in sandbox.ran if c[:2] == ["git", "checkout"]]
    assert len(checkouts) == 2
    assert result.success is True


def test_hard_rollback_rejects_an_unsafe_path_before_calling_git(sandbox) -> None:
    result = asyncio.run(_manager().rollback(strategy="hard", target_files=["../../etc/passwd; rm -rf /"]))
    assert not [c for c in sandbox.ran if c[:2] == ["git", "checkout"]]
    assert any("Unsafe path rejected" in e for e in result.errors)


def test_hard_rollback_reports_a_failed_checkout(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="pathspec did not match")

    monkeypatch.setattr(subprocess, "run", _fail)
    result = asyncio.run(_manager().rollback(strategy="hard", target_files=["ai/core.py"]))
    assert result.success is False
    assert any("git checkout failed" in e for e in result.errors)


def test_hard_rollback_takes_targets_from_recent_drift_when_none_given(sandbox) -> None:
    sandbox.healer._drift_events = [
        {"type": "modified", "path": "ai/a.py"},
        {"type": "created", "path": "ai/b.py"},
    ]
    asyncio.run(_manager().rollback(strategy="hard"))
    checkouts = [c for c in sandbox.ran if c[:2] == ["git", "checkout"]]
    assert len(checkouts) == 1 and "ai/a.py" in checkouts[0]


def test_hard_rollback_with_nothing_to_restore_returns_after_medium(sandbox) -> None:
    result = asyncio.run(_manager().rollback(strategy="hard"))
    assert not [c for c in sandbox.ran if c[:2] == ["git", "checkout"]]
    assert result.success is True


# ── full ────────────────────────────────────────────────────────────────────


def test_full_rollback_resets_to_the_last_tag(sandbox) -> None:
    result = asyncio.run(_manager().rollback(strategy="full"))
    resets = [c for c in sandbox.ran if c[:2] == ["git", "reset"]]
    assert resets and "v1.2.3" in resets[0]
    assert result.success is True


def test_full_rollback_refuses_when_there_is_no_tag(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: SimpleNamespace(returncode=0, stdout="\n", stderr=""))
    result = asyncio.run(_manager().rollback(strategy="full"))
    assert result.success is False
    assert any("No git tags" in e for e in result.errors)


def test_full_rollback_rejects_an_unsafe_tag(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **k: SimpleNamespace(returncode=0, stdout="v1;rm -rf\n", stderr="")
    )
    result = asyncio.run(_manager().rollback(strategy="full"))
    assert result.success is False
    assert any("Unsafe git tag" in e for e in result.errors)


def test_full_rollback_reports_a_failed_reset(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def _run(cmd, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return SimpleNamespace(returncode=0, stdout="v9.9.9\n", stderr="")
        return SimpleNamespace(returncode=128, stdout="", stderr="fatal: bad revision")

    monkeypatch.setattr(subprocess, "run", _run)
    result = asyncio.run(_manager().rollback(strategy="full"))
    assert result.success is False
    assert any("git reset failed" in e for e in result.errors)


# ── dispatch and bookkeeping ────────────────────────────────────────────────


def test_an_unknown_strategy_is_refused(sandbox) -> None:
    result = asyncio.run(_manager().rollback(strategy="nuke"))
    assert result.success is False
    assert any("Unknown strategy" in e for e in result.errors)


def test_every_rollback_is_counted_and_written_to_history(sandbox) -> None:
    mgr = _manager()
    asyncio.run(mgr.rollback(strategy="soft", reason="trigger:broker_circuit_open"))
    assert mgr._rollback_count == 1
    assert ar.ROLLBACK_HISTORY_PATH.exists()
    history = json.loads(ar.ROLLBACK_HISTORY_PATH.read_text())
    assert history[-1]["strategy"] == "soft"


def test_history_survives_a_restart(sandbox) -> None:
    ar.ROLLBACK_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    ar.ROLLBACK_HISTORY_PATH.write_text(json.dumps([{"strategy": "soft", "success": True}]))
    mgr = _manager()
    assert mgr._history and mgr._history[0]["strategy"] == "soft"


def test_a_corrupt_history_file_is_ignored_at_startup(sandbox) -> None:
    ar.ROLLBACK_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    ar.ROLLBACK_HISTORY_PATH.write_text("not json")
    assert _manager()._history == []


def test_status_reports_counts_and_the_last_rollback(sandbox) -> None:
    mgr = _manager()
    assert mgr.get_status()["last_rollback"] is None
    asyncio.run(mgr.rollback(strategy="soft"))
    status = mgr.get_status()
    assert status["rollback_count"] == 1
    assert status["last_rollback"] is not None


# ── triggers ────────────────────────────────────────────────────────────────


def test_a_trigger_respects_its_enabled_flag_and_cooldown() -> None:
    trig = ar.RollbackTrigger(
        name="t",
        condition=lambda: True,
        strategy="soft",
        cooldown_seconds=60,
        enabled=False,
    )
    assert trig.should_trigger() is False
    trig.enabled = True
    assert trig.should_trigger() is True
    trig.mark_triggered()
    assert trig.should_trigger() is False  # inside the cooldown


def test_a_trigger_whose_condition_raises_does_not_fire() -> None:
    def _boom():
        raise RuntimeError("probe failed")

    trig = ar.RollbackTrigger(name="t", condition=_boom, strategy="soft", cooldown_seconds=0)
    assert trig.should_trigger() is False


def test_check_triggers_runs_the_strategy_of_a_firing_trigger(sandbox) -> None:
    mgr = _manager()
    mgr._triggers = [
        ar.RollbackTrigger(name="always", condition=lambda: True, strategy="soft", cooldown_seconds=0),
    ]
    asyncio.run(mgr._check_triggers())
    assert mgr._rollback_count == 1


def test_check_triggers_does_nothing_when_no_condition_holds(sandbox) -> None:
    mgr = _manager()
    mgr._triggers = [ar.RollbackTrigger(name="never", condition=lambda: False, strategy="soft", cooldown_seconds=0)]
    asyncio.run(mgr._check_triggers())
    assert mgr._rollback_count == 0


def test_the_monitor_loop_survives_a_failing_check(sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    mgr = _manager()
    mgr._monitor_interval = 0.0
    mgr._running = True
    calls = {"n": 0}

    async def _check():
        calls["n"] += 1
        mgr._running = False
        raise RuntimeError("monitor blew up")

    monkeypatch.setattr(mgr, "_check_triggers", _check)
    asyncio.run(mgr._monitor_loop())
    assert calls["n"] == 1


def test_stop_ends_the_monitor_loop(sandbox) -> None:
    mgr = _manager()
    asyncio.run(mgr.stop())
    assert mgr._running is False
