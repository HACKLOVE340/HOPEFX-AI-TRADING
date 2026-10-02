# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The AI assistant layer shared by every page that talks to a model.

* ``knowledge`` — what the platform tells a model about itself (facts, pages,
  live routing, documentation excerpts).
* ``routing``   — which model would answer, decided the way the gateway decides.
* ``service``   — one conversation path: routed, grounded, image-aware, attributed.

The agent itself is built by ``brain.llm_agent.make_chat_agent``: ``ai`` may not
import ``brain`` (package-ownership boundary), so the factory lives there.
"""

__all__ = ["knowledge", "routing", "service"]
