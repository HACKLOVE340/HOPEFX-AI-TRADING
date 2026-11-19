# HOPEFX-AI-TRADING
# Copyright (c) 2025-2025
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Authority Ladder.

A first-class, inspectable 6-level permission model. Every action —
every tool call, every agent dispatch, every workspace write — carries
an `AuthorityLevel`. The system refuses any action that requires higher
authority than the current context grants.

The ladder:

    observe      → Read information and inspect systems
    analyse      → Research, calculate and evaluate
    prepare      → Create drafts, plans and proposed changes
    execute_sandbox → Run isolated tests and experiments
    execute_approved → Apply significant changes after authorisation
    restricted   → Production financial actions and sensitive operations

An agent never grants itself authority. The authority level is set by
the context that created the agent, and can only be raised by a human
approval token.
"""

from .ladder import (
    AuthorityLevel,
    AuthorityGate,
    ApprovalToken,
    AuthorityError,
)

__all__ = ["AuthorityLevel", "AuthorityGate", "ApprovalToken", "AuthorityError"]
