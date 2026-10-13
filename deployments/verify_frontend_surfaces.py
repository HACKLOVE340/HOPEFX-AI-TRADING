#!/usr/bin/env python3
"""Verify the one production frontend artifact and its compatibility adapters.

This is intentionally structural: it does not contact a broker, a registry, or a
running service. A missing or ambiguous surface is an error rather than a reason
to silently fall back to the legacy dashboard.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parents[1]) not in sys.path:  # pragma: no cover — import bootstrap
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.frontend_artifact import check as check_frontend_artifact  # noqa: E402


# The paths are NOT restated here. This dict used to carry
# `"build_output": "frontend/dist/"` and the check below compared the manifest
# against it, which made the guard require the defect it existed to catch (F-32):
# `frontend/dist` is a directory no build creates. Anything about *where the
# artifact goes* is now derived from vite.config.ts and core/page_routes.py in
# `scripts/frontend_artifact.py` and checked there; what remains here is the
# policy this module owns — the canonical mount, the adapters, and the routes.
REQUIRED_CANONICAL_POLICY = {
    "source": "frontend/",
    "build_command": "npm run build",
    "runtime_artifact": None,  # derived: whichever directory the server mounts
    "mount": "/",
    "route_source": "frontend/src/App.tsx",
    "api_boundary": "/api/",
}
REQUIRED_FLOWS = ("dashboard", "ai-hub", "voice", "visual", "trading")
REQUIRED_ROUTES = ("/dashboard", "/ai-assistant", "/ai-core", "/trading", "/terminal")


def _read(root: Path, relative: str) -> str:
    path = root / relative
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FileNotFoundError(relative) from exc


def _error(errors: list[str], message: str) -> None:
    errors.append(message)


def check_repository(root: Path) -> list[str]:
    """Return all contract violations; never infer a missing value as healthy."""
    errors: list[str] = []
    manifest_path = root / "frontend/production-artifact.json"
    try:
        contract: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot read canonical artifact contract: {exc}"]

    if contract.get("schema_version") != 1:
        _error(errors, "canonical artifact contract schema_version must be 1")
    canonical = contract.get("canonical")
    if not isinstance(canonical, dict):
        _error(errors, "canonical artifact contract has no canonical section")
        canonical = {}
    if canonical.get("mount") != REQUIRED_CANONICAL_POLICY["mount"]:
        _error(errors, "canonical mount must be / and may not be the legacy dashboard mount")
    for key in ("source", "build_command", "route_source", "api_boundary"):
        if canonical.get(key) != REQUIRED_CANONICAL_POLICY[key]:
            _error(
                errors,
                f"canonical artifact contract has an unexpected {key}: "
                f"{canonical.get(key)!r} (expected {REQUIRED_CANONICAL_POLICY[key]!r})",
            )

    adapters = contract.get("compatibility_adapters")
    if not isinstance(adapters, dict):
        _error(errors, "compatibility_adapters must be an object")
        adapters = {}
    dashboard = adapters.get("dashboard")
    if not isinstance(dashboard, dict) or dashboard.get("mount") != "/godmode/" or dashboard.get("base") != "/godmode/":
        _error(errors, "dashboard compatibility adapter must use the /godmode/ mount and base")
    mobile = adapters.get("mobile-app")
    if not isinstance(mobile, dict) or mobile.get("api_boundary") != "/api/":
        _error(errors, "mobile-app compatibility adapter must use the /api/ boundary")
    if tuple(contract.get("required_flows", ())) != REQUIRED_FLOWS:
        _error(errors, "required_flows must retain dashboard, AI Hub, voice, visual, and trading")

    try:
        frontend_app = _read(root, "frontend/src/App.tsx")
        for route in REQUIRED_ROUTES:
            if not re.search(rf"path\s*=\s*[\"']{re.escape(route)}[\"']", frontend_app):
                _error(errors, f"canonical frontend route is missing: {route}")
        source_tree = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (root / "frontend/src").rglob("*")
            if path.is_file() and path.suffix in {".ts", ".tsx"}
        )
        for symbol in ("PresenceAnywhere", "AIChat", "VoiceTradingPanel", "ChartDashboard", "VisualIntelligence"):
            if symbol not in source_tree:
                _error(errors, f"canonical frontend flow wiring is missing: {symbol}")
    except FileNotFoundError as exc:
        _error(errors, f"canonical frontend source is missing: {exc.args[0]}")

    try:
        dockerfile = _read(root, "deployments/docker/Dockerfile")
        required_fragments = (
            "AS frontend-builder",
            "COPY frontend/package*.json",
            "RUN npm ci",
            "RUN npm run build",
        )
        for fragment in required_fragments:
            if fragment not in dockerfile:
                _error(errors, f"deployment Dockerfile does not build/copy canonical frontend: {fragment}")
        # The COPY source and destination are checked by the derived resolver
        # below, against the directory the build actually writes. The literals
        # that used to live here required `/frontend/dist`, a path no build
        # creates, so this guard could not fail (F-32).
    except FileNotFoundError as exc:
        _error(errors, f"canonical deployment Dockerfile is missing: {exc.args[0]}")

    try:
        app_py = _read(root, "app.py")
        for fragment in (
            # CANONICAL_FRONTEND_ARTIFACT's *value* is derived and checked below;
            # asserting the literal here is what let the wrong path ship (F-32).
            'CANONICAL_FRONTEND_MOUNT = "/"',
            '"dashboard": "/godmode/"',
            '"mobile-app": "/api/"',
        ):
            if fragment not in app_py:
                _error(errors, f"backend source-of-truth declaration is missing: {fragment}")
    except FileNotFoundError as exc:
        _error(errors, f"backend entrypoint is missing: {exc.args[0]}")

    try:
        dashboard_vite = _read(root, "dashboard/vite.config.ts")
        if not re.search(r"^\s*base:\s*['\"]\/godmode\/['\"]", dashboard_vite, re.MULTILINE):
            _error(errors, "dashboard adapter Vite base must be /godmode/")
        dashboard_main = _read(root, "dashboard/src/main.tsx")
        if "basename=" not in dashboard_main:
            _error(errors, "dashboard adapter router must declare a basename")
    except FileNotFoundError as exc:
        _error(errors, f"dashboard compatibility source is missing: {exc.args[0]}")

    try:
        mobile_client = _read(root, "mobile-app/src/services/apiClient.ts")
        if "BASE_URL" not in mobile_client or "axios.create" not in mobile_client:
            _error(errors, "mobile-app adapter does not expose its API client boundary")
    except FileNotFoundError as exc:
        _error(errors, f"mobile-app compatibility source is missing: {exc.args[0]}")

    # Where the artifact goes: derived from vite.config.ts + core/page_routes.py
    # and compared against every declaration (the manifest, app.py, both
    # Dockerfiles). Delegated so there is one implementation, not a second copy of
    # the same reasoning that can drift from the first.
    errors.extend(check_frontend_artifact(root))

    return errors


def main() -> int:
    errors = check_repository(Path(__file__).resolve().parents[1])
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("frontend canonical artifact and compatibility surfaces: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
