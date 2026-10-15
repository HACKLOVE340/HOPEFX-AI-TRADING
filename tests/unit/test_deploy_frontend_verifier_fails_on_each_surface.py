"""The deploy-time frontend verifier must be able to fail on every surface it guards.

`deployments/verify_frontend_surfaces.py` is the structural guard F-32 left behind:
it reads the canonical artifact contract and the compatibility adapters from a
checkout and refuses to pass when a surface is missing, misshapen or silently
renamed. A guard whose failure branches are never executed is the same defect
class the audit keeps finding in the product — so every `_error(...)` branch and
both `main()` exits are exercised here against a disposable tree.

The delegated resolver (`scripts.frontend_artifact.check`) is patched out: it has
its own suite (`test_frontend_canonical_artifact.py`), and these tests target the
policy this module itself owns.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import deployments.verify_frontend_surfaces as vfs


def _healthy_contract() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "canonical": {
            "source": "frontend/",
            "build_command": "npm run build",
            "runtime_artifact": "dashboard/dist",
            "mount": "/",
            "route_source": "frontend/src/App.tsx",
            "api_boundary": "/api/",
        },
        "compatibility_adapters": {
            "dashboard": {"mount": "/godmode/", "base": "/godmode/"},
            "mobile-app": {"api_boundary": "/api/"},
        },
        "required_flows": ["dashboard", "ai-hub", "voice", "visual", "trading"],
    }


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _healthy_tree(root: Path) -> Path:
    """A disposable checkout that satisfies every policy check this module owns."""
    _write(root, "frontend/production-artifact.json", json.dumps(_healthy_contract(), indent=2))
    _write(
        root,
        "frontend/src/App.tsx",
        "\n".join(
            (
                "export default function App() {",
                "  return (",
                "    <Routes>",
                '      <Route path="/dashboard" element={<ChartDashboard />} />',
                '      <Route path="/ai-assistant" element={<AIChat />} />',
                '      <Route path="/ai-core" element={<PresenceAnywhere />} />',
                '      <Route path="/trading" element={<VoiceTradingPanel />} />',
                '      <Route path="/terminal" element={<VisualIntelligence />} />',
                "    </Routes>",
                "  );",
                "}",
            )
        ),
    )
    _write(
        root,
        "deployments/docker/Dockerfile",
        "\n".join(
            (
                "FROM node:20 AS frontend-builder",
                "COPY frontend/package*.json ./",
                "RUN npm ci",
                "COPY frontend/ ./",
                "RUN npm run build",
            )
        ),
    )
    _write(
        root,
        "app.py",
        "\n".join(
            (
                'CANONICAL_FRONTEND_MOUNT = "/"',
                "COMPATIBILITY_ADAPTERS = {",
                '    "dashboard": "/godmode/",',
                '    "mobile-app": "/api/",',
                "}",
            )
        ),
    )
    _write(root, "dashboard/vite.config.ts", "export default defineConfig({\n  base: '/godmode/',\n});\n")
    _write(root, "dashboard/src/main.tsx", 'createRoot(<Router basename="/godmode"><App /></Router>);\n')
    _write(
        root,
        "mobile-app/src/services/apiClient.ts",
        'export const BASE_URL = "/api";\nexport const client = axios.create({ baseURL: BASE_URL });\n',
    )
    return root


@pytest.fixture(autouse=True)
def _delegate_resolver_is_the_other_suites_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vfs, "check_frontend_artifact", lambda _root: [])


def test_a_healthy_disposable_checkout_passes_with_no_errors(tmp_path: Path) -> None:
    """The fixture itself is the control: if this fails, every test below proves nothing."""
    assert vfs.check_repository(_healthy_tree(tmp_path)) == []


def test_an_unreadable_contract_is_one_early_error_not_a_crash(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    (root / "frontend/production-artifact.json").unlink()
    errors = vfs.check_repository(root)
    assert len(errors) == 1
    assert errors[0].startswith("cannot read canonical artifact contract:")


def test_a_malformed_contract_is_refused_the_same_way(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    _write(root, "frontend/production-artifact.json", "{not json")
    errors = vfs.check_repository(root)
    assert len(errors) == 1
    assert errors[0].startswith("cannot read canonical artifact contract:")


def test_every_contract_section_violation_is_named_individually(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    _write(root, "frontend/production-artifact.json", json.dumps({"schema_version": 2}))
    errors = vfs.check_repository(root)
    joined = "\n".join(errors)
    assert "schema_version must be 1" in joined
    assert "has no canonical section" in joined
    assert "canonical mount must be /" in joined
    assert "compatibility_adapters must be an object" in joined
    assert "required_flows must retain" in joined


def test_unexpected_canonical_policy_values_are_reported_with_both_sides(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    contract = _healthy_contract()
    contract["canonical"]["source"] = "dashboard/"
    contract["canonical"]["build_command"] = "npm run build:legacy"
    _write(root, "frontend/production-artifact.json", json.dumps(contract))
    joined = "\n".join(vfs.check_repository(root))
    assert "unexpected source: 'dashboard/' (expected 'frontend/')" in joined
    assert "unexpected build_command" in joined


def test_adapter_shapes_are_held_to_their_mounts(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    contract = _healthy_contract()
    contract["compatibility_adapters"] = {"dashboard": {"mount": "/"}, "mobile-app": {}}
    _write(root, "frontend/production-artifact.json", json.dumps(contract))
    joined = "\n".join(vfs.check_repository(root))
    assert "dashboard compatibility adapter must use the /godmode/ mount and base" in joined
    assert "mobile-app compatibility adapter must use the /api/ boundary" in joined


def test_a_missing_canonical_route_is_named(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    app = (root / "frontend/src/App.tsx").read_text(encoding="utf-8")
    _write(
        root,
        "frontend/src/App.tsx",
        app.replace('      <Route path="/terminal" element={<VisualIntelligence />} />\n', ""),
    )
    assert "canonical frontend route is missing: /terminal" in vfs.check_repository(root)


def test_a_missing_flow_symbol_is_named(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    app = (root / "frontend/src/App.tsx").read_text(encoding="utf-8")
    _write(root, "frontend/src/App.tsx", app.replace("VoiceTradingPanel", "SomeRenamedPanel"))
    joined = "\n".join(vfs.check_repository(root))
    assert "canonical frontend flow wiring is missing: VoiceTradingPanel" in joined


def test_missing_frontend_source_is_an_error_not_a_silent_pass(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    (root / "frontend/src/App.tsx").unlink()
    assert "canonical frontend source is missing: frontend/src/App.tsx" in vfs.check_repository(root)


def test_a_dockerfile_that_stops_building_the_frontend_is_refused(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    dockerfile = (root / "deployments/docker/Dockerfile").read_text(encoding="utf-8")
    _write(root, "deployments/docker/Dockerfile", dockerfile.replace("RUN npm ci\n", ""))
    assert "deployment Dockerfile does not build/copy canonical frontend: RUN npm ci" in vfs.check_repository(root)


def test_a_missing_dockerfile_is_named(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    (root / "deployments/docker/Dockerfile").unlink()
    assert "canonical deployment Dockerfile is missing: deployments/docker/Dockerfile" in vfs.check_repository(root)


def test_a_backend_declaration_that_disappears_is_refused(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    app_py = (root / "app.py").read_text(encoding="utf-8")
    _write(root, "app.py", app_py.replace('    "dashboard": "/godmode/",\n', ""))
    assert 'backend source-of-truth declaration is missing: "dashboard": "/godmode/"' in vfs.check_repository(root)


def test_a_missing_backend_entrypoint_is_named(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    (root / "app.py").unlink()
    assert "backend entrypoint is missing: app.py" in vfs.check_repository(root)


def test_the_dashboard_adapter_may_not_leave_its_base_or_basename(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    _write(root, "dashboard/vite.config.ts", "export default defineConfig({\n  base: '/',\n});\n")
    _write(root, "dashboard/src/main.tsx", "createRoot(<Router><App /></Router>);\n")
    joined = "\n".join(vfs.check_repository(root))
    assert "dashboard adapter Vite base must be /godmode/" in joined
    assert "dashboard adapter router must declare a basename" in joined


def test_missing_dashboard_adapter_source_is_named(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    (root / "dashboard/vite.config.ts").unlink()
    assert "dashboard compatibility source is missing: dashboard/vite.config.ts" in vfs.check_repository(root)


def test_the_mobile_client_must_expose_its_boundary(tmp_path: Path) -> None:
    root = _healthy_tree(tmp_path)
    _write(root, "mobile-app/src/services/apiClient.ts", "export const client = fetch;\n")
    assert "mobile-app adapter does not expose its API client boundary" in vfs.check_repository(root)


def test_main_prints_every_error_to_stderr_and_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(vfs, "check_repository", lambda _root: ["first violation", "second violation"])
    assert vfs.main() == 1
    captured = capsys.readouterr()
    assert "ERROR: first violation" in captured.err
    assert "ERROR: second violation" in captured.err
    assert captured.out == ""


def test_main_announces_the_pass_on_stdout_and_returns_0(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(vfs, "check_repository", lambda _root: [])
    assert vfs.main() == 0
    captured = capsys.readouterr()
    assert "PASS" in captured.out
    assert captured.err == ""
