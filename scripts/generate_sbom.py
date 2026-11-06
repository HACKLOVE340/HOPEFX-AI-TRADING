#!/usr/bin/env python3
"""Generate a CycloneDX 1.5 SBOM from the installed Python environment (G2-16).

Answers "are we affected by CVE-X" by query rather than search. Stdlib only.

Usage:
    python scripts/generate_sbom.py --out sbom/python-sbom.cdx.json
    python scripts/generate_sbom.py --out sbom/python-sbom.cdx.json \\
        --check-requirements requirements-ci.txt

``--check-requirements`` measures SBOM coverage: every package named in the
requirements file must appear as an installed component, or the script exits 1
and lists what is missing. Markers and extras are ignored for that check; a
requirement whose marker excludes this platform must be listed in
``--allow-missing`` rather than silently passing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

SPEC_VERSION = "1.5"


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _license(meta) -> str | None:
    expr = meta.get("License-Expression")
    if expr:
        return expr
    lic = meta.get("License")
    if lic and len(lic) < 120 and "\n" not in lic:
        return lic
    for value in meta.get_all("Classifier") or []:
        if value.startswith("License :: "):
            return value.rsplit("::", 1)[-1].strip()
    return None


def installed_components() -> list[dict]:
    seen: dict[str, dict] = {}
    for dist in metadata.distributions():
        meta = dist.metadata
        names = meta.get_all("Name") or []
        name = names[0] if names else None
        version = dist.version
        if not name or not version:
            continue
        key = _normalise(name)
        if key in seen:
            continue
        component = {
            "type": "library",
            "bom-ref": f"pkg:pypi/{key}@{version}",
            "name": name,
            "version": version,
            "purl": f"pkg:pypi/{key}@{version}",
        }
        lic = _license(meta)
        if lic:
            component["licenses"] = [{"license": {"name": lic}}]
        seen[key] = component
    return sorted(seen.values(), key=lambda c: c["name"].lower())


def declared_names(requirements: Path) -> set[str]:
    names: set[str] = set()
    for raw in requirements.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if match:
            names.add(_normalise(match.group(1)))
    return names


def build_document(components: list[dict]) -> dict:
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC_VERSION,
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "component": {"type": "application", "name": "hopefx-ai-trading"},
            "tools": [{"name": "scripts/generate_sbom.py"}],
        },
        "components": components,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--check-requirements", type=Path, default=None)
    parser.add_argument(
        "--allow-missing",
        default="",
        help="comma-separated package names whose marker excludes this platform",
    )
    args = parser.parse_args(argv)

    components = installed_components()
    doc = build_document(components)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    args.out.write_text(body, encoding="utf-8")
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    print(f"components={len(components)} sha256={digest} out={args.out}")

    if args.check_requirements is None:
        return 0
    wanted = declared_names(args.check_requirements)
    allowed = {_normalise(n.strip()) for n in args.allow_missing.split(",") if n.strip()}
    have = {_normalise(c["name"]) for c in components}
    missing = sorted((wanted - have) - allowed)
    covered = len(wanted & have)
    print(f"coverage: {covered}/{len(wanted)} declared packages in the SBOM")
    if allowed & wanted - have:
        print(f"allowed to be absent on this platform: {', '.join(sorted(allowed & wanted - have))}")
    if missing:
        print("missing from the SBOM (installed nowhere in this environment):")
        for name in missing:
            print(f"  - {name}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
