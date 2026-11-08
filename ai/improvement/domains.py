# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read-only access to the 60-domain register.

Reuses `scripts/ai_domain_capabilities.load` rather than re-parsing the TOML.
The register is documentation, not runtime configuration: if the loader or the
file is unavailable (e.g. a container image without `scripts/` or `docs/`) this
raises `RegisterUnavailable` and the caller does nothing -- it never guesses.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class RegisterUnavailable(RuntimeError):
    """The register could not be read; no detection or overlap is possible."""


def load_domains(path: str | Path | None = None) -> list[Any]:
    try:
        from scripts import ai_domain_capabilities as caps
    except ImportError as exc:  # pragma: no cover - depends on the image
        raise RegisterUnavailable(f"register loader unavailable: {exc}") from exc
    try:
        entries, _meta = caps.load(Path(path) if path is not None else None)
    except caps.RegisterBroken as exc:
        raise RegisterUnavailable(str(exc)) from exc
    return list(entries)
