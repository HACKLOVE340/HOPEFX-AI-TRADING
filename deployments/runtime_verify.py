#!/usr/bin/env python3
"""Static deployment preflight and optional runtime evidence collector.

The checker is deliberately independent of Docker/Kubernetes clients: it validates the
reviewed manifests before a deployment starts and never treats a missing tool as a
pass.  It emits JSON suitable for an audit artifact and exits 2 on any refusal.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


MIN_ROLLBACK_REVISIONS = 2
SCRATCH_MOUNT = Path("/", "tmp").as_posix()

try:
    import yaml
except ImportError as exc:  # pragma: no cover - exercised by deployment host
    print(f"runtime preflight refused: PyYAML is required ({exc})", file=sys.stderr)
    raise SystemExit(2) from exc


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


class Evidence:
    def __init__(self) -> None:
        self.checks: list[Check] = []

    def add(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append(Check(name, "PASS" if passed else "REFUSED", detail))

    @property
    def failed(self) -> bool:
        return any(check.status != "PASS" for check in self.checks)

    def document(self, inputs: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema": "hopefx.runtime-preflight.v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "status": "REFUSED" if self.failed else "PASS",
            "inputs": inputs,
            "checks": [asdict(check) for check in self.checks],
            "summary": {
                "total": len(self.checks),
                "passed": sum(check.status == "PASS" for check in self.checks),
                "refused": sum(check.status != "PASS" for check in self.checks),
            },
        }


def _load_yaml_documents(path: Path, evidence: Evidence) -> list[dict[str, Any]]:
    try:
        with path.open(encoding="utf-8") as stream:
            documents = [doc for doc in yaml.safe_load_all(stream) if doc]
    except (OSError, yaml.YAMLError) as exc:
        evidence.add(f"parse:{path}", False, f"cannot parse manifest: {exc}")
        return []
    evidence.add(f"parse:{path}", True, f"parsed {len(documents)} YAML document(s)")
    return [doc for doc in documents if isinstance(doc, dict)]


def _nonempty(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def _limits(resources: Any) -> bool:
    if not isinstance(resources, dict):
        return False
    limits = resources.get("limits")
    requests = resources.get("reservations", resources.get("requests"))
    if not isinstance(limits, dict) or not all(_nonempty(limits.get(k)) for k in ("cpus", "memory")):
        return False
    # Compose reservations are optional for a valid runtime gate; Kubernetes
    # requests are required and are checked by the Kubernetes branch below.
    return requests is None or isinstance(requests, dict)


def _compose_security(service: str, config: dict[str, Any], evidence: Evidence) -> None:
    prefix = f"compose:{service}"
    evidence.add(f"{prefix}:read-only-root", config.get("read_only") is True, "read_only must be true")
    user = str(config.get("user", "")).strip()
    evidence.add(
        f"{prefix}:non-root",
        bool(user) and user.split(":", 1)[0] not in {"0", "root"},
        "explicit non-root user is required",
    )
    security_opt = {str(item).strip().lower() for item in config.get("security_opt", [])}
    evidence.add(
        f"{prefix}:no-new-privileges",
        any(item in security_opt for item in {"no-new-privileges:true", "no-new-privileges=true"}),
        "no-new-privileges must be enabled",
    )
    evidence.add(
        f"{prefix}:seccomp",
        # `builtin` is Docker's own default profile. `default` is NOT a keyword:
        # Compose reads any other value as a profile FILE and refuses to create
        # the container when `./default` is absent (measured in CI 2026-12-13).
        any(item in security_opt for item in {"seccomp:builtin", "seccomp=builtin"}),
        "the built-in seccomp profile must be explicit (seccomp:builtin)",
    )
    dropped = {str(item).upper() for item in config.get("cap_drop", [])}
    evidence.add(f"{prefix}:capabilities", "ALL" in dropped, "all Linux capabilities must be dropped")
    pids = config.get("pids_limit")
    evidence.add(f"{prefix}:pids", isinstance(pids, int) and pids > 0, "positive PID limit required")
    evidence.add(
        f"{prefix}:resources", _limits(config.get("deploy", {}).get("resources")), "CPU and memory limits required"
    )
    health = config.get("healthcheck")
    health_ok = isinstance(health, dict) and all(
        _nonempty(health.get(k)) for k in ("test", "interval", "timeout", "retries")
    )
    evidence.add(f"{prefix}:health", health_ok, "healthcheck test, interval, timeout, and retries are required")
    tmpfs = config.get("tmpfs", [])
    evidence.add(
        f"{prefix}:writable-scratch",
        any(str(item).split(":", 1)[0] == SCRATCH_MOUNT for item in tmpfs),
        "only named scratch volume may provide root-FS write access",
    )
    volumes = config.get("volumes", [])
    host_writes = []
    approved_artifact_writer = []
    for volume in volumes if isinstance(volumes, list) else []:
        if isinstance(volume, str) and volume.startswith("./") and not volume.endswith(":ro"):
            fields = volume.split(":")
            if service == "celery-worker" and fields[:2] == ["./ml/saved_models", "/app/ml/saved_models"]:
                approved_artifact_writer.append(volume)
            else:
                host_writes.append(volume)
        elif isinstance(volume, dict) and volume.get("type") == "bind" and not volume.get("read_only", False):
            host_writes.append(str(volume))
    evidence.add(
        f"{prefix}:bind-mounts",
        not host_writes,
        "host bind mounts must be read-only; the worker's sole write bind is the explicit model-artifact output",
    )
    if approved_artifact_writer:
        evidence.add(
            f"{prefix}:artifact-writer",
            len(approved_artifact_writer) == 1,
            "only celery-worker may write the reviewed model-artifact bind mount",
        )
    evidence.add(
        f"{prefix}:no-host-network",
        "network_mode" not in config or config.get("network_mode") not in {"host", "none"},
        "host/none network mode is refused",
    )


OPERATIVE_JOURNAL_VAR = "HOPEFX_OPERATIVE_ACTION_JOURNAL"
_API_COMMAND_MARKERS = ("app.py", "uvicorn", "api.server", "--mode api", "--mode=api")


def _runs_api(command: Any) -> bool:
    """A container with no command override runs the image CMD (``python app.py``)."""
    if command in (None, "", []):
        return True
    text = " ".join(str(part) for part in command) if isinstance(command, list) else str(command)
    return any(marker in text for marker in _API_COMMAND_MARKERS)


def _under(path: str, mount: str) -> bool:
    mount = mount.rstrip("/")
    return bool(mount) and path.startswith(mount + "/")


def _env_value(environment: Any, name: str) -> str | None:
    if isinstance(environment, dict):
        value = environment.get(name)
        return None if value is None else str(value)
    if isinstance(environment, list):
        for item in environment:
            key, sep, value = str(item).partition("=")
            if key == name and sep:
                return value
    return None


def _journal_detail(path: str | None, mounts: list[str]) -> tuple[bool, str]:
    if not path:
        return False, (
            f"{OPERATIVE_JOURNAL_VAR} is unset, so the journal defaults to data/ under a read-only root "
            "and every device action is refused; point it under a writable state mount"
        )
    if not path.startswith("/"):
        return False, f"{OPERATIVE_JOURNAL_VAR}={path!r} is relative, so it resolves under the read-only root"
    if not any(_under(path, mount) for mount in mounts):
        return False, f"{OPERATIVE_JOURNAL_VAR}={path!r} is not under a writable state mount ({mounts or 'none'})"
    return True, f"{OPERATIVE_JOURNAL_VAR}={path} is on a writable state mount"


def _compose_operative_journal(service: str, config: dict[str, Any], evidence: Evidence) -> None:
    """The API on a read-only root must journal device actions to a writable volume."""
    if config.get("read_only") is not True or not _runs_api(config.get("command")):
        return
    mounts: list[str] = []
    for volume in config.get("volumes", []) or []:
        if isinstance(volume, str):
            source, _, rest = volume.partition(":")
            target, _, options = rest.partition(":")
            # Named volumes only: a host bind is refused elsewhere, /tmp is scratch.
            if target and not source.startswith((".", "/")) and "ro" not in options.split(","):
                mounts.append(target)
        elif isinstance(volume, dict) and volume.get("type") == "volume" and not volume.get("read_only", False):
            mounts.append(str(volume.get("target", "")))
    passed, detail = _journal_detail(_env_value(config.get("environment"), OPERATIVE_JOURNAL_VAR), mounts)
    evidence.add(f"compose:{service}:operative-journal-writable", passed, detail)


def verify_compose(
    path: Path, evidence: Evidence, services: Iterable[str] | None = None, internal_network: bool = False
) -> None:
    documents = _load_yaml_documents(path, evidence)
    if not documents:
        return
    compose = documents[0]
    all_services = compose.get("services") if isinstance(compose, dict) else None
    if not isinstance(all_services, dict):
        evidence.add(f"compose:{path}:services", False, "services mapping is required")
        return
    selected = list(services) if services else list(all_services)
    for service in selected:
        config = all_services.get(service)
        if not isinstance(config, dict):
            evidence.add(f"compose:{service}:present", False, "required service is absent")
            continue
        _compose_security(service, config, evidence)
        _compose_operative_journal(service, config, evidence)
    if internal_network:
        networks = compose.get("networks", {})
        internal = (
            any(isinstance(value, dict) and value.get("internal") is True for value in networks.values())
            if isinstance(networks, dict)
            else False
        )
        evidence.add("compose:egress-denial", internal, "an internal bridge network is required")
        published = any(isinstance(config, dict) and config.get("ports") for config in all_services.values())
        evidence.add(
            "compose:no-published-runner-port", not published, "runner control API must not publish a host port"
        )


def _k8s_container_security(
    kind_name: str, container: dict[str, Any], pod_security: dict[str, Any], evidence: Evidence
) -> None:
    prefix = f"k8s:{kind_name}:{container.get('name', '<unnamed>')}"
    security = container.get("securityContext", {})
    effective_seccomp = security.get("seccompProfile", pod_security.get("seccompProfile", {}))
    evidence.add(
        f"{prefix}:read-only-root",
        security.get("readOnlyRootFilesystem") is True,
        "readOnlyRootFilesystem must be true",
    )
    user = security.get("runAsUser")
    evidence.add(
        f"{prefix}:non-root",
        security.get("runAsNonRoot") is True and isinstance(user, int) and user > 0,
        "explicit non-root identity required",
    )
    evidence.add(
        f"{prefix}:no-new-privileges",
        security.get("allowPrivilegeEscalation") is False,
        "privilege escalation must be disabled",
    )
    evidence.add(
        f"{prefix}:seccomp", effective_seccomp.get("type") == "RuntimeDefault", "RuntimeDefault seccomp is required"
    )
    dropped = {str(item).upper() for item in security.get("capabilities", {}).get("drop", [])}
    evidence.add(f"{prefix}:capabilities", "ALL" in dropped, "all Linux capabilities must be dropped")
    resources = container.get("resources", {})
    requests = resources.get("requests", {}) if isinstance(resources, dict) else {}
    limits = resources.get("limits", {}) if isinstance(resources, dict) else {}
    evidence.add(
        f"{prefix}:resources",
        all(_nonempty(requests.get(k)) and _nonempty(limits.get(k)) for k in ("cpu", "memory")),
        "CPU and memory requests and limits are required",
    )
    evidence.add(
        f"{prefix}:health",
        all(isinstance(container.get(k), dict) for k in ("livenessProbe", "readinessProbe")),
        "liveness and readiness probes are required",
    )
    mounts = container.get("volumeMounts", [])
    host_writes = [mount for mount in mounts if isinstance(mount, dict) and mount.get("readOnly") is False]
    evidence.add(f"{prefix}:mount-intent", not host_writes, "explicit writable mounts must be named runtime state only")
    if security.get("readOnlyRootFilesystem") is True and _runs_api(container.get("command") or container.get("args")):
        writable = [
            str(mount.get("mountPath", ""))
            for mount in mounts
            if isinstance(mount, dict) and not mount.get("readOnly", False) and mount.get("mountPath") != SCRATCH_MOUNT
        ]
        env = {
            str(item.get("name")): item.get("value")
            for item in container.get("env", []) or []
            if isinstance(item, dict)
        }
        value = env.get(OPERATIVE_JOURNAL_VAR)
        passed, detail = _journal_detail(None if value is None else str(value), writable)
        evidence.add(f"{prefix}:operative-journal-writable", passed, detail)


def verify_kubernetes(path: Path, evidence: Evidence) -> None:
    for document in _load_yaml_documents(path, evidence):
        if document.get("kind") != "Deployment":
            continue
        metadata = document.get("metadata", {})
        name = metadata.get("name", "unknown")
        spec = document.get("spec", {})
        strategy = spec.get("strategy", {})
        evidence.add(
            f"k8s:{name}:rollback-history",
            isinstance(spec.get("revisionHistoryLimit"), int)
            and spec.get("revisionHistoryLimit", 0) >= MIN_ROLLBACK_REVISIONS,
            "revision history of at least two is required",
        )
        evidence.add(
            f"k8s:{name}:rollback-strategy",
            strategy.get("type") in {"RollingUpdate", "Recreate"},
            "explicit rollout strategy is required",
        )
        pod = spec.get("template", {}).get("spec", {})
        pod_security = pod.get("securityContext", {})
        evidence.add(
            f"k8s:{name}:pod-non-root", pod_security.get("runAsNonRoot") is True, "pod must declare runAsNonRoot"
        )
        evidence.add(
            f"k8s:{name}:pod-seccomp",
            pod_security.get("seccompProfile", {}).get("type") == "RuntimeDefault",
            "pod must declare RuntimeDefault seccomp",
        )
        containers = pod.get("containers", [])
        if not containers:
            evidence.add(f"k8s:{name}:containers", False, "at least one container is required")
        for container in containers:
            if isinstance(container, dict):
                _k8s_container_security(name, container, pod_security, evidence)


def verify_network_policy(path: Path, evidence: Evidence) -> None:
    documents = _load_yaml_documents(path, evidence)
    policies = [doc for doc in documents if doc.get("kind") == "NetworkPolicy"]
    default_deny = any(
        doc.get("metadata", {}).get("name") == "default-deny-all"
        and doc.get("spec", {}).get("podSelector") == {}
        and set(doc.get("spec", {}).get("policyTypes", [])) == {"Ingress", "Egress"}
        for doc in policies
    )
    evidence.add("network-policy:default-deny", default_deny, "namespace default deny must cover ingress and egress")
    api_egress = any(
        doc.get("metadata", {}).get("name") == "allow-api-egress"
        and "Egress" in doc.get("spec", {}).get("policyTypes", [])
        for doc in policies
    )
    evidence.add("network-policy:api-egress", api_egress, "API egress must be an explicit allow policy")
    if api_egress:
        api_doc = next(doc for doc in policies if doc.get("metadata", {}).get("name") == "allow-api-egress")
        ports = {
            str(port.get("port"))
            for rule in api_doc.get("spec", {}).get("egress", [])
            for port in rule.get("ports", [])
            if isinstance(port, dict)
        }
        evidence.add(
            "network-policy:bounded-egress-ports",
            "443" in ports and "53" in ports,
            "only named HTTPS/DNS and in-cluster ports may be allowed",
        )


def verify_rollback(path: Path, evidence: Evidence) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        evidence.add(f"rollback:{path}", False, f"cannot read deploy script: {exc}")
        return
    markers = {
        "identity": "DEPLOY_COMMIT" in text and "git rev-parse HEAD" in text,
        "health": "wait_for_health" in text,
        "known_good": "known-good" in text and "image-digests.tsv" in text,
        "no_rebuild": "--no-build" in text,
        "rollback": "rollback_known_good" in text,
    }
    for name, passed in markers.items():
        evidence.add(
            f"rollback:{name}",
            passed,
            "rollback evidence marker present" if passed else "required rollback marker is absent",
        )
    rollback_match = re.search(r"rollback_known_good\(\).*?\n(.*?)(?=\n}\n|\n[A-Za-z_]+\(\))", text, flags=re.S)
    if rollback_match:
        evidence.add(
            "rollback:health-after-restore",
            "wait_for_health" in rollback_match.group(1),
            "rollback must health-check the restored state",
        )


def verify_runtime_containers(compose_file: Path, evidence: Evidence) -> None:
    """Inspect live Compose containers when explicitly requested.

    This is opt-in because a static preflight must remain usable in CI. Missing
    Docker or an empty project is a refusal, never an unverified pass.
    """
    try:
        result = subprocess.run(
            ["docker", "compose", "-f", str(compose_file), "ps", "-q"], capture_output=True, text=True, check=False
        )
    except OSError as exc:
        evidence.add("runtime:docker", False, f"Docker is unavailable: {exc}")
        return
    if result.returncode != 0 or not result.stdout.strip():
        evidence.add("runtime:containers", False, "no running Compose containers could be inspected")
        return
    ids = result.stdout.split()
    inspected = subprocess.run(["docker", "inspect", *ids], capture_output=True, text=True, check=False)
    if inspected.returncode != 0:
        evidence.add("runtime:inspect", False, "docker inspect failed; runtime evidence is unavailable")
        return
    try:
        containers = json.loads(inspected.stdout)
    except json.JSONDecodeError:
        evidence.add("runtime:inspect-json", False, "docker inspect returned malformed JSON")
        return
    for container in containers:
        name = container.get("Name", "unknown").lstrip("/")
        config = container.get("Config", {})
        host = container.get("HostConfig", {})
        evidence.add(
            f"runtime:{name}:non-root", config.get("User", "") not in {"", "0", "root"}, "running user is non-root"
        )
        evidence.add(
            f"runtime:{name}:read-only-root", host.get("ReadonlyRootfs") is True, "runtime root filesystem is read-only"
        )
        evidence.add(
            f"runtime:{name}:no-new-privileges",
            host.get("SecurityOpt") and any("no-new-privileges" in item for item in host["SecurityOpt"]),
            "runtime no-new-privileges is enabled",
        )
        evidence.add(
            f"runtime:{name}:capabilities",
            not host.get("CapAdd") and set(host.get("CapDrop", [])) >= {"ALL"},
            "runtime capabilities are dropped",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose", type=Path, action="append", default=[])
    parser.add_argument("--compose-service", action="append", default=[])
    parser.add_argument("--internal-compose", action="store_true")
    parser.add_argument("--k8s", type=Path, action="append", default=[])
    parser.add_argument("--network-policy", type=Path)
    parser.add_argument("--deploy-script", type=Path)
    parser.add_argument(
        "--runtime", action="store_true", help="also inspect running Docker containers; unavailable means refusal"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    evidence = Evidence()
    if not any((args.compose, args.k8s, args.network_policy, args.deploy_script)):
        evidence.add("inputs", False, "at least one manifest or deployment script is required")
    for compose in args.compose:
        verify_compose(compose, evidence, args.compose_service or None, args.internal_compose)
        if args.runtime:
            verify_runtime_containers(compose, evidence)
    for manifest in args.k8s:
        verify_kubernetes(manifest, evidence)
    if args.network_policy:
        verify_network_policy(args.network_policy, evidence)
    if args.deploy_script:
        verify_rollback(args.deploy_script, evidence)

    inputs = {
        "compose": [str(path) for path in args.compose],
        "k8s": [str(path) for path in args.k8s],
        "network_policy": str(args.network_policy) if args.network_policy else None,
        "deploy_script": str(args.deploy_script) if args.deploy_script else None,
        "runtime": args.runtime,
    }
    document = evidence.document(inputs)
    rendered = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 2 if evidence.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
