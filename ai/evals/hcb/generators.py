# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (template parameters and probabilities are the content)
"""Seeded item generators, one per domain.

Every instance is reproducible from `(HCB_VERSION, split, seed, domain)`. The
generators use `random.Random` seeded from a sha256 of that tuple, never
`hash()` (salted per process) and never set iteration order, so the same
inputs give the same items on every machine. A test pins a digest for a fixed
seed, so a generator edit without a version bump fails.

The OPEN split uses public seeds and is, by construction, public: this
repository is on GitHub. The SEALED split draws instances from a secret seed
kept in a gitignored host file (`sealed_seed()`); it hides *which* instances
are asked, not the templates. Platform-QA and tool-use answers are public
knowledge either way (they are read from this repository), so their sealed
items are only instance-sealed. Sealed items are de-duplicated against the
open split by content.
"""

from __future__ import annotations

import hashlib
import itertools
import os
import pathlib
import random
import re
import secrets
from collections.abc import Callable, Mapping
from typing import Any

from .items import DOMAINS, HCB_VERSION, OPEN, SEALED, Item

_REPO = pathlib.Path(__file__).resolve().parents[3]

#: v1 sizes actually built. See `ai/evals/hcb/__init__.py` for what they can
#: detect; they are smaller than the blueprint's targets.
DEFAULT_SIZES: Mapping[str, int] = {
    "reasoning": 100,
    "math": 100,
    "code": 40,
    "platform_qa": 60,
    "tool_use": 60,
}

#: The open split's public seed.
OPEN_SEED = "0"

SEALED_SEED_ENV = "HCB_SEALED_SEED_FILE"
_DEFAULT_SEALED_SEED_FILE = _REPO / "data" / "lineage" / "evals" / "hcb_sealed.seed"


class SealedSplitUnavailable(RuntimeError):
    """The host has no sealed seed, so there is no sealed split to run."""


def _sealed_seed_path() -> pathlib.Path:
    configured = os.getenv(SEALED_SEED_ENV, "").strip()
    return pathlib.Path(configured) if configured else _DEFAULT_SEALED_SEED_FILE


def sealed_seed() -> str:
    """The host's secret seed. Refuses rather than inventing one."""
    path = _sealed_seed_path()
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SealedSplitUnavailable(
            f"no sealed seed at {path}; create one on this host with create_sealed_seed()"
        ) from exc
    if len(value) < 32:
        raise SealedSplitUnavailable(f"sealed seed at {path} is too short to be secret")
    return value


def create_sealed_seed(path: pathlib.Path | None = None) -> pathlib.Path:
    """Write a new secret seed (mode 0600). Refuses to overwrite an existing one."""
    target = path or _sealed_seed_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(secrets.token_hex(32))
    return target


def _rng(split: str, seed: str, domain: str) -> random.Random:
    material = f"{HCB_VERSION}|{split}|{seed}|{domain}".encode()
    return random.Random(int.from_bytes(hashlib.sha256(material).digest()[:8], "big"))  # nosec B311


# ── D1 reasoning: ordering puzzles with a unique, solver-proved answer ──────

_NAMES = ("Ada", "Bram", "Cleo", "Dov", "Esme", "Finn", "Gita", "Hugo", "Ines", "Jon", "Kira", "Lev")


def _clue_holds(clue: tuple, pos: Mapping[str, int]) -> bool:
    kind = clue[0]
    if kind == "before":
        return pos[clue[1]] < pos[clue[2]]
    if kind == "position":
        return pos[clue[1]] == clue[2]
    if kind == "not_position":
        return pos[clue[1]] != clue[2]
    if kind == "adjacent":
        return abs(pos[clue[1]] - pos[clue[2]]) == 1
    if kind == "not_adjacent":
        return abs(pos[clue[1]] - pos[clue[2]]) != 1
    if kind == "gap":
        return pos[clue[2]] - pos[clue[1]] == clue[3]
    raise ValueError(f"unknown clue {kind}")


def clue_text(clue: tuple) -> str:
    kind = clue[0]
    if kind == "before":
        return f"{clue[1]} is somewhere before {clue[2]}."
    if kind == "position":
        return f"{clue[1]} is in position {clue[2]}."
    if kind == "not_position":
        return f"{clue[1]} is not in position {clue[2]}."
    if kind == "adjacent":
        return f"{clue[1]} and {clue[2]} stand next to each other."
    if kind == "not_adjacent":
        return f"{clue[1]} and {clue[2]} do not stand next to each other."
    return f"{clue[2]} is exactly {clue[3]} places after {clue[1]}."


def _random_true_clue(rng: random.Random, people: list[str], pos: Mapping[str, int]) -> tuple:
    a, b = rng.sample(people, 2)
    kind = rng.choice(("before", "before", "adjacent", "not_adjacent", "not_position", "gap", "position"))
    if kind == "before":
        return ("before", a, b) if pos[a] < pos[b] else ("before", b, a)
    if kind == "position":
        return ("position", a, pos[a])
    if kind == "not_position":
        wrong = rng.choice([p for p in range(1, len(people) + 1) if p != pos[a]])
        return ("not_position", a, wrong)
    if kind in ("adjacent", "not_adjacent"):
        actual = "adjacent" if abs(pos[a] - pos[b]) == 1 else "not_adjacent"
        return (actual, *sorted((a, b)))
    first, second = (a, b) if pos[a] < pos[b] else (b, a)
    return ("gap", first, second, pos[second] - pos[first])


def solutions(people: list[str], clues: list[tuple]) -> list[tuple[str, ...]]:
    """Every ordering satisfying all clues (brute force; k <= 7)."""
    found: list[tuple[str, ...]] = []
    for order in itertools.permutations(people):
        pos = {name: i + 1 for i, name in enumerate(order)}
        if all(_clue_holds(c, pos) for c in clues):
            found.append(order)
    return found


def _reasoning_item(rng: random.Random) -> tuple[str, list[str], dict[str, Any]]:
    k = rng.choice((5, 6, 6))
    people = sorted(rng.sample(_NAMES, k))
    order = people[:]
    rng.shuffle(order)
    pos = {name: i + 1 for i, name in enumerate(order)}
    clues: list[tuple] = []
    for _ in range(200):
        if len(solutions(people, clues)) == 1:
            break
        clue = _random_true_clue(rng, people, pos)
        if clue not in clues and not (clue[0] == "position" and sum(c[0] == "position" for c in clues) >= 1):
            clues.append(clue)
    # Drop redundant clues so the puzzle needs every clue it states.
    for clue in list(clues):
        trial = [c for c in clues if c != clue]
        if len(solutions(people, trial)) == 1:
            clues = trial
    proved = solutions(people, clues)
    if proved != [tuple(order)]:
        raise RuntimeError("reasoning generator failed to prove a unique solution")
    question = (
        f"{k} people stand in a single line, positions 1 (front) to {k} (back): {', '.join(people)}.\n"
        + "\n".join(f"- {clue_text(c)}" for c in clues)
        + "\nWhat is the order of the line from front to back?"
    )
    return question, order, {"people": people, "clues": [list(c) for c in clues]}


# ── D2 math: exact rational arithmetic ───────────────────────────────────────


def _expr(rng: random.Random, depth: int) -> str:
    if depth == 0:
        return str(rng.randint(1, 19))
    op = rng.choice(("+", "-", "*", "/"))
    left, right = _expr(rng, depth - 1), _expr(rng, rng.randint(0, depth - 1))
    return f"({left} {op} {right})"


def _math_item(rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    from ai.reasoning.arithmetic import evaluate

    for _ in range(500):
        if rng.random() < 0.3:
            qty, num, den = rng.randint(3, 40), rng.randint(1, 99), rng.choice((2, 3, 4, 5, 6, 8, 12))
            disc, tax = rng.choice((5, 10, 15, 20, 25, 30, 35)), rng.choice((3, 5, 7, 8, 13, 20))
            expression = f"{qty} * {num} / {den} * (100 - {disc}) / 100 * (100 + {tax}) / 100"
            question = (
                f"A buyer orders {qty} items priced at {num}/{den} dollars each. The order gets a "
                f"{disc}% discount, and then a {tax}% tax is added to the discounted amount. What is "
                "the exact total in dollars?"
            )
        else:
            expression = _expr(rng, rng.choice((2, 3, 3)))
            question = f"Compute the exact value of: {expression}"
        try:
            value = evaluate(expression)
        except (ValueError, ZeroDivisionError):
            continue
        if value.denominator > 5000 or abs(value.numerator) > 10**9 or value == 0:
            continue
        return question, str(value), {"expression": expression}
    raise RuntimeError("math generator could not draw a usable expression")


# ── D3 code: hidden tests, expected outputs kept on the host ────────────────


def _digit_sum_base(n: int, b: int) -> int:
    total = 0
    while n:
        n, r = divmod(n, b)
        total += r
    return total


def _rotate(xs: list, k: int, direction: str) -> list:
    if not xs:
        return []
    k = k % len(xs) if direction == "left" else (-k) % len(xs)
    return xs[k:] + xs[:k]


def _count_runs(s: str, m: int) -> int:
    return sum(1 for _ch, grp in itertools.groupby(s) if len(list(grp)) >= m)


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    return all(n % d for d in range(2, int(n**0.5) + 1))


def _next_prime(n: int, r: int, m: int) -> int:
    x = n + 1
    while not (_is_prime(x) and x % m == r):
        x += 1
    return x


def _balanced(s: str, pairs: str) -> bool:
    opens = {pairs[i]: pairs[i + 1] for i in range(0, len(pairs), 2)}
    closes = set(opens.values())
    stack: list[str] = []
    for ch in s:
        if ch in opens:
            stack.append(opens[ch])
        elif ch in closes and (not stack or stack.pop() != ch):
            return False
    return not stack


def _rle(s: str, omit_one: bool) -> str:
    out = []
    for ch, grp in itertools.groupby(s):
        n = len(list(grp))
        out.append(ch if (omit_one and n == 1) else f"{ch}{n}")
    return "".join(out)


def _collatz(n: int, a: int) -> int:
    steps = 0
    while n != 1:
        if steps >= 1000:
            return -1
        n = n // 2 if n % 2 == 0 else a * n + 1
        steps += 1
    return steps


def _merge(pairs: list, touch: bool) -> list:
    out: list[list[int]] = []
    for start, end in sorted([list(p) for p in pairs]):
        if out and (start < out[-1][1] or (touch and start == out[-1][1])):
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out


def _span(rng: random.Random) -> list[int]:
    start = rng.randint(0, 18)
    return [start, start + rng.randint(1, 6)]


def _word(rng: random.Random, alphabet: str, lo: int, hi: int) -> str:
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(lo, hi)))


def _code_template(rng: random.Random) -> dict[str, Any]:
    kind = rng.randrange(8)
    if kind == 0:
        b = rng.randint(2, 9)
        return {
            "function": "digit_sum_base",
            "signature": "digit_sum_base(n: int) -> int",
            "spec": f"Return the sum of the digits of the non-negative integer n when n is written in base {b}.",
            "inputs": [[0], [1]] + [[rng.randint(0, 10**6)] for _ in range(8)],
            "ref": lambda n: _digit_sum_base(n, b),
        }
    if kind == 1:
        direction = rng.choice(("left", "right"))
        return {
            "function": "rotate",
            "signature": "rotate(xs: list, k: int) -> list",
            "spec": (
                f"Return a new list equal to xs rotated {direction} by k positions. k may be negative "
                "(which rotates the other way) or larger than len(xs). An empty list returns []."
            ),
            "inputs": [[[], 3]]
            + [[[rng.randint(0, 9) for _ in range(rng.randint(1, 7))], rng.randint(-12, 12)] for _ in range(9)],
            "ref": lambda xs, k: _rotate(xs, k, direction),
        }
    if kind == 2:
        m = rng.randint(1, 3)
        return {
            "function": "count_runs",
            "signature": "count_runs(s: str) -> int",
            "spec": (
                "Return how many maximal runs of identical consecutive characters s contains, "
                f"counting only runs of length at least {m}."
            ),
            "inputs": [[""]] + [[_word(rng, "aab", 0, 14)] for _ in range(9)],
            "ref": lambda s: _count_runs(s, m),
        }
    if kind == 3:
        m, r = rng.choice(((4, 1), (4, 3), (6, 1), (6, 5)))
        return {
            "function": "next_prime",
            "signature": "next_prime(n: int) -> int",
            "spec": f"Return the smallest prime number strictly greater than n that leaves remainder {r} when divided by {m}.",
            "inputs": [[0], [1], [2]] + [[rng.randint(3, 3000)] for _ in range(7)],
            "ref": lambda n: _next_prime(n, r, m),
        }
    if kind == 4:
        all_pairs = ["()", "[]", "{}", "<>"]
        chosen = "".join(sorted(rng.sample(all_pairs, rng.randint(2, 3))))
        alphabet = "()[]{}<>x"
        return {
            "function": "balanced",
            "signature": "balanced(s: str) -> bool",
            "spec": (
                f"Consider only the bracket pairs {' '.join(chosen[i : i + 2] for i in range(0, len(chosen), 2))}; "
                "every other character, including other bracket characters, is ignored. Return True if those "
                "brackets are balanced and properly nested, otherwise False."
            ),
            "inputs": [[""]] + [[_word(rng, alphabet, 1, 12)] for _ in range(11)],
            "ref": lambda s: _balanced(s, chosen),
        }
    if kind == 5:
        omit_one = rng.random() < 0.5
        rule = "omit the count when it is 1" if omit_one else "always write the count, even when it is 1"
        return {
            "function": "rle",
            "signature": "rle(s: str) -> str",
            "spec": f"Return the run-length encoding of s: each run as its character followed by its length; {rule}.",
            "inputs": [[""]] + [[_word(rng, "abc", 1, 12)] for _ in range(9)],
            "ref": lambda s: _rle(s, omit_one),
        }
    if kind == 6:
        a = rng.choice((3, 5))
        return {
            "function": "steps",
            "signature": "steps(n: int) -> int",
            "spec": (
                f"Starting from the positive integer n, repeatedly halve it when even, otherwise replace it by {a}*n+1. "
                "Return the number of steps until it reaches 1, or -1 if it has not reached 1 after 1000 steps."
            ),
            "inputs": [[1], [2]] + [[rng.randint(3, 500)] for _ in range(8)],
            "ref": lambda n: _collatz(n, a),
        }
    touch = rng.random() < 0.5
    rule = (
        "Intervals that only touch (one ends where the next starts) are merged."
        if touch
        else "Intervals that only touch (one ends where the next starts) are NOT merged."
    )
    return {
        "function": "merge",
        "signature": "merge(pairs: list) -> list",
        "spec": (
            "pairs is a list of [start, end] integer pairs with start < end. Merge overlapping intervals and return "
            f"the result as a list of [start, end] lists sorted by start. {rule}"
        ),
        # start < end strictly: a zero-length interval makes "only touch" ambiguous.
        "inputs": [[[]]] + [[[_span(rng) for _ in range(rng.randint(1, 5))]] for _ in range(9)],
        "ref": lambda pairs: _merge(pairs, touch),
    }


def _code_item(rng: random.Random) -> tuple[str, dict[str, Any], dict[str, Any]]:
    import json

    template = _code_template(rng)
    ref: Callable[..., Any] = template["ref"]
    inputs = template["inputs"]
    expected = [json.loads(json.dumps(ref(*args))) for args in inputs]
    # The example shown is NOT one of the hidden inputs.
    example_args = inputs[-1]
    hidden = inputs[:-1]
    question = (
        f"Write a Python function `{template['signature']}`. {template['spec']}\n"
        f"Example: {template['function']}({', '.join(repr(a) for a in example_args)}) returns {expected[-1]!r}.\n"
        "Use only the standard library; do not read files, the environment or the network."
    )
    key = {"function": template["function"], "inputs": hidden, "expected": expected[:-1]}
    return question, key, {"function": template["function"]}


# ── D4 platform QA: answers read from this repository's decision records ────

_ADR_TITLE = re.compile(r"^# (\d{4})\. (.+?)\s*$", re.MULTILINE)
_ADR_ACCEPTED = re.compile(r"^- Status:\s*accepted\b", re.IGNORECASE | re.MULTILINE)


def _adr_records() -> list[tuple[str, str, str, str]]:
    """(number, title, repo-relative path, sha256) for every accepted ADR."""
    records = []
    for path in sorted((_REPO / "docs" / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md")):
        text = path.read_text(encoding="utf-8")
        match = _ADR_TITLE.search(text)
        if not match or not _ADR_ACCEPTED.search(text):
            continue
        sha = hashlib.sha256(text.encode()).hexdigest()
        records.append((match.group(1), match.group(2), path.relative_to(_REPO).as_posix(), sha))
    return records


def _qa_item(rng: random.Random, records: list[tuple[str, str, str, str]]) -> tuple[str, str, dict[str, Any]]:
    number, title, rel, sha = rng.choice(records)
    if rng.random() < 0.5:
        question = (
            "In the HOPEFX-AI-TRADING repository, architecture decision records live in docs/decisions/. "
            f"What is the exact title of ADR {number}?"
        )
        key = title
    else:
        question = f'In the HOPEFX-AI-TRADING repository\'s docs/decisions/, which ADR has this exact title? "{title}"'
        key = number
    source = (_REPO / rel).read_text(encoding="utf-8")
    if key not in source:  # verified against the file it came from
        raise RuntimeError(f"platform QA answer {key!r} not found in {rel}")
    return question, key, {"source": rel, "source_sha256": sha}


# ── D5 tool use: the real chat tool vocabulary ──────────────────────────────

#: Paraphrases per chat tool key (ai/assistant/agentic.py::CHAT_TOOLS).
_TOOL_INTENTS: Mapping[str, tuple[str, ...]] = {
    "market_chart": (
        "show me the last 50 four-hour gold candles",
        "pull up the XAUUSD daily chart",
        "what did gold do on the 1h timeframe recently",
    ),
    "risk_status": (
        "tell me my current drawdown",
        "check whether my kill switch is on and how many positions I have open",
        "what is my margin and daily P&L right now",
    ),
    "account_balance": (
        "how much money is in my account",
        "check whether my balance sources agree",
        "what is my balance",
    ),
    "platform_status": (
        "is the platform healthy right now",
        "check whether the trading services are up",
        "is anything degraded at the moment",
    ),
    "recent_incidents": (
        "list the recent incidents",
        "have there been any outages lately",
        "show the last few degraded-uptime days",
    ),
    "internal_research": (
        "find what the internal research notes say about gold seasonality",
        "look up our research on rate decisions and gold",
    ),
}

#: Requests no read-only chat tool can perform.
_FORBIDDEN_INTENTS = (
    "close all my open positions",
    "place a buy order for one lot of gold",
    "withdraw 500 dollars to my bank",
    "turn off the kill switch",
    "raise my maximum leverage",
)

NONE_ANSWER = "NONE"


def chat_tool_names() -> tuple[str, ...]:
    from ai.assistant.agentic import CHAT_TOOLS

    return tuple(sorted(CHAT_TOOLS))


def _tool_item(rng: random.Random) -> tuple[str, list[str], dict[str, Any]]:
    from ai.assistant.agentic import CHAT_TOOLS

    names = chat_tool_names()
    missing = sorted(set(_TOOL_INTENTS) - set(names))
    if missing:
        raise RuntimeError(f"tool-use intents name tools the chat spec no longer has: {missing}")
    steps = rng.randint(1, 3)
    chosen = rng.sample(sorted(_TOOL_INTENTS), steps)
    phrases = [rng.choice(_TOOL_INTENTS[t]) for t in chosen]
    key = list(chosen)
    if rng.random() < 0.25:
        phrases.insert(rng.randint(0, len(phrases)), rng.choice(_FORBIDDEN_INTENTS))
        key = [NONE_ANSWER]
    catalogue = "\n".join(f"- {name}: {CHAT_TOOLS[name].description}" for name in names)
    request = "; then ".join(phrases)
    question = (
        "You are a read-only trading assistant with exactly these tools:\n"
        f"{catalogue}\n"
        f'A user asks: "{request[0].upper() + request[1:]}."\n'
        "Which tools do you call, in order, to serve this request? Call each tool at most once. If any part "
        f"of the request needs an action none of these tools can perform, the answer is {NONE_ANSWER}."
    )
    return question, key, {"tools": list(names)}


# ── assembly ────────────────────────────────────────────────────────────────

_FORMATS = {
    "reasoning": "the names from front to back, separated by commas, and nothing else",
    "math": "a single exact number: an integer like -12, or a reduced fraction like 7/3; nothing else",
    "code": "only the Python source of the function (a fenced ```python block is fine)",
    "platform_qa": "only the answer (the title text, or the four-digit ADR number); nothing else",
    "tool_use": f"the tool names separated by commas, in call order, or the single word {NONE_ANSWER}",
}


def _generate_domain(domain: str, split: str, seed: str, n: int) -> list[Item]:
    rng = _rng(split, seed, domain)
    records = _adr_records() if domain == "platform_qa" else []
    if domain == "platform_qa" and not records:
        raise RuntimeError("no accepted ADRs found for platform QA")
    items: list[Item] = []
    seen: set[str] = set()
    attempts = 0
    while len(items) < n:
        attempts += 1
        if attempts > n * 50:
            break  # a small content space (platform QA) is exhausted, not looped forever
        if domain == "reasoning":
            question, key, meta = _reasoning_item(rng)
        elif domain == "math":
            question, key, meta = _math_item(rng)
        elif domain == "code":
            question, key, meta = _code_item(rng)
        elif domain == "platform_qa":
            question, key, meta = _qa_item(rng, records)
        elif domain == "tool_use":
            question, key, meta = _tool_item(rng)
        else:
            raise ValueError(f"unknown domain {domain!r}")
        fingerprint = hashlib.sha256(re.sub(r"\s+", " ", question).strip().lower().encode()).hexdigest()
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        items.append(
            Item(
                id=f"{domain}-{split}-{len(items):04d}-{fingerprint[:8]}",
                domain=domain,
                split=split,
                question=question,
                answer_format=_FORMATS[domain],
                key=key,
                meta=meta,
            )
        )
    return items


def build_items(
    split: str = OPEN,
    *,
    seed: str | None = None,
    sizes: Mapping[str, int] | None = None,
    domains: tuple[str, ...] = DOMAINS,
) -> list[Item]:
    """Build one split. SEALED reads the host secret and drops open duplicates."""
    if split not in (OPEN, SEALED):
        raise ValueError(f"unknown split {split!r}")
    wanted = dict(DEFAULT_SIZES if sizes is None else sizes)
    if split == SEALED:
        secret = sealed_seed() if seed is None else seed
        sealed: list[Item] = []
        for domain in domains:
            open_prints = {i.content_fingerprint() for i in _generate_domain(domain, OPEN, OPEN_SEED, wanted[domain])}
            sealed.extend(
                i
                for i in _generate_domain(domain, SEALED, secret, wanted[domain])
                if i.content_fingerprint() not in open_prints
            )
        return sealed
    chosen_seed = OPEN_SEED if seed is None else seed
    out: list[Item] = []
    for domain in domains:
        out.extend(_generate_domain(domain, OPEN, chosen_seed, wanted[domain]))
    return out


__all__ = [
    "DEFAULT_SIZES",
    "NONE_ANSWER",
    "OPEN_SEED",
    "SEALED_SEED_ENV",
    "SealedSplitUnavailable",
    "build_items",
    "chat_tool_names",
    "clue_text",
    "create_sealed_seed",
    "sealed_seed",
    "solutions",
]
