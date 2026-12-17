# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Tests for api/superadmin.py

Covers: Pydantic models, _load_platform_config, _save_platform_config,
        _load_engine_config, _log_superadmin_action, _iso helper,
        and all HTTP endpoints via TestClient with auth bypass.
"""

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

UTC = timezone.utc


# ---------------------------------------------------------------------------
# Auth bypass helpers
# ---------------------------------------------------------------------------


def _make_superadmin_app() -> FastAPI:
    """Create a minimal FastAPI app with the superadmin router and auth bypassed."""
    from api.auth import TokenPayload, require_role
    from api.superadmin import router

    from api.superadmin._shared import require_superadmin_2fa

    app = FastAPI()
    app.include_router(router)

    # Bypass auth as the owner who completed TOTP (D5). Every superadmin route
    # depends on require_superadmin_2fa, so that is the gate to satisfy; the
    # role check underneath is satisfied too for anything that resolves it.
    app.dependency_overrides[require_role("superadmin")] = lambda: TokenPayload(
        sub="test-superadmin", role="superadmin", two_factor_verified=True
    )
    app.dependency_overrides[require_superadmin_2fa] = lambda: TokenPayload(
        sub="test-superadmin", role="superadmin", two_factor_verified=True
    )
    return app


@contextmanager
def _totp_not_completed(sa_client):
    """Simulate a superadmin token that carries the role but not the TOTP claim.

    The real ``require_superadmin_2fa`` runs (it is not overridden), so any 403
    it returns comes from the gate itself, not from a test stub. Overrides are
    restored on exit so the owner fixture applies to the next request.
    """
    from api.auth import TokenPayload, require_role
    from api.superadmin._shared import require_superadmin_2fa

    app = sa_client.app
    saved = dict(app.dependency_overrides)
    app.dependency_overrides.pop(require_superadmin_2fa, None)
    app.dependency_overrides[require_role("superadmin")] = lambda: TokenPayload(
        sub="test-superadmin", role="superadmin", two_factor_verified=False
    )
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)


_MISSING = object()


@contextmanager
def _isolated_db():
    """An isolated in-memory schema, and the module globals put back afterwards.

    Two things this module needs that the shared `hopefx.db` cannot give it: a clean schema, and a
    `database.connection._db_manager` bound to *this* engine rather than to whatever DB a previous
    test module initialised (`test_api_exception_leak_fixes.py` points it at
    `sqlite:///./test_leak_fixes.db`). So the singleton is re-pointed here.

    It used to be re-pointed and left. That made this file a polluter of everything scheduled after
    it in the same pytest process: the stand-in is built with `DatabaseManager.__new__`, which skips
    `__init__`, so it has no `_circuit_open` — and `DatabaseManager.session()` reads that attribute
    on every call. Running the two files together produced 8 fixture errors in
    `tests/integration/test_money_and_access_boundaries.py`
    (`AttributeError: 'DatabaseManager' object has no attribute '_circuit_open'`) that disappeared
    when either file ran alone, so no per-tier run in this repository had ever seen them. Restoring
    what a fixture replaces is the fix; the stand-in also carries the circuit attributes now, so an
    object claiming to be a `DatabaseManager` answers the messages `DatabaseManager` sends itself.
    """
    saved: list[tuple[object, str, object]] = []

    def _replace(module: object, attr: str, value: object) -> None:
        saved.append((module, attr, getattr(module, attr, _MISSING)))
        setattr(module, attr, value)

    try:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from database.models import Base  # user_models also uses this Base

        # Import user_models to register User/Session/LoginAttempt with Base
        import database.user_models  # pylint: disable=unused-import

        # Use a unique in-memory DB per test module to avoid cross-module pollution
        mem_engine = create_engine(
            "sqlite:///file:superadmin_test?mode=memory&cache=shared&uri=true",
            connect_args={"check_same_thread": False},
        )
        if Base is not None:
            Base.metadata.drop_all(mem_engine)
            Base.metadata.create_all(mem_engine)

        from database.connection import DatabaseManager

        import database.connection as _db_conn

        new_manager = DatabaseManager.__new__(DatabaseManager)
        new_manager._engine = mem_engine
        new_manager._session_factory = sessionmaker(bind=mem_engine)
        new_manager.__dict__["_metrics"] = None
        # The three attributes `__init__` would have set that `session()` consults. Set explicitly
        # because `__new__` skipped the constructor, not because the class changed.
        new_manager._circuit_open = False
        new_manager._circuit_half_open = False
        new_manager._circuit_failure_count = 0

        _replace(_db_conn, "_db_manager", new_manager)
        _replace(_db_conn, "engine", mem_engine)  # the module-level proxy `session()` may read

        try:
            import api.superadmin.users as _users_mod

            _replace(_users_mod, "SessionLocal", sessionmaker(bind=mem_engine))
        except Exception:
            pass
    except Exception:
        # Fall back to the shared file DB - drop/recreate for a clean schema
        try:
            from database.connection import engine
            from database.models import Base
            from sqlalchemy.engine import Engine

            import database.user_models  # noqa: F401

            if Base is not None and engine is not None:
                Base.metadata.drop_all(cast(Engine, engine))
                Base.metadata.create_all(cast(Engine, engine))
        except Exception:
            pass

    try:
        yield
    finally:
        for module, attr, previous in reversed(saved):
            try:
                if previous is _MISSING:
                    delattr(module, attr)
                else:
                    setattr(module, attr, previous)
            except Exception:  # a failed restore is reported by the next test that needs the global
                pass


@pytest.fixture(autouse=True)
def _no_broker_retry_backoff(monkeypatch):
    """Skip kombu's reconnect back-off sleeps; the retries themselves still happen.

    With no Redis broker in the test environment, ``probe_celery`` fails with
    "connection refused" and kombu's ``retry_over_time`` sleeps between its
    reconnect attempts (about 2 s per probe attempt, twice because the probe
    retries a refused connection once). That wall-clock wait added ~4 s to every
    request that runs the Celery probe and nothing here asserts on it: the probe
    still attempts to connect, still fails, still reports the same status and
    detail. Only the delay between attempts is removed.
    """
    import kombu.utils.functional as kombu_functional

    monkeypatch.setattr(kombu_functional, "sleep", lambda _seconds: None)


@pytest.fixture(scope="module")
def sa_client():
    # The `with` is the point: the isolation has to end when the module's tests do, so the fixture
    # yields instead of returning and the globals are handed back on teardown.
    with _isolated_db():
        app = _make_superadmin_app()
        yield TestClient(app, raise_server_exceptions=True)


@pytest.fixture(autouse=True)
def _no_real_training_job(monkeypatch, tmp_path, refuse_runtime_state_writes):
    """No test in this file may start a training job or write its state into the repo.

    `POST /ml/retrain/{model}` is wired to `ops/training_job_runner` (d1b9458ab), so a
    test that posts to it without a fake starts `scripts/retrain_horizon5.py` on a
    background thread and records the job under `instance/`. Three layers, because
    each alone has a hole:

    * the runner's job table and artifact root are pointed at `tmp_path` (both are
      read at call time), so a real `create_job` writes nowhere that outlives the test;
    * `start_job_thread` is replaced by one that fails loudly, so nothing is spawned
      unless a test installs its own fake and says what it expects;
    * `refuse_runtime_state_writes` (tests/conftest.py) fails the test on any write
      under `instance/training_jobs*` or `ml/saved_models/`, at teardown as well,
      because the route turns a runner exception into a 503.
    """
    from ops import training_job_runner as runner

    monkeypatch.setattr(runner, "DEFAULT_DB", tmp_path / "training_jobs.sqlite3")
    monkeypatch.setattr(runner, "DEFAULT_ARTIFACT_ROOT", tmp_path / "training_jobs")

    def _refuse_to_train(job, **_kwargs):
        raise AssertionError(f"a test started a real training job ({job.job_id}); install a fake start_job_thread")

    monkeypatch.setattr(runner, "start_job_thread", _refuse_to_train)


class _FakeRunner:
    """Stands in for `ops.training_job_runner` at the three calls the retrain route makes.

    `JobSpec` stays the real class, so the spec the route builds is compared with
    the real type. `create_job`, `start_job_thread` and `get_job` record what they
    were given; `recorded_state` is what the job row says when the route reads it
    back, which is the only state the route may report.
    """

    def __init__(self, monkeypatch, *, created=True, recorded_state="running", create_error=None):
        from ops import training_job_runner as runner

        self.runner = runner
        self.created = created
        self.recorded_state = recorded_state
        self.create_error = create_error
        self.create_calls: list[tuple] = []
        self.started: list = []
        self.job = runner.Job(
            job_id="job_fake0000000001",
            model_name="xgboost",
            spec_digest="d" * 32,
            state="queued",
            argv=["<never run>"],
            artifact_dir="<fake>",
            log_path="<fake>.log",
            requested_by="test-superadmin",
            created_at="2026-11-23T00:00:00+00:00",
        )
        monkeypatch.setattr(runner, "create_job", self._create_job)
        monkeypatch.setattr(runner, "start_job_thread", self._start_job_thread)
        monkeypatch.setattr(runner, "get_job", self._get_job)

    def _create_job(self, spec, *, requested_by=None, **kwargs):
        self.create_calls.append((spec, requested_by, kwargs))
        if self.create_error is not None:
            raise self.create_error
        return self.job, self.created

    def _start_job_thread(self, job, **kwargs):
        self.started.append((job, kwargs))

    def _get_job(self, job_id, **_kwargs):
        from dataclasses import replace

        assert job_id == self.job.job_id
        return replace(self.job, state=self.recorded_state)


@pytest.fixture(scope="module")
def sa_read(sa_client):
    """GET a superadmin path once per module and share the response.

    The system-health read routes run the real service, backup, job and
    dependency probes, which is the expensive part of these tests. Two tests
    assert different things about the same response (its status and shape, and
    that it leaks no traceback), so the second request only repeated the first.
    Assertions are unchanged; only the duplicate probe is removed.
    """
    cache: dict[str, object] = {}

    def get(path: str):
        if path not in cache:
            cache[path] = sa_client.get(path)
        return cache[path]

    return get


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSuperadminModels:
    def test_update_user_body_all_optional(self):
        from api.superadmin import UpdateUserBody

        body = UpdateUserBody()
        assert body.username is None
        assert body.email is None
        assert body.status is None

    def test_update_user_body_with_values(self):
        from api.superadmin import UpdateUserBody

        body = UpdateUserBody(username="alice", email="alice@example.com", status="active")
        assert body.username == "alice"

    def test_set_role_body(self):
        from api.superadmin import SetRoleBody

        body = SetRoleBody(role="admin")
        assert body.role == "admin"

    def test_set_plan_body(self):
        from api.superadmin import SetPlanBody

        body = SetPlanBody(plan="pro")
        assert body.plan == "pro"

    def test_ban_user_body_default_reason(self):
        from api.superadmin import BanUserBody

        body = BanUserBody()
        assert body.reason == "Policy violation"

    def test_ban_user_body_custom_reason(self):
        from api.superadmin import BanUserBody

        body = BanUserBody(reason="Fraud")
        assert body.reason == "Fraud"

    def test_maintenance_body(self):
        from api.superadmin import MaintenanceBody

        body = MaintenanceBody(enabled=True, message="Down for maintenance")
        assert body.enabled is True
        assert body.message == "Down for maintenance"

    def test_broadcast_body_defaults(self):
        from api.superadmin import BroadcastBody

        body = BroadcastBody(title="Alert", body="Something happened")
        assert body.type == "info"

    def test_platform_config_body_all_optional(self):
        from api.superadmin import PlatformConfigBody

        body = PlatformConfigBody()
        assert body.platform_name is None
        assert body.max_users is None

    def test_platform_config_body_with_values(self):
        from api.superadmin import PlatformConfigBody

        body = PlatformConfigBody(platform_name="MyPlatform", max_users=500)
        assert body.platform_name == "MyPlatform"
        assert body.max_users == 500

    def test_kill_switch_body(self):
        from api.superadmin import KillSwitchBody

        body = KillSwitchBody(enabled=True)
        assert body.enabled is True

    def test_engine_config_body_all_optional(self):
        from api.superadmin import EngineConfigBody

        body = EngineConfigBody()
        assert body.paper_trading_mode is None

    def test_set_feature_flag_body(self):
        from api.superadmin import SetFeatureFlagBody

        body = SetFeatureFlagBody(enabled=True)
        assert body.enabled is True

    def test_ml_control_body(self):
        from api.superadmin import MLControlBody

        body = MLControlBody(action="start")
        assert body.action == "start"

    def test_deploy_model_body(self):
        from api.superadmin import DeployModelBody

        body = DeployModelBody(model="xgboost", version="v2")
        assert body.model == "xgboost"
        assert body.version == "v2"


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHelperFunctions:
    def test_iso_with_datetime(self):
        from api.superadmin import _iso

        dt = datetime(2025, 1, 15, 10, 30, 0, tzinfo=UTC)
        result = _iso(dt)
        assert "2025-01-15" in result

    def test_iso_with_none(self):
        from api.superadmin import _iso

        assert _iso(None) is None

    def test_load_platform_config_returns_defaults_when_no_store(self):
        from api.superadmin import _PLATFORM_CONFIG_DEFAULTS, _load_platform_config

        with patch("api.superadmin.platform._get_config_store", return_value=None):
            cfg = _load_platform_config()
        assert cfg["platform_name"] == _PLATFORM_CONFIG_DEFAULTS["platform_name"]
        assert cfg["max_users"] == _PLATFORM_CONFIG_DEFAULTS["max_users"]

    def test_load_platform_config_merges_stored_values(self):
        from api.superadmin import _load_platform_config

        mock_store = MagicMock()
        mock_store.get.return_value = json.dumps({"platform_name": "Custom", "max_users": 999})
        with patch("api.superadmin.platform._get_config_store", return_value=mock_store):
            cfg = _load_platform_config()
        assert cfg["platform_name"] == "Custom"
        assert cfg["max_users"] == 999
        # Defaults for unset keys should still be present
        assert "support_email" in cfg

    def test_load_platform_config_handles_invalid_json(self):
        from api.superadmin import _PLATFORM_CONFIG_DEFAULTS, _load_platform_config

        mock_store = MagicMock()
        mock_store.get.return_value = "not valid json {{{"
        with patch("api.superadmin.platform._get_config_store", return_value=mock_store):
            cfg = _load_platform_config()
        # Falls back to defaults
        assert cfg == dict(_PLATFORM_CONFIG_DEFAULTS)

    def test_save_platform_config_calls_store(self):
        from api.superadmin import _save_platform_config

        mock_store = MagicMock()
        with patch("api.superadmin.platform._get_config_store", return_value=mock_store):
            _save_platform_config({"platform_name": "Test"})
        mock_store.set.assert_called_once()
        _, value = mock_store.set.call_args[0]
        assert "platform_name" in value

    def test_save_platform_config_noop_when_no_store(self):
        from api.superadmin import _save_platform_config

        with patch("api.superadmin.platform._get_config_store", return_value=None):
            # Should not raise
            _save_platform_config({"platform_name": "Test"})

    def test_load_engine_config_returns_defaults_when_no_store(self):
        from api.superadmin import _load_engine_config

        with (
            patch("api.superadmin.platform._get_config_store", return_value=None),
            patch("api.admin._get_risk_settings", side_effect=ImportError),
        ):
            cfg = _load_engine_config()
        assert "paper_trading_mode" in cfg
        assert "kill_switch_active" in cfg

    def test_log_superadmin_action_does_not_raise(self):
        from api.auth import TokenPayload
        from api.superadmin import _log_superadmin_action

        user = TokenPayload(sub="admin-user", role="superadmin")
        with patch("api.admin.log_activity"):
            _log_superadmin_action(user, "test_action", "detail here")


# ---------------------------------------------------------------------------
# HTTP endpoints — overview
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestOverviewEndpoint:
    def test_get_overview_200(self, sa_client):
        resp = sa_client.get("/api/superadmin/overview")
        assert resp.status_code == 200

    def test_get_overview_required_keys(self, sa_client):
        resp = sa_client.get("/api/superadmin/overview")
        body = resp.json()
        for key in ("total_users", "system_health", "engine_status", "kill_switch_active"):
            assert key in body, f"Missing key: {key}"

    def test_get_overview_system_health_valid(self, sa_client):
        resp = sa_client.get("/api/superadmin/overview")
        assert resp.json()["system_health"] in ("unknown", "degraded", "critical")

    def test_every_null_figure_is_named_with_a_reason(self, sa_client):
        """F-225: a null figure carries its reason in `unmeasured`; a measured one does not."""
        body = sa_client.get("/api/superadmin/overview").json()
        reasons = body["unmeasured"]
        assert isinstance(reasons, dict)
        # Nothing on the test app measures uptime, so it is always named.
        assert body["uptime_pct"] is None and reasons["uptime_pct"]
        for field, reason in reasons.items():
            assert body[field] is None, field
            assert isinstance(reason, str) and reason, field
        for field in ("db_connections", "redis_memory_mb", "error_rate_pct", "avg_response_ms", "cpu_pct"):
            assert (body[field] is None) == (field in reasons), field

    def test_get_overview_unauthenticated_returns_403(self):
        """Without auth bypass, unauthenticated requests should be rejected."""
        from api.superadmin import router

        bare_app = FastAPI()
        bare_app.include_router(router)
        client = TestClient(bare_app, raise_server_exceptions=False)
        resp = client.get("/api/superadmin/overview")
        assert resp.status_code in (401, 403, 422)


# ---------------------------------------------------------------------------
# HTTP endpoints — platform config
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPlatformConfigEndpoints:
    def test_get_platform_config_refuses_when_policy_unavailable(self, sa_client):
        with patch("api.superadmin.platform._get_config_store", return_value=None):
            resp = sa_client.get("/api/superadmin/platform/config")
        assert resp.status_code == 503

    def test_get_platform_config_has_defaults(self, sa_client):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = (None, True)
        with patch("api.superadmin.platform._get_config_store", return_value=mock_store):
            resp = sa_client.get("/api/superadmin/platform/config")
        body = resp.json()
        assert "platform_name" in body
        assert "max_users" in body
        assert body["llm_local_only"] is True

    @pytest.mark.parametrize(
        "record",
        [("{}", True), ("{broken", True), ('{"llm_local_only":"false"}', True), (None, False)],
    )
    def test_platform_editor_rejects_unverified_egress_policy(self, sa_client, record):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = record
        with patch("api.superadmin.platform._get_config_store", return_value=mock_store):
            assert sa_client.get("/api/superadmin/platform/config").status_code == 503
            assert sa_client.patch("/api/superadmin/platform/config", json={"platform_name": "A"}).status_code == 503
            assert sa_client.put("/api/superadmin/platform/config/full", json={"platform_name": "A"}).status_code == 503
        mock_store.set.assert_not_called()

    def test_partial_edit_preserves_saved_local_only_policy(self, sa_client):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = ('{"llm_local_only":true,"platform_name":"Old"}', True)
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.patch("/api/superadmin/platform/config", json={"platform_name": "New"})
        assert resp.status_code == 200
        saved = json.loads(mock_store.set.call_args.args[1])
        assert saved["llm_local_only"] is True
        assert saved["platform_name"] == "New"

    def test_missing_record_partial_edit_persists_local_only(self, sa_client):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = (None, True)
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.patch("/api/superadmin/platform/config", json={"platform_name": "New"})
        assert resp.status_code == 200
        assert json.loads(mock_store.set.call_args.args[1])["llm_local_only"] is True

    @pytest.mark.parametrize(
        "method,path", [("patch", "/api/superadmin/platform/config"), ("put", "/api/superadmin/platform/config/full")]
    )
    def test_platform_edit_fails_when_durable_write_fails(self, sa_client, method, path):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = ('{"llm_local_only":true}', True)
        mock_store.set.return_value = False
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity") as audit,
        ):
            resp = getattr(sa_client, method)(path, json={"platform_name": "Discarded"})
        assert resp.status_code == 503
        audit.assert_not_called()

    def test_full_edit_merges_saved_config(self, sa_client):
        mock_store = MagicMock()
        mock_store.read_with_status.return_value = ('{"llm_local_only":true,"max_users":42}', True)
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.put("/api/superadmin/platform/config/full", json={"platform_name": "Full"})
        assert resp.status_code == 200
        assert resp.json()["saved_keys"] == 1
        saved = json.loads(mock_store.set.call_args.args[1])
        assert (saved["llm_local_only"], saved["max_users"], saved["platform_name"]) == (True, 42, "Full")

    def test_patch_platform_config_200(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        mock_store.read_with_status.return_value = (None, True)
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.patch(
                "/api/superadmin/platform/config",
                json={"platform_name": "Updated Platform", "max_users": 5000},
            )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    def test_patch_platform_config_saves_to_store(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        mock_store.read_with_status.return_value = (None, True)
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            sa_client.patch(
                "/api/superadmin/platform/config",
                json={"platform_name": "NewName"},
            )
        mock_store.set.assert_called()

    def test_post_maintenance_mode_enable(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/platform/maintenance",
                json={"enabled": True, "message": "Scheduled maintenance"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["maintenance_mode"] is True

    def test_post_maintenance_mode_disable(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/platform/maintenance",
                json={"enabled": False},
            )
        assert resp.status_code == 200
        assert resp.json()["maintenance_mode"] is False

    def test_post_broadcast_without_a_store_refuses(self, sa_client):
        """F-50: this used to assert `{"ok": true}` from an endpoint that wrote nothing.

        The test above it supplies no store either — there is no Redis in this harness — so the
        endpoint skipped its `rc.lpush` and reported success anyway. A broadcast that was never
        queued is not a broadcast; it now says so, in the body shape these endpoints already use for
        failure, and the working path is pinned by
        `test_broadcast_records_in_redis_and_caps_history` below, which patches a store.
        """
        # "Without a store" is stated, not inherited: the harness happens to have no Redis, but a
        # developer shell or CI runner with REDIS_URL set would hand the endpoint a live one and this
        # test would pass a claim it never checked.
        with patch("api.admin.log_activity"), patch("cache.redis_client.get_sync_redis_client", return_value=None):
            resp = sa_client.post(
                "/api/superadmin/platform/broadcast",
                json={"title": "Test Alert", "body": "This is a test", "type": "warning"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is False
        assert body["error"] == "redis_unavailable"
        assert body["control"] == "broadcast_message"
        assert "was NOT applied" in body["detail"]

    def test_broadcast_records_in_redis_and_caps_history(self, sa_client):
        redis = MagicMock()
        with patch("api.admin.log_activity"), patch("cache.redis_client.get_sync_redis_client", return_value=redis):
            resp = sa_client.post(
                "/api/superadmin/platform/broadcast",
                json={"title": "Warning", "body": "Maintenance", "type": "warning"},
            )
        assert resp.status_code == 200
        event = json.loads(redis.lpush.call_args.args[1])
        assert (event["title"], event["body"], event["type"]) == ("Warning", "Maintenance", "warning")
        redis.ltrim.assert_called_once_with("platform:broadcasts", 0, 49)

    def test_smtp_requires_host(self, sa_client):
        with patch("api.superadmin.platform._load_platform_config", return_value={"smtp_host": ""}):
            resp = sa_client.post("/api/superadmin/platform/test-smtp", json={})
        assert resp.json() == {"ok": False, "error": "SMTP host not configured"}

    @pytest.mark.parametrize("tls", [True, False])
    def test_smtp_connection_checks_override_and_credentials(self, sa_client, tls):
        smtp = MagicMock()
        with (
            patch("api.superadmin.platform._load_platform_config", return_value={}),
            patch("smtplib.SMTP", return_value=smtp) as connect,
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/platform/test-smtp",
                json={"host": "mail.example", "port": 2525, "user": "u", "password": "p", "tls": tls},
            )
        assert resp.status_code == 200 and resp.json()["ok"] is True
        connect.assert_called_once_with("mail.example", 2525, timeout=10)
        assert smtp.starttls.called is tls
        smtp.login.assert_called_once_with("u", "p")
        smtp.quit.assert_called_once()

    def test_smtp_failure_reports_safe_error(self, sa_client):
        import smtplib

        with (
            patch("api.superadmin.platform._load_platform_config", return_value={"smtp_host": "mail.example"}),
            patch("smtplib.SMTP", side_effect=smtplib.SMTPException("secret credential")),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post("/api/superadmin/platform/test-smtp", json={})
        assert resp.status_code == 200
        assert resp.json()["ok"] is False
        assert "secret credential" not in resp.json()["error"]

    def test_config_validation_reports_errors_and_warnings(self, sa_client):
        config = {
            "platform_name": "",
            "support_email": "",
            "debug": True,
            "env": "production",
            "access_token_expire_minutes": 1441,
            "ml_drift_threshold": 0.3,
            "signal_threshold_long": 0.4,
            "risk_max_daily_loss_pct": 0.3,
            "risk_max_drawdown_pct": 0.6,
            "risk_kelly_fraction": 0.7,
            "engine_tick_loop_hz": 101,
            "hopefx_kill_switch": True,
            "trading_mode": "live",
            "smtp_enabled": True,
            "smtp_host": "",
            "kyc_required_for_live": False,
        }
        with patch("api.superadmin.platform._load_platform_config", return_value=config):
            resp = sa_client.get("/api/superadmin/platform/config/validate")
        assert resp.status_code == 200
        body = resp.json()
        assert body["valid"] is False
        assert body["error_count"] == 5
        assert {i["field"] for i in body["issues"]} >= {
            "platform_name",
            "debug",
            "risk_max_drawdown_pct",
            "smtp_host",
            "kyc_required_for_live",
        }

    def test_config_validation_accepts_safe_values(self, sa_client):
        with patch("api.superadmin.platform._load_platform_config", return_value={"platform_name": "HOPEFX"}):
            resp = sa_client.get("/api/superadmin/platform/config/validate")
        assert resp.status_code == 200
        assert resp.json()["valid"] is True
        assert resp.json()["error_count"] == 0


# ---------------------------------------------------------------------------
# HTTP endpoints — engine
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEngineEndpoints:
    def test_get_engine_status_200(self, sa_client):
        with (
            patch("api.superadmin.platform._get_config_store", return_value=None),
            patch("api.admin._get_risk_settings", return_value={}),
        ):
            resp = sa_client.get("/api/superadmin/engine/status")
        assert resp.status_code == 200
        body = resp.json()
        assert "status" in body
        assert "kill_switch_active" in body

    def test_engine_status_uses_live_snapshot_and_decision_counters(self, sa_client):
        from api import admin

        engine = MagicMock()
        engine._running = True
        engine._heartbeat = object()
        engine._last_signal_at = datetime(2026, 1, 2, tzinfo=UTC)
        engine._get_status.return_value = {
            "open_positions": 3,
            "last_signal": {"direction": "buy", "confidence": 0.8},
            "mode": "live",
        }
        app_state = MagicMock(engine=engine)
        app_state.decision_engine.status.return_value = {
            "cycles_total": 9,
            "executed": 3,
            "blocked": 5,
            "errors": 1,
            "execution_rate": 0.33,
        }
        with (
            patch("api.superadmin.platform._load_engine_config", return_value={"engine_status": "running"}),
            patch.object(admin, "app_state", app_state, create=True),
            patch.object(admin, "_start_time", 1.0, create=True),
        ):
            resp = sa_client.get("/api/superadmin/engine/status")
        body = resp.json()
        assert body["running"] and body["heartbeat_ok"]
        assert body["positions_open"] == 3 and body["last_signal_direction"] == "buy"
        assert body["last_signal_confidence"] == 0.8 and body["mode"] == "live"
        assert body["decision_engine_cycles"] == 9 and body["decision_engine_blocked"] == 5
        assert body["last_signal_at"].startswith("2026-01-02")

    def test_engine_status_standby_and_redis_signal_fallback(self, sa_client):
        from api import admin

        engine = MagicMock(spec=["_running", "positions"])
        engine._running = False
        engine.positions = {"one": object()}
        redis = MagicMock()
        redis.get.return_value = b"2026-01-02T00:00:00Z"
        with (
            patch("api.superadmin.platform._load_engine_config", return_value={"engine_status": "running"}),
            patch.object(admin, "app_state", MagicMock(engine=engine, spec=["engine"]), create=True),
            patch("cache.redis_client.get_sync_redis_client", return_value=redis),
        ):
            resp = sa_client.get("/api/superadmin/engine/status")
        body = resp.json()
        assert body["status"] == "standby" and body["heartbeat_ok"] is True
        assert body["positions_open"] == 1
        assert body["last_signal_at"] == "2026-01-02T00:00:00Z"

    def test_engine_status_preserves_stopped_config_when_idle(self, sa_client):
        from api import admin

        engine = MagicMock(spec=["_running", "positions"])
        engine._running = False
        engine.positions = {}
        with (
            patch(
                "api.superadmin.platform._load_engine_config",
                return_value={"engine_status": "stopped", "paper_trading_mode": True},
            ),
            patch.object(admin, "app_state", MagicMock(engine=engine, spec=["engine"]), create=True),
            patch("cache.redis_client.get_sync_redis_client", return_value=None),
        ):
            resp = sa_client.get("/api/superadmin/engine/status")
        assert resp.json()["status"] == "stopped"

    def test_engine_metrics_combines_db_engine_and_redis(self, sa_client):
        from api import admin
        from database import connection

        engine = MagicMock()
        engine.rejected_orders = 2
        engine.kill_switch_triggers = 1
        engine._get_status.return_value = {"open_positions": 2}
        closed_win = MagicMock(is_open=False, total_pnl=12.5)
        closed_loss = MagicMock(is_open=False, total_pnl=-2.5)
        opened = MagicMock(is_open=True, total_pnl=0)
        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = [closed_win, closed_loss, opened]
        redis = MagicMock()
        redis.get.return_value = b'{"avg_execution_ms":41,"rejected_orders":4}'
        with (
            patch.object(admin, "app_state", MagicMock(engine=engine, spec=["engine"]), create=True),
            patch.object(admin, "_start_time", 1.0, create=True),
            patch.object(connection, "SessionLocal", return_value=db),
            patch("cache.redis_client.get_sync_redis_client", return_value=redis),
        ):
            resp = sa_client.get("/api/superadmin/engine/metrics")
        assert resp.status_code == 200
        body = resp.json()
        assert body["trades_today"] == 3 and body["open_positions"] == 2
        assert body["pnl_today"] == 10.0 and body["win_rate_today"] == 0.5
        assert body["avg_execution_ms"] == 41 and body["rejected_orders"] == 4
        assert body["kill_switch_triggers"] == 1
        db.close.assert_called_once()

    def test_get_engine_config_200(self, sa_client):
        with (
            patch("api.superadmin.platform._get_config_store", return_value=None),
            patch("api.admin._get_risk_settings", return_value={}),
        ):
            resp = sa_client.get("/api/superadmin/engine/config")
        assert resp.status_code == 200
        body = resp.json()
        assert "paper_trading_mode" in body

    def test_patch_engine_config_200(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin._get_risk_settings", return_value={}),
            patch("api.admin.log_activity"),
            patch("api.admin.apply_persisted_risk_settings", side_effect=ImportError),
        ):
            resp = sa_client.patch(
                "/api/superadmin/engine/config",
                json={"paper_trading_mode": False, "max_open_positions": 10},
            )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    def test_post_kill_switch_enable(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin._get_risk_settings", return_value={}),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/engine/kill-switch",
                json={"enabled": True, "reason": "Test"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["kill_switch_active"] is True

    def test_post_kill_switch_disable(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin._get_risk_settings", return_value={}),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/engine/kill-switch",
                json={"enabled": False},
            )
        assert resp.status_code == 200
        assert resp.json()["kill_switch_active"] is False

    def test_post_engine_pause(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin._get_risk_settings", return_value={}),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post(
                "/api/superadmin/engine/pause",
                json={"reason": "Manual pause"},
            )
        assert resp.status_code == 200

    def test_post_engine_resume(self, sa_client):
        mock_store = MagicMock()
        mock_store.get.return_value = None
        with (
            patch("api.superadmin.platform._get_config_store", return_value=mock_store),
            patch("api.admin._get_risk_settings", return_value={}),
            patch("api.admin.log_activity"),
        ):
            resp = sa_client.post("/api/superadmin/engine/resume")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# HTTP endpoints — users
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestUserEndpoints:
    def test_list_users_200(self, sa_client):
        resp = sa_client.get("/api/superadmin/users")
        assert resp.status_code == 200
        body = resp.json()
        assert "users" in body
        assert "total" in body

    def test_list_users_pagination_params(self, sa_client):
        resp = sa_client.get("/api/superadmin/users?page=1&page_size=10")
        assert resp.status_code == 200

    def test_get_user_not_found(self, sa_client):
        resp = sa_client.get("/api/superadmin/users/nonexistent-user-id")
        assert resp.status_code == 404

    def test_delete_user_not_found(self, sa_client):
        resp = sa_client.delete("/api/superadmin/users/nonexistent-user-id")
        assert resp.status_code == 404

    def test_set_user_role(self, sa_client):
        with patch("api.admin.log_activity"):
            resp = sa_client.patch(
                "/api/superadmin/users/some-user-id/role",
                json={"role": "admin"},
            )
        assert resp.status_code == 404

    def test_ban_user(self, sa_client):
        with patch("api.admin.log_activity"):
            resp = sa_client.post(
                "/api/superadmin/users/some-user-id/ban",
                json={"reason": "Violation"},
            )
        assert resp.status_code == 404

    def test_unban_user(self, sa_client):
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/users/some-user-id/unban")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# HTTP endpoints — ML
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestMLEndpoints:
    @pytest.mark.parametrize("baseline", [float("nan"), float("inf"), -0.1, 1.01, 65.5, True])
    def test_invalid_majority_baseline_is_unmeasured(self, baseline):
        from api.superadmin.ml_ai import _base_rate_fields

        fields = _base_rate_fields({"oos_majority_baseline_accuracy": baseline})

        assert fields["baseline_accuracy"] is None
        assert fields["beats_base_rate"] is None

    @pytest.mark.parametrize(("baseline", "percent"), [(0.5, 50.0), (0.655, 65.5), (1.0, 100.0)])
    def test_valid_majority_baseline_preserves_measured_value(self, baseline, percent):
        from api.superadmin.ml_ai import _base_rate_fields

        fields = _base_rate_fields({"oos_majority_baseline_accuracy": baseline})

        assert fields["baseline_accuracy"] == percent
        assert fields["beats_base_rate"] is False

    def test_get_ml_status_200(self, sa_client):
        resp = sa_client.get("/api/superadmin/ml/status")
        assert resp.status_code == 200

    @pytest.mark.parametrize(
        ("health", "measured", "accuracy"),
        [
            ({"status": "healthy"}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": None}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": 0.0}, True, 0.0),
            ({"status": "healthy", "oos_accuracy": 0.5734}, True, 57.34),
            ({"status": "healthy", "oos_accuracy": float("nan")}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": float("inf")}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": -0.1}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": 101.0}, False, 0.0),
            ({"status": "healthy", "oos_accuracy": "invalid"}, False, 0.0),
        ],
    )
    def test_ml_status_distinguishes_missing_accuracy_from_zero(self, sa_client, health, measured, accuracy):
        with patch("ml.inference_engine.get_inference_engine") as get_engine:
            get_engine.return_value.health.return_value = health
            resp = sa_client.get("/api/superadmin/ml/status")

        assert resp.status_code == 200
        assert resp.json()["accuracy_measured"] is measured
        assert resp.json()["accuracy_7d"] == accuracy

    def test_list_ml_models_200(self, sa_client):
        resp = sa_client.get("/api/superadmin/ml/models")
        assert resp.status_code == 200
        body = resp.json()
        assert "models" in body

    @pytest.mark.parametrize(
        ("entry", "measured", "accuracy"),
        [
            ({}, False, 0.0),
            ({"oos_accuracy": None}, False, 0.0),
            ({"oos_accuracy": 0.0}, True, 0.0),
            ({"oos_accuracy": 0.5734}, True, 57.34),
            ({"oos_accuracy": float("nan")}, False, 0.0),
            ({"oos_accuracy": float("inf")}, False, 0.0),
            ({"oos_accuracy": -0.1}, False, 0.0),
            ({"oos_accuracy": 101.0}, False, 0.0),
            ({"oos_accuracy": "invalid"}, False, 0.0),
        ],
    )
    def test_ml_model_row_distinguishes_missing_accuracy_from_zero(self, sa_client, entry, measured, accuracy):
        with patch("ml.model_registry.get_registry") as get_registry:
            get_registry.return_value.list_versions.return_value = {"candidate": {"state": "staging", **entry}}
            get_registry.return_value._load.return_value = {"active_version": "candidate"}
            get_registry.return_value.audit_manifest.return_value = {"ok": True}
            resp = sa_client.get("/api/superadmin/ml/models")

        assert resp.status_code == 200
        row = next(m for m in resp.json()["models"] if m["name"] == "candidate")
        assert row["accuracy_measured"] is measured
        assert row["accuracy"] == accuracy

    def test_get_ml_metrics_200(self, sa_client):
        resp = sa_client.get("/api/superadmin/ml/metrics")
        assert resp.status_code == 200

    def test_retrain_starts_exactly_the_requested_job_and_reports_its_recorded_state(self, sa_client, monkeypatch):
        # Reason for change (2026-11-23): this test asserted 501 "no per-model training
        # job is wired". d1b9458ab built the runner, so the route now answers 200, and
        # the unfaked test started a real training job. The property it protected is
        # kept in the next test; this one pins what the route hands the runner.
        from ops.training_job_runner import JobSpec

        fake = _FakeRunner(monkeypatch, created=True, recorded_state="running")
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")

        assert resp.status_code == 200, resp.text[:300]
        assert len(fake.create_calls) == 1
        spec, requested_by, _ = fake.create_calls[0]
        assert spec == JobSpec(model_name="xgboost", years=8, oos_years=3, horizon=5, smoke=False, no_macro=False)
        assert requested_by == "test-superadmin"
        assert [job.job_id for job, _ in fake.started] == ["job_fake0000000001"]
        body = resp.json()
        # The state is the ROW's, read back after the start, not the route's intent.
        assert body["status"] == "running"
        assert body["job_id"] == "job_fake0000000001"
        assert body["created"] is True
        assert body["already_running"] is False
        assert "NOT promote" in body["note"]

    @pytest.mark.parametrize(
        "error",
        [OSError("disk full"), RuntimeError("database is locked")],
        ids=["oserror", "runtimeerror"],
    )
    def test_retrain_never_claims_a_queued_job_without_one(self, sa_client, monkeypatch, error):
        # Reason for change (2026-11-23): was a 501 assertion (D-1, 2026-10-20), from
        # when the route swallowed a TypeError and answered "retrain_queued" with
        # nothing queued. The runner exists now (d1b9458ab); the property is the same:
        # when no job could be recorded, the answer names no job and claims no queue.
        fake = _FakeRunner(monkeypatch, create_error=error)
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")

        assert resp.status_code == 503, resp.text[:300]
        assert fake.started == [], "a thread was started for a job that was never recorded"
        assert "job_id" not in resp.text
        assert "retrain_queued" not in resp.text
        assert '"queued"' not in resp.text and '"running"' not in resp.text
        assert "No job was queued" in resp.json()["detail"]

    def test_retrain_reports_no_job_when_the_runner_cannot_be_imported(self, sa_client, monkeypatch):
        import sys as _sys

        import ops

        # Both, because `from ops import training_job_runner` reads the package
        # attribute first and only falls back to the import system without it.
        monkeypatch.delattr(ops, "training_job_runner")
        monkeypatch.setitem(_sys.modules, "ops.training_job_runner", None)
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")

        assert resp.status_code == 503, resp.text[:300]
        assert "job_id" not in resp.text
        assert "No job was queued" in resp.json()["detail"]

    def test_retrain_of_an_already_active_spec_starts_no_second_job(self, sa_client, monkeypatch):
        fake = _FakeRunner(monkeypatch, created=False, recorded_state="running")
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")

        assert resp.status_code == 200, resp.text[:300]
        assert fake.started == [], "a second training was started into the same spec"
        body = resp.json()
        assert body["created"] is False
        assert body["already_running"] is True
        assert body["job_id"] == "job_fake0000000001"

    def test_retrain_reports_a_failed_start_as_failed(self, sa_client, monkeypatch):
        # The row moved to `failed` (e.g. the interpreter could not be spawned) before
        # the route read it back. The response must say so, not "queued".
        _FakeRunner(monkeypatch, created=True, recorded_state="failed")
        with patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")

        assert resp.status_code == 200, resp.text[:300]
        assert resp.json()["status"] == "failed"

    def test_retrain_still_requires_two_factor(self, sa_client, monkeypatch):
        fake = _FakeRunner(monkeypatch)
        with _totp_not_completed(sa_client), patch("api.admin.log_activity"):
            resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")
        assert resp.status_code == 403, resp.text[:300]
        assert fake.create_calls == [] and fake.started == []

    def test_rollback_model_403_without_2fa(self, sa_client):
        # rollback() bypasses quality gates to force-promote a previous model
        # version into live trading. A superadmin token with no TOTP claim
        # must not reach it. _totp_not_completed runs the real gate with the
        # TOTP claim absent: this is the "stolen token" case.
        # get_registry is mocked even though the request should be blocked
        # before reaching it: if the gate ever regresses, this must not fall
        # through to mutating the real committed ml/saved_models/registry.json.
        with (
            _totp_not_completed(sa_client),
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", side_effect=AssertionError("must not reach the registry")),
        ):
            resp = sa_client.post("/api/superadmin/ml/rollback/xgboost")
        assert resp.status_code == 403

    def test_rollback_model_200(self, sa_client):
        # Mock the registry so the rollback finds a previously promoted target,
        # regardless of the real registry state on disk.
        mock_registry = MagicMock()
        mock_registry._load.return_value = {
            "active_version": "xgb_v2",
            "versions": {
                "xgb_v2": {"state": "active", "registered_at": "2026-05-01T00:00:00+00:00"},
                "xgb_v1": {"state": "retired", "promoted_at": "2026-04-01T00:00:00+00:00"},
            },
        }
        mock_registry.rollback = MagicMock()
        mock_engine = MagicMock()
        mock_engine.reload_model.return_value = True
        with (
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", return_value=mock_registry),
            patch("ml.inference_engine.get_inference_engine", return_value=mock_engine),
        ):
            resp = sa_client.post("/api/superadmin/ml/rollback/xgboost")
        assert resp.status_code == 200
        mock_registry.rollback.assert_called_once_with("xgb_v1")
        mock_engine.reload_model.assert_called_once_with()

    def test_deploy_model_403_without_2fa(self, sa_client):
        # Mocked for the same reason as the rollback case above: a regressed
        # gate must not fall through to mutating the real registry on disk.
        with (
            _totp_not_completed(sa_client),
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", side_effect=AssertionError("must not reach the registry")),
        ):
            resp = sa_client.post("/api/superadmin/ml/deploy", json={"model": "xgboost", "version": "v3"})
        assert resp.status_code == 403

    @staticmethod
    def _registry_with(active: str, names: tuple[str, ...]):
        """A stateful stand-in: promote() moves the active pointer like the real registry."""
        manifest = {
            "active_version": active,
            "versions": {
                n: {
                    "state": "active" if n == active else "retired",
                    "promoted_at": "2026-10-01T00:00:00+00:00",
                    "sha256": "f00dfeed" + "0" * 56,  # the label the listing shows: "f00dfeed"
                }
                for n in names
            },
        }
        registry = MagicMock()
        registry._load.side_effect = lambda: manifest

        def _active_version():
            # Mirrors ModelRegistry.active_version: the entry, or None unless active.
            entry = manifest["versions"].get(manifest.get("active_version"))
            return entry if entry and entry.get("state") == "active" else None

        def _promote(name):
            for entry in manifest["versions"].values():
                if entry["state"] == "active":
                    entry["state"] = "retired"
            manifest["versions"][name]["state"] = "active"
            manifest["active_version"] = name
            return {"name": name}

        registry.active_version.side_effect = _active_version
        registry.promote.side_effect = _promote
        return registry

    def test_deploy_model_200(self, sa_client):
        # Reason for change (2026-10-20, D-2): the old test asserted
        # promote("xgboost") with version "v3", a name that is not in the
        # registry, which is the defect itself. The deploy now targets the
        # registry version the operator named (model == version, as the
        # listing sets them) and verifies that version is active afterwards.
        registry = self._registry_with("xgb_horizon5_v1", ("xgb_horizon5_v1", "xgb_horizon5_v3"))
        mock_engine = MagicMock()
        mock_engine.reload_model.return_value = True
        with (
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", return_value=registry),
            patch("ml.inference_engine.get_inference_engine", return_value=mock_engine),
        ):
            resp = sa_client.post(
                "/api/superadmin/ml/deploy",
                json={"model": "xgb_horizon5_v3", "version": "f00dfeed"},
            )
        assert resp.status_code == 200, resp.text[:300]
        assert resp.json()["status"] == "deployed"
        registry.promote.assert_called_once_with("xgb_horizon5_v3")
        mock_engine.reload_model.assert_called_once_with()

    def test_deploy_unknown_version_is_404_and_mutates_nothing(self, sa_client):
        registry = self._registry_with("xgb_horizon5_v1", ("xgb_horizon5_v1",))
        mock_engine = MagicMock()
        with (
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", return_value=registry),
            patch("ml.inference_engine.get_inference_engine", return_value=mock_engine),
        ):
            resp = sa_client.post(
                "/api/superadmin/ml/deploy",
                json={"model": "xgb_horizon5_v9", "version": "xgb_horizon5_v9"},
            )
        assert resp.status_code == 404, resp.text[:300]
        registry.promote.assert_not_called()
        mock_engine.reload_model.assert_not_called()

    def test_deploy_refuses_a_label_that_is_not_the_one_shown(self, sa_client):
        # A known key with a label other than the displayed one must not deploy.
        # "xgboost" + "v3" is the shape that used to reach promote("xgboost") and 500.
        registry = self._registry_with("xgb_horizon5_v1", ("xgb_horizon5_v1", "xgb_horizon5_v3"))
        with (
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", return_value=registry),
        ):
            resp = sa_client.post("/api/superadmin/ml/deploy", json={"model": "xgb_horizon5_v3", "version": "v3"})
            unknown = sa_client.post("/api/superadmin/ml/deploy", json={"model": "xgboost", "version": "v3"})
        assert resp.status_code == 422, resp.text[:300]
        assert unknown.status_code == 404, unknown.text[:300]
        registry.promote.assert_not_called()

    def test_deploy_does_not_claim_success_when_promotion_did_not_take(self, sa_client):
        registry = self._registry_with("xgb_horizon5_v1", ("xgb_horizon5_v1", "xgb_horizon5_v3"))
        registry.promote.side_effect = None  # promote returns but the pointer does not move
        mock_engine = MagicMock()
        mock_engine.reload_model.return_value = True
        with (
            patch("api.admin.log_activity"),
            patch("ml.model_registry.get_registry", return_value=registry),
            patch("ml.inference_engine.get_inference_engine", return_value=mock_engine),
        ):
            resp = sa_client.post(
                "/api/superadmin/ml/deploy",
                json={"model": "xgb_horizon5_v3", "version": "f00dfeed"},
            )
        assert resp.status_code == 503, resp.text[:300]
        assert '"status"' not in resp.text, "no success status may be reported"
        mock_engine.reload_model.assert_not_called()


# ---------------------------------------------------------------------------
# HTTP endpoints — dashboard HTML
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestBackupTriggerEndpoint:
    """POST /api/superadmin/system-health/backups/trigger.

    This used to run its own ad-hoc pg_dump/shutil copy instead of the
    verified database/backup.py::run_backup() path from Phase R1, and its
    except block forced status="completed" on ANY exception — so a missing
    pg_dump binary, a permission error, or a timeout all reported success
    with size_mb=0.0 and a location that was never written. §B2 item 14 in
    docs/ai/MASTER_OUTSTANDING.md names the unverified-path half of this;
    this covers the fail-open half found while fixing it.
    """

    def test_a_failed_backup_is_reported_as_failed_not_completed(self, sa_client):
        with (
            patch("database.backup.run_backup", side_effect=RuntimeError("DATABASE_URL is not set")),
            patch("api.superadmin.system_health._log_superadmin_action"),
        ):
            resp = sa_client.post("/api/superadmin/system-health/backups/trigger", json={"type": "incremental"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["backup"]["status"] == "failed"
        assert body["ok"] is False
        assert body["backup"]["size_mb"] == 0.0

    def test_a_successful_backup_is_verified_and_reports_the_real_path(self, sa_client, tmp_path):
        fake_backup = tmp_path / "hopefx_20260908.sql.gz"
        fake_backup.write_bytes(b"not a real dump, just needs to exist")
        fake_report = MagicMock(bytes_uncompressed=2 * 1024 * 1024)
        with (
            patch("database.backup.run_backup", return_value=fake_backup),
            patch("database.restore.verify_backup", return_value=fake_report),
            patch("api.superadmin.system_health._log_superadmin_action"),
        ):
            resp = sa_client.post("/api/superadmin/system-health/backups/trigger", json={"type": "incremental"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["backup"]["status"] == "completed"
        assert body["backup"]["location"] == str(fake_backup)
        assert body["backup"]["size_mb"] == 2.0

    def test_an_unverifiable_backup_is_reported_as_failed(self, sa_client, tmp_path):
        # run_backup() succeeded but the artefact it wrote does not survive
        # verify_backup() (e.g. the WAL-sidecar defect Phase R1 found) — the
        # trigger must not call that success either.
        fake_backup = tmp_path / "hopefx_20260908.sql.gz"
        fake_backup.write_bytes(b"not a real dump, just needs to exist")
        with (
            patch("database.backup.run_backup", return_value=fake_backup),
            patch("database.restore.verify_backup", side_effect=RuntimeError("backup contains no tables")),
            patch("api.superadmin.system_health._log_superadmin_action"),
        ):
            resp = sa_client.post("/api/superadmin/system-health/backups/trigger", json={"type": "incremental"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["backup"]["status"] == "failed"
        assert body["ok"] is False


@pytest.mark.unit
class TestDashboardEndpoint:
    def test_dashboard_returns_html(self, sa_client):
        resp = sa_client.get("/api/superadmin/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers.get("content-type", "")


# ---------------------------------------------------------------------------
# Coverage for api/superadmin/ml_ai.py and system_health.py
#
# Both sat in docs/COVERAGE_UNMEASURABLE.txt as recorded debt — ml_ai.py at 55%,
# system_health.py at 30% — which means most of two operator-facing surfaces
# had never been executed by a test. These are the panels an operator reaches
# for when something is wrong, so "it 500s" is exactly the wrong thing to
# discover mid-incident.
#
# These exercise every route rather than asserting rich payloads: the point is
# that each handler runs to completion against a real request, with whatever
# backing services happen to be absent in a test environment. A route that
# returns a degraded-but-shaped response when its backend is missing is
# behaving correctly; one that raises is not.
# ---------------------------------------------------------------------------


class TestMlAiSurfaceResponds:
    """Every /ml/* read endpoint returns a shaped response, not a stack trace."""

    READ_ROUTES = [
        "/ml/status",
        "/ml/models",
        "/ml/metrics",
        "/ml/rl/status",
        "/ml/training-jobs",
        "/ml/ab-tests",
        "/ml/drift",
        "/ml/explainability",
    ]

    @pytest.mark.parametrize("route", READ_ROUTES)
    def test_read_route_responds(self, sa_client, route):
        resp = sa_client.get(f"/api/superadmin{route}")
        assert resp.status_code in (200, 404), f"{route} -> {resp.status_code}: {resp.text[:300]}"
        if resp.status_code == 200:
            assert isinstance(resp.json(), (dict, list))

    @pytest.mark.parametrize("route", READ_ROUTES)
    def test_read_route_never_leaks_a_traceback(self, sa_client, route):
        """An operator panel must not hand back internals when a backend is down."""
        body = sa_client.get(f"/api/superadmin{route}").text
        assert "Traceback" not in body
        assert "/home/" not in body, "a filesystem path in an error body is an information leak"

    def test_retrain_accepts_a_known_model(self, sa_client, monkeypatch):
        # Reason for change (2026-11-23): accepted 501 (D-1) and, unfaked, started a
        # real training job once d1b9458ab wired the runner. Accepting a model now
        # means one job created and started for it, with the state the row records.
        fake = _FakeRunner(monkeypatch, created=True, recorded_state="queued")
        resp = sa_client.post("/api/superadmin/ml/retrain/xgboost")
        assert resp.status_code == 200, resp.text[:300]
        assert [spec.model_name for spec, _, _ in fake.create_calls] == ["xgboost"]
        assert len(fake.started) == 1
        assert resp.json()["status"] == "queued"
        assert "retrain_queued" not in resp.text

    @pytest.mark.parametrize("name", ["../etc", "a b", "x" * 65])
    def test_retrain_refuses_a_model_name_that_is_not_an_identifier(self, sa_client, monkeypatch, name):
        fake = _FakeRunner(monkeypatch)
        resp = sa_client.post(f"/api/superadmin/ml/retrain/{name}")
        assert resp.status_code in (404, 422), resp.text[:300]
        assert fake.create_calls == []

    def test_rl_control_rejects_an_unknown_action(self, sa_client):
        resp = sa_client.post("/api/superadmin/ml/rl/control", json={"action": "definitely-not-an-action"})
        assert resp.status_code in (400, 404, 422, 503), f"an unknown RL action must be refused, got {resp.status_code}"

    def test_deploy_still_requires_two_factor(self, sa_client):
        """The 2FA gate added earlier must not have been loosened by this work."""
        with _totp_not_completed(sa_client):
            resp = sa_client.post("/api/superadmin/ml/deploy", json={"model_name": "xgboost", "version": "1"})
        assert resp.status_code in (401, 403), f"deploy without 2FA returned {resp.status_code} — the gate is open"

    def test_rollback_still_requires_two_factor(self, sa_client):
        with _totp_not_completed(sa_client):
            resp = sa_client.post("/api/superadmin/ml/rollback/xgboost")
        assert resp.status_code in (401, 403), f"rollback without 2FA returned {resp.status_code} — the gate is open"


class TestSystemHealthSurfaceResponds:
    READ_ROUTES = [
        "/system-health/services",
        "/system/services",
        "/system-health/backups",
        "/system/backups",
        "/system-health/jobs",
        "/system/jobs",
        "/system-health/resources",
        "/system/resources",
        "/system/api-keys",
        "/system-health/dependencies",
    ]

    @pytest.mark.parametrize("route", READ_ROUTES)
    def test_read_route_responds(self, sa_read, route):
        resp = sa_read(f"/api/superadmin{route}")
        assert resp.status_code in (200, 404), f"{route} -> {resp.status_code}: {resp.text[:300]}"
        if resp.status_code == 200:
            assert isinstance(resp.json(), (dict, list))

    @pytest.mark.parametrize("route", READ_ROUTES)
    def test_read_route_never_leaks_a_traceback(self, sa_read, route):
        body = sa_read(f"/api/superadmin{route}").text
        assert "Traceback" not in body
        assert "/home/" not in body

    def test_the_alias_and_the_canonical_route_agree(self, sa_read):
        """Two paths to one panel must not diverge into two answers.

        `/system/services` exists because the frontend calls it; if it ever
        stops matching `/system-health/services`, the operator's view depends
        on which URL their build happens to use.
        """
        canonical = sa_read("/api/superadmin/system-health/services")
        alias = sa_read("/api/superadmin/system/services")
        assert canonical.status_code == alias.status_code
        if canonical.status_code == 200:
            assert set(canonical.json()) == set(alias.json()) if isinstance(canonical.json(), dict) else True

    def test_running_an_unknown_job_is_refused(self, sa_client):
        resp = sa_client.post("/api/superadmin/system-health/jobs/no-such-job/run")
        assert resp.status_code in (400, 404, 422, 503), f"an unknown job id must be refused, got {resp.status_code}"

    def test_deleting_an_unknown_api_key_is_refused(self, sa_client):
        resp = sa_client.delete("/api/superadmin/system/api-keys/no-such-key")
        assert resp.status_code in (400, 404, 422, 503)

    def test_backup_trigger_reports_what_it_did(self, sa_client):
        """The backup trigger must not report success for work that did not happen.

        Fixed earlier in this programme (task #2) — it used to return ok for an
        unverified path. This pins that a response either carries a real
        outcome or is an error, never a bare optimistic ok.
        """
        # This performs a REAL backup — the endpoint routes through the
        # verified database/restore.py path from Phase R1 rather than a mock,
        # which is the point: a trigger that only pretends proves nothing. The
        # archive lands in backups/, which is gitignored for exactly this
        # reason.
        resp = sa_client.post(
            "/api/superadmin/system-health/backups/trigger",
            json={"type": "incremental"},
        )
        assert resp.status_code in (200, 202, 400, 403, 500, 503), resp.text[:300]
        if resp.status_code in (200, 202):
            payload = resp.json()
            assert isinstance(payload, dict)
            assert payload, "an empty body cannot report whether a backup happened"
