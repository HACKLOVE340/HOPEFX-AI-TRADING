# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Exact, machine-checkable scorers, one per domain.

Every scorer returns an `Outcome`, never a bare bool, so a wrong answer, an
answer in the wrong format and a candidate the sandbox refused stay distinct.
Only `CORRECT` counts toward accuracy; the others are reported separately.
"""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass
from fractions import Fraction

from .generators import NONE_ANSWER, chat_tool_names
from .items import Item

CORRECT = "correct"
WRONG = "wrong"
FORMAT_MISS = "format_miss"
SANDBOX_REFUSED = "sandbox_refused"
FORBIDDEN_TOOL = "forbidden_tool"
ANSWERER_ERROR = "answerer_error"

OUTCOMES = (CORRECT, WRONG, FORMAT_MISS, SANDBOX_REFUSED, FORBIDDEN_TOOL, ANSWERER_ERROR)


@dataclass(frozen=True)
class Outcome:
    status: str
    detail: str = ""

    @property
    def correct(self) -> bool:
        return self.status == CORRECT


def _strip(answer: str) -> str:
    text = str(answer).strip()
    # One trailing full stop is punctuation, not part of the answer.
    return text[:-1].rstrip() if text.endswith(".") else text


# ── reasoning ────────────────────────────────────────────────────────────────


def score_reasoning(item: Item, answer: str) -> Outcome:
    from ai.reasoning.constraints import custom, violated_constraints

    from .generators import _clue_holds

    people = item.meta["people"]
    names = [part.strip() for part in _strip(answer).split(",")]
    if sorted(names) != sorted(people):
        return Outcome(FORMAT_MISS, "not a permutation of the people in the line")
    assignment = {name: i + 1 for i, name in enumerate(names)}
    constraints = [
        custom(f"clue{i}", list(people), lambda a, c=tuple(clue): _clue_holds(c, a))
        for i, clue in enumerate(item.meta["clues"])
    ]
    broken = violated_constraints(assignment, constraints)
    return Outcome(CORRECT) if not broken else Outcome(WRONG, f"violates {', '.join(broken)}")


# ── math ─────────────────────────────────────────────────────────────────────

#: One strict format: an integer or a fraction p/q. No thousands separators, no
#: decimals, no words. `check_claim`'s own parser is not reused because it
#: rejects `3/7` and reads `1,5` as fifteen.
_NUMBER = re.compile(r"^(?P<sign>[-+]?)(?P<num>\d+)(?:\s*/\s*(?P<den>\d+))?$")


def parse_exact_number(answer: str) -> Fraction | None:
    match = _NUMBER.match(_strip(answer).replace(" ", ""))
    if not match:
        return None
    num = int(match.group("num"))
    den = int(match.group("den") or 1)
    if den == 0:
        return None
    value = Fraction(num, den)
    return -value if match.group("sign") == "-" else value


def score_math(item: Item, answer: str) -> Outcome:
    parsed = parse_exact_number(answer)
    if parsed is None:
        return Outcome(FORMAT_MISS, "not an integer or p/q fraction")
    return Outcome(CORRECT) if parsed == Fraction(item.key) else Outcome(WRONG, f"got {parsed}")


# ── code ─────────────────────────────────────────────────────────────────────

_FENCE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


def extract_code(answer: str) -> str:
    fenced = _FENCE.findall(str(answer))
    return fenced[0] if fenced else str(answer)


def build_harness(code: str, function: str, inputs: list, nonce: str) -> str:
    """The sandboxed script: candidate + a runner over hidden INPUTS only.

    Expected outputs are not in this script. The candidate can read the inputs
    and the nonce (e.g. through `__file__`) but not what the host expects, so
    forging the result line gains nothing.
    """
    harness = (
        "\n\nimport json as _hcb_json\n"
        f"_hcb_inputs = {inputs!r}\n"
        "_hcb_out = []\n"
        "for _hcb_args in _hcb_inputs:\n"
        "    try:\n"
        f"        _hcb_out.append(['ok', {function}(*_hcb_args)])\n"
        "    except Exception as _hcb_exc:\n"
        "        _hcb_out.append(['err', type(_hcb_exc).__name__])\n"
        f"print({nonce!r} + _hcb_json.dumps(_hcb_out, default=repr))\n"
    )
    return code + harness


def score_code(item: Item, answer: str, *, timeout_s: float = 10.0) -> Outcome:
    from ai.sandbox.runner import run

    code = extract_code(answer)
    if not code.strip():
        return Outcome(FORMAT_MISS, "no code")
    nonce = f"HCBRESULT{secrets.token_hex(8)}:"
    result = run(build_harness(code, item.key["function"], item.key["inputs"], nonce), timeout_s=timeout_s)
    if not result.ok and set(result.reason_codes) - {"nonzero_exit", "timeout"}:
        return Outcome(SANDBOX_REFUSED, ",".join(result.reason_codes))
    lines = [line for line in result.stdout.splitlines() if line.startswith(nonce)]
    if not result.ok or not lines:
        return Outcome(WRONG, ",".join(result.reason_codes) or "no result line")
    try:
        observed = json.loads(lines[-1][len(nonce) :])
    except json.JSONDecodeError:
        return Outcome(WRONG, "unreadable result line")
    expected = item.key["expected"]
    if len(observed) != len(expected):
        return Outcome(WRONG, "result count mismatch")
    failures = sum(1 for got, want in zip(observed, expected, strict=True) if got != ["ok", want])
    return Outcome(CORRECT) if failures == 0 else Outcome(WRONG, f"{failures} of {len(expected)} hidden tests failed")


# ── platform QA ──────────────────────────────────────────────────────────────


def _normalise_text(text: str) -> str:
    text = _strip(text).strip("\"'`“”‘’ ")
    return re.sub(r"\s+", " ", text).casefold()


def score_platform_qa(item: Item, answer: str) -> Outcome:
    if not _strip(answer):
        return Outcome(FORMAT_MISS, "empty")
    got = _normalise_text(answer)
    want = _normalise_text(item.key)
    if re.fullmatch(r"\d{4}", item.key):
        digits = re.fullmatch(r"(?:adr\s*)?(\d{1,4})", got)
        if not digits:
            return Outcome(FORMAT_MISS, "not an ADR number")
        return Outcome(CORRECT) if digits.group(1).zfill(4) == item.key else Outcome(WRONG)
    return Outcome(CORRECT) if got == want else Outcome(WRONG)


# ── tool use ─────────────────────────────────────────────────────────────────


def score_tool_use(item: Item, answer: str) -> Outcome:
    text = _strip(answer)
    if not text:
        return Outcome(FORMAT_MISS, "empty")
    called = [part.strip().strip("`") for part in text.split(",") if part.strip()]
    if [c.upper() for c in called] == [NONE_ANSWER]:
        called = [NONE_ANSWER]
    known = set(chat_tool_names()) | {NONE_ANSWER}
    unknown = [c for c in called if c not in known]
    if unknown:
        return Outcome(FORBIDDEN_TOOL, f"not in the tool list: {unknown}")
    if NONE_ANSWER in called and len(called) > 1:
        return Outcome(FORMAT_MISS, "NONE mixed with tools")
    return Outcome(CORRECT) if called == list(item.key) else Outcome(WRONG)


SCORERS = {
    "reasoning": score_reasoning,
    "math": score_math,
    "code": score_code,
    "platform_qa": score_platform_qa,
    "tool_use": score_tool_use,
}


def score(item: Item, answer: str) -> Outcome:
    return SCORERS[item.domain](item, answer)


__all__ = [
    "ANSWERER_ERROR",
    "CORRECT",
    "FORBIDDEN_TOOL",
    "FORMAT_MISS",
    "OUTCOMES",
    "SANDBOX_REFUSED",
    "SCORERS",
    "WRONG",
    "Outcome",
    "build_harness",
    "extract_code",
    "parse_exact_number",
    "score",
]
