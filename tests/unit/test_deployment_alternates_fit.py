"""The deployment artifacts that once sat outside every supported path must now fit it.

MASTER_OUTSTANDING §A21 item 1 (owner decision: "make them work on a supported
path"). Docker is not available in the sandbox, so these checks are static: they
prove that every build context, Dockerfile, COPY source, bind mount, entrypoint
target and port binding named by the artifacts exists and is safe, rather than
proving that an image builds. The image build itself is still unexecuted here.
"""

from __future__ import annotations

import glob
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
COMPOSE_FILES = [REPO / "docker" / "docker-compose.yml", REPO / "deployment" / "docker-compose.yml"]
DOCKERFILES = [REPO / "docker" / "Dockerfile", REPO / "deployment" / "Dockerfile"]


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# ── compose files ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("compose", COMPOSE_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_every_build_context_and_dockerfile_exists(compose: Path):
    for name, svc in _load(compose)["services"].items():
        build = svc.get("build")
        if not build:
            continue
        if isinstance(build, str):
            build = {"context": build}
        context = (compose.parent / build.get("context", ".")).resolve()
        assert context.is_dir(), f"{name}: build context {context} does not exist"
        dockerfile = context / build.get("dockerfile", "Dockerfile")
        assert dockerfile.is_file(), f"{name}: Dockerfile {dockerfile} does not exist"


@pytest.mark.parametrize("compose", COMPOSE_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_every_bind_mount_source_exists(compose: Path):
    for name, svc in _load(compose)["services"].items():
        for vol in svc.get("volumes", []) or []:
            if not isinstance(vol, str):
                continue
            source = vol.split(":", 1)[0]
            if not source.startswith((".", "/")):
                continue  # a named volume
            resolved = (compose.parent / source).resolve()
            # Docker creates a missing bind-mount directory on `up`. Only the two
            # runtime-data directories may be absent from a fresh checkout.
            runtime_dirs = {"models", "data"}
            assert resolved.exists() or resolved.name in runtime_dirs, f"{name}: bind mount {source} does not exist"
            if resolved.exists():
                target = Path(vol.split(":", 2)[1])
                expected_file = target.suffix in {".yml", ".yaml", ".json", ".conf"}
                actual_kind = resolved.is_file()
                assert actual_kind == expected_file, (
                    f"{name}: bind mount {source} has the wrong type for container target {target}"
                )


@pytest.mark.parametrize("compose", COMPOSE_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_database_and_cache_are_published_on_loopback_only(compose: Path):
    for name, svc in _load(compose)["services"].items():
        if name not in {"db", "postgres", "redis"}:
            continue
        for port in svc.get("ports", []) or []:
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port} on all interfaces"


@pytest.mark.parametrize("compose", COMPOSE_FILES, ids=lambda p: str(p.relative_to(REPO)))
def test_redis_requires_a_password_and_the_url_carries_it(compose: Path):
    services = _load(compose)["services"]
    redis = services["redis"]
    assert "--requirepass" in str(redis.get("command", "")), "redis must require a password"
    app = next(s for n, s in services.items() if n in {"api", "hopefx-trading"})
    urls = [e for e in app.get("environment", []) if str(e).startswith("REDIS_URL=")]
    assert urls and "redis://:" in urls[0], "REDIS_URL must carry the password"


def test_deployment_compose_preserves_the_postgres_15_data_volume_version():
    services = _load(REPO / "deployment" / "docker-compose.yml")["services"]
    assert services["postgres"]["image"].startswith("postgres:15")


def test_secrets_are_required_not_defaulted_to_empty():
    for compose in COMPOSE_FILES:
        text = compose.read_text(encoding="utf-8")
        for var in ("DB_PASSWORD", "REDIS_PASSWORD", "POSTGRES_PASSWORD"):
            if re.search(rf"\$\{{{var}\}}", text):
                pytest.fail(f"{compose.name}: ${{{var}}} is used without ':?' so an unset value becomes empty")


def test_docker_compose_api_and_worker_read_the_repository_env_file():
    services = _load(REPO / "docker" / "docker-compose.yml")["services"]
    for name in ("api", "worker"):
        assert "../.env" in services[name].get("env_file", []), f"{name} must read ../.env"


# ── Dockerfiles ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: str(p.relative_to(REPO)))
def test_dockerfile_python_matches_the_supported_version(dockerfile: Path):
    froms = re.findall(r"^FROM\s+python:(\d+\.\d+)", dockerfile.read_text(encoding="utf-8"), re.MULTILINE)
    assert froms, "no python base image"
    assert set(froms) == {"3.12"}, f"{dockerfile.name} builds on {set(froms)}, models are pickled on 3.12"


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: str(p.relative_to(REPO)))
def test_every_copy_source_exists_under_the_repository_root(dockerfile: Path):
    # Both Dockerfiles are built with the repository root as context (see the compose files).
    for line in dockerfile.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*COPY\s+(?!--from)(.+)$", line)
        if not m:
            continue
        parts = m.group(1).split()
        for src in parts[:-1]:
            if src == ".":
                continue
            matches = glob.glob(str(REPO / src))
            assert matches, f"{dockerfile.name}: COPY source {src!r} does not exist"


def test_the_image_has_no_src_directory_to_copy():
    assert not (REPO / "src").exists(), "docker/Dockerfile copied src/ until it was changed to COPY . ."
    assert "COPY src/" not in (REPO / "docker" / "Dockerfile").read_text(encoding="utf-8")


# ── entrypoint ───────────────────────────────────────────────────────────────


def test_entrypoint_targets_exist():
    text = (REPO / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "python -m hopefx" not in text, "the hopefx package does not exist in this repository"
    assert (REPO / "app.py").is_file()
    assert (REPO / "core" / "main_loop.py").is_file()
    for target in re.findall(r"exec python (?!-m)(\S+\.py)", text):
        assert (REPO / target).is_file(), f"entrypoint runs missing script {target}"


# ── root entry points ────────────────────────────────────────────────────────


def test_root_deploy_sh_is_valid_bash_and_delegates():
    script = REPO / "deploy.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    text = script.read_text(encoding="utf-8")
    assert "deployments/vps_bootstrap.sh" in text
    assert "deployments/deploy.sh" in text
    assert "--scale nginx=0" not in text.split("set -euo pipefail", 1)[1]


def test_start_dev_bat_delegates_to_start_bat():
    text = (REPO / "scripts" / "start_dev.bat").read_text(encoding="utf-8")
    assert 'call "start.bat"' in text
    assert "pip install" not in text.lower()
    assert (REPO / "start.bat").is_file()


def test_deploy_py_dry_run_makes_no_network_call(monkeypatch):
    sys.path.insert(0, str(REPO))
    try:
        import deploy as deploy_mod
    finally:
        sys.path.pop(0)

    def _boom(*_a, **_k):
        raise AssertionError("dry-run must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", _boom)
    manager = deploy_mod.DeploymentManager(environments=["production"], dry_run=True)
    assert manager.check_health("production") is True


def test_deploy_py_has_no_built_in_remote_host():
    text = (REPO / "deploy.py").read_text(encoding="utf-8")
    assert "app.hopefx.ai" not in text
    assert "staging.hopefx.ai" not in text


def test_quickstart_is_the_script_not_a_generator():
    text = (REPO / "quickstart.py").read_text(encoding="utf-8")
    assert "/mnt/kimi" not in text
    assert "quickstart_content" not in text
    assert "scripts/xauusd_bot.py" in text
    assert (REPO / "scripts" / "xauusd_bot.py").is_file()


def test_quickstart_creates_env_through_the_verified_bootstrap():
    text = (REPO / "quickstart.py").read_text(encoding="utf-8")
    assert "scripts/bootstrap_dev.py" in text, "quickstart must use the verified dev bootstrap"
    # Copying the template leaves CHANGE_ME_* placeholders that the startup validator refuses.
    assert ".env.example" not in text.split("def create_env_file", 1)[1].split("def create_directories", 1)[0]
    assert (REPO / "scripts" / "bootstrap_dev.py").is_file()


def test_deployment_guide_broker_check_depends_on_mode(monkeypatch):
    sys.path.insert(0, str(REPO))
    try:
        import deployment_guide as dg
    finally:
        sys.path.pop(0)
    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    monkeypatch.delenv("PAPER_TRADING", raising=False)
    assert dg._broker_required() is False
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    assert dg._broker_required() is True
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "false")
    monkeypatch.setenv("PAPER_TRADING", "false")
    assert dg._broker_required() is True


def test_deployment_guide_reads_the_python_version_from_the_dockerfile():
    sys.path.insert(0, str(REPO))
    try:
        import deployment_guide as dg
    finally:
        sys.path.pop(0)
    assert dg._dockerfile_python_version() == "3.12"
