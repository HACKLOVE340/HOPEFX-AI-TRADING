"""Fail-closed checks for the canonical production frontend artifact contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deployments.verify_frontend_surfaces import check_repository


REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "frontend" / "production-artifact.json"


@pytest.mark.unit
class TestCanonicalFrontendArtifact:
    def test_contract_selects_frontend_and_root_as_the_only_production_surface(self):
        contract = json.loads(MANIFEST.read_text(encoding="utf-8"))
        canonical = contract["canonical"]
        assert canonical == {
            "source": "frontend/",
            "build_command": "npm run build",
            "build_output": "frontend/dist/",
            "runtime_artifact": "static/",
            "mount": "/",
            "route_source": "frontend/src/App.tsx",
            "api_boundary": "/api/",
        }
        assert contract["compatibility_adapters"]["dashboard"]["mount"] == "/godmode/"
        assert contract["compatibility_adapters"]["mobile-app"]["api_boundary"] == "/api/"

    def test_repository_contract_passes(self):
        result = check_repository(REPO_ROOT)
        assert result == [], "\n".join(result)

    def test_missing_frontend_build_stage_is_rejected(self, tmp_path: Path):
        copied = tmp_path / "repo"
        copied.mkdir()
        for rel in (
            "frontend/production-artifact.json",
            "frontend/src/App.tsx",
            "dashboard/vite.config.ts",
            "dashboard/src/main.tsx",
            "deployments/docker/Dockerfile",
            "app.py",
        ):
            target = copied / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((REPO_ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
        dockerfile = copied / "deployments/docker/Dockerfile"
        dockerfile.write_text(dockerfile.read_text().replace("npm run build", "npm run typecheck"), encoding="utf-8")
        errors = check_repository(copied)
        assert any("frontend-builder" in error or "npm run build" in error for error in errors)

    def test_wrong_legacy_mount_is_rejected(self, tmp_path: Path):
        copied = tmp_path / "repo"
        copied.mkdir()
        for rel in (
            "frontend/production-artifact.json",
            "frontend/src/App.tsx",
            "dashboard/vite.config.ts",
            "dashboard/src/main.tsx",
            "deployments/docker/Dockerfile",
            "app.py",
        ):
            target = copied / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((REPO_ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
        manifest = copied / "frontend/production-artifact.json"
        contract = json.loads(manifest.read_text(encoding="utf-8"))
        contract["canonical"]["mount"] = "/godmode/"
        manifest.write_text(json.dumps(contract), encoding="utf-8")
        errors = check_repository(copied)
        assert any("canonical mount" in error for error in errors)


@pytest.mark.unit
def test_required_frontend_flows_remain_reachable_from_the_canonical_app():
    source = (REPO_ROOT / "frontend/src/App.tsx").read_text(encoding="utf-8")
    source_tree = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (REPO_ROOT / "frontend/src").rglob("*")
        if path.is_file() and path.suffix in {".ts", ".tsx"}
    )
    for route in ("/dashboard", "/ai-assistant", "/ai-core", "/trading", "/terminal"):
        assert f'path="{route}"' in source or f"path='{route}'" in source
    for symbol in ("PresenceAnywhere", "AIChat", "VoiceTradingPanel", "ChartDashboard", "VisualIntelligence"):
        assert symbol in source_tree
