# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Where ``ml`` asks whether a governed asset may be trained on.

``ai.knowledge`` owns the rule (``can_train``); ``ml`` may not import ``ai`` (ai -> ml is allowed).
``ai.knowledge.registry`` registers its rule here when it is imported, and
``can_train`` below delegates to it.

Fail closed: if no policy has been registered, NOTHING is cleared. A training
contract that cannot ask the knowledge registry must refuse, not assume yes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol


class GovernedAsset(Protocol):
    """The attributes ``ml`` reads from an ``ai.knowledge.Asset`` (the rule itself stays in ``ai``)."""

    @property
    def id(self) -> str: ...

    @property
    def sha256(self) -> str: ...

    @property
    def source(self) -> Any: ...

    @property
    def state(self) -> Any: ...


_policy: Callable[[Any], bool] | None = None


def register_training_policy(policy: Callable[[Any], bool]) -> None:
    global _policy
    _policy = policy


def can_train(asset: Any) -> bool:
    if _policy is None:
        return False
    return bool(_policy(asset))
