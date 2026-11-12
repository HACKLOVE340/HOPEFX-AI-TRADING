# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reader for the 60-domain capability register (``docs/ai/specs/AI_60_DOMAINS.toml``).

Lives in ``ai`` because ``ai.improvement`` reads the register and the package
register forbids ``ai -> scripts``. ``scripts/ai_domain_capabilities.py`` re-exports
these names, so its CLI and every importer of it are unchanged.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REGISTER = REPO / "docs" / "ai" / "specs" / "AI_60_DOMAINS.toml"


class RegisterBroken(RuntimeError):
    """The check could not be performed, so a clean result would mean nothing."""


@dataclass(frozen=True)
class Entry:
    id: str
    layer: str
    title: str
    status: str
    evidence: tuple[str, ...]
    gap: str
    runtime_evidence: tuple[str, ...]


def load(path: Path | None = None) -> tuple[list[Entry], dict]:
    target = Path(path) if path is not None else REGISTER
    if not target.exists():
        raise RegisterBroken(f"register not found: {target}")
    data = tomllib.loads(target.read_text(encoding="utf-8"))
    meta = data.pop("meta", {})
    entries = [
        Entry(
            id=key,
            layer=str(row.get("layer", "")),
            title=str(row.get("title", "")),
            status=str(row.get("status", "")),
            evidence=tuple(row.get("evidence", []) or ()),
            gap=str(row.get("gap", "")).strip(),
            runtime_evidence=tuple(row.get("runtime_evidence", []) or ()),
        )
        for key, row in data.items()
        if isinstance(row, dict)
    ]
    if not entries:
        raise RegisterBroken(f"register has no entries: {target}")
    declared = meta.get("entries")
    if declared is not None and int(declared) != len(entries):
        raise RegisterBroken(f"register declares {declared} entries but carries {len(entries)}")
    return entries, meta
