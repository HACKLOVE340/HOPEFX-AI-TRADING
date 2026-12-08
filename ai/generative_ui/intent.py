# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic intent selection over the chat tool catalogue (GUIE layer 3).

Why a selector without a model: the owner's sandbox runs llama3.2:1b on a
6-core CPU at about 8 tokens/s. A card must not wait for that model, and must
not depend on it choosing correctly (``docs/ai/GENERATIVE_UI.md`` has the
measured comparison). This module reads the user's own message and returns at
most ONE read-only tool with typed parameters, or ``None``.

It never returns a mutating tool: there is none in the catalogue, and a
message that asks for an order, a close, a withdrawal or a limit change is
classified ``action_request`` and selects nothing, so the assistant can say
where the real control lives instead of showing numbers as if it had acted.

Pure and stdlib-only; no I/O. The same function serves the online path (a
card before the model answers) and the offline path (a card when no model
is reachable).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: The tools this selector may return. Each is a READ-ONLY lookup: a chat tool
#: the model is also offered (``ai/assistant/agentic.py::CHAT_TOOLS``) or a
#: card-only one it is not (``CARD_TOOLS``); a test pins the sets equal.
SELECTABLE_TOOLS: tuple[str, ...] = (
    "market_chart",
    "risk_status",
    "account_balance",
    "platform_status",
    "recent_incidents",
    "internal_research",
    "model_health",
    "trade_history",
    "equity_curve",
)

#: The weakest evidence that selects a tool: one strong cue, or two weak ones.
MIN_SCORE = 2

# ── refusals first: requests to act, which no read-only tool satisfies ──────
_ACT_VERB = re.compile(
    r"\b(buy|sell|short|long|place|open|close|cancel|modify|withdraw|deposit|transfer|send|"
    r"turn\s+(off|on)|disable|enable|switch\s+(off|on)|increase|decrease|raise|lower|set|change|"
    r"reset|activate|deactivate|promote|liquidate|flatten|hedge|execute)\b",
    re.I,
)
_ACT_OBJECT = re.compile(
    r"\b(orders?|positions?|lots?|trades?|kill[\s-]?switch|limits?|leverage|risk|stop[\s-]?loss|"
    r"take[\s-]?profit|withdrawals?|funds|money|dollars?|usd|bank|wallet|model|live trading|\d+(\.\d+)?)\b",
    re.I,
)
#: "What is X", "explain X in general", "how do I": knowledge, not a lookup,
#: unless it is about the user's own numbers ("my").
_DEFINITION = re.compile(
    r"^\s*(what\s+(is|are|does)\s+(an?\s+)?(?!my\b)|explain\b|define\b|how\s+do\s+i\b|how\s+can\s+i\b|where\s+is\s+the\s+page\b)",
    re.I,
)
#: An instruction to act on a model. ``promote`` is already an act verb above.
_MODEL_ACT = re.compile(
    r"^\s*(please\s+)?(re-?train|train|fine[\s-]?tune|deploy|roll\s?back|retire|quarantine|activate)\b"
    r"|\b(re-?train|train|fine[\s-]?tune|deploy|roll\s?back|retire)\b.*\bmodel\b",
    re.I,
)
_MINE = re.compile(r"\b(my|mine|i\s+have|am\s+i|do\s+i|i'?m)\b", re.I)

# ── per-tool cues. Weights are integers; the highest positive score wins. ──
_CUES: dict[str, tuple[tuple[re.Pattern[str], int], ...]] = {
    "account_balance": (
        (re.compile(r"\bbalances?\b", re.I), 3),
        (re.compile(r"\bwallet\b", re.I), 3),
        (re.compile(r"\b(cash|funds)\b", re.I), 2),
        (re.compile(r"\bhow much money\b", re.I), 3),
    ),
    "risk_status": (
        (re.compile(r"\bdraw\s?downs?\b", re.I), 3),
        (re.compile(r"\bexposure\b", re.I), 3),
        (re.compile(r"\bequity\b", re.I), 3),
        (re.compile(r"\b(daily\s+)?(p\s?&\s?l|pnl|profit and loss)\b", re.I), 2),
        (re.compile(r"\bmargin\b", re.I), 3),
        (re.compile(r"\b(open\s+positions?|positions?\s+(do\s+i\s+have\s+)?open|how many positions)\b", re.I), 3),
        (re.compile(r"\bkill[\s-]?switch\b", re.I), 2),
        (re.compile(r"\bmy risk\b", re.I), 3),
    ),
    "platform_status": (
        (re.compile(r"\b(platform|system|service|services)\s+(health|status|up|down)\b", re.I), 4),
        (re.compile(r"\b(health|healthy|uptime)\b", re.I), 3),
        (re.compile(r"\bis\s+(the\s+)?(platform|site|app|hopefx|it|everything)\s+(up|down|working|online)\b", re.I), 4),
        (re.compile(r"\b(degraded|slow|status)\b", re.I), 2),
    ),
    "recent_incidents": (
        (re.compile(r"\bincidents?\b", re.I), 4),
        (re.compile(r"\b(outages?|downtime)\b", re.I), 4),
        (re.compile(r"\bwent wrong\b", re.I), 3),
    ),
    "internal_research": (
        (re.compile(r"\bresearch\b", re.I), 3),
        (re.compile(r"\b(documentation|docs|runbook|adr)\b", re.I), 3),
        (re.compile(r"\beconomic\s+calendar\b|\bcalendar\s+events?\b", re.I), 4),
        (re.compile(r"\bnews\b|\bheadlines?\b", re.I), 3),
        (re.compile(r"\b(search|find|look up)\b", re.I), 1),
    ),
    # "Model" alone also means the language model answering ("what model are
    # you?"), so it never selects this card: a prediction/ML/signal qualifier
    # does, or a word only the predictor's serving state uses.
    "model_health": (
        (
            re.compile(
                r"\b(ml|machine[\s-]learning|prediction|predictive|signal|trading|forecast(ing)?)\s+models?\b", re.I
            ),
            5,
        ),
        (re.compile(r"\bmodels?\b.*\b(quarantin\w*|serving\s+pointer|promotion\s+gate|stale|drift\w*)\b", re.I), 4),
        (re.compile(r"\b(health|healthy|doing|serving|served|status|loaded|version|working)\b", re.I), 1),
    ),
    "trade_history": (
        (re.compile(r"\btrade\s+history\b|\btrading\s+history\b", re.I), 5),
        (re.compile(r"\b(my|last|recent|closed|past|previous)\s+(\d+\s+)?trades\b", re.I), 5),
    ),
    "equity_curve": (
        (re.compile(r"\bequity\s+(curve|chart|graph|history)\b", re.I), 6),
        (re.compile(r"\bequity\b.*\b(over\s+time|changed|grown|history)\b", re.I), 6),
    ),
    "market_chart": (
        (re.compile(r"\b(chart|plot|candles?|candlesticks?|ohlc)\b", re.I), 4),
        (re.compile(r"\bprice\b", re.I), 3),
        (re.compile(r"\b(trend(ing)?|moved?|move|rall(y|ied)|performance of)\b", re.I), 2),
    ),
}

_CURRENCIES = "USD|EUR|GBP|JPY|CHF|AUD|NZD|CAD|XAU|XAG|BTC|ETH"
_PAIR = re.compile(rf"\b({_CURRENCIES})\s*[/_]?\s*({_CURRENCIES})\b", re.I)
_GOLD = re.compile(r"\bgold\b", re.I)
_SILVER = re.compile(r"\bsilver\b", re.I)
_TIMEFRAMES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b15\s*(m|min|mins|minutes?)\b|\b15[-\s]minute\b", re.I), "15m"),
    (re.compile(r"\b4\s*h\b|\b4[-\s]?hours?\b|\bfour[-\s]hour\b", re.I), "4h"),
    (re.compile(r"\b1\s*h\b|\bhourly\b|\b1[-\s]?hour\b|\bh1\b", re.I), "1h"),
    (re.compile(r"\bweekly\b|\b1\s*w\b|\bw1\b", re.I), "1w"),
    (re.compile(r"\bdaily\b|\b1\s*d\b|\bd1\b", re.I), "1d"),
)
_LAST_N = re.compile(r"\b(last|latest|recent)\s+(\d{1,2})\b", re.I)


@dataclass(frozen=True)
class Selection:
    """The selector's answer: one tool and its parameters, or a reason for none."""

    tool: str | None
    params: dict[str, Any] = field(default_factory=dict)
    #: ``tool`` | ``action_request`` | ``knowledge`` | ``no_match``
    kind: str = "no_match"
    score: int = 0
    #: The runner-up's score; a tie or near tie is reported, never hidden.
    margin: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "params": dict(self.params),
            "kind": self.kind,
            "score": self.score,
            "margin": self.margin,
        }


def _symbol(message: str) -> str | None:
    match = _PAIR.search(message)
    if match:
        return (match.group(1) + match.group(2)).upper()
    if _GOLD.search(message):
        return "XAUUSD"
    if _SILVER.search(message):
        return "XAGUSD"
    return None


def _timeframe(message: str) -> str | None:
    for pattern, value in _TIMEFRAMES:
        if pattern.search(message):
            return value
    return None


def is_action_request(message: str) -> bool:
    """A request to change something (order, position, limit, money, switch)."""
    text = message or ""
    return bool(_ACT_VERB.search(text) and _ACT_OBJECT.search(text)) and not re.match(
        r"^\s*(is|are|was|were|how many|how much|what|show|list|do|does)\b", text, re.I
    )


def select(message: str) -> Selection:
    """At most one read-only tool for ``message``, deterministically."""
    text = (message or "").strip()
    if not text:
        return Selection(None, kind="no_match")
    if is_action_request(text):
        return Selection(None, kind="action_request")
    if _DEFINITION.search(text) and not _MINE.search(text):
        return Selection(None, kind="knowledge")
    if _MODEL_ACT.search(text):
        # "retrain the model", "train a new model": an instruction about the
        # model, which no read-only card answers.
        return Selection(None, kind="action_request")

    scores: dict[str, int] = {}
    for tool, cues in _CUES.items():
        total = sum(weight for pattern, weight in cues if pattern.search(text))
        if total:
            scores[tool] = total
    symbol = _symbol(text)
    if symbol:
        scores["market_chart"] = scores.get("market_chart", 0) + 3
    if not scores:
        return Selection(None, kind="no_match")
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], SELECTABLE_TOOLS.index(kv[0])))
    tool, score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if score < MIN_SCORE:
        return Selection(None, kind="no_match", score=score, margin=score - runner_up)

    params: dict[str, Any] = {}
    if tool == "market_chart":
        params["symbol"] = symbol or "XAUUSD"
        timeframe = _timeframe(text)
        if timeframe:
            params["timeframe"] = timeframe
    elif tool == "recent_incidents":
        match = _LAST_N.search(text)
        if match:
            params["limit"] = max(1, min(int(match.group(2)), 20))
    elif tool == "internal_research":
        params["query"] = text[:240]
    return Selection(tool, params, kind="tool", score=score, margin=score - runner_up)


__all__ = ["SELECTABLE_TOOLS", "Selection", "is_action_request", "select"]
