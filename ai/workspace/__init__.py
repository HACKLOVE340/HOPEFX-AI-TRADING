# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Shared Intelligence Workspace.

The single communication channel between agent divisions. Agents do not
talk to each other directly — they deposit evidence, intermediate results,
and findings into the workspace, and read each other's entries. This
enforces the "structured messages, not conversations" principle from the
vision and gives every finding a provenance trail.
"""

from .store import WorkspaceStore, WorkspaceEntry, EvidenceEnvelope

__all__ = ["WorkspaceStore", "WorkspaceEntry", "EvidenceEnvelope"]
