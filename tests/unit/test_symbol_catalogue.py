"""One instrument table, and the gate that reads it.

`api/symbol_catalogue.py` holds the instruments this platform trades. Everything
that needs to know which instruments exist reads it: `api/trading.py` serves it at
`GET /api/trading/symbols` and validates against it, `api/auth.py` derives the
default allowlist from its keys, and the frontend's shared catalogue mirrors it.

It is one module because the alternative was measured and failed twice. First an
allowlist literal in `api/auth.py` and a second in `api/server.py` disagreed about
ETHUSD, so the terminal offered an instrument the order route refused. That was
repaired by importing the literal — and then the **value** drifted instead of the
copy: eight permitted instruments against seventeen traded ones, so silver,
platinum, three indices, oil and two more forex pairs answered

    Symbol 'XAGUSD' is not in the permitted instrument list.

with HTTP 400 from market data and from order entry, live, on 2026-10-16. This
file is what makes that impossible rather than merely unlikely: the default is
computed from this table, and the assertions below fail if a second list appears.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols
from api.symbol_catalogue import SYMBOL_CATALOGUE

REPO = Path(__file__).resolve().parents[2]

#: The spec fields every instrument must carry. Not a schema for its own sake:
#: `pip_size` and `lot_size` are what the risk calculator sizes positions from, and
#: a missing one becomes a `KeyError` in a live order path rather than here.
REQUIRED_FIELDS = (
    "description",
    "category",
    "pip_size",
    "lot_size",
    "min_lot",
    "max_lot",
    "margin_rate",
    "swap_long",
    "swap_short",
    "trading_hours",
)

CATEGORIES = {"metals", "forex", "crypto", "indices", "commodities"}


def test_the_table_is_not_empty_and_every_instrument_is_fully_specified() -> None:
    assert len(SYMBOL_CATALOGUE) >= 2, "the instrument table looks truncated"
    for symbol, spec in SYMBOL_CATALOGUE.items():
        missing = [field for field in REQUIRED_FIELDS if field not in spec]
        assert not missing, f"{symbol} is missing {missing}"
        assert spec["category"] in CATEGORIES, f"{symbol} has category {spec['category']!r}"


def test_every_spec_is_a_number_a_sizing_formula_can_use() -> None:
    for symbol, spec in SYMBOL_CATALOGUE.items():
        assert isinstance(spec["pip_size"], (int, float)) and spec["pip_size"] > 0, symbol
        assert isinstance(spec["lot_size"], (int, float)) and spec["lot_size"] > 0, symbol
        assert 0 < spec["min_lot"] <= spec["max_lot"], symbol
        assert 0 <= spec["margin_rate"] < 1, f"{symbol} margin_rate is not a fraction"


def test_every_symbol_is_already_canonical() -> None:
    """The allowlist compares canonical spellings, so the table must hold them.

    `validate_order_symbol` canonicalises the incoming value and then tests
    membership. An entry stored as `XAU/USD` would therefore never match itself,
    which is a gate that refuses the instrument it was written for.
    """
    from utils.symbol import canonical

    for symbol in SYMBOL_CATALOGUE:
        assert canonical(symbol) == symbol, f"{symbol} is not the canonical spelling"


# ── the gate and the table are the same fact ──────────────────────────────────


def test_the_default_allowlist_is_exactly_the_traded_instruments() -> None:
    """Both directions. The second one is what let the divergence ship.

    `⊆` alone would have passed while the terminal offered nine instruments the
    gate refused, because the gate's list was only ever checked for symbols it
    *shouldn't* have had.
    """
    permitted = parse_allowed_symbols(DEFAULT_ALLOWED_SYMBOLS)
    assert set(SYMBOL_CATALOGUE) <= permitted, "an instrument the platform trades is not permitted"
    assert permitted <= set(SYMBOL_CATALOGUE), "the gate permits an instrument the platform does not trade"


def test_the_shipped_env_example_matches_the_table() -> None:
    """A deployment copies `.env.example`; its copy is what production runs."""
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    found = [line for line in text.splitlines() if line.startswith("ALLOWED_SYMBOLS=")]
    assert len(found) == 1, f"ALLOWED_SYMBOLS appears {len(found)} times in .env.example"
    shipped = parse_allowed_symbols(found[0].split("=", 1)[1])
    assert shipped == set(SYMBOL_CATALOGUE), (
        "a deployment copying .env.example would trade a different universe than the platform defines"
    )


def test_the_environment_still_narrows_the_set() -> None:
    """The derived default did not remove the operator's control."""
    assert parse_allowed_symbols("XAUUSD") == frozenset({"XAUUSD"})
    assert DEFAULT_ALLOWED_SYMBOLS != "XAUUSD"


# ── no second list may re-grow ────────────────────────────────────────────────


def test_the_trading_module_reads_the_table_rather_than_holding_one() -> None:
    """`api/trading.py` must import the table, not define a copy of it.

    Identity, not equality: an equal-but-separate dict is the second list this
    file exists to prevent, and it would start drifting the day someone edits one.
    """
    from api.trading import _SYMBOL_CATALOGUE

    assert _SYMBOL_CATALOGUE is SYMBOL_CATALOGUE, (
        "api/trading.py has its own instrument table again — import "
        "api.symbol_catalogue.SYMBOL_CATALOGUE instead, or the allowlist and the UI "
        "will drift out of agreement exactly as they did on 2026-10-16"
    )


def test_the_auth_module_derives_the_default_rather_than_typing_it() -> None:
    """The literal is the defect; its value was only ever the symptom."""
    source = (REPO / "api" / "auth.py").read_text(encoding="utf-8")
    code = re.sub(r"^\s*#.*$", "", source, flags=re.M)
    # The shape being forbidden is a *typed instrument list* — two or more codes.
    # A first cut matched any string literal and fired on the repaired line's own
    # `",".join(...)`, which would have made the guard a reason not to fix the bug.
    hits = re.findall(r"DEFAULT_ALLOWED_SYMBOLS\s*=\s*\"([A-Z]{4,7}(?:,[A-Z]{4,7})+)\"", code)
    assert not hits, (
        "api/auth.py hardcodes the allowlist again: "
        f"{hits}. Derive it from api.symbol_catalogue.SYMBOL_CATALOGUE — eight typed symbols "
        "against seventeen traded ones is what the terminal 400'd on."
    )


def test_the_frontend_catalogue_mirrors_the_table() -> None:
    """The UI's offline default is the same universe as the server's.

    The hook fetches the catalogue and falls back to this list, so a symbol here
    that the server does not trade is an offer that 404s, and one here that is
    missing is a symbol no page can show when that fetch fails.
    """
    src = (REPO / "frontend" / "src" / "hooks" / "useTradeableSymbols.ts").read_text(encoding="utf-8")
    block = re.search(r"BUILTIN_CATALOGUE[^=]*=\s*\[([\s\S]*?)\n\];", src)
    assert block, "BUILTIN_CATALOGUE not found in useTradeableSymbols.ts"
    offered = re.findall(r"^\s*\[\s*'([^']+)'", block.group(1), flags=re.M)
    assert offered, "BUILTIN_CATALOGUE parsed as empty"
    assert set(offered) == set(SYMBOL_CATALOGUE), (
        f"the frontend offers {sorted(set(offered) - set(SYMBOL_CATALOGUE))} the server does not trade "
        f"and omits {sorted(set(SYMBOL_CATALOGUE) - set(offered))}"
    )


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
