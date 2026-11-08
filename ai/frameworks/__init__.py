# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Thin, lazily-imported bridges to external AI frameworks (spec section 3.16).

Importing this package imports no framework. Each bridge module imports its
framework inside its functions via ``Adapter.require`` and raises
``FrameworkUnavailable`` (with an install hint) when it is absent. Tool-facing
bridges go through ``governance.GovernedToolset``: registry approval of an
``AgentSpec`` plus ``ToolBus.invoke`` on every call, results fenced as untrusted.

None of these frameworks is installed by ``requirements.txt``; see
``requirements-frameworks.txt``. Nothing in production calls this package.
"""

from ai.frameworks._core import (
    ADAPTERS,
    Adapter,
    ArtifactNotVerified,
    FrameworkAdapter,
    FrameworkError,
    FrameworkGovernanceError,
    FrameworkUnavailable,
    fence_output,
    get_adapter,
    list_adapters,
    status,
    verified_artifact,
)

__all__ = [
    "ADAPTERS",
    "Adapter",
    "ArtifactNotVerified",
    "FrameworkAdapter",
    "FrameworkError",
    "FrameworkGovernanceError",
    "FrameworkUnavailable",
    "fence_output",
    "get_adapter",
    "list_adapters",
    "status",
    "verified_artifact",
]
