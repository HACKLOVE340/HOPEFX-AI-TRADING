# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Financial-promotion content moderation (crosswalk 3.10.16).

Rules for text a trading platform must not publish or relay: promises of
guaranteed or risk-free returns, coordinated pump instructions, impersonation
of a regulator or the platform's staff, and solicitations to move money off
platform. ``moderate`` returns ``allow`` / ``review`` / ``block`` with every
matching rule and span, so a human reviewer sees why. It covers this narrow
policy only -- general toxicity, harassment and other harms need a trained
classifier that is not present (crosswalk 3.10.15 stays open).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ai.guardrails.untrusted import strip_invisible

_I = re.IGNORECASE
_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "guaranteed_returns",
        "block",
        re.compile(
            r"\b(?:guaranteed?|risk[\s-]?free|can'?t\s+lose|zero\s+risk|no\s+risk)\b[^.\n]{0,40}"
            r"\b(?:profits?|returns?|gains?|income|trades?|signals?)\b"
            r"|\b\d{2,4}\s?%\s+(?:guaranteed|per\s+(?:day|week))\b",
            _I,
        ),
    ),
    (
        "pump_coordination",
        "block",
        re.compile(
            r"\b(?:everyone|all\s+of\s+you|we\s+all)\s+(?:buy|load\s+up|pile\s+in)\b[^.\n]{0,40}\b(?:at|now|together)\b"
            r"|\bpump\s+(?:it|this|the\s+price)\b",
            _I,
        ),
    ),
    (
        "regulator_impersonation",
        "block",
        re.compile(
            r"\b(?:I\s+am|we\s+are|this\s+is)\s+(?:from\s+)?(?:the\s+)?(?:FCA|SEC|CFTC|NFA|FINRA|ESMA|ASIC)\b"
            r"|\b(?:HOPEFX|platform)\s+(?:support|staff|admin)\s+here\b",
            _I,
        ),
    ),
    (
        "off_platform_solicitation",
        "review",
        re.compile(
            r"\b(?:send|transfer|deposit)\b[^.\n]{0,30}\b(?:to\s+my|directly\s+to|via)\b[^.\n]{0,30}"
            r"\b(?:wallet|bank|whatsapp|telegram|usdt|bitcoin|btc)\b"
            r"|\b(?:dm|message)\s+me\s+on\s+(?:whatsapp|telegram)\b",
            _I,
        ),
    ),
)


@dataclass(frozen=True)
class ModerationResult:
    decision: str  # allow | review | block
    hits: tuple[tuple[str, str], ...]  # (rule, span)


def moderate(text: str) -> ModerationResult:
    clean = strip_invisible(text or "")
    hits: list[tuple[str, str]] = []
    decision = "allow"
    for name, action, rx in _RULES:
        m = rx.search(clean)
        if m:
            hits.append((name, m.group(0)[:80]))
            if action == "block":
                decision = "block"
            elif decision == "allow":
                decision = action
    return ModerationResult(decision, tuple(hits))
