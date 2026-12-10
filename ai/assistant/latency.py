"""Chat latency on a slow local model: what to send, and what to report.

Measured 2026-12-07 on the owner's CPU sandbox (llama3.2:1b, num_ctx 4096,
prefill ~11.8 tokens/s, decode ~8 tokens/s): one grounded chat turn sent
~4,300 estimated prompt tokens, one SuperAdmin turn ~4,600. At that prefill
rate that is 6 minutes before the first word, and above ``num_ctx`` so
Ollama silently dropped the front of the prompt. The cost is the prompt, not the
model, so the fix is in what is sent:

* ``local_profile()`` -- the first model the gateway would try is local. Only
  then is the prompt shrunk; a hosted model keeps the full brief, because its
  prefill is not the bottleneck and the brief is what grounds it.
* ``needs_lookup()`` -- the lookup tools (and their ~400-token protocol) are
  offered on a local model only to a turn that can use them.
* ``record_turn()`` / ``snapshot()`` -- time to first token, prompt tokens and
  the answering leg, kept in memory for ``GET /api/chat/status`` and sent on
  the stream's ``done`` frame, so a slow turn is visible instead of a guess.

Nothing here changes a risk gate, the egress policy or what a hosted model may
be sent: it only decides how much of the already-allowed reference a LOCAL model
is made to read before it answers.
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any, Final

# One source for the three Ollama defaults (ai/gateway/adapters.py applies them).
from ai.gateway.adapters import _DEFAULT_KEEP_ALIVE as DEFAULT_KEEP_ALIVE
from ai.gateway.adapters import _DEFAULT_NUM_CTX as DEFAULT_NUM_CTX
from ai.gateway.adapters import _DEFAULT_STREAM_NUM_PREDICT as DEFAULT_NUM_PREDICT

#: Characters per prompt token for the estimate. Same figure the stub uses.
CHARS_PER_TOKEN: Final = 4.0

#: Characters of platform reference (rules included) a LOCAL model is sent.
#: ~2,400 characters is ~600 tokens: the rules (~950 characters) plus the
#: best-ranked facts. ``CHAT_LOCAL_BRIEF_MAX_CHARS`` overrides it.
DEFAULT_LOCAL_BRIEF_CHARS: Final = 2_400
LOCAL_BRIEF_ENV: Final = "CHAT_LOCAL_BRIEF_MAX_CHARS"

#: A first byte this often keeps the stream visibly alive through a long prefill.
DEFAULT_HEARTBEAT_S: Final = 5.0


def estimate_tokens(text: str) -> int:
    """A rough prompt-token count: characters / 4, rounded up. An estimate, not a tokenizer."""
    return int(-(-len(text or "") // CHARS_PER_TOKEN))


def _float_env(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = (os.getenv(name, "") or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= minimum else default


def local_profile() -> bool:
    """Whether the first model the chat chain would try is a local one.

    Reads the chain only (no network, no probe). ``CHAT_LOCAL_PROFILE=0`` turns
    the shrunken prompt off, ``=1`` forces it on; unset means "decide from the
    chain". Never raises: if the chain cannot be resolved the answer is False
    and the prompt is unchanged.
    """
    forced = (os.getenv("CHAT_LOCAL_PROFILE", "") or "").strip().lower()
    if forced in ("0", "false", "no", "off"):
        return False
    if forced in ("1", "true", "yes", "on"):
        return True
    try:
        from ai.gateway.chain import LOCAL_PROVIDER, resolve_chain

        legs = list(resolve_chain("reasoning"))
    except Exception:
        return False
    return bool(legs) and legs[0].provider == LOCAL_PROVIDER


def local_brief_max_chars() -> int:
    """``CHAT_LOCAL_BRIEF_MAX_CHARS``, never below the rules (the caller floors it)."""
    raw = (os.getenv(LOCAL_BRIEF_ENV, "") or "").strip()
    if not raw:
        return DEFAULT_LOCAL_BRIEF_CHARS
    try:
        return max(1, int(raw))
    except ValueError:
        return DEFAULT_LOCAL_BRIEF_CHARS


def heartbeat_s() -> float:
    """Seconds between keep-alive frames while no text has arrived. 0 turns them off."""
    return _float_env("CHAT_HEARTBEAT_S", DEFAULT_HEARTBEAT_S)


def hosted_first_byte_s() -> float | None:
    """The first-byte cap for a hosted leg ahead of a later leg; None = no cap."""
    from ai.gateway.client import hosted_leg_cap_s

    return hosted_leg_cap_s()


# A turn "can use a lookup" when it names live account or platform state. The
# list mirrors the five read-only tools in ``ai.assistant.agentic`` (chart, the
# user's risk snapshot, the user's balance, platform health, recent incidents).
# A miss costs the lookup on a LOCAL model only: the user can say "check my
# balance", which matches.
_LOOKUP: Final = re.compile(
    r"\b(?:balance|equity|margin|drawdown|exposure|risk|positions?|pnl|p&l|price|quote|chart|candles?|"
    r"xauusd|gold|eurusd|gbpusd|usdjpy|health|healthy|status|incidents?|outage|latency|uptime|kill ?switch|halted)\b",
    re.IGNORECASE,
)


def needs_lookup(message: str) -> bool:
    """Whether the question could be answered by one of the read-only lookups.

    Deliberately generous: a false positive costs one tool protocol block on a
    local model; a false negative would withhold a lookup the user asked for.

    Also true whenever the card selector (``ai.generative_ui.intent.select``)
    picks a lookup, so the two can never disagree: a question that gets a card
    is never answered by a model that was sent no lookup protocol (measured
    2026-12-08: 7 of the 44 frozen cases did, e.g. "Is the platform up?").
    """
    if _LOOKUP.search(message or ""):
        return True
    from ai.generative_ui.intent import select

    return select(message or "").tool is not None


@dataclass(frozen=True)
class TurnTiming:
    """What one finished chat turn cost, measured in this process."""

    at: float
    provider: str | None
    model: str | None
    local: bool
    prompt_tokens: int | None
    first_token_ms: float | None
    total_ms: float | None
    tokens_out: int | None
    mode: str
    profile: str

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["at"] = round(self.at, 3)
        return out


_LOCK = threading.Lock()
_RECENT: deque[TurnTiming] = deque(maxlen=20)


def record_turn(**fields: Any) -> TurnTiming:
    """Remember one finished turn. Never raises."""
    timing = TurnTiming(at=time.time(), **fields)
    with _LOCK:
        _RECENT.append(timing)
    return timing


def reset() -> None:
    with _LOCK:
        _RECENT.clear()


def snapshot() -> dict[str, Any]:
    """The latency block of ``GET /api/chat/status``: last turn and medians. Numbers only."""
    with _LOCK:
        turns = list(_RECENT)
    firsts = sorted(t.first_token_ms for t in turns if t.first_token_ms is not None)
    median = None
    if firsts:
        mid = len(firsts) // 2
        median = firsts[mid] if len(firsts) % 2 else (firsts[mid - 1] + firsts[mid]) / 2
    return {
        "turns_recorded": len(turns),
        "last": turns[-1].as_dict() if turns else None,
        "median_first_token_ms": None if median is None else round(median, 1),
        "profile": "local" if local_profile() else "full",
        "local_brief_max_chars": local_brief_max_chars(),
        "num_ctx": DEFAULT_NUM_CTX,
        "heartbeat_s": heartbeat_s(),
        "hosted_first_byte_s": hosted_first_byte_s(),
    }


WARM_ENV: Final = "CHAT_WARM_PREFIX"


def warm_enabled() -> bool:
    """``CHAT_WARM_PREFIX=true`` asks for the prefix to be evaluated once at startup. Off by default."""
    return (os.getenv(WARM_ENV, "") or "").strip().lower() in ("1", "true", "yes", "on")


__all__ = [
    "WARM_ENV",
    "warm_enabled",
    "DEFAULT_KEEP_ALIVE",
    "DEFAULT_NUM_CTX",
    "DEFAULT_NUM_PREDICT",
    "TurnTiming",
    "estimate_tokens",
    "heartbeat_s",
    "hosted_first_byte_s",
    "local_brief_max_chars",
    "local_profile",
    "needs_lookup",
    "record_turn",
    "reset",
    "snapshot",
]
