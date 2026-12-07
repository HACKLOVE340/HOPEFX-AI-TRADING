# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CycloneDX-1.5-shaped SBOM from requirements files and lockfiles. No network.

Reads `requirements*.txt` / `requirements.lock` text only. Pinned (`==`)
entries carry a version and a purl; ranged entries carry the specifier as a
property and NO version -- inventing one would be a false claim. `--hash=`
pins become component hashes. Shape-compatible, not schema-validated.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_LINE = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?P<spec>[<>=!~][^;#]*)?")
_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _logical_lines(text: str) -> list[str]:
    out: list[str] = []
    buf = ""
    for raw in text.splitlines():
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1] + " "
            continue
        out.append(buf + raw)
        buf = ""
    if buf:
        out.append(buf)
    return out


def parse_requirements(path: Path) -> list[dict[str, Any]]:
    components = []
    for raw in _logical_lines(Path(path).read_text(encoding="utf-8")):
        line = raw.strip()
        if not line or line.startswith(("#", "-")):
            continue
        hashes = _HASH.findall(line)
        body, _, marker = line.partition(";")
        body = re.sub(r"\s--hash=\S+", "", body)
        body = re.sub(r"\s#.*", "", body).strip()
        m = _LINE.match(body)
        if not m:
            continue
        name = _norm(m.group("name"))
        spec = (m.group("spec") or "").strip().replace(" ", "")
        version = spec[2:] if spec.startswith("==") and "," not in spec and "*" not in spec else None
        comp: dict[str, Any] = {
            "type": "library",
            "bom-ref": f"pkg:pypi/{name}" + (f"@{version}" if version else ""),
            "name": name,
            "properties": [{"name": "hopefx:source-file", "value": Path(path).name}],
        }
        if version:
            comp["version"] = version
            comp["purl"] = f"pkg:pypi/{name}@{version}"
        if spec and not version:
            comp["properties"].append({"name": "hopefx:specifier", "value": spec})
        if marker.strip():
            comp["properties"].append({"name": "hopefx:marker", "value": marker.strip()})
        if hashes:
            comp["hashes"] = [{"alg": "SHA-256", "content": h} for h in hashes]
        components.append(comp)
    return components


def generate_sbom(paths: list[str | Path], *, timestamp: datetime | None = None) -> dict[str, Any]:
    """Merge components across files; the same (name, version/specifier) appears once."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for p in paths:
        for comp in parse_requirements(Path(p)):
            spec = next((x["value"] for x in comp["properties"] if x["name"] == "hopefx:specifier"), "")
            key = (comp["name"], comp.get("version", spec))
            if key in merged:
                merged[key]["properties"].append(comp["properties"][0])
            else:
                merged[key] = comp
    components = sorted(merged.values(), key=lambda c: (c["name"], c.get("version", "")))
    seed = "|".join(c["bom-ref"] for c in components)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, seed)}",
        "version": 1,
        "metadata": {
            "timestamp": (timestamp or datetime.now(UTC)).isoformat(),
            "component": {"type": "application", "name": "hopefx-ai-trading"},
        },
        "components": components,
    }
