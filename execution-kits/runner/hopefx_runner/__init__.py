# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The bounded AI job runner: the execution half of the AI hub's job surface.

Its own trust domain. Nothing here imports from ``api/``, ``ai/`` or ``core/``, and
the application does not import it either — the two sides meet only over HTTP, in
``ai/job_runner_client.py``, behind a shared secret and an HMAC-signed body.
Standard library only: see ``contracts.py`` for why that is not an accident.
"""

__all__ = ["contracts", "release", "sandbox", "service", "store"]
