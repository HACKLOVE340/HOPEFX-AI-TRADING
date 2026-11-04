"""Nothing in the data plane is reachable from off the host.

The runner dossier's own conclusion was that the only safe action in *this*
repository is guardrail work: the external job runner has no source, no image
and no contract to review, so wiring it would be guessing. What can be checked
here is the other half of the finding — that the stateful services the app talks
to (Postgres, Redis, Ollama, Sentinel) are not published to every interface.

`docker-compose.sentinel.yml` published all three Sentinel ports on `0.0.0.0`
while `prometheus` and `grafana` in the canonical file were already bound to
`127.0.0.1`. A Sentinel tells any caller which Redis is master; publishing that
on every interface hands a network peer an unauthenticated map to the cache.

These tests are structural, not a substitute for a live isolation test: they read
the committed Compose files and assert the properties that must hold before any
runner integration is reviewed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
CANONICAL = ROOT / "docker-compose.yml"
HOSTINGER = ROOT / "deployments" / "docker-compose.hostinger.yml"
SENTINEL = ROOT / "docker-compose.sentinel.yml"
LOW_LATENCY = ROOT / "docker-compose.lowlatency.yml"

#: Services that hold state and must never answer from off-box.
DATA_SERVICES = re.compile(r"(postgres|redis|ollama|sentinel|^db$)", re.IGNORECASE)

COMPOSES = (CANONICAL, HOSTINGER, SENTINEL)


def _services(path: Path) -> dict:
    if not path.exists():  # an alternate deployment may not ship every file
        pytest.skip(f"{path.name} is not present in this checkout")
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict), f"{path.name} is not a Compose document"
    return parsed.get("services") or {}


def _is_loopback(spec: str) -> bool:
    """A published port spec binds to loopback or it does not."""
    return str(spec).startswith(("127.0.0.1:", "[::1]:"))


@pytest.mark.parametrize("compose_path", COMPOSES, ids=lambda p: p.name)
def test_stateful_services_publish_nothing_to_every_interface(compose_path):
    offenders: list[str] = []
    for name, service in _services(compose_path).items():
        if not DATA_SERVICES.search(name):
            continue
        for spec in service.get("ports") or []:
            if not _is_loopback(str(spec)):
                offenders.append(f"{compose_path.name}:{name} -> {spec}")
    assert not offenders, (
        "these stateful services are published off-host; bind them to 127.0.0.1 "
        f"unless a reviewed deployment needs otherwise: {offenders}"
    )


@pytest.mark.parametrize("compose_path", COMPOSES, ids=lambda p: p.name)
def test_no_service_is_privileged_or_reaches_the_docker_socket(compose_path):
    offenders: list[str] = []
    for name, service in _services(compose_path).items():
        if service.get("privileged"):
            offenders.append(f"{name}: privileged")
        for volume in service.get("volumes") or []:
            source = volume if isinstance(volume, str) else str(volume.get("source", ""))
            if "docker.sock" in source:
                offenders.append(f"{name}: {source}")
    assert not offenders, f"container escape surface in {compose_path.name}: {offenders}"


@pytest.mark.parametrize("compose_path", (CANONICAL, HOSTINGER), ids=lambda p: p.name)
def test_host_networking_is_confined_to_the_low_latency_file(compose_path):
    """`network_mode: host` removes the container boundary; it is a deliberate
    choice in docker-compose.lowlatency.yml and must not leak into a general
    deployment file where nobody is measuring the latency it was bought for."""
    offenders = [name for name, svc in _services(compose_path).items() if svc.get("network_mode") == "host"]
    assert not offenders, f"{compose_path.name} uses host networking for {offenders}"


def test_the_low_latency_exception_is_still_the_only_one():
    services = _services(LOW_LATENCY)
    host_net = [name for name, svc in services.items() if svc.get("network_mode") == "host"]
    assert host_net, (
        "docker-compose.lowlatency.yml no longer uses host networking — if that was "
        "deliberate, delete this test rather than leaving a guard nobody can trip"
    )


# ── the network the data plane sits on ───────────────────────────────────────
#
# An unpublished port stops the world reaching in. It does not stop the other
# containers on the default bridge reaching sideways, which is every service in
# the file. `internal: true` on a dedicated bridge closes that route, and the
# services that need the data plane are explicitly attached to it.


def _canonical() -> dict:
    parsed = yaml.safe_load(CANONICAL.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict), "docker-compose.yml is not a Compose document"
    return parsed


#: Every committed deployment that runs its own Postgres and Redis. Both are
#: pinned, because a second deployment file that skips the boundary is the same
#: defect in a different directory -- and the one nobody reads.
_DATA_PLANE_FILES = (CANONICAL, HOSTINGER)


def _networks_of(service: dict) -> list[str]:
    attached = service.get("networks") or []
    if isinstance(attached, dict):
        return list(attached)
    return list(attached)


@pytest.mark.parametrize("compose_path", _DATA_PLANE_FILES, ids=lambda p: p.name)
def test_the_data_network_is_internal(compose_path):
    if not compose_path.exists():
        pytest.skip(f"{compose_path.name} is not present in this checkout")
    networks = yaml.safe_load(compose_path.read_text(encoding="utf-8")).get("networks") or {}
    assert "data" in networks, (
        "the canonical Compose file has no dedicated data network, so Postgres and Redis share the "
        "default bridge with every web-facing service"
    )
    assert networks["data"].get("internal") is True, (
        "the data network is not `internal: true`, so a container on it can egress and the isolation "
        "is only an unpublished port"
    )


@pytest.mark.parametrize("compose_path", _DATA_PLANE_FILES, ids=lambda p: p.name)
def test_the_stateful_services_sit_only_on_the_data_network(compose_path):
    if not compose_path.exists():
        pytest.skip(f"{compose_path.name} is not present in this checkout")
    services = yaml.safe_load(compose_path.read_text(encoding="utf-8"))["services"]
    for name in ("postgres", "redis"):
        attached = _networks_of(services[name])
        assert attached == ["data"], f"{name} is attached to {attached}; it must sit on `data` alone"


@pytest.mark.parametrize("compose_path", _DATA_PLANE_FILES, ids=lambda p: p.name)
def test_the_services_that_need_the_database_sit_on_both(compose_path):
    """Both, not one: they serve the web surface and they talk to the data plane."""
    if not compose_path.exists():
        pytest.skip(f"{compose_path.name} is not present in this checkout")
    services = yaml.safe_load(compose_path.read_text(encoding="utf-8"))["services"]
    for name in ("app", "trading", "celery-worker", "celery-beat"):
        attached = _networks_of(services[name])
        assert set(attached) == {"default", "data"}, f"{name} is attached to {attached}"


@pytest.mark.parametrize("compose_path", _DATA_PLANE_FILES, ids=lambda p: p.name)
def test_no_service_that_serves_the_web_reaches_the_data_plane(compose_path):
    """A web-facing service on `data` would be a route around the boundary."""
    if not compose_path.exists():
        pytest.skip(f"{compose_path.name} is not present in this checkout")
    services = yaml.safe_load(compose_path.read_text(encoding="utf-8"))["services"]
    for name in ("nginx", "prometheus", "grafana", "alertmanager"):
        if name not in services:
            continue
        assert "data" not in _networks_of(services[name]), f"{name} must not be attached to `data`"
