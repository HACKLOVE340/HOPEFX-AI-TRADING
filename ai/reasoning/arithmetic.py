# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Exact arithmetic evaluation and claim checking (crosswalk 3.4.07).

A model's arithmetic is checked, not trusted. ``evaluate`` parses an
expression with ``ast`` and computes it with ``fractions.Fraction`` -- no
``eval``, no names, no calls except a fixed whitelist, no float rounding.
``check_claim`` recomputes ``"<expr> = <value>"`` and says whether the stated
value is right (exactly, or within an explicit absolute tolerance).

Scope: + - * / // % ** (integer exponents, bounded), unary +/-, parentheses,
``abs``, ``min``, ``max``, ``round``. It is not a symbolic algebra system and
does not prove theorems.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

MAX_EXPONENT = 1000
MAX_LENGTH = 2000


class ArithmeticError_(ValueError):
    """Expression is outside the supported, safe subset."""


def _num(node: ast.AST) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        # float literals go through Decimal(str()) so 0.1 means 1/10, as written
        return Fraction(Decimal(str(node.value)))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _num(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp):
        a, b = _num(node.left), _num(node.right)
        op = node.op
        if isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Sub):
            return a - b
        if isinstance(op, ast.Mult):
            return a * b
        if isinstance(op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
            raise ZeroDivisionError("division by zero")
        if isinstance(op, ast.Div):
            return a / b
        if isinstance(op, ast.FloorDiv):
            return Fraction(a // b)
        if isinstance(op, ast.Mod):
            return a % b
        if isinstance(op, ast.Pow):
            if b.denominator != 1 or abs(b.numerator) > MAX_EXPONENT:
                raise ArithmeticError_("only bounded integer exponents are supported")
            if a == 0 and b < 0:
                raise ZeroDivisionError("zero to a negative power")
            return a ** int(b)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        args = [_num(x) for x in node.args]
        name = node.func.id
        if name == "abs" and len(args) == 1:
            return abs(args[0])
        if name in ("min", "max") and args:
            return min(args) if name == "min" else max(args)
        if name == "round" and len(args) in (1, 2):
            digits = int(args[1]) if len(args) == 2 else 0  # noqa: PLR2004
            return Fraction(round(args[0], digits))
    raise ArithmeticError_(f"unsupported syntax: {ast.dump(node)[:60]}")


def evaluate(expression: str) -> Fraction:
    if len(expression) > MAX_LENGTH:
        raise ArithmeticError_("expression too long")
    try:
        tree = ast.parse(expression.replace("^", "**").replace("×", "*").replace("÷", "/"), mode="eval")
    except SyntaxError as exc:
        raise ArithmeticError_(f"not an arithmetic expression: {exc.msg}") from exc
    return _num(tree.body)


@dataclass(frozen=True)
class ClaimCheck:
    expression: str
    claimed: Fraction
    actual: Fraction
    correct: bool
    error: Fraction


_CLAIM = re.compile(r"^(?P<expr>.+?)\s*=\s*(?P<value>[-+]?[\d_.,]+)\s*$")


def check_claim(claim: str, *, abs_tolerance: Fraction | str | int = 0) -> ClaimCheck:
    m = _CLAIM.match(claim.strip())
    if not m:
        raise ArithmeticError_("claim must look like '<expression> = <number>'")
    expr = m.group("expr")
    claimed = Fraction(Decimal(m.group("value").replace(",", "").replace("_", "")))
    actual = evaluate(expr)
    err = abs(actual - claimed)
    return ClaimCheck(expr, claimed, actual, err <= Fraction(abs_tolerance), err)
