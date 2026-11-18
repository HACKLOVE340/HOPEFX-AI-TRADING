"""
tests/unit/test_instrument_allowlist_agrees.py
==============================================
The deployed terminal offered ETH/USD in its symbol dropdown and answered

    Symbol 'ETHUSD' is not in the permitted instrument list.

Four lists of instruments existed and none of them agreed:

  1. ``frontend/src/pages/Trading.tsx`` — what the UI lets you select.
  2. ``api/auth.py::ALLOWED_SYMBOLS``  — what ``validate_order_symbol`` enforces
     (default included ETHUSD).
  3. ``api/server.py::_ALLOWED_SYMBOLS`` — what the order routes enforce
     (its own hardcoded literal, which did **not** include ETHUSD).
  4. ``.env.example``                  — what a deployment actually copies into
     its ``.env``; also missing ETHUSD, which is why production rejected it.

So the instrument was permitted by one gate and refused by another, and the
gate a real deployment ran was the refusing one. This is the writer/reader
divergence again, in configuration rather than code.

These tests pin the invariant that matters: **a symbol the UI offers must be
accepted by every gate that can see it.** They deliberately read the shipped
default and the shipped ``.env.example`` rather than the process environment,
because the process environment in CI is not what a deployment runs.

**2026-11-06 (ADR 0046) — the UI half of this file was re-anchored.** It used to
parse ``const SYMBOLS`` out of ``Trading.tsx``; that array stopped existing when
the chart pickers started reading the deployment's history coverage (ADR 0043),
and the parser's failure aborted collection of the entire unit suite — one stale
regex holding 31,000 tests hostage. What the terminal offers is no longer a
frontend literal at all: the order ticket offers what the feed broadcasts, the
trade strip derives from the server's own catalogue (ADR 0044). So the gate is
now pinned to those authorities directly: every symbol the feed config prices
must be permitted, and every symbol the strip derives must be permitted, both
against the code default and the ``.env.example`` copy. Repairing this also
exposed the live defect the old parser had been looking at the wrong page to
find: the gate still permitted the old 8 while the terminal offered 12, so
XAG/USD, XPT/USD, NZD/USD and USD/CAD orders 400'd in a default deployment —
the ETHUSD failure with four more names, pre-existing since the strip was a
hand list.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FEED_CONFIG = ROOT / "config" / "multi_source_feed.yaml"


def _canonical(sym: str) -> str:
    from utils.symbol import canonical

    return canonical(sym)


def _env_example_allowed() -> frozenset[str]:
    """The ALLOWED_SYMBOLS value a fresh deployment copies from .env.example."""
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    matches = [line.split("=", 1)[1] for line in text.splitlines() if line.startswith("ALLOWED_SYMBOLS=")]
    assert matches, ".env.example no longer defines ALLOWED_SYMBOLS"
    assert len(matches) == 1, f"ALLOWED_SYMBOLS defined {len(matches)} times in .env.example"

    from api.auth import parse_allowed_symbols

    return parse_allowed_symbols(matches[0])


def _broadcast_symbols() -> set[str]:
    """The symbols the price channel actually broadcasts — the order ticket's
    dropdown is the live price keys, so this is what the terminal can offer."""
    from api.ws_live import _SYMBOLS
    from utils.symbol import canonical

    assert _SYMBOLS, "the broadcaster exposes no symbols — the import has gone stale"
    return {canonical(k) for k in _SYMBOLS}


def _strip_symbols() -> list[str]:
    """The trade strip's universe, derived exactly as the frontend derives it
    (ADR 0044/0048): six-letter tickers slash-joined, the rest passed through —
    the catalogue is exactly the offerable set."""
    from api.trading import _SYMBOL_CATALOGUE

    strip = [f"{s[:3]}/{s[3:]}" if re.fullmatch(r"[A-Za-z]{6}", s) else s for s in _SYMBOL_CATALOGUE]
    assert strip, "catalogue has no members — the derivation has gone stale"
    return strip


# ── The shipped defaults agree with each other ────────────────────────────────


def test_server_and_auth_enforce_the_same_default_allowlist():
    """api/server.py must not carry its own copy of the literal.

    Conditional now, because the file no longer parses an allowlist at all: the compatibility
    registrars that consumed `_ALLOWED_SYMBOLS`/`_MAX_QTY` were deleted on owner decision
    2026-11-18, and they never enforced what they were handed — they forwarded to
    `Depends(trading.place_order)`, which does. Requiring the import to be present would have
    asserted a dependency the app has outgrown, so the contract is stated as it should be: *if*
    `api/server.py` ever mentions the allowlist again, it must import the constant rather than
    restate it.
    """
    src = (ROOT / "api/server.py").read_text(encoding="utf-8")
    code = re.sub(r"^\s*#.*$", "", src, flags=re.M)

    # The old divergent literal, or any second hardcoded instrument list.
    assert "XAUUSD,EURUSD" not in code, (
        "api/server.py has re-grown a hardcoded ALLOWED_SYMBOLS default. "
        "Import DEFAULT_ALLOWED_SYMBOLS from api.auth instead — the two copies "
        "drifted on ETHUSD and shipped two different gates."
    )
    if "ALLOWED_SYMBOLS" in code:
        assert "DEFAULT_ALLOWED_SYMBOLS" in code, (
            "api/server.py reads ALLOWED_SYMBOLS without importing the shared default — the "
            "divergence pattern that shipped two different instrument gates"
        )


def test_env_example_matches_the_code_default():
    from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols

    assert _env_example_allowed() == parse_allowed_symbols(DEFAULT_ALLOWED_SYMBOLS), (
        ".env.example and api/auth.DEFAULT_ALLOWED_SYMBOLS disagree. A deployment "
        "runs the .env.example copy, so this divergence is what users hit."
    )


def test_the_gate_permits_every_symbol_the_terminal_can_offer():
    """The order ticket offers what the price channel broadcasts. A broadcast
    symbol the gate refuses is the ETHUSD defect again: fetchable, quotable,
    selectable — and then a 400 the moment the operator commits. The reverse
    holds too: a permitted symbol nothing broadcasts is an order the system
    cannot price, so it stays refused (fail closed) until it is offerable."""
    from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols

    offered = _broadcast_symbols()
    permitted = parse_allowed_symbols(DEFAULT_ALLOWED_SYMBOLS)

    assert offered <= permitted, (
        f"the price channel broadcasts {sorted(offered - permitted)} but the "
        "default gate refuses them. The terminal offers them, the operator "
        "commits, the order 400s. Permit them or stop broadcasting them — "
        "but make the two lists agree (ADR 0046)."
    )
    assert permitted <= offered, (
        f"the default gate permits {sorted(permitted - offered)} but nothing "
        "broadcasts them: an order would be accepted for an instrument no "
        "surface can quote. Fail closed — broadcast it or refuse it (ADR 0046)."
    )


# ── Every instrument the UI offers is actually permitted ──────────────────────


@pytest.mark.parametrize("ui_symbol", _strip_symbols())
def test_every_symbol_the_terminal_offers_is_permitted(ui_symbol):
    from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols

    canonical = _canonical(ui_symbol)
    shipped_default = parse_allowed_symbols(DEFAULT_ALLOWED_SYMBOLS)

    assert canonical in shipped_default, (
        f"the trade strip offers {ui_symbol!r} (canonical {canonical!r}) but the "
        f"code default does not permit it. Selecting it returns 400."
    )
    assert canonical in _env_example_allowed(), (
        f"the trade strip offers {ui_symbol!r} (canonical {canonical!r}) but "
        f".env.example does not permit it — this is the exact ETHUSD failure."
    )
    assert canonical in _env_example_allowed(), (
        f"Trading.tsx offers {ui_symbol!r} (canonical {canonical!r}) but "
        f".env.example does not permit it — this is the exact ETHUSD failure."
    )


def test_ethusd_specifically_is_permitted():
    """The reported failure, pinned by name so a rename cannot quietly drop it."""
    from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols

    assert "ETHUSD" in parse_allowed_symbols(DEFAULT_ALLOWED_SYMBOLS)
    assert "ETHUSD" in _env_example_allowed()


# ── Parsing is forgiving of the way people actually write env vars ────────────


def test_spaces_after_commas_do_not_silently_disable_an_instrument():
    """`XAUUSD, ETHUSD` used to yield the member " ETHUSD", matching nothing."""
    from api.auth import parse_allowed_symbols

    assert parse_allowed_symbols("XAUUSD, ETHUSD") == frozenset({"XAUUSD", "ETHUSD"})
    assert parse_allowed_symbols("xauusd,ethusd") == frozenset({"XAUUSD", "ETHUSD"})
    assert parse_allowed_symbols("XAUUSD,,ETHUSD,") == frozenset({"XAUUSD", "ETHUSD"})


def test_an_empty_allowlist_permits_nothing_rather_than_everything():
    """Fail closed: a blank or missing value must not become a wildcard."""
    from api.auth import parse_allowed_symbols

    assert parse_allowed_symbols("") == frozenset()
    assert parse_allowed_symbols(None) == frozenset()
    assert parse_allowed_symbols("   ") == frozenset()
