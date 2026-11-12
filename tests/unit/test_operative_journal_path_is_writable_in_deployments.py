# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_operative_journal_path_is_writable_in_deployments.py
====================================================================
The operative action journal defaults to ``data/operative_actions.sqlite3``
(relative to ``/app``). The API containers run with a read-only root
filesystem, and only ``/app/state`` (a named volume) and ``/tmp`` are writable,
so the default path could never be created there: the journal failed to
install and every device action was refused.

Every manifest that runs the API on a read-only root must point
``HOPEFX_OPERATIVE_ACTION_JOURNAL`` under a writable state mount, and
``deployments/runtime_verify.py`` refuses a manifest that does not.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from deployments.runtime_verify import Evidence, verify_compose, verify_kubernetes

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
HOSTINGER = ROOT / "deployments" / "docker-compose.hostinger.yml"
K8S = ROOT / "deployments" / "k8s" / "deployment.yaml"
VAR = "HOPEFX_OPERATIVE_ACTION_JOURNAL"


def _journal_checks(evidence: Evidence) -> list:
    return [c for c in evidence.checks if c.name.endswith(":operative-journal-writable")]


def test_compose_api_points_the_journal_at_the_state_volume():
    app = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["app"]
    path = app["environment"].get(VAR)
    assert path, f"{VAR} must be set on the read-only API service"
    assert str(path).startswith("/app/state/"), path
    assert any(str(v).endswith(":/app/state") for v in app["volumes"])


def test_hostinger_api_points_the_journal_at_the_state_volume():
    app = yaml.safe_load(HOSTINGER.read_text(encoding="utf-8"))["services"]["app"]
    path = app["environment"].get(VAR)
    assert path and str(path).startswith("/app/state/"), path


def test_k8s_api_points_the_journal_at_a_writable_mount():
    docs = [d for d in yaml.safe_load_all(K8S.read_text(encoding="utf-8")) if d]
    deployment = next(d for d in docs if d.get("kind") == "Deployment")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in container.get("env", [])}
    assert env.get(VAR, "").startswith("/app/state/"), env


def test_runtime_verify_passes_the_committed_compose_journal_check():
    evidence = Evidence()
    verify_compose(COMPOSE, evidence, ["app"])
    checks = _journal_checks(evidence)
    assert checks, "runtime_verify must check the operative journal path for the API service"
    assert all(c.status == "PASS" for c in checks), checks


def test_runtime_verify_refuses_compose_without_the_journal_variable(tmp_path):
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    broken = copy.deepcopy(compose)
    broken["services"]["app"]["environment"].pop(VAR, None)
    path = tmp_path / "compose.yml"
    path.write_text(yaml.safe_dump(broken), encoding="utf-8")

    evidence = Evidence()
    verify_compose(path, evidence, ["app"])
    checks = _journal_checks(evidence)
    assert checks and checks[0].status == "REFUSED", checks


def test_runtime_verify_refuses_compose_with_a_journal_off_the_writable_mount(tmp_path):
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    broken = copy.deepcopy(compose)
    broken["services"]["app"]["environment"][VAR] = "data/operative_actions.sqlite3"
    path = tmp_path / "compose.yml"
    path.write_text(yaml.safe_dump(broken), encoding="utf-8")

    evidence = Evidence()
    verify_compose(path, evidence, ["app"])
    checks = _journal_checks(evidence)
    assert checks and checks[0].status == "REFUSED", checks


def test_runtime_verify_checks_the_k8s_journal_path(tmp_path):
    evidence = Evidence()
    verify_kubernetes(K8S, evidence)
    checks = _journal_checks(evidence)
    assert checks and all(c.status == "PASS" for c in checks), checks

    docs = [d for d in yaml.safe_load_all(K8S.read_text(encoding="utf-8")) if d]
    for doc in docs:
        if doc.get("kind") == "Deployment":
            for container in doc["spec"]["template"]["spec"]["containers"]:
                container["env"] = [e for e in container.get("env", []) if e["name"] != VAR]
    path = tmp_path / "k8s.yaml"
    path.write_text(yaml.safe_dump_all(docs), encoding="utf-8")
    evidence = Evidence()
    verify_kubernetes(path, evidence)
    checks = _journal_checks(evidence)
    assert checks and checks[0].status == "REFUSED", checks


def test_worker_services_with_their_own_command_are_not_held_to_the_api_rule():
    """trading / celery run their own commands and never build the operative runtime."""
    evidence = Evidence()
    verify_compose(COMPOSE, evidence, ["trading", "celery-worker", "celery-beat"])
    assert not _journal_checks(evidence)


def test_journal_check_reads_list_environment_and_long_form_volumes():
    from deployments.runtime_verify import _compose_operative_journal

    base = {"read_only": True, "volumes": [{"type": "volume", "source": "s", "target": "/app/state"}]}
    ok = dict(base, environment=[f"{VAR}=/app/state/j.sqlite3"])
    evidence = Evidence()
    _compose_operative_journal("api", ok, evidence)
    assert [c.status for c in _journal_checks(evidence)] == ["PASS"]

    relative = dict(base, environment=[f"{VAR}=state/j.sqlite3"])
    read_only_mount = {"read_only": True, "volumes": ["s:/app/state:ro"], "environment": {VAR: "/app/state/j"}}
    command_api = dict(read_only_mount, command=["uvicorn", "api.server:app"])
    for config in (relative, read_only_mount, command_api):
        evidence = Evidence()
        _compose_operative_journal("api", config, evidence)
        assert [c.status for c in _journal_checks(evidence)] == ["REFUSED"], config

    writable_root = {"read_only": False, "environment": {}}
    evidence = Evidence()
    _compose_operative_journal("api", writable_root, evidence)
    assert not _journal_checks(evidence), "a writable root can create data/ itself"
