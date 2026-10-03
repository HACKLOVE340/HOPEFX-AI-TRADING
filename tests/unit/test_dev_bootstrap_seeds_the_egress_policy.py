# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_dev_bootstrap_seeds_the_egress_policy.py
=========================================================
§A22, decided 2026-10-02: a fresh LOCAL clone gets hosted AI models out of the
box; a fresh PRODUCTION deployment still needs a superadmin to save the policy.

The gateway fails closed (``ai/gateway/chain.py::_stored_config``): with no
saved platform configuration every role resolves to the local Ollama leg,
whatever API keys are set. That stays. What changed is who saves the first
policy on a developer machine — ``scripts/bootstrap_dev.py`` now does, with
``llm_local_only: false``, recorded as ``changed_by="bootstrap_dev"``.

Measured before the change, on a fresh dev bootstrap with ``ANTHROPIC_API_KEY``
set: ``egress_policy_state()["state"] == "local_only_unsaved"`` and the
reasoning chain was ``["ollama"]`` — the key sat in the environment unused.

Both halves are proven by EXECUTION against a real SQLite database, in a
subprocess, because ``database.connection`` binds ``DATABASE_URL`` at import:

* dev: seed, then resolve the chain through the same code path the gateway
  dispatches on and watch a call reach the hosted adapter;
* prod: run ``scripts/bootstrap_prod.py`` (the documented final deploy step,
  and the only production script that touches the database) and watch the
  chain stay local-only with the same key set.

Two refusals are pinned too, because a seed that overwrites an operator's
explicit "local only" is a privacy regression, and one that runs under
``APP_ENV=production`` is the unattended paid-egress default the owner ruled
out.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.unit

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_DEV = _ROOT / "scripts/bootstrap_dev.py"
_PROD = _ROOT / "scripts/bootstrap_prod.py"

_FAKE_KEY = "sk-ant-test-not-a-real-key"  # pragma: allowlist secret — test fixture


def _run(tmp_path: pathlib.Path, body: str, **env_overrides: str) -> dict:
    """Run *body* in a fresh interpreter bound to a throwaway SQLite database."""
    db = tmp_path / "egress.db"
    prelude = textwrap.dedent(f"""
        import json, os, sys
        sys.path.insert(0, {str(_ROOT)!r})
        import importlib.util

        def load(name, path):
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod

        def bind_app_state():
            # What app startup does: the config store reads through
            # app_state.db_session_factory, so the gateway sees exactly the
            # database the bootstrap wrote to.
            from sqlalchemy import create_engine
            from sqlalchemy.orm import sessionmaker
            from core.app_state import app_state
            from database.models import Base
            engine = create_engine(os.environ["DATABASE_URL"])
            Base.metadata.create_all(engine, checkfirst=True)
            app_state.db_session_factory = sessionmaker(bind=engine)

        def egress_report():
            from ai.gateway import chain
            from ai.gateway.adapters import build_providers
            return {{
                "state": chain.egress_policy_state()["state"],
                "reasoning_chain": [leg.provider for leg in chain.resolve_chain("reasoning")],
                "providers": sorted(build_providers()),
            }}
    """)
    env = {
        "PATH": "/usr/bin:/bin",
        "DATABASE_URL": f"sqlite:///{db}",
        "SECURITY_JWT_SECRET": "j" * 48,
        # A closed port: Redis is best-effort and the policy's authority is the DB.
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "ANTHROPIC_API_KEY": _FAKE_KEY,
        **env_overrides,
    }
    proc = subprocess.run(
        [sys.executable, "-c", prelude + textwrap.dedent(body)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
        timeout=300,
        check=False,
    )
    marker = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")]
    assert marker, f"driver produced no result\nstdout:\n{proc.stdout[-3000:]}\nstderr:\n{proc.stderr[-3000:]}"
    return json.loads(marker[-1][len("RESULT") :])


def test_a_fresh_dev_bootstrap_reaches_hosted_models_when_a_key_is_set(tmp_path):
    result = _run(
        tmp_path,
        """
        bd = load("bd", __DEV__)
        outcome = bd.seed_ai_egress_policy(verbose=False)
        bind_app_state()
        report = egress_report()

        # Dispatch, not just resolution: a stub hosted adapter must be CALLED.
        from types import SimpleNamespace
        from ai.gateway.client import GatewayClient, ModelRequest, ModelResponse
        calls = []
        def complete(**kw):
            calls.append(kw)
            raise RuntimeError("stub reached")
        hosted = SimpleNamespace(complete=complete, supports_streaming=False)
        client = GatewayClient({"anthropic": hosted})
        try:
            client.call_sync(ModelRequest(prompt="hello"), operator="dev")
        except Exception:
            pass
        report["hosted_calls"] = len(calls)

        from database.models import ConfigStore
        from core.app_state import app_state
        s = app_state.db_session_factory()
        row = s.query(ConfigStore).filter_by(key="superadmin_platform_config").first()
        report["changed_by"] = row.changed_by if row else None
        print("RESULT" + json.dumps({"outcome": outcome, **report}))
        """.replace("__DEV__", repr(str(_DEV))),
        APP_ENV="development",
    )
    assert result["outcome"] == "seeded"
    assert result["state"] == "hosted_allowed"
    assert result["reasoning_chain"][0] == "anthropic", result
    assert "anthropic" in result["providers"]
    assert result["hosted_calls"] >= 1, "the policy was saved but no call reached a hosted adapter"
    # Provenance: the row says an installer, not a person, made this decision.
    assert result["changed_by"] == "bootstrap_dev"


def test_the_seed_never_overrides_a_policy_someone_already_saved(tmp_path):
    result = _run(
        tmp_path,
        """
        bind_app_state()
        from core.app_state import app_state
        from database.models import ConfigStore
        s = app_state.db_session_factory()
        s.add(ConfigStore(key="superadmin_platform_config",
                          value_json=json.dumps(json.dumps({"llm_local_only": True})),
                          changed_by="superadmin"))
        s.commit(); s.close()

        bd = load("bd", __DEV__)
        first = bd.seed_ai_egress_policy(verbose=False)
        second = bd.seed_ai_egress_policy(verbose=False)
        print("RESULT" + json.dumps({"first": first, "second": second, **egress_report()}))
        """.replace("__DEV__", repr(str(_DEV))),
        APP_ENV="development",
    )
    assert result["first"] == "kept" and result["second"] == "kept"
    assert result["state"] == "local_only_saved"
    assert result["reasoning_chain"] == ["ollama"]


def test_the_seed_is_idempotent(tmp_path):
    result = _run(
        tmp_path,
        """
        bd = load("bd", __DEV__)
        first = bd.seed_ai_egress_policy(verbose=False)
        second = bd.seed_ai_egress_policy(verbose=False)
        bind_app_state()
        print("RESULT" + json.dumps({"first": first, "second": second, **egress_report()}))
        """.replace("__DEV__", repr(str(_DEV))),
        APP_ENV="development",
    )
    assert (result["first"], result["second"]) == ("seeded", "kept")
    assert result["state"] == "hosted_allowed"


@pytest.mark.parametrize("app_env", ["production", "staging", "prod"])
def test_the_dev_seed_refuses_outside_development(tmp_path, app_env):
    """bootstrap_dev.py run by mistake on a server must not open egress."""
    result = _run(
        tmp_path,
        """
        bd = load("bd", __DEV__)
        outcome = bd.seed_ai_egress_policy(verbose=False)
        bind_app_state()
        print("RESULT" + json.dumps({"outcome": outcome, **egress_report()}))
        """.replace("__DEV__", repr(str(_DEV))),
        APP_ENV=app_env,
    )
    assert result["outcome"] == "refused"
    assert result["state"] == "local_only_unsaved"
    assert result["reasoning_chain"] == ["ollama"]


def test_a_fresh_production_bootstrap_still_requires_the_superadmin_save(tmp_path):
    """The prod half: same key in the environment, chain stays local-only."""
    result = _run(
        tmp_path,
        """
        bind_app_state()
        bp = load("bp", __PROD__)
        rc = 0
        try:
            bp.main()
        except SystemExit as exc:
            rc = exc.code or 0
        print("RESULT" + json.dumps({"rc": rc, **egress_report()}))
        """.replace("__PROD__", repr(str(_PROD))),
        APP_ENV="production",
        BOOTSTRAP_SUPERADMIN_EMAIL="superadmin@hopefx.test",
        BOOTSTRAP_SUPERADMIN_PASSWORD="Sup3r!AdminPassw0rd-xyz",  # pragma: allowlist secret
    )
    assert result["rc"] == 0
    assert result["state"] == "local_only_unsaved"
    assert result["reasoning_chain"] == ["ollama"]
    assert "anthropic" in result["providers"], "the key is set; only the policy is withholding it"


@pytest.mark.parametrize(
    "path",
    [
        "scripts/bootstrap_env.py",
        "scripts/bootstrap_prod.py",
        "deployments/gen_env.sh",
        "deployments/vps_bootstrap.sh",
    ],
)
def test_no_production_generator_writes_the_egress_policy(path):
    """Static half: no production script names the policy key or the seed."""
    text = (_ROOT / path).read_text(encoding="utf-8")
    for forbidden in ("superadmin_platform_config", "llm_local_only", "seed_ai_egress_policy"):
        assert forbidden not in text, f"{path} mentions {forbidden!r}; production egress is a superadmin decision"


def test_bootstrap_runs_the_seed(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("bd_static", _DEV)
    boot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(boot)

    seen: list[str] = []
    monkeypatch.setattr(boot, "_generate_env", lambda: False)
    monkeypatch.setattr(boot, "install_git_hooks", lambda verbose=True: True)
    monkeypatch.setattr(boot, "build_frontend", lambda verbose=True: True)
    for name in ("_seed_superadmin", "_seed_admin", "_seed_trader"):
        monkeypatch.setattr(boot, name, lambda: "x")
    monkeypatch.setattr(boot, "seed_ai_egress_policy", lambda verbose=True: seen.append("seeded") or "seeded")
    boot.bootstrap(verbose=False)
    assert seen == ["seeded"]
