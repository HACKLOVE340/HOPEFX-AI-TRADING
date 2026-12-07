"""Behaviour of deployments/runtime_verify.py: it must REFUSE what it cannot prove."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from deployments import runtime_verify as rv


def _status(ev: rv.Evidence) -> dict[str, str]:
    return {c.name: c.status for c in ev.checks}


GOOD_CONTAINER = {
    "name": "api",
    "securityContext": {
        "readOnlyRootFilesystem": True,
        "runAsNonRoot": True,
        "runAsUser": 10001,
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"]},
    },
    "resources": {
        "requests": {"cpu": "1", "memory": "1Gi"},
        "limits": {"cpu": "2", "memory": "2Gi"},
    },
    "env": [{"name": "HOPEFX_OPERATIVE_ACTION_JOURNAL", "value": "/var/lib/hopefx/journal.jsonl"}],
    "volumeMounts": [{"name": "state", "mountPath": "/var/lib/hopefx"}],
    "livenessProbe": {"httpGet": {"path": "/h", "port": 8000}},
    "readinessProbe": {"httpGet": {"path": "/h", "port": 8000}},
}


def _deployment(container, **spec_extra):
    spec = {
        "revisionHistoryLimit": 3,
        "strategy": {"type": "RollingUpdate"},
        "template": {
            "spec": {
                "securityContext": {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [container],
            }
        },
    }
    spec.update(spec_extra)
    return {"kind": "Deployment", "metadata": {"name": "web"}, "spec": spec}


def _write_yaml(tmp_path: Path, *docs, name: str = "m.yaml") -> Path:
    import yaml

    p = tmp_path / name
    p.write_text(yaml.safe_dump_all(list(docs)), encoding="utf-8")
    return p


def test_k8s_good_deployment_passes(tmp_path):
    ev = rv.Evidence()
    rv.verify_kubernetes(_write_yaml(tmp_path, _deployment(GOOD_CONTAINER)), ev)
    assert ev.checks and not ev.failed


def test_k8s_weak_deployment_is_refused_check_by_check(tmp_path):
    weak = {
        "name": "api",
        "securityContext": {"runAsNonRoot": True, "runAsUser": 0},
        "volumeMounts": [{"mountPath": "/data", "readOnly": False}],
    }
    doc = _deployment(weak, revisionHistoryLimit=1, strategy={})
    ev = rv.Evidence()
    rv.verify_kubernetes(_write_yaml(tmp_path, doc), ev)
    st = _status(ev)
    assert st["k8s:web:rollback-history"] == "REFUSED"
    assert st["k8s:web:rollback-strategy"] == "REFUSED"
    assert st["k8s:web:api:read-only-root"] == "REFUSED"
    assert st["k8s:web:api:non-root"] == "REFUSED"  # uid 0 is not non-root
    assert st["k8s:web:api:capabilities"] == "REFUSED"
    assert st["k8s:web:api:no-new-privileges"] == "REFUSED"
    assert st["k8s:web:api:resources"] == "REFUSED"
    assert st["k8s:web:api:health"] == "REFUSED"
    assert st["k8s:web:api:mount-intent"] == "REFUSED"
    assert ev.failed


def test_k8s_deployment_without_containers_is_refused_and_other_kinds_ignored(tmp_path):
    doc = _deployment(GOOD_CONTAINER)
    doc["spec"]["template"]["spec"]["containers"] = []
    ev = rv.Evidence()
    rv.verify_kubernetes(_write_yaml(tmp_path, doc, {"kind": "Service", "metadata": {"name": "s"}}), ev)
    assert _status(ev)["k8s:web:containers"] == "REFUSED"
    assert not any(n.startswith("k8s:s") for n in _status(ev))


NET_OK = [
    {
        "kind": "NetworkPolicy",
        "metadata": {"name": "default-deny-all"},
        "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
    },
    {
        "kind": "NetworkPolicy",
        "metadata": {"name": "allow-api-egress"},
        "spec": {"policyTypes": ["Egress"], "egress": [{"ports": [{"port": 443}, {"port": 53}]}]},
    },
]


def test_network_policy_complete_passes(tmp_path):
    ev = rv.Evidence()
    rv.verify_network_policy(_write_yaml(tmp_path, *NET_OK), ev)
    assert not ev.failed


def test_network_policy_missing_default_deny_and_unbounded_ports_refused(tmp_path):
    docs = [NET_OK[1] | {"spec": {"policyTypes": ["Egress"], "egress": [{"ports": [{"port": 8080}]}]}}]
    ev = rv.Evidence()
    rv.verify_network_policy(_write_yaml(tmp_path, *docs), ev)
    st = _status(ev)
    assert st["network-policy:default-deny"] == "REFUSED"
    assert st["network-policy:bounded-egress-ports"] == "REFUSED"


def test_network_policy_without_api_egress_is_refused(tmp_path):
    ev = rv.Evidence()
    rv.verify_network_policy(_write_yaml(tmp_path, NET_OK[0]), ev)
    assert _status(ev)["network-policy:api-egress"] == "REFUSED"
    assert "network-policy:bounded-egress-ports" not in _status(ev)


GOOD_SCRIPT = """
DEPLOY_COMMIT=$(git rev-parse HEAD)
wait_for_health() { :; }
rollback_known_good() {
  cp known-good/image-digests.tsv x
  docker compose up --no-build
  wait_for_health
}
main() { :; }
"""


def test_rollback_script_with_all_markers_passes(tmp_path):
    p = tmp_path / "deploy.sh"
    p.write_text(GOOD_SCRIPT, encoding="utf-8")
    ev = rv.Evidence()
    rv.verify_rollback(p, ev)
    assert not ev.failed
    assert _status(ev)["rollback:health-after-restore"] == "PASS"


def test_rollback_script_missing_markers_is_refused(tmp_path):
    p = tmp_path / "deploy.sh"
    p.write_text("docker compose up --build\n", encoding="utf-8")
    ev = rv.Evidence()
    rv.verify_rollback(p, ev)
    st = _status(ev)
    assert {st[f"rollback:{m}"] for m in ("identity", "health", "known_good", "no_rebuild", "rollback")} == {"REFUSED"}


def test_rollback_without_health_check_after_restore_is_refused(tmp_path):
    p = tmp_path / "deploy.sh"
    p.write_text(GOOD_SCRIPT.replace("  wait_for_health\n}", "  true\n}"), encoding="utf-8")
    ev = rv.Evidence()
    rv.verify_rollback(p, ev)
    assert _status(ev)["rollback:health-after-restore"] == "REFUSED"


def test_rollback_unreadable_script_is_refused(tmp_path):
    ev = rv.Evidence()
    rv.verify_rollback(tmp_path / "missing.sh", ev)
    assert ev.failed and "cannot read" in ev.checks[0].detail


def _run_factory(responses):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(returncode=r[0], stdout=r[1], stderr="")

    return run, calls


def test_runtime_docker_missing_is_refusal_not_pass(monkeypatch, tmp_path):
    run, _ = _run_factory([FileNotFoundError("docker")])
    monkeypatch.setattr(subprocess, "run", run)
    ev = rv.Evidence()
    rv.verify_runtime_containers(tmp_path / "c.yml", ev)
    assert _status(ev) == {"runtime:docker": "REFUSED"}


@pytest.mark.parametrize(
    "responses,name",
    [
        ([(1, "")], "runtime:containers"),
        ([(0, "  \n")], "runtime:containers"),
        ([(0, "abc\n"), (1, "")], "runtime:inspect"),
        ([(0, "abc\n"), (0, "{not json")], "runtime:inspect-json"),
    ],
)
def test_runtime_failures_are_refusals(monkeypatch, tmp_path, responses, name):
    run, _ = _run_factory(list(responses))
    monkeypatch.setattr(subprocess, "run", run)
    ev = rv.Evidence()
    rv.verify_runtime_containers(tmp_path / "c.yml", ev)
    assert _status(ev) == {name: "REFUSED"}


def test_runtime_inspect_judges_each_container(monkeypatch, tmp_path):
    good = {
        "Name": "/good",
        "Config": {"User": "1000"},
        "HostConfig": {"ReadonlyRootfs": True, "SecurityOpt": ["no-new-privileges:true"], "CapDrop": ["ALL"]},
    }
    bad = {
        "Name": "/bad",
        "Config": {"User": ""},
        "HostConfig": {"ReadonlyRootfs": False, "CapAdd": ["SYS_ADMIN"], "CapDrop": []},
    }
    run, calls = _run_factory([(0, "a b\n"), (0, json.dumps([good, bad]))])
    monkeypatch.setattr(subprocess, "run", run)
    ev = rv.Evidence()
    rv.verify_runtime_containers(tmp_path / "c.yml", ev)
    st = _status(ev)
    assert calls[1][:3] == ["docker", "inspect", "a"]
    assert all(v == "PASS" for k, v in st.items() if k.startswith("runtime:good:"))
    assert all(v != "PASS" for k, v in st.items() if k.startswith("runtime:bad:"))
    assert len([k for k in st if k.startswith("runtime:bad:")]) == 4


def test_main_without_inputs_refuses_with_exit_2(capsys):
    assert rv.main([]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "REFUSED" and out["checks"][0]["name"] == "inputs"


def test_main_writes_audit_document_and_exits_2_on_refusal(tmp_path, capsys):
    script = tmp_path / "deploy.sh"
    script.write_text(GOOD_SCRIPT, encoding="utf-8")
    net = _write_yaml(tmp_path, NET_OK[0])  # no api egress -> refusal
    out_path = tmp_path / "sub" / "evidence.json"
    code = rv.main(["--deploy-script", str(script), "--network-policy", str(net), "--output", str(out_path)])
    assert code == 2
    doc = json.loads(out_path.read_text(encoding="utf-8"))
    assert doc["schema"] == "hopefx.runtime-preflight.v1"
    assert doc["summary"]["refused"] >= 1 and doc["inputs"]["deploy_script"] == str(script)
    assert json.loads(capsys.readouterr().out)["status"] == "REFUSED"


def test_main_exit_0_when_everything_passes(tmp_path, capsys):
    script = tmp_path / "deploy.sh"
    script.write_text(GOOD_SCRIPT, encoding="utf-8")
    net = _write_yaml(tmp_path, *NET_OK)
    k8s = _write_yaml(tmp_path, _deployment(GOOD_CONTAINER), name="k.yaml")
    assert rv.main(["--deploy-script", str(script), "--network-policy", str(net), "--k8s", str(k8s)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "PASS"


def test_main_runtime_flag_inspects_each_compose_file(monkeypatch, tmp_path, capsys):
    seen = []
    monkeypatch.setattr(rv, "verify_compose", lambda *a, **k: None)
    monkeypatch.setattr(rv, "verify_runtime_containers", lambda c, e: (seen.append(c), e.add("runtime:x", True, "ok")))
    c = tmp_path / "compose.yml"
    c.write_text("services: {}\n", encoding="utf-8")
    assert rv.main(["--compose", str(c), "--runtime"]) == 0
    assert seen == [c]


@pytest.mark.parametrize(
    "value,mounts,ok,fragment",
    [
        (None, ["/var/lib/hopefx"], False, "is unset"),
        ("data/j.jsonl", ["/data"], False, "relative"),
        ("/data/j.jsonl", ["/tmp"], False, "not under a writable state mount"),
        ("/var/lib/hopefx/j.jsonl", ["/var/lib/hopefx"], True, "on a writable state mount"),
    ],
)
def test_journal_detail_requires_an_absolute_path_on_a_writable_mount(value, mounts, ok, fragment):
    passed, detail = rv._journal_detail(value, mounts)
    assert passed is ok and fragment in detail


def test_helpers_read_env_in_both_shapes_and_judge_mount_prefixes():
    assert rv._env_value({"A": 1}, "A") == "1" and rv._env_value({"A": 1}, "B") is None
    assert rv._env_value(["A=x", "B"], "A") == "x" and rv._env_value(["B"], "B") is None
    assert rv._env_value("junk", "A") is None
    assert rv._under("/state/j", "/state/") and not rv._under("/statement/j", "/state")
    assert not rv._under("/state/j", "")
    assert rv._runs_api(None) and rv._runs_api(["python", "app.py"]) and not rv._runs_api(["sleep", "9"])


def test_k8s_api_container_without_journal_env_is_refused(tmp_path):
    bare = {k: v for k, v in GOOD_CONTAINER.items() if k not in ("env", "volumeMounts")}
    ev = rv.Evidence()
    rv.verify_kubernetes(_write_yaml(tmp_path, _deployment(bare)), ev)
    assert _status(ev)["k8s:web:api:operative-journal-writable"] == "REFUSED"


def test_unparseable_manifest_is_a_refusal_not_an_empty_pass(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("a: [unclosed\n", encoding="utf-8")
    ev = rv.Evidence()
    rv.verify_kubernetes(p, ev)
    assert ev.failed and ev.checks[0].name.startswith("parse:")
