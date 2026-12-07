# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Rules of the admin router in ``api.admin``.

Endpoint functions are called directly with a stub caller, so no application,
database, Redis or network is started. Where an endpoint reaches a store it is
handed a fake. The behaviours pinned here are the ones that matter on a
money-moving platform: a risk limit is range-checked before it is enforced,
paper -> live is refused through the settings route, a refused store write is
never reported as a success, and the caller can only manage users below their
own role.
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from api import admin

pytestmark = pytest.mark.unit


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


ADMIN = SimpleNamespace(sub="admin-1", role="admin")
SUPER = SimpleNamespace(sub="root-1", role="superadmin")


@pytest.fixture(autouse=True)
def _isolate_module_state(monkeypatch):
    """Every test starts with fresh module-level state."""
    monkeypatch.setattr(admin, "app_state", None)
    monkeypatch.setattr(admin, "activity_log", [])
    monkeypatch.setattr(admin, "_risk_settings", dict(admin._RISK_SETTINGS_DEFAULTS))


class FakeConfigStore:
    """Stands in for ``core.config_store.config_store``; copies on get/set like a JSON round trip."""

    def __init__(self, data: dict | None = None, *, accept: bool = True, raises: bool = False):
        self.data = copy.deepcopy(data or {})
        self.accept = accept
        self.raises = raises
        self.writes: list[tuple[str, Any, str | None]] = []

    def get(self, key: str, default: Any = None) -> Any:
        if self.raises:
            raise RuntimeError("store down")
        return copy.deepcopy(self.data.get(key, default))

    def set(self, key: str, value: Any, changed_by: str | None = None) -> bool:
        if self.raises:
            raise RuntimeError("store down")
        self.writes.append((key, copy.deepcopy(value), changed_by))
        if self.accept:
            self.data[key] = copy.deepcopy(value)
        return self.accept


@pytest.fixture
def store(monkeypatch) -> FakeConfigStore:
    from core import config_store as cs_module

    fake = FakeConfigStore()
    monkeypatch.setattr(cs_module, "config_store", fake)
    return fake


# ── risk setting validation ───────────────────────────────────────────────────


class TestRiskValidation:
    def test_valid_values_are_typed_and_unknown_keys_ignored(self):
        clean = admin._validate_risk_values(
            {"max_risk_per_trade": 2, "max_open_positions": 7.0, "paper_trading_mode": True, "other": object()}
        )
        assert clean == {"max_risk_per_trade": 2.0, "max_open_positions": 7, "paper_trading_mode": True}
        assert isinstance(clean["max_risk_per_trade"], float)
        assert isinstance(clean["max_open_positions"], int)

    @pytest.mark.parametrize(
        ("values", "message"),
        [
            ({"paper_trading_mode": "yes"}, "paper_trading_mode must be true or false"),
            ({"max_risk_per_trade": True}, "max_risk_per_trade must be a number"),
            ({"max_daily_loss": "5"}, "max_daily_loss must be a number"),
            ({"max_open_positions": 2.5}, "max_open_positions must be a whole number"),
            ({"max_open_positions": 0}, "max_open_positions must be between 1 and 100"),
            ({"max_open_positions": 101}, "max_open_positions must be between 1 and 100"),
            ({"max_risk_per_trade": 0}, "must be above 0 and at most 10"),
            ({"max_risk_per_trade": 10.5}, "must be above 0 and at most 10"),
            ({"max_drawdown": -1}, "must be above 0 and at most 50"),
            ({"max_daily_loss": 50.01}, "must be above 0 and at most 50"),
        ],
    )
    def test_out_of_range_values_are_refused_with_the_rule(self, values, message):
        with pytest.raises(admin.RiskSettingError, match=message):
            admin._validate_risk_values(values)

    def test_range_edges_are_inclusive_at_the_top_exclusive_at_zero(self):
        assert admin._validate_risk_values({"max_risk_per_trade": 10.0}) == {"max_risk_per_trade": 10.0}
        assert admin._validate_risk_values({"max_open_positions": 100}) == {"max_open_positions": 100}
        assert admin._validate_risk_values({"max_open_positions": 1}) == {"max_open_positions": 1}

    def test_error_statuses(self):
        assert admin.RiskSettingError.status_code == 422
        assert admin.RiskSwitchToLiveError.status_code == 400
        assert issubclass(admin.RiskSwitchToLiveError, admin.RiskSettingError)


class TestSwitchToLive:
    def test_paper_to_live_is_refused(self):
        with pytest.raises(admin.RiskSwitchToLiveError, match="approval path"):
            admin._check_no_switch_to_live({"paper_trading_mode": True}, {"paper_trading_mode": False})

    def test_missing_current_mode_counts_as_paper(self):
        with pytest.raises(admin.RiskSwitchToLiveError):
            admin._check_no_switch_to_live({}, {"paper_trading_mode": False})

    @pytest.mark.parametrize(
        ("current", "new"),
        [
            ({"paper_trading_mode": False}, {"paper_trading_mode": False}),  # already live: not a switch
            ({"paper_trading_mode": True}, {"paper_trading_mode": True}),
            ({"paper_trading_mode": True}, {}),
            ({"paper_trading_mode": False}, {"paper_trading_mode": True}),  # live -> paper is safe
        ],
    )
    def test_other_transitions_are_allowed(self, current, new):
        before = (copy.deepcopy(current), copy.deepcopy(new))
        assert admin._check_no_switch_to_live(current, new) is None
        assert (current, new) == before  # the check only reads; it never rewrites the request


class TestPushToManager:
    def test_percent_values_become_the_fractions_the_manager_enforces(self):
        config = SimpleNamespace(
            max_position_size_pct=0.0,
            max_daily_loss_pct=0.0,
            daily_loss_limit_pct=0.0,
            max_drawdown_pct=0.0,
            max_open_positions=0,
        )
        admin._push_risk_to_manager(
            config,
            {"max_risk_per_trade": 2.0, "max_daily_loss": 5.0, "max_drawdown": 10.0, "max_open_positions": 4},
        )
        assert config.max_position_size_pct == pytest.approx(0.02)
        assert config.max_daily_loss_pct == pytest.approx(0.05)
        assert config.daily_loss_limit_pct == pytest.approx(0.05)
        assert config.max_drawdown_pct == pytest.approx(0.10)
        assert config.max_open_positions == 4

    def test_a_key_the_config_does_not_have_is_not_invented(self):
        config = SimpleNamespace()
        admin._push_risk_to_manager(config, {"max_open_positions": 4})
        assert not hasattr(config, "max_open_positions")

    def test_legacy_push_sets_only_existing_attributes_and_swallows_errors(self, monkeypatch):
        rm = SimpleNamespace(max_open_positions=1)
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        admin._push_risk_settings_to_manager({"max_open_positions": 9, "not_there": 1})
        assert rm.max_open_positions == 9
        assert not hasattr(rm, "not_there")

        class Exploding:
            def __getattr__(self, name):
                raise RuntimeError("boom")

        monkeypatch.setattr(admin, "app_state", Exploding())
        admin._push_risk_settings_to_manager({"x": 1})  # logged, not raised

    def test_legacy_push_without_state_or_manager_is_a_noop(self, monkeypatch, caplog):
        monkeypatch.setattr(admin, "app_state", None)
        with caplog.at_level("DEBUG", logger=admin.logger.name):
            assert admin._push_risk_settings_to_manager({"x": 1}) is None
        state = SimpleNamespace(risk_manager=None)
        monkeypatch.setattr(admin, "app_state", state)
        with caplog.at_level("DEBUG", logger=admin.logger.name):
            assert admin._push_risk_settings_to_manager({"x": 1}) is None
        # nothing was set and nothing failed: no "set risk_manager" and no "update failed" record
        assert state.risk_manager is None
        assert not [r for r in caplog.records if "risk_manager" in r.getMessage() or "failed" in r.getMessage()]


# ── persistence ───────────────────────────────────────────────────────────────


class TestRiskPersistence:
    def test_store_value_overrides_defaults_and_refreshes_the_cache(self, store):
        store.data[admin._RISK_SETTINGS_KEY] = {"max_open_positions": 8}
        got = admin._get_risk_settings()
        assert got["max_open_positions"] == 8
        assert got["max_drawdown"] == admin._RISK_SETTINGS_DEFAULTS["max_drawdown"]
        assert admin._risk_settings["max_open_positions"] == 8

    def test_empty_store_falls_back_to_the_cache(self, store, monkeypatch):
        monkeypatch.setattr(admin, "_risk_settings", {"max_open_positions": 3})
        assert admin._get_risk_settings() == {"max_open_positions": 3}

    def test_store_failure_falls_back_to_the_cache_instead_of_raising(self, store, monkeypatch):
        store.raises = True
        monkeypatch.setattr(admin, "_risk_settings", {"max_open_positions": 3})
        assert admin._get_risk_settings() == {"max_open_positions": 3}

    def test_returned_settings_are_a_copy(self, store):
        got = admin._get_risk_settings()
        got["max_open_positions"] = 99
        assert admin._risk_settings["max_open_positions"] != 99

    def test_legacy_file_loader(self, tmp_path, monkeypatch):
        f = tmp_path / "risk.json"
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        assert admin._load_persisted_risk_settings() == {}  # absent
        f.write_text('{"max_open_positions": 2}', encoding="utf-8")
        assert admin._load_persisted_risk_settings() == {"max_open_positions": 2}
        f.write_text("{not json", encoding="utf-8")
        assert admin._load_persisted_risk_settings() == {}  # invalid JSON is not an error

    def test_save_goes_to_the_store_with_the_actor(self, store, tmp_path, monkeypatch):
        f = tmp_path / "risk.json"
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        assert admin._save_risk_settings({"a": 1}, changed_by="bob") is True
        assert store.writes == [(admin._RISK_SETTINGS_KEY, {"a": 1}, "bob")]
        assert not f.exists()

    @pytest.mark.parametrize("mode", ["refuses", "raises"])
    def test_a_failing_store_falls_back_to_the_legacy_file(self, store, tmp_path, monkeypatch, mode):
        f = tmp_path / "sub" / "risk.json"
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        if mode == "refuses":
            store.accept = False
        else:
            store.raises = True
        assert admin._save_risk_settings({"a": 1}) is True
        assert f.read_text(encoding="utf-8").endswith("\n")
        assert json.loads(f.read_text(encoding="utf-8")) == {"a": 1}

    def test_nothing_persisted_is_reported_as_failure(self, store, tmp_path, monkeypatch):
        store.accept = False
        blocker = tmp_path / "blocker"
        blocker.write_text("a file, not a directory")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", blocker / "risk.json")
        assert admin._save_risk_settings({"a": 1}) is False

    def test_startup_migrates_the_legacy_file_when_the_store_is_empty(self, store, tmp_path, monkeypatch):
        f = tmp_path / "risk.json"
        f.write_text('{"max_open_positions": 6}', encoding="utf-8")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        admin.apply_persisted_risk_settings()
        assert store.writes == [(admin._RISK_SETTINGS_KEY, {"max_open_positions": 6}, "migration")]

    def test_startup_does_not_overwrite_an_existing_store_value(self, store, tmp_path, monkeypatch):
        f = tmp_path / "risk.json"
        f.write_text('{"max_open_positions": 6}', encoding="utf-8")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        store.data[admin._RISK_SETTINGS_KEY] = {"max_open_positions": 2}
        admin.apply_persisted_risk_settings()
        assert store.writes == []

    def test_startup_survives_a_corrupt_legacy_file_and_a_dead_store(self, store, tmp_path, monkeypatch):
        f = tmp_path / "risk.json"
        f.write_text("{broken", encoding="utf-8")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", f)
        admin.apply_persisted_risk_settings()  # migration failure is non-fatal
        assert store.writes == []
        store.raises = True
        admin.apply_persisted_risk_settings()  # store failure is non-fatal


# ── status, pause, resume, logs ───────────────────────────────────────────────


class TestStatusAndKillSwitch:
    def test_status_is_503_before_the_app_is_initialised(self):
        with pytest.raises(HTTPException) as exc:
            _run(admin.admin_status(user=ADMIN))
        assert exc.value.status_code == 503

    def test_status_reports_each_component_from_app_state(self, monkeypatch):
        state = SimpleNamespace(
            config=object(),
            db_engine=None,
            cache=object(),
            broker=object(),
            risk_manager=None,
            strategy_brain=object(),
            hourly_trainer=None,
            nuclear_streamer=SimpleNamespace(status=lambda: {"is_running": True}),
        )
        monkeypatch.setattr(admin, "app_state", state)
        components = _run(admin.admin_status(user=ADMIN))["components"]
        assert components["config"] is True
        assert components["database"] is False
        assert components["cache"] is True
        assert components["broker"] is True
        assert components["risk_manager"] is False
        assert components["brain"] is True
        assert components["hourly_trainer"] is False
        assert components["data_feed"] is True
        assert set(components) >= {"signal_engine", "online_learner"}

    def test_data_feed_falls_back_to_the_price_engine_and_a_crash_reads_false(self, monkeypatch):
        base = {"config": 1, "db_engine": 1, "cache": 1}
        monkeypatch.setattr(
            admin, "app_state", SimpleNamespace(**base, price_engine=SimpleNamespace(active=False, is_running=True))
        )
        assert _run(admin.admin_status(user=ADMIN))["components"]["data_feed"] is True

        monkeypatch.setattr(admin, "app_state", SimpleNamespace(**base))
        assert _run(admin.admin_status(user=ADMIN))["components"]["data_feed"] is False

        def boom():
            raise RuntimeError("down")

        monkeypatch.setattr(admin, "app_state", SimpleNamespace(**base, nuclear_streamer=SimpleNamespace(status=boom)))
        assert _run(admin.admin_status(user=ADMIN))["components"]["data_feed"] is False

    def test_logs_are_the_tail_of_the_activity_log(self):
        for i in range(5):
            admin.log_activity(f"m{i}")
        # log_activity inserts newest first, so the tail holds the oldest entries
        assert [e["message"] for e in _run(admin.get_logs(limit=2, user=ADMIN))] == ["m1", "m0"]

    def test_activity_log_is_bounded(self):
        for i in range(admin._ACTIVITY_MAX + 10):
            admin.log_activity(f"m{i}")
        assert len(admin.activity_log) == admin._ACTIVITY_MAX
        assert admin.activity_log[0]["message"] == f"m{admin._ACTIVITY_MAX + 9}"

    def test_set_state_replaces_the_module_state(self, monkeypatch):
        marker = object()
        admin.set_state(marker)
        assert admin.app_state is marker

    def test_pause_activates_the_real_kill_switch_with_the_actor_named(self, monkeypatch):
        import kill_switch

        calls: list[str] = []
        monkeypatch.setattr(
            kill_switch, "get_kill_switch", lambda: SimpleNamespace(activate=lambda reason: calls.append(reason))
        )
        assert _run(admin.pause_trading(user=ADMIN)) == {"status": "paused"}
        assert calls == ["Admin pause by admin-1"]
        assert admin.activity_log[0]["message"] == "Trading paused by admin-1"

    def test_resume_passes_the_configured_token_and_reports_failure_as_503(self, monkeypatch):
        import kill_switch

        tokens: list[Any] = []
        monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "unit-test-token")  # pragma: allowlist secret
        monkeypatch.setattr(
            kill_switch, "get_kill_switch", lambda: SimpleNamespace(deactivate=lambda token: tokens.append(token))
        )
        assert _run(admin.resume_trading(user=ADMIN)) == {"status": "resumed"}
        assert tokens == ["unit-test-token"]  # pragma: allowlist secret
        logged_before = len(admin.activity_log)

        def refuse(token):
            raise RuntimeError("no token configured")

        monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(deactivate=refuse))
        with pytest.raises(HTTPException) as exc:
            _run(admin.resume_trading(user=ADMIN))
        assert exc.value.status_code == 503
        assert "HOPEFX_KILL_SWITCH_TOKEN" in exc.value.detail
        assert len(admin.activity_log) == logged_before  # a failed resume is not logged as a resume


# ── risk-settings endpoints ───────────────────────────────────────────────────


def _manager() -> SimpleNamespace:
    return SimpleNamespace(
        config=SimpleNamespace(
            max_position_size_pct=0.02,
            max_daily_loss_pct=0.05,
            daily_loss_limit_pct=0.05,
            max_drawdown_pct=0.10,
            max_open_positions=5,
        )
    )


class TestUpdateRiskSettings:
    def test_503_without_a_risk_manager(self, store):
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_risk_settings({"max_open_positions": 3}, user=ADMIN))
        assert exc.value.status_code == 503

    def test_unknown_keys_are_a_422_that_names_them(self, store, monkeypatch):
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=_manager()))
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_risk_settings({"zeta": 1, "alpha": 2}, user=ADMIN))
        assert exc.value.status_code == 422
        assert "alpha, zeta" in exc.value.detail
        assert store.writes == []

    def test_out_of_range_value_is_refused_and_nothing_is_written(self, store, monkeypatch):
        rm = _manager()
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_risk_settings({"max_risk_per_trade": 99}, user=ADMIN))
        assert exc.value.status_code == 422
        assert store.writes == []
        assert rm.config.max_position_size_pct == 0.02

    def test_switching_to_live_is_a_400_and_changes_nothing(self, store, monkeypatch):
        rm = _manager()
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_risk_settings({"paper_trading_mode": False}, user=ADMIN))
        assert exc.value.status_code == 400
        assert store.writes == []

    def test_a_refused_write_is_503_and_the_manager_is_not_touched(self, store, monkeypatch, tmp_path):
        store.accept = False
        blocker = tmp_path / "blocker"
        blocker.write_text("x")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", blocker / "risk.json")
        rm = _manager()
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        with pytest.raises(HTTPException) as exc:
            _run(admin.update_risk_settings({"max_risk_per_trade": 1.0}, user=ADMIN))
        assert exc.value.status_code == 503
        assert rm.config.max_position_size_pct == 0.02

    def test_success_persists_pushes_to_the_enforced_fields_and_audits(self, store, monkeypatch):
        rm = _manager()
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        out = _run(admin.update_risk_settings({"max_risk_per_trade": 1.5, "max_open_positions": 3}, user=ADMIN))
        assert out == {"status": "success", "settings": {"max_risk_per_trade": 1.5, "max_open_positions": 3}}
        saved = store.data[admin._RISK_SETTINGS_KEY]
        assert saved["max_risk_per_trade"] == 1.5
        assert saved["max_drawdown"] == admin._RISK_SETTINGS_DEFAULTS["max_drawdown"]  # merged, not replaced
        assert store.writes[0][2] == "admin-1"
        assert rm.config.max_position_size_pct == pytest.approx(0.015)
        assert rm.config.max_open_positions == 3
        assert "Risk settings updated by admin-1" in admin.activity_log[0]["message"]


class TestSettingsEndpoints:
    def test_get_settings_reads_the_shared_store(self, store):
        store.data[admin._RISK_SETTINGS_KEY] = {"max_open_positions": 8}
        assert admin.get_settings(user=ADMIN)["max_open_positions"] == 8

    def test_save_validates_persists_and_pushes(self, store, monkeypatch):
        rm = _manager()
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        out = admin.save_settings({"max_open_positions": 4, "theme": "dark"}, user=ADMIN)
        assert out == {"status": "ok", "saved": ["max_open_positions", "theme"]}
        assert store.data[admin._RISK_SETTINGS_KEY]["theme"] == "dark"  # non-risk keys are stored as before
        assert rm.config.max_open_positions == 4
        assert admin._risk_settings["max_open_positions"] == 4

    def test_save_rejects_a_bad_risk_value_with_422(self, store):
        with pytest.raises(HTTPException) as exc:
            admin.save_settings({"max_drawdown": 80}, user=ADMIN)
        assert exc.value.status_code == 422
        assert store.writes == []

    def test_save_refuses_paper_to_live_with_400(self, store):
        with pytest.raises(HTTPException) as exc:
            admin.save_settings({"paper_trading_mode": False}, user=ADMIN)
        assert exc.value.status_code == 400

    def test_save_reports_a_refused_write_as_503(self, store, monkeypatch, tmp_path):
        store.accept = False
        blocker = tmp_path / "blocker"
        blocker.write_text("x")
        monkeypatch.setattr(admin, "_RISK_SETTINGS_FILE", blocker / "risk.json")
        with pytest.raises(HTTPException) as exc:
            admin.save_settings({"theme": "dark"}, user=ADMIN)
        assert exc.value.status_code == 503

    def test_save_turns_an_unexpected_failure_into_a_generic_500(self, store, monkeypatch):
        def explode(*_a, **_k):
            raise RuntimeError("secret internals")

        monkeypatch.setattr(admin, "_save_risk_settings", explode)
        with pytest.raises(HTTPException) as exc:
            admin.save_settings({"theme": "dark"}, user=ADMIN)
        assert exc.value.status_code == 500
        assert "secret internals" not in exc.value.detail

    def test_a_manager_that_fails_to_update_does_not_fail_the_save(self, store, monkeypatch):
        class BadManager:
            @property
            def config(self):
                raise RuntimeError("config gone")

        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=BadManager()))
        out = admin.save_settings({"max_open_positions": 4}, user=ADMIN)
        assert out["status"] == "ok"


# ── read-only informational endpoints ─────────────────────────────────────────


class TestInformationalEndpoints:
    def test_system_info(self):
        info = admin.get_system_info(user=ADMIN)
        assert info["status"] == "running"
        assert info["uptime"] >= 0

    def test_activity_maps_log_entries(self):
        admin.log_activity("Trading Paused By Someone Quite Long Indeed")
        out = admin.get_activity(user=ADMIN)
        assert out["count"] == 1
        event = out["events"][0]
        assert event["message"] == "Trading Paused By Someone Quite Long Indeed"
        assert event["action"] == "trading_paused_by_someone_quit"  # lower-cased, underscored, cut to 30 chars
        assert len(event["timestamp"]) == len("2026-01-01T00:00:00")

    def test_system_metrics_reports_the_process(self):
        import os

        out = admin.get_system_metrics(user=ADMIN)
        assert out["pid"] == os.getpid()
        assert out["uptime"] == out["uptime_seconds"] >= 0
        assert out["memory_mb"] >= 0

    def test_system_metrics_survive_a_missing_psutil(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "psutil", None)
        out = admin.get_system_metrics(user=ADMIN)
        assert out["memory_mb"] == 0.0
        assert out["cpu_pct"] == 0.0

    def test_check_module(self):
        assert admin._check_module("json") is True
        assert admin._check_module("definitely_not_a_module_xyz") is False


class TestDashboardHelpers:
    def test_broker_stats_count_cached_positions(self, monkeypatch):
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(broker=SimpleNamespace(_cached_positions=[1, 2, 3])))
        trading: dict = {}
        modules: dict = {}
        admin._dashboard_broker_stats(trading, modules)
        assert modules == {"brokers": True}
        assert trading == {"open_positions": 3}

    def test_broker_stats_without_broker_or_positions(self, monkeypatch):
        trading: dict = {}
        modules: dict = {}
        admin._dashboard_broker_stats(trading, modules)
        assert (trading, modules) == ({}, {})
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(broker=object()))
        admin._dashboard_broker_stats(trading, modules)
        assert modules == {"brokers": True}
        assert trading == {}

    def test_risk_stats_default_to_within_limits_with_no_manager(self):
        trading: dict = {}
        assert admin._dashboard_risk_stats(trading) == {"within_limits": True}
        assert trading == {}

    def test_risk_stats_report_a_halt(self, monkeypatch):
        rm = SimpleNamespace(
            get_status=lambda: {
                "trading_halted": True,
                "halt_reason": "daily loss",
                "daily_pnl": -42.0,
                "drawdown_pct": 3.5,
                "kill_switch_active": True,
            }
        )
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=rm))
        trading: dict = {}
        out = admin._dashboard_risk_stats(trading)
        assert out["within_limits"] is False
        assert out["halt_reason"] == "daily loss"
        assert out["kill_switch"] is True
        assert trading["daily_pnl"] == -42.0

    def test_risk_stats_for_a_manager_without_get_status_and_a_crashing_one(self, monkeypatch):
        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=SimpleNamespace()))
        assert admin._dashboard_risk_stats({})["within_limits"] is True

        def boom():
            raise RuntimeError("x")

        monkeypatch.setattr(admin, "app_state", SimpleNamespace(risk_manager=SimpleNamespace(get_status=boom)))
        assert admin._dashboard_risk_stats({}) == {"within_limits": True}

    def test_trade_stats_read_the_logger_and_the_paper_gate(self, monkeypatch):
        from monitoring import trade_logger
        from research.pipeline import paper_trading_gate

        monkeypatch.setattr(
            trade_logger, "get_trade_logger", lambda: SimpleNamespace(get_stats=lambda: {"total_fills": 7})
        )
        monkeypatch.setattr(paper_trading_gate, "get_gate", lambda: SimpleNamespace(fill_count=11))
        trading: dict = {}
        admin._dashboard_trade_stats(trading)
        assert trading == {"total_trades": 7, "paper_fill_count": 11}

    def test_trade_stats_survive_failing_sources(self, monkeypatch):
        from monitoring import trade_logger
        from research.pipeline import paper_trading_gate

        def boom():
            raise RuntimeError("x")

        monkeypatch.setattr(trade_logger, "get_trade_logger", boom)
        monkeypatch.setattr(paper_trading_gate, "get_gate", boom)
        trading: dict = {}
        admin._dashboard_trade_stats(trading)
        assert trading == {}

    def test_signal_status(self, monkeypatch):
        from core import signal_engine

        monkeypatch.setattr(signal_engine, "get_signal_engine_status", lambda: {"ml_available": True})
        modules: dict = {}
        admin._dashboard_signal_status(modules)
        assert modules == {"signal_engine": True, "strategies": True}

        def boom():
            raise RuntimeError("x")

        monkeypatch.setattr(signal_engine, "get_signal_engine_status", boom)
        modules = {}
        admin._dashboard_signal_status(modules)
        assert modules == {}


class TestDashboardData:
    def _state(self) -> SimpleNamespace:
        running = SimpleNamespace(status="running", is_running=False)
        flagged = SimpleNamespace(status="idle", is_running=True)
        stopped = SimpleNamespace(status="stopped", is_running=False)
        return SimpleNamespace(
            db_engine=object(),
            cache=SimpleNamespace(symbol_count=4, last_update="12:00"),
            risk_manager=SimpleNamespace(
                get_status=lambda: {"daily_pnl": -10.0, "drawdown_pct": 5.0, "balance": 1000.0}
            ),
            broker=SimpleNamespace(_cached_positions=[1, 2]),
            strategies={"a": running, "b": flagged, "c": stopped},
            nuclear_streamer=SimpleNamespace(status=lambda: {"is_running": False}),
        )

    def test_dashboard_assembles_every_section(self, monkeypatch, store):
        from core import signal_engine

        monkeypatch.setattr(signal_engine, "get_signal_engine_status", lambda: {"ml_available": False})
        monkeypatch.setattr(admin, "app_state", self._state())
        admin.log_activity("hello")
        out = admin.get_dashboard_data(user=ADMIN)

        assert set(out) == {
            "system_health",
            "trading_stats",
            "risk_status",
            "module_status",
            "market_data",
            "recent_activity",
        }
        ts = out["trading_stats"]
        assert ts["open_positions"] == 2
        assert ts["total_strategies"] == 3
        assert ts["active_strategies"] == 2  # RUNNING status or is_running flag
        assert ts["daily_pnl"] == -10.0
        rs = out["risk_status"]
        assert rs["current_balance"] == 1000.0
        assert rs["max_drawdown_limit"] == admin._RISK_SETTINGS_DEFAULTS["max_drawdown"]
        assert rs["risk_utilization"] == pytest.approx(50.0)  # 5.0 / 10.0 * 100
        assert out["module_status"]["database"] is True
        assert out["module_status"]["risk"] is True
        assert out["module_status"]["brokers"] is True
        md = out["market_data"]
        assert md["cached_symbols"] == 4
        assert md["data_feed"] == "Nuclear Streamer"
        assert md["status"] == "degraded"  # the streamer reports it is not running
        assert out["recent_activity"][0]["message"] == "hello"
        assert out["system_health"]["uptime"].count(":") == 0
        assert out["system_health"]["status"] == "running"

    def test_dashboard_with_no_app_state_still_answers(self, store):
        out = admin.get_dashboard_data(user=ADMIN)
        assert out["trading_stats"]["total_strategies"] == 0
        assert out["market_data"]["status"] == "operational"
        assert out["risk_status"]["within_limits"] is True


# ── HTML admin pages ──────────────────────────────────────────────────────────


class TestAdminTemplates:
    def test_missing_template_gets_a_visible_fallback_page(self, monkeypatch, tmp_path):
        monkeypatch.setattr(admin, "_TEMPLATES_DIR", tmp_path)
        resp = admin._serve_admin_template("nope.html", "Nope")
        body = resp.body.decode()
        assert "Template not found: templates/admin/nope.html" in body
        assert "HOPEFX Admin" in body

    def test_template_is_rendered_into_the_base_without_a_template_engine(self, monkeypatch, tmp_path):
        (tmp_path / "admin").mkdir()
        (tmp_path / "admin" / "page.html").write_text(
            "{% extends 'base.html' %}{% block title %}x{% endblock %}{% block content %}<h1>Body</h1>{% endblock %}",
            encoding="utf-8",
        )
        (tmp_path / "base.html").write_text(
            "<title>{% block title %}Default{% endblock %}</title>{{ title }}|{% block content %}{% endblock %}",
            encoding="utf-8",
        )
        monkeypatch.setattr(admin, "_TEMPLATES_DIR", tmp_path)
        body = admin._serve_admin_template("page.html", "My Title").body.decode()
        assert "<h1>Body</h1>" in body
        assert "<title>My Title</title>" in body
        assert "{%" not in body

    def test_template_without_a_base_falls_through_to_the_fallback(self, monkeypatch, tmp_path):
        (tmp_path / "admin").mkdir()
        (tmp_path / "admin" / "page.html").write_text("<p>x</p>", encoding="utf-8")
        monkeypatch.setattr(admin, "_TEMPLATES_DIR", tmp_path)
        body = admin._serve_admin_template("page.html", "T").body.decode()
        assert "Template not found" in body

    @pytest.mark.parametrize(
        ("endpoint", "name", "title"),
        [
            ("admin_dashboard", "dashboard.html", "Dashboard"),
            ("admin_strategies", "strategies.html", "Strategies"),
            ("admin_settings_page", "settings.html", "Settings"),
            ("admin_monitoring", "monitoring.html", "Monitoring"),
        ],
    )
    def test_each_page_asks_for_its_own_template(self, monkeypatch, endpoint, name, title):
        seen: list[tuple[str, str]] = []
        monkeypatch.setattr(admin, "_serve_admin_template", lambda n, t: seen.append((n, t)) or "page")
        assert getattr(admin, endpoint)(user=ADMIN) == "page"
        assert seen == [(name, title)]


# ── red team observability ────────────────────────────────────────────────────


class TestRedTeamObservability:
    def test_missing_modules_report_unavailable(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "ai.redteam.metrics", None)
        assert admin.get_redteam_observability(user=SUPER) == {
            "available": False,
            "error": "Red Team modules not available",
        }

    def test_live_modules_produce_a_complete_summary(self):
        out = admin.get_redteam_observability(user=SUPER)
        assert out["available"] is True
        assert out["adapter_health"]["total_adapters"] == (
            out["adapter_health"]["healthy"] + out["adapter_health"]["degraded"] + out["adapter_health"]["unhealthy"]
        )
        gates = out["acceptance_gates"]
        assert gates["gates_total"] >= gates["passed_gates"] + gates["failed_gates"]
        expected = (
            "healthy"
            if gates["all_passed"]
            and not out["policy_gateway"]["kill_switch_active"]
            and out["findings"]["open_findings"] is not None
            else "degraded"
        )
        assert out["overall_status"] == expected
        assert {"total_findings", "open_findings", "closed_findings"} <= set(out["findings"])
