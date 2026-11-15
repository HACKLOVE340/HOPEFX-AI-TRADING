# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Independent Verification Layer.

A verification agent that reads the shared workspace but has NO execution
authority. It checks evidence against sources, identifies contradictions
between agents, and produces verification records. It cannot write to
production, call tools, or modify another agent's findings.

This is the "Quality and Safety Gates" from the vision's flowchart — the
epistemically independent check that sits between orchestration and
synthesis.
"""

from .checker import VerificationChecker, VerificationResult, VerificationRecord

__all__ = ["VerificationChecker", "VerificationResult", "VerificationRecord"]
