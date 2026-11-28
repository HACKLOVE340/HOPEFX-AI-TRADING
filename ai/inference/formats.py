# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Which task a prompt is, and the prompt scaffold (technique 1).

`hcb_domain_of` recognises an HCB prompt by its `Answer format:` line, so a
wrapper that sees only the prompt (which is all `run_benchmark` passes) knows
how to treat the reply. An unrecognised prompt maps to `None`, and every
technique then passes the task through untouched.

The scaffold appends one instruction: work it out if you need to, then end
with a final line in the scored format. On its own it cannot raise an HCB
score, because the reply still carries the working and the scorers require the
whole reply to be the answer; it is measured separately from, and together
with, the extractor (`extract.py`) so each part's contribution is visible.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from ai.evals.hcb.generators import _FORMATS

#: The marker the scaffold asks for and the extractor accepts.
FINAL_MARKER = "FINAL ANSWER"

_FORMAT_LINE = re.compile(r"^Answer format: (?P<fmt>.+?)\s*$", re.MULTILINE)
_BY_FORMAT = {fmt: domain for domain, fmt in _FORMATS.items()}

_INSTRUCTIONS = {
    "code": (
        "\n\nThink it through if you need to. Then give the complete function in exactly one "
        "```python fenced block, and nothing after it."
    ),
}
_DEFAULT_INSTRUCTION = (
    "\n\nWork it out step by step if you need to. Then end your reply with exactly one final line of the form\n"
    f"{FINAL_MARKER}: <answer>\n"
    "where <answer> is written exactly in the answer format above, with nothing else on that line."
)


def hcb_domain_of(prompt: str) -> str | None:
    """The HCB domain whose answer format this prompt states, or None."""
    for match in _FORMAT_LINE.finditer(str(prompt)):
        domain = _BY_FORMAT.get(match.group("fmt"))
        if domain is not None:
            return domain
    return None


def question_part(prompt: str) -> str:
    """The task text before the `Answer format:` line (the whole prompt if none)."""
    match = _FORMAT_LINE.search(str(prompt))
    return str(prompt)[: match.start()].rstrip() if match else str(prompt)


def instruction_for(domain: str) -> str:
    return _INSTRUCTIONS.get(domain, _DEFAULT_INSTRUCTION)


def scaffold_prompt(prompt: str) -> str:
    """The prompt with the final-line instruction appended; unknown tasks unchanged."""
    domain = hcb_domain_of(prompt)
    return prompt if domain is None else prompt + instruction_for(domain)


def off_host_of(inner: Any) -> bool:
    """Fail-closed: only an inner callable that declares `off_host=False` is local."""
    return getattr(inner, "off_host", True) is not False


class _Wrapper:
    """Base for wrappers: forwards `off_host` from the inner callable, live."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    @property
    def off_host(self) -> bool:
        return off_host_of(self._inner)


class _ScaffoldedAnswerer(_Wrapper):
    def __call__(self, prompt: str) -> Any:
        return self._inner(scaffold_prompt(prompt))


class _ScaffoldedSampler(_Wrapper):
    def __call__(self, prompt: str, index: int = 0) -> Any:
        return self._inner(scaffold_prompt(prompt), index)


def with_scaffold(answer: Callable[[str], Any]) -> Callable[[str], Any]:
    """An answerer that sends `scaffold_prompt(prompt)` to `answer`."""
    return _ScaffoldedAnswerer(answer)


def with_scaffold_sampler(sampler: Callable[[str, int], Any]) -> Callable[[str, int], Any]:
    """A sampler (`sampler(prompt, index)`) that sends the scaffolded prompt."""
    return _ScaffoldedSampler(sampler)


__all__ = [
    "FINAL_MARKER",
    "hcb_domain_of",
    "instruction_for",
    "off_host_of",
    "question_part",
    "scaffold_prompt",
    "with_scaffold",
    "with_scaffold_sampler",
]
