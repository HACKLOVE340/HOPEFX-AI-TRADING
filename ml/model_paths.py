# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/model_paths.py
=================
Where model artifacts live. One answer, for readers and writers alike.

There used to be five answers. Three writers each resolved ``ML_MODEL_DIR``
themselves, with two different defaults (``ml/saved_models`` twice,
``ml/models`` once); ``.env.example`` documented a third (``models``); the Helm
chart sets a fourth in production (``/app/data/models``). Both readers —
``ml/inference_engine.py`` and ``ml/__init__.py`` — ignored the variable
entirely and hardcoded ``Path(__file__).parent / "saved_models"``.

The consequence was not untidiness. In production, Helm points every trainer at
``/app/data/models`` while inference loads the packaged ``ml/saved_models``, so
retraining has never changed what the model serves: it writes files nothing
reads, and the container keeps serving the artifacts baked in at build time.
``ml/hourly_trainer.py``'s ``ml/models`` default was worse — no reader consults
that path under any configuration at all.

Readers use an explicitly configured directory exclusively
---------------------------------------------------------
``find_model_file`` uses ``ML_MODEL_DIR`` when it is set and the packaged
directory only when it is unset. Falling back from an explicitly configured
directory can serve a stale or unapproved model when a mount is missing; that
is a readiness failure, not permission to choose different model bytes.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

_ENV_VAR = "ML_MODEL_DIR"


def packaged_model_dir() -> Path:
    """The ``ml/saved_models`` directory that ships with the code.

    These artifacts are committed deliberately and checksum-verified in CI (see
    CLAUDE.md), so this is the floor every deployment can rely on.
    """
    return Path(__file__).parent / "saved_models"


def configured_model_dir() -> Path | None:
    """The directory ``ML_MODEL_DIR`` names, or None when it is unset.

    A blank or whitespace-only value counts as unset: ``ML_MODEL_DIR=`` in an
    env file would otherwise resolve to the process working directory, which
    varies with how the service was started.
    """
    raw = os.getenv(_ENV_VAR, "")
    raw = raw.strip() if isinstance(raw, str) else ""
    return Path(raw) if raw else None


def model_dir() -> Path:
    """Where models are written, and the first place they are looked for."""
    return configured_model_dir() or packaged_model_dir()


def find_model_file(name: str) -> Path | None:
    """Locate artifact *name* under the selected model directory.

    An explicit ``ML_MODEL_DIR`` is authoritative, including when the requested
    file is missing. The packaged directory is the default only when the
    variable is unset; it is never an emergency fallback for a configured path.
    Returns None when the selected directory does not hold the file.
    """
    if not name:
        return None

    selected_dir = model_dir()
    candidate = selected_dir / name
    if candidate.exists():
        return candidate
    if configured_model_dir() is not None:
        logger.error(
            "%s is set to %s but required artifact %r is absent; refusing to substitute a packaged model.",
            _ENV_VAR,
            selected_dir,
            name,
        )
    return None
