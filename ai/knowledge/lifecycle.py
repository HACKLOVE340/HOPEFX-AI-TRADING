# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Asset lifecycle states and the explicit transition table."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from itertools import pairwise
from typing import Final


class AssetState(str, Enum):
    DISCOVERED = "discovered"
    REVIEWED = "reviewed"
    QUARANTINED = "quarantined"
    VALIDATED = "validated"
    APPROVED = "approved"
    STAGED = "staged"
    EVALUATED = "evaluated"
    CANARY = "canary"
    PRODUCTION = "production"
    REJECTED = "rejected"
    BLOCKED = "blocked"


S = AssetState

#: The happy path, in order. Each state may only advance to the next one.
PIPELINE: Final = (
    S.DISCOVERED,
    S.REVIEWED,
    S.QUARANTINED,
    S.VALIDATED,
    S.APPROVED,
    S.STAGED,
    S.EVALUATED,
    S.CANARY,
    S.PRODUCTION,
)

#: States at or beyond APPROVED on the pipeline (REJECTED/BLOCKED excluded).
APPROVED_OR_LATER: Final = frozenset(PIPELINE[PIPELINE.index(S.APPROVED) :])

# Rejection is only possible before approval; after that, BLOCKED is the exit.
_REJECTABLE = frozenset(PIPELINE[: PIPELINE.index(S.APPROVED)])

ALLOWED_TRANSITIONS: Final[dict[AssetState, frozenset[AssetState]]] = {
    **{a: frozenset({b, S.BLOCKED} | ({S.REJECTED} if a in _REJECTABLE else set())) for a, b in pairwise(PIPELINE)},
    S.PRODUCTION: frozenset({S.BLOCKED}),
    S.REJECTED: frozenset(),
    S.BLOCKED: frozenset(),
}


class IllegalTransition(ValueError):
    """Raised when a state change is not in ALLOWED_TRANSITIONS."""


@dataclass(frozen=True)
class Transition:
    """One append-only audit entry."""

    from_state: AssetState
    to_state: AssetState
    reason: str
    actor: str
    at: datetime
