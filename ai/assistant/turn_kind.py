"""What kind of chat turn this is, decided without a model.

Measured 2026-12-07 on a CPU-only box with Llama 3.2 3B (Q4_K_M, llama.cpp,
4 shared cores): "hi" was sent with the full platform brief and the tool
protocol, 3,743 prompt tokens, and the first token arrived after 278 s. The
same greeting with only the system prompt (399 tokens) answered its first
token in 0.6 s with the system prompt already cached, and the rules block adds
about 200 tokens more. A greeting needs neither the page list, the facts nor
the lookup tools, so it does not get them.

The classifier is deliberately narrow: a whole message that is ONLY a
greeting, a thank-you or a goodbye. "hi, what is my balance?" is a question
and gets the full brief and the tools. A miss costs a slower answer, never a
wrong one.
"""

from __future__ import annotations

import re
from typing import Final

#: Longest message that can still be small talk. "good morning hopefx assistant" is 29.
_MAX_CHARS: Final = 40

_GREETING: Final = r"(?:hi|hello|hey|hiya|howdy|yo|greetings|good (?:morning|afternoon|evening|day))"
_THANKS: Final = r"(?:thanks|thank you|thx|ty|cheers|much appreciated|great thanks|ok thanks|okay thanks)"
_BYE: Final = r"(?:bye|goodbye|good bye|see you|see ya|later|good night)"
_HOW: Final = r"(?:how are you|how are you doing|how's it going|hows it going|what's up|whats up|sup)"
_ADDRESS: Final = r"(?: (?:there|again|all|everyone|so much|very much|a lot|hopefx|assistant|hopefx assistant))*"

_SMALL_TALK: Final = re.compile(
    rf"^(?:{_GREETING}|{_THANKS}|{_BYE}|{_HOW}){_ADDRESS}$",
)
_KIND_OF: Final = (
    ("thanks", re.compile(rf"^{_THANKS}")),
    ("goodbye", re.compile(rf"^{_BYE}")),
)


def _normalise(message: str) -> str:
    text = (message or "").strip().lower()
    # Trailing punctuation and emoji carry no meaning for this decision.
    text = re.sub(r"[^\w\s']+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_small_talk(message: str) -> bool:
    """True only for a whole message that is a greeting, a thank-you or a goodbye."""
    if not message or len(message.strip()) > _MAX_CHARS:
        return False
    return bool(_SMALL_TALK.match(_normalise(message)))


def small_talk_kind(message: str) -> str | None:
    """'greeting', 'thanks' or 'goodbye' for small talk; None for anything else."""
    if not is_small_talk(message):
        return None
    text = _normalise(message)
    for kind, pattern in _KIND_OF:
        if pattern.match(text):
            return kind
    return "greeting"


__all__ = ["is_small_talk", "small_talk_kind"]
