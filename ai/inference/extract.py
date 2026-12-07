# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Take the model's final answer out of its working (technique 2), strictly.

The rule is that the extractor never guesses. It returns an answer only when

1. the reply MARKS one (a `FINAL ANSWER:` line, or a LaTeX `\\boxed{}` for
   math), and every marked value is the same answer; or
2. the whole reply is already in the task's format.

Anything else is `None` with a status saying why: nothing marked
(`none_found`), two different marked answers (`ambiguous`), or a marked value
that is not in the format (`invalid`). It never takes "the last number in the
text", the first name list it sees, or a value it had to repair.

Only lossless normalisations are applied, each one tested: surrounding
whitespace, `**bold**` asterisks, backticks, quotes and `$...$`; a trailing full stop
(the scorer drops it too); a Unicode minus sign; `\\frac{a}{b}` / `\\dfrac{a}{b}`
written as `a/b`; comma spacing in a name or tool list; `none` for NONE. A
reply the extractor cannot read is passed through unchanged by
`with_extraction`, so it is scored exactly as it would have been without it.
"""

from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ai.evals.hcb.generators import NONE_ANSWER
from ai.evals.hcb.scorers import parse_exact_number

from .formats import FINAL_MARKER, _Wrapper, hcb_domain_of, question_part

MARKED = "marked"
WHOLE = "whole"
NONE_FOUND = "none_found"
AMBIGUOUS = "ambiguous"
INVALID = "invalid"
UNKNOWN_TASK = "unknown_task"


@dataclass(frozen=True)
class Extraction:
    answer: str | None
    status: str
    domain: str | None

    @property
    def ok(self) -> bool:
        return self.answer is not None


def text_of(response: Any) -> str:
    """The text of an answerer's response (a str, or an object with `.text`)."""
    if isinstance(response, str):
        return response
    return str(getattr(response, "text", "") or "")


_MARKER_LINE = re.compile(
    rf"^\s*[*_#>\s]*{re.escape(FINAL_MARKER)}\s*[*_]*\s*[:\uff1a]\s*(?P<value>.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_BOXED = re.compile(r"\\boxed\{(?P<value>(?:[^{}]|\{[^{}]*\})*)\}")
_FRAC = re.compile(r"^(?P<sign>[-+]?)\\d?frac\{\s*(?P<num>[-+]?\d+)\s*\}\{\s*(?P<den>\d+)\s*\}$")
_FENCE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.DOTALL)
_PEOPLE = re.compile(r"positions 1 \(front\) to \d+ \(back\): (?P<names>[^\n]+?)\.\n")
_FUNCTION = re.compile(r"Write a Python function `(?P<name>[A-Za-z_]\w*)\(")
_IDENT = re.compile(r"^[A-Za-z_]\w*$")


def _clean(value: str) -> str:
    """Lossless surface normalisation of one marked value."""
    text = value.strip()
    for _ in range(4):
        before = text
        text = text.strip("*").strip()  # markdown emphasis, on either side
        for left, right in (("`", "`"), ("$", "$"), ('"', '"'), ("'", "'"), ("\u201c", "\u201d")):
            if len(text) >= len(left) + len(right) and text.startswith(left) and text.endswith(right):
                text = text[len(left) : len(text) - len(right)].strip()
        if text.endswith(".") and not text.endswith(".."):
            text = text[:-1].rstrip()
        if text == before:
            break
    return text.replace("\u2212", "-")


def _math(value: str) -> str | None:
    text = value.replace(" ", "")
    frac = _FRAC.match(text)
    if frac:
        num = int(frac.group("num"))
        num = -num if frac.group("sign") == "-" else num
        text = f"{num}/{frac.group('den')}"
    parsed = parse_exact_number(text)
    return None if parsed is None else text.lstrip("+")


def _list(value: str) -> list[str]:
    return [part.strip().strip("`").strip() for part in value.split(",")]


def _reasoning(value: str, question: str) -> str | None:
    names = _list(value)
    people = _PEOPLE.search(question)
    if people is None or any(not _IDENT.match(n) for n in names):
        return None
    if sorted(names) != sorted(_list(people.group("names"))):
        return None
    return ", ".join(names)


def _tools(value: str) -> str | None:
    names = _list(value)
    if not names or any(not _IDENT.match(n) for n in names):
        return None
    if [n.upper() for n in names] == [NONE_ANSWER]:
        return NONE_ANSWER
    return ", ".join(names)


def _platform_qa(value: str) -> str | None:
    return value if value and "\n" not in value else None


def _validate(domain: str, value: str, question: str) -> str | None:
    value = _clean(value)
    if domain == "math":
        return _math(value)
    if domain == "reasoning":
        return _reasoning(value, question)
    if domain == "tool_use":
        return _tools(value)
    return _platform_qa(value)


def _defines(source: str, name: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    return any(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == name for n in tree.body)


def _code(question: str, text: str) -> Extraction:
    match = _FUNCTION.search(question)
    if match is None:
        return Extraction(None, INVALID, "code")
    name = match.group("name")
    blocks = [b for b in _FENCE.findall(text) if _defines(b, name)]
    distinct = list(dict.fromkeys(blocks))
    if len(distinct) == 1:
        return Extraction(distinct[0], MARKED, "code")
    if len(distinct) > 1:
        return Extraction(None, AMBIGUOUS, "code")
    if "```" not in text and _defines(text, name):
        return Extraction(text, WHOLE, "code")
    return Extraction(None, NONE_FOUND, "code")


def extract(prompt: str, reply: Any, *, domain: str | None = None) -> Extraction:
    """The final answer in `reply` to `prompt`, or `None` and the reason."""
    text = text_of(reply)
    domain = domain or hcb_domain_of(prompt)
    if domain is None:
        return Extraction(None, UNKNOWN_TASK, None)
    question = question_part(prompt) + "\n"
    if domain == "code":
        return _code(question, text)

    marked = [m.group("value") for m in _MARKER_LINE.finditer(text)]
    if domain == "math":
        marked += [m.group("value") for m in _BOXED.finditer(text)]
    if marked:
        checked = [_validate(domain, v, question) for v in marked]
        validated = [v for v in checked if v is not None]
        if len(validated) != len(checked):
            return Extraction(None, INVALID, domain)
        keys = {_identity(domain, v) for v in validated}
        if len(keys) > 1:
            return Extraction(None, AMBIGUOUS, domain)
        return Extraction(validated[-1], MARKED, domain)

    whole = _validate(domain, text, question) if text.strip() and "\n" not in text.strip() else None
    return Extraction(whole, WHOLE, domain) if whole is not None else Extraction(None, NONE_FOUND, domain)


def _identity(domain: str, value: str) -> Any:
    if domain == "math":
        return parse_exact_number(value)
    if domain == "platform_qa":
        return re.sub(r"\s+", " ", value).casefold()
    return value


class _Extracting(_Wrapper):
    def __init__(self, inner: Any, log: list | None) -> None:
        super().__init__(inner)
        self.log = log

    def __call__(self, prompt: str) -> str:
        reply = text_of(self._inner(prompt))
        got = extract(prompt, reply)
        if self.log is not None:
            self.log.append((hashlib.sha256(prompt.encode()).hexdigest(), got))
        return got.answer if got.answer is not None else reply


def with_extraction(answer: Callable[[str], Any], *, log: list | None = None) -> Callable[[str], str]:
    """An answerer that returns the extracted answer, or the raw reply if none.

    With `log`, each call appends `(sha256 of the prompt, Extraction)`, so a
    FORMAT_MISS can be split into unmarked, invalid and ambiguous replies.
    An exception from `answer` propagates, so the runner records an
    ANSWERER_ERROR rather than a wrong answer.
    """
    return _Extracting(answer, log)


__all__ = [
    "AMBIGUOUS",
    "INVALID",
    "MARKED",
    "NONE_FOUND",
    "UNKNOWN_TASK",
    "WHOLE",
    "Extraction",
    "extract",
    "text_of",
    "with_extraction",
]
