"""Celery task bodies in ``celery_app``: success, lock-held skip, failure, and branch paths.

Each task runs through its undecorated function with ``_redis_lock`` replaced, and its
heavy dependencies replaced by stubs, so no broker, database or model is touched.
"""

from __future__ import annotations

import contextlib
import sys
import types
from types import SimpleNamespace

import pytest

import celery_app


def _raw(task):
    """Return the undecorated function behind a Celery task (or the plain function)."""
    run = getattr(task, "run", task)
    return getattr(run, "__func__", run)


def _call(task):
    return _raw(task)(None)


@contextlib.contextmanager
def _free_lock(name, timeout=3600):
    yield


@contextlib.contextmanager
def _held_lock(name, timeout=3600):
    raise RuntimeError(f"celery_lock:{name} already held — skipping concurrent task")
    yield  # pragma: no cover


@pytest.fixture(autouse=True)
def _no_real_lock(monkeypatch):
    monkeypatch.setattr(celery_app, "_redis_lock", _free_lock)


def _stub(monkeypatch, dotted: str, **attrs) -> types.ModuleType:
    mod = types.ModuleType(dotted)
    for k, v in attrs.items():
        setattr(mod, k, v)
    monkeypatch.setitem(sys.modules, dotted, mod)
    return mod


# ── ML ───────────────────────────────────────────────────────────────────────


class _Trainer:
    enabled = True
    calls: list = []

    def __init__(self):
        self.enabled = _Trainer.enabled

    async def run_online_update(self):
        _Trainer.calls.append("online")

    async def run_full_retrain(self):
        _Trainer.calls.append("full")


@pytest.fixture
def trainer(monkeypatch):
    _Trainer.enabled = True
    _Trainer.calls = []
    _stub(monkeypatch, "ml.hourly_trainer", HourlyTrainer=_Trainer)
    return _Trainer


def test_hourly_update_runs_the_online_update(trainer) -> None:
    assert _call(celery_app.ml_hourly_online_update) == {"status": "ok"}
    assert trainer.calls == ["online"]


def test_hourly_update_reports_disabled_without_training(trainer) -> None:
    trainer.enabled = False
    assert _call(celery_app.ml_hourly_online_update) == {"status": "disabled"}
    assert trainer.calls == []


def test_hourly_update_skips_when_the_lock_is_held(monkeypatch, trainer) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.ml_hourly_online_update) == {"status": "skipped", "reason": "concurrent_lock"}
    assert trainer.calls == []


def test_hourly_update_reraises_unrelated_runtime_errors(monkeypatch, trainer) -> None:
    @contextlib.contextmanager
    def _boom(name, timeout=3600):
        raise RuntimeError("disk full")
        yield  # pragma: no cover

    monkeypatch.setattr(celery_app, "_redis_lock", _boom)
    with pytest.raises(RuntimeError, match="disk full"):
        _call(celery_app.ml_hourly_online_update)


def test_hourly_update_logs_and_reraises_training_failures(monkeypatch) -> None:
    class _Broken:
        enabled = True

        async def run_online_update(self):
            raise ValueError("bad bars")

    _stub(monkeypatch, "ml.hourly_trainer", HourlyTrainer=_Broken)
    with pytest.raises(ValueError, match="bad bars"):
        _call(celery_app.ml_hourly_online_update)


def test_hourly_update_retries_when_bound_to_a_task(monkeypatch) -> None:
    class _Broken:
        enabled = True

        async def run_online_update(self):
            raise ValueError("bad bars")

    _stub(monkeypatch, "ml.hourly_trainer", HourlyTrainer=_Broken)
    monkeypatch.setattr(celery_app, "_CELERY_AVAILABLE", True)

    class _Task:
        def retry(self, exc):
            return RuntimeError(f"retry:{exc}")

    with pytest.raises(RuntimeError, match="retry:bad bars"):
        _raw(celery_app.ml_hourly_online_update)(_Task())


def _registry(*, active=None, verify=(True, "")):
    reg = SimpleNamespace(
        active_version=lambda: active,
        verify_active=lambda: verify,
    )
    return reg


@pytest.fixture
def retrain(monkeypatch, trainer):
    def _set(reg=None, reg_error=None):
        _stub(
            monkeypatch,
            "ml.model_registry",
            get_registry=lambda: (_ for _ in ()).throw(reg_error) if reg_error else reg,
        )

    return _set


def test_full_retrain_runs_and_reports_ok(trainer, retrain) -> None:
    retrain(_registry(active=None))
    assert _call(celery_app.ml_daily_full_retrain) == {"status": "ok"}
    assert trainer.calls == ["full"]


def test_full_retrain_verifies_an_active_artifact_that_still_passes(trainer, retrain) -> None:
    retrain(_registry(active={"name": "xgb"}, verify=(True, "")))
    assert _call(celery_app.ml_daily_full_retrain) == {"status": "ok"}


def test_full_retrain_flags_an_active_artifact_that_fails_integrity(trainer, retrain, caplog) -> None:
    retrain(_registry(active={"name": "xgb"}, verify=(False, "hash mismatch")))
    with caplog.at_level("CRITICAL", logger="celery_app"):
        assert _call(celery_app.ml_daily_full_retrain) == {"status": "ok"}
    assert any("failed integrity" in r.getMessage() for r in caplog.records)


def test_full_retrain_warns_when_no_version_is_active(trainer, retrain, caplog) -> None:
    retrain(_registry(active=None))
    with caplog.at_level("WARNING", logger="celery_app"):
        _call(celery_app.ml_daily_full_retrain)
    assert any("no active version" in r.getMessage() for r in caplog.records)


def test_full_retrain_survives_a_registry_failure(trainer, retrain, caplog) -> None:
    retrain(reg_error=OSError("registry unreadable"))
    with caplog.at_level("ERROR", logger="celery_app"):
        assert _call(celery_app.ml_daily_full_retrain) == {"status": "ok"}
    assert any("integrity verification failed" in r.getMessage() for r in caplog.records)


def test_full_retrain_skips_when_the_lock_is_held(monkeypatch, trainer) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.ml_daily_full_retrain) == {"status": "skipped", "reason": "concurrent_lock"}
    assert trainer.calls == []


def test_full_retrain_failure_is_reraised(monkeypatch, trainer) -> None:
    class _Broken(_Trainer):
        async def run_full_retrain(self):
            raise OSError("no disk")

    _stub(monkeypatch, "ml.hourly_trainer", HourlyTrainer=_Broken)
    with pytest.raises(OSError, match="no disk"):
        _call(celery_app.ml_daily_full_retrain)


# ── Billing ──────────────────────────────────────────────────────────────────


class _Session:
    closed = False

    def close(self):
        _Session.closed = True


@pytest.fixture
def billing(monkeypatch):
    _Session.closed = False
    state = SimpleNamespace(expired=[], updates=[], fail_for=set())

    class _Mgr:
        def get_expired_subscriptions(self):
            return state.expired

        def update_subscription(self, user_id, new_tier, reason):
            if user_id in state.fail_for:
                raise RuntimeError(f"stripe down for {user_id}")
            state.updates.append((user_id, new_tier, reason))

    class _Tier:
        FREE = "free"

    _stub(monkeypatch, "database.connection", SessionLocal=_Session)
    _stub(monkeypatch, "monetization.subscription", SubscriptionManager=_Mgr, SubscriptionTier=_Tier)
    return state


def test_expiry_check_downgrades_each_expired_subscription(billing) -> None:
    billing.expired = [SimpleNamespace(user_id=1), SimpleNamespace(user_id=2)]
    assert _call(celery_app.subscription_expiry_check) == {"status": "ok", "downgraded": 2}
    assert billing.updates == [(1, "free", "subscription_expired"), (2, "free", "subscription_expired")]
    assert _Session.closed


def test_expiry_check_counts_only_successful_downgrades(billing) -> None:
    billing.expired = [SimpleNamespace(user_id=1), SimpleNamespace(user_id=2)]
    billing.fail_for = {1}
    assert _call(celery_app.subscription_expiry_check) == {"status": "ok", "downgraded": 1}


def test_expiry_check_with_nothing_expired(billing) -> None:
    assert _call(celery_app.subscription_expiry_check) == {"status": "ok", "downgraded": 0}


def test_expiry_check_skips_when_the_lock_is_held(monkeypatch, billing) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.subscription_expiry_check) == {"status": "skipped", "reason": "concurrent_lock"}


def test_expiry_check_failure_is_reraised_and_session_closed(monkeypatch, billing) -> None:
    class _Bad:
        def get_expired_subscriptions(self):
            raise ConnectionError("db gone")

    _stub(
        monkeypatch,
        "monetization.subscription",
        SubscriptionManager=_Bad,
        SubscriptionTier=SimpleNamespace(FREE="free"),
    )
    with pytest.raises(ConnectionError, match="db gone"):
        _call(celery_app.subscription_expiry_check)
    assert _Session.closed


def test_affiliate_payout_reports_totals(monkeypatch) -> None:
    class _Aff:
        def process_pending_payouts(self):
            return {"paid_count": 3, "total_paid_usd": 42.5}

    _stub(monkeypatch, "monetization.affiliate", affiliate_manager=_Aff())
    assert _call(celery_app.affiliate_commission_payout) == {
        "status": "ok",
        "paid_count": 3,
        "total_paid_usd": 42.5,
    }


def test_affiliate_payout_defaults_when_the_result_is_empty(monkeypatch) -> None:
    class _Aff:
        def process_pending_payouts(self):
            return {}

    _stub(monkeypatch, "monetization.affiliate", affiliate_manager=_Aff())
    assert _call(celery_app.affiliate_commission_payout) == {"status": "ok", "paid_count": 0, "total_paid_usd": 0.0}


def test_affiliate_payout_skips_when_the_lock_is_held(monkeypatch) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.affiliate_commission_payout) == {"status": "skipped", "reason": "concurrent_lock"}


def test_affiliate_payout_failure_is_reraised(monkeypatch) -> None:
    class _Aff:
        def process_pending_payouts(self):
            raise RuntimeError("provider 500")

    _stub(monkeypatch, "monetization.affiliate", affiliate_manager=_Aff())
    with pytest.raises(RuntimeError, match="provider 500"):
        _call(celery_app.affiliate_commission_payout)


# ── Risk ─────────────────────────────────────────────────────────────────────


def test_pnl_reconciliation_reports_the_gate_result(monkeypatch) -> None:
    class _Rec:
        async def reconcile(self):
            return SimpleNamespace(passed=True, drift_pct=0.0125)

    _stub(monkeypatch, "ml.pnl_reconciler", get_reconciler=lambda: _Rec())
    assert _call(celery_app.pnl_reconciliation) == {"status": "ok", "passed": True, "drift_pct": 0.0125}


def test_pnl_reconciliation_reports_a_failed_gate(monkeypatch) -> None:
    class _Rec:
        async def reconcile(self):
            return SimpleNamespace(passed=False, drift_pct=3.2)

    _stub(monkeypatch, "ml.pnl_reconciler", get_reconciler=lambda: _Rec())
    assert _call(celery_app.pnl_reconciliation)["passed"] is False


def test_pnl_reconciliation_skips_when_the_lock_is_held(monkeypatch) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.pnl_reconciliation) == {"status": "skipped", "reason": "concurrent_lock"}


def test_pnl_reconciliation_failure_is_reraised(monkeypatch) -> None:
    class _Rec:
        async def reconcile(self):
            raise KeyError("fills")

    _stub(monkeypatch, "ml.pnl_reconciler", get_reconciler=lambda: _Rec())
    with pytest.raises(KeyError):
        _call(celery_app.pnl_reconciliation)


# ── Infrastructure ───────────────────────────────────────────────────────────


class _RestoreRefused(Exception):
    pass


@pytest.fixture
def backup(monkeypatch):
    state = SimpleNamespace(path="/backups/snap.sql.gz", verify=None, runs=0)

    def _run():
        state.runs += 1
        return state.path

    def _verify(path):
        if state.verify is not None:
            raise state.verify
        return SimpleNamespace(
            format=SimpleNamespace(value="pg_dump"),
            tables=59,
            bytes_uncompressed=1234567,
        )

    _stub(monkeypatch, "database.backup", run_backup=_run)
    _stub(monkeypatch, "database.restore", RestoreRefused=_RestoreRefused, verify_backup=_verify)
    return state


def test_backup_reports_a_verified_snapshot(backup) -> None:
    assert _call(celery_app.database_backup) == {
        "status": "ok",
        "verified": True,
        "backup": "/backups/snap.sql.gz",
        "format": "pg_dump",
        "tables": 59,
        "bytes_uncompressed": 1234567,
    }


def test_backup_reports_an_unverifiable_snapshot_without_raising(backup) -> None:
    backup.verify = _RestoreRefused("empty database")
    result = _call(celery_app.database_backup)
    assert result["status"] == "unverified"
    assert result["verified"] is False
    assert "empty database" in result["reason"]


def test_backup_skips_when_the_lock_is_held(monkeypatch, backup) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.database_backup) == {"status": "skipped", "reason": "concurrent_lock"}
    assert backup.runs == 0


def test_backup_failure_is_reraised(monkeypatch) -> None:
    def _boom():
        raise OSError("disk full")

    _stub(monkeypatch, "database.backup", run_backup=_boom)
    _stub(monkeypatch, "database.restore", RestoreRefused=_RestoreRefused, verify_backup=lambda p: None)
    with pytest.raises(OSError, match="disk full"):
        _call(celery_app.database_backup)


def test_self_healer_reports_the_actions_taken(monkeypatch) -> None:
    class _Healer:
        async def scan(self):
            return {"actions_taken": ["restart_cache", "clear_queue"]}

    _stub(monkeypatch, "core.self_healer", get_self_healer=lambda: _Healer())
    assert _call(celery_app.self_healer_scan) == {"status": "ok", "actions_taken": 2}


def test_self_healer_with_no_actions(monkeypatch) -> None:
    class _Healer:
        async def scan(self):
            return {}

    _stub(monkeypatch, "core.self_healer", get_self_healer=lambda: _Healer())
    assert _call(celery_app.self_healer_scan) == {"status": "ok", "actions_taken": 0}


def test_self_healer_skips_when_the_lock_is_held(monkeypatch) -> None:
    monkeypatch.setattr(celery_app, "_redis_lock", _held_lock)
    assert _call(celery_app.self_healer_scan) == {"status": "skipped", "reason": "concurrent_lock"}


# ── Health registration ──────────────────────────────────────────────────────


def test_register_celery_health_is_a_no_op_without_celery(monkeypatch) -> None:
    monkeypatch.setattr(celery_app, "_CELERY_AVAILABLE", False)

    class _Redis:
        def __init__(self):
            self.calls = []

        def set(self, *a, **k):
            self.calls.append((a, k))

    redis = _Redis()
    celery_app.register_celery_health(redis)
    assert redis.calls == []


def test_register_celery_health_writes_and_clears_the_heartbeat(monkeypatch) -> None:
    monkeypatch.setattr(celery_app, "_CELERY_AVAILABLE", True)
    ready, shutdown = [], []
    signals = types.ModuleType("celery.signals")
    signals.worker_ready = SimpleNamespace(connect=lambda fn: ready.append(fn) or fn)
    signals.worker_shutdown = SimpleNamespace(connect=lambda fn: shutdown.append(fn) or fn)
    monkeypatch.setitem(sys.modules, "celery.signals", signals)

    writes, deletes = [], []

    class _Redis:
        def set(self, key, value, ex=None):
            writes.append((key, value, ex))

        def delete(self, key):
            deletes.append(key)

    celery_app.register_celery_health(_Redis())
    ready[0](sender=None)
    shutdown[0](sender=None)
    assert writes == [("celery:active_workers", "1", 300)]
    assert deletes == ["celery:active_workers"]


def test_register_celery_health_survives_redis_errors(monkeypatch, caplog) -> None:
    caplog.set_level("WARNING")
    monkeypatch.setattr(celery_app, "_CELERY_AVAILABLE", True)
    ready, shutdown = [], []
    signals = types.ModuleType("celery.signals")
    signals.worker_ready = SimpleNamespace(connect=lambda fn: ready.append(fn) or fn)
    signals.worker_shutdown = SimpleNamespace(connect=lambda fn: shutdown.append(fn) or fn)
    monkeypatch.setitem(sys.modules, "celery.signals", signals)

    class _Down:
        def set(self, *a, **k):
            raise ConnectionError("down")

        def delete(self, *a, **k):
            raise ConnectionError("down")

    celery_app.register_celery_health(_Down())
    assert len(ready) == 1
    assert len(shutdown) == 1
    ready[0](sender=None)
    shutdown[0](sender=None)
    assert "Failed to register Celery worker in Redis: down" in caplog.text


# ── Celery absent: the no-op stand-in ────────────────────────────────────────


@pytest.fixture
def without_celery(monkeypatch):
    """Reload ``celery_app`` with the celery package blocked; restore the real module after."""
    import importlib

    for name in ("celery", "celery.schedules", "celery.signals"):
        monkeypatch.setitem(sys.modules, name, None)
    mod = importlib.reload(celery_app)
    try:
        yield mod
    finally:
        monkeypatch.undo()
        importlib.reload(celery_app)


def test_without_celery_the_app_is_a_no_op_stand_in(without_celery) -> None:
    mod = without_celery
    assert mod._CELERY_AVAILABLE is False
    assert mod.app.send_task("x", 1, a=2) is None
    assert mod.app.signature("x") is None
    assert mod.app.conf() is None
    assert mod.app.control.purge() == 0
    assert mod.app.control.ping() == []
    assert mod.app.control.broadcast("ping") is None
    assert mod.app.control.revoke("task-1") is None
    assert mod.app.control.rate_limit("t", "1/m") is None
    assert mod.app.control.time_limit("t") is None
    inspect = mod.app.control.inspect(timeout=0.1)
    for method in (
        "stats",
        "active",
        "registered",
        "ping",
        "active_queues",
        "reserved",
        "scheduled",
        "revoked",
        "conf",
        "report",
    ):
        assert getattr(inspect, method)() is None


def test_without_celery_tasks_are_plain_functions_that_reraise(without_celery, monkeypatch) -> None:
    mod = without_celery
    monkeypatch.setattr(mod, "_redis_lock", _free_lock)

    class _Broken:
        enabled = True

        async def run_online_update(self):
            raise ValueError("boom")

    _stub(monkeypatch, "ml.hourly_trainer", HourlyTrainer=_Broken)
    with pytest.raises(ValueError, match="boom"):
        mod.ml_hourly_online_update()


def test_without_celery_the_health_registration_does_nothing(without_celery) -> None:
    class _Redis:
        def __init__(self):
            self.calls = []

        def set(self, *a, **k):
            self.calls.append((a, k))

    redis = _Redis()
    without_celery.register_celery_health(redis)
    assert redis.calls == []
