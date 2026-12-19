"""Exercise the assembled lifespan's fatal callback in an isolated process."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest


@pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None or importlib.util.find_spec("multipart") is None,
    reason="assembled app dependencies matplotlib and python-multipart are required",
)
def test_assembled_app_fatal_startup_forces_exit_and_drains_log(tmp_path):
    script = textwrap.dedent(
        """
        import asyncio, logging, pathlib, threading, types
        from unittest.mock import patch
        import app as application
        import ai.gateway.adapters, ai.assistant.corpus_sources
        import api.social_feed, api.db_store, api.ws_live
        import core.safety_config_report

        async def noop(*args, **kwargs):
            pass
        async def fatal():
            from ai.agent.registry import AgentStatus, get_agent_registry
            approved = get_agent_registry().list(AgentStatus.APPROVED)
            if len(approved) != 25:
                logging.getLogger('fatal.startup.probe').error('INCOMPLETE-ROSTER: %s', len(approved))
                raise SystemExit(42)
            logging.getLogger('fatal.startup.probe').error('INJECTED-FATAL-STARTUP-RECORD')
            raise SystemExit(41)
        def unavailable():
            raise RuntimeError('nuclear chart disabled in isolated test')
        class Relay:
            async def run(self):
                pass
        static_index = pathlib.Path(application.__file__).parent / 'static' / 'index.html'
        original_exists = pathlib.Path.exists
        checked_static = []
        def exists_without_build(path):
            if path == static_index:
                checked_static.append(path)
                return True
            return original_exists(path)
        replacements = {
            'prometheus_monitoring': types.SimpleNamespace(_sync_loop=noop),
            'core.outbox': types.SimpleNamespace(get_relay=lambda: Relay()),
            'charting.nuclear_ai_chart_engine': types.SimpleNamespace(get_chart_engine=unavailable),
        }
        async def main():
            # Without os._exit, this thread would keep a failed container alive.
            threading.Thread(target=lambda: threading.Event().wait(60), daemon=False).start()
            with patch.dict('sys.modules', replacements), \\
                 patch.object(pathlib.Path, 'exists', exists_without_build), \\
                 patch.object(application, 'startup_event', fatal), \\
                 patch.object(application, 'validate_environment'), \\
                 patch.object(application, 'init_sentry'), \\
                 patch.object(application, 'setup_rate_limiting'), \\
                 patch.object(application, 'install_state_unavailable_handler'), \\
                 patch.object(application, '_seed_subscriptions_from_user_plans'), \\
                 patch.object(application, '_mark_control_plane_component'), \\
                 patch.object(application.kill_switch, 'start', noop), \\
                 patch.object(ai.gateway.adapters, 'start_http_clients'), \\
                 patch.object(ai.assistant.corpus_sources, 'install_durable_registry_async', noop), \\
                 patch.object(core.safety_config_report, 'log_safety_config'), \\
                 patch.object(api.ws_live, 'start_broadcasters'), \\
                 patch.object(api.social_feed, 'refresh_leaderboard_cache'), \\
                 patch.object(api.db_store, 'db_get', lambda *_: 'present'):
                async with application.lifespan(application.app):
                    assert checked_static, 'test did not intercept frontend build check'
                    await asyncio.sleep(30)
        asyncio.run(main())
        """
    )
    env = {
        **os.environ,
        "APP_ENV": "test",
        "SECURITY_JWT_SECRET": "test-only-local-secret-0123456789-abcdef",
        "BROKER_TYPE": "paper",
        "DATABASE_URL": "sqlite:///:memory:",
        "LOG_DIR": str(tmp_path),
        "LOG_ASYNC": "true",
        "LOG_JSON": "false",
        "PYTHONUNBUFFERED": "1",
    }
    repo = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 41, (result.returncode, result.stdout[-4000:], result.stderr[-2000:])
    assert "fatal startup gate failure" in result.stderr
    logfile = (tmp_path / "hopefx.log").read_text(encoding="utf-8")
    assert "INJECTED-FATAL-STARTUP-RECORD" in logfile
    assert "STARTUP GATE DEMANDED EXIT" in logfile
