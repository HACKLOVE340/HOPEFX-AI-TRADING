# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read-only access to the 60-domain register.

Reuses the register reader in `ai/improvement/register_loader.py` (re-exported by `scripts/ai_domain_capabilities`) rather than re-parsing the TOML.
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
    from ai.improvement import register_loader as caps

    try:
        entries, _meta = caps.load(Path(path) if path is not None else None)
    except caps.RegisterBroken as exc:
        raise RegisterUnavailable(str(exc)) from exc
    return list(entries)
